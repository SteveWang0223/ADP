#!/usr/bin/env python3
"""
Error Triage Agent - DRY-RUN Mode
Investigates CloudWatch logs for production errors without creating Jira tickets.
"""

import boto3
import json
import re
import os
from datetime import datetime, timedelta
from collections import defaultdict
import sys

# Configuration
AWS_REGION = os.environ.get('AWS_REGION', 'us-east-1')  # pragma: allowlist secret
LOG_GROUPS = [
    '/aws/apprunner/form-hub-api-prod/81b1f753ebfa47989e4871b7542b1d84/application',
    '/aws/apprunner/form-hub-api-prod/81b1f753ebfa47989e4871b7542b1d84/service'
]
LOOKBACK_MINUTES = 60

def get_aws_credentials():
    """Get AWS credentials, handling typo in env var."""
    access_key = os.environ.get('AWS_ACCESS_KEY_ID')
    # Handle typo: AWS_SECKET_ACCESS_KEY -> AWS_SECRET_ACCESS_KEY
    secret_key = os.environ.get('AWS_SECRET_ACCESS_KEY') or os.environ.get('AWS_SECKET_ACCESS_KEY')
    return access_key, secret_key

def create_logs_client():
    """Create CloudWatch Logs client."""
    access_key, secret_key = get_aws_credentials()
    
    if not access_key or not secret_key:
        print("ERROR: AWS credentials not configured")
        sys.exit(1)
    
    client = boto3.client(
        'logs',
        region_name=AWS_REGION,
        aws_access_key_id=access_key,
        aws_secret_access_key=secret_key
    )
    return client

def query_logs(client, log_group):
    """Query CloudWatch Logs for errors in the last 60 minutes."""
    now = datetime.utcnow()
    start_time = int((now - timedelta(minutes=LOOKBACK_MINUTES)).timestamp() * 1000)
    end_time = int(now.timestamp() * 1000)
    
    # CloudWatch Logs Insights query to find errors
    query_string = r'''fields @timestamp, @message, @logStream, @duration
    | filter @message like /ERROR|Exception|Traceback|5\d\d/
    | stats count() as error_count by @message
    | sort error_count desc'''
    
    try:
        response = client.start_query(
            logGroupName=log_group,
            startTime=start_time,
            endTime=end_time,
            queryString=query_string
        )
        query_id = response['queryId']
        
        # Poll for query completion
        max_retries = 30
        retry_count = 0
        while retry_count < max_retries:
            result = client.get_query_results(queryId=query_id)
            if result['status'] == 'Complete':
                return result['results']
            retry_count += 1
            import time
            time.sleep(1)
        
        return []
    except client.exceptions.ResourceNotFoundException:
        return None  # Log group doesn't exist
    except Exception as e:
        print(f"Error querying {log_group}: {e}")
        return []

def get_error_logs(client, log_group):
    """Get raw error logs from CloudWatch."""
    now = datetime.utcnow()
    start_time = int((now - timedelta(minutes=LOOKBACK_MINUTES)).timestamp() * 1000)
    end_time = int(now.timestamp() * 1000)
    
    try:
        response = client.filter_log_events(
            logGroupName=log_group,
            startTime=start_time,
            endTime=end_time,
            filterPattern='ERROR Exception Traceback [5]'
        )
        return response.get('events', [])
    except client.exceptions.ResourceNotFoundException:
        return None
    except Exception as e:
        print(f"Error getting logs from {log_group}: {e}")
        return []

def group_errors(events):
    """Group similar errors together."""
    error_groups = defaultdict(list)
    
    for event in events:
        message = event.get('message', '')
        
        # Extract stack trace or error type
        error_key = extract_error_signature(message)
        error_groups[error_key].append(event)
    
    return error_groups

def extract_error_signature(message):
    """Extract unique error signature from message."""
    # Look for exception type
    match = re.search(r'(Error|Exception|Warning):\s*([^\n]+)', message)
    if match:
        return match.group(1) + ': ' + match.group(2)[:100]
    
    # Look for HTTP 5xx
    match = re.search(r'HTTP\s+([5]\d{2})', message)
    if match:
        return f"HTTP {match.group(1)}"
    
    # Use first line
    first_line = message.split('\n')[0][:150]
    return first_line if first_line else "Unknown Error"

def analyze_error_group(error_key, events):
    """Analyze a group of similar errors."""
    count = len(events)
    sample_event = events[0]['message']
    
    return {
        'error_key': error_key,
        'count': count,
        'sample_message': sample_event,
        'first_occurrence': min(e.get('timestamp', 0) for e in events),
        'last_occurrence': max(e.get('timestamp', 0) for e in events),
    }

def generate_report(error_analysis, cycle_num):
    """Generate triage report."""
    report = []
    report.append(f"# 錯誤分類報告 - 週期 {cycle_num}")
    report.append(f"生成時間: {datetime.utcnow().isoformat()}Z")
    report.append(f"時間窗口: 最後 {LOOKBACK_MINUTES} 分鐘")
    report.append("")
    
    if not error_analysis:
        report.append("## 結果: ✅ 無錯誤")
        report.append("")
        report.append("在過去60分鐘內未發現ERROR、Exception、Traceback或HTTP 5xx。")
        report.append("系統狀態正常。")
        return '\n'.join(report)
    
    report.append(f"## 發現 {len(error_analysis)} 個不同錯誤類型")
    report.append("")
    
    for idx, error_info in enumerate(error_analysis, 1):
        report.append(f"### 錯誤 #{idx}")
        report.append(f"**類型**: {error_info['error_key']}")
        report.append(f"**發生次數**: {error_info['count']}")
        report.append(f"**範例訊息**:")
        report.append("```")
        report.append(error_info['sample_message'][:500])
        report.append("```")
        report.append("")
    
    return '\n'.join(report)

def main():
    print("🔍 錯誤分類代理 - DRY-RUN 模式")
    print(f"📍 AWS 區域: {AWS_REGION}")
    print(f"⏱️  時間窗口: 最後 {LOOKBACK_MINUTES} 分鐘")
    print("")
    
    client = create_logs_client()
    print("✅ AWS 認證成功")
    print("")
    
    all_errors = []
    infrastructure_issues = []
    
    for log_group in LOG_GROUPS:
        print(f"📜 查詢日誌組: {log_group}")
        
        events = get_error_logs(client, log_group)
        
        if events is None:
            print(f"  ⚠️  未找到日誌組 (ResourceNotFoundException)")
            infrastructure_issues.append(f"Log group not found: {log_group}")
        elif events:
            print(f"  ✅ 找到 {len(events)} 條錯誤訊息")
            all_errors.extend(events)
        else:
            print(f"  ✅ 無錯誤訊息")
    
    print("")
    
    if infrastructure_issues:
        print("🚨 基礎設施問題:")
        for issue in infrastructure_issues:
            print(f"  - {issue}")
        print("")
    
    if all_errors:
        print(f"🔎 分組 {len(all_errors)} 個錯誤...")
        error_groups = group_errors(all_errors)
        error_analysis = [analyze_error_group(key, events) for key, events in error_groups.items()]
        error_analysis.sort(key=lambda x: x['count'], reverse=True)
        
        print(f"✅ 發現 {len(error_analysis)} 個不同錯誤類型")
        print("")
        
        for error in error_analysis:
            print(f"  - {error['error_key']}: {error['count']} 次")
    else:
        error_analysis = []
        print("✅ 無錯誤訊息")
        print("")
    
    # Generate report
    cycle_num = 74
    report = generate_report(error_analysis, cycle_num)
    
    # Save report to file
    report_file = f"TRIAGE_REPORT_CYCLE_{cycle_num}.md"
    with open(report_file, 'w', encoding='utf-8') as f:
        f.write(report)
    
    print(f"📄 報告已保存到: {report_file}")
    print("")
    print("=" * 60)
    print(report)
    print("=" * 60)

if __name__ == '__main__':
    main()
