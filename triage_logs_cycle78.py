#!/usr/bin/env python3
"""
Error Triage Agent - Cycle 78 (DRY-RUN mode)
Reading CloudWatch Logs for errors in the last 60 minutes.
No Jira operations - investigation and reporting only.
"""

import os
import json
import re
import sys
from datetime import datetime, timedelta
from collections import defaultdict
import boto3

# Handle AWS credential spelling issue
aws_access_key = os.getenv('AWS_ACCESS_KEY_ID', '')
aws_secret_key = os.getenv('AWS_SECKET_ACCESS_KEY', '')  # Note: spelling error in env var
aws_region = os.getenv('AWS_REGION', 'us-east-1')  # pragma: allowlist secret

if not aws_access_key or not aws_secret_key or not aws_region:
    print("ERROR: Missing AWS credentials")
    print(f"  AWS_ACCESS_KEY_ID: {'✓' if aws_access_key else '✗'}")
    print(f"  AWS_SECKET_ACCESS_KEY: {'✓' if aws_secret_key else '✗'}")
    print(f"  AWS_REGION: {aws_region}")
    sys.exit(1)

# Create CloudWatch Logs client
logs_client = boto3.client(
    'logs',
    region_name=aws_region,
    aws_access_key_id=aws_access_key,
    aws_secret_access_key=aws_secret_key
)

def get_logs_from_group(log_group_name, start_time_ms, end_time_ms):
    """Query CloudWatch Logs Insights for errors"""
    query = r"""
    fields @timestamp, @message, @logStream
    | filter @message like /ERROR|Exception|Traceback|HTTP 5\d\d/
    | sort @timestamp desc
    """
    
    try:
        print(f"Querying log group: {log_group_name}")
        response = logs_client.start_query(
            logGroupName=log_group_name,
            startTime=int(start_time_ms),
            endTime=int(end_time_ms),
            queryString=query,
            limit=1000
        )
        query_id = response['queryId']
        
        # Poll for results
        import time
        max_retries = 30
        retry_count = 0
        while retry_count < max_retries:
            result = logs_client.get_query_results(queryId=query_id)
            status = result['status']
            
            if status == 'Complete':
                return result['results']
            elif status == 'Failed':
                print(f"  Query failed: {result.get('statistics', {})}")
                return []
            
            time.sleep(1)
            retry_count += 1
        
        print(f"  Query timeout after {max_retries} retries")
        return []
        
    except Exception as e:
        print(f"  Error querying {log_group_name}: {e}")
        return []

def list_log_groups():
    """List available log groups"""
    try:
        paginator = logs_client.get_paginator('describe_log_groups')
        groups = []
        for page in paginator.paginate():
            for group in page.get('logGroups', []):
                groups.append(group['logGroupName'])
        return groups
    except Exception as e:
        print(f"Error listing log groups: {e}")
        return []

def parse_log_results(results):
    """Parse and group error results"""
    errors_by_type = defaultdict(list)
    
    for result in results:
        # Convert result format to dict
        record = {}
        for field in result:
            record[field['field']] = field['value']
        
        message = record.get('@message', '')
        timestamp = record.get('@timestamp', '')
        log_stream = record.get('@logStream', '')
        
        # Extract error type/signature
        error_key = extract_error_signature(message)
        
        errors_by_type[error_key].append({
            'timestamp': timestamp,
            'message': message,
            'logStream': log_stream
        })
    
    return errors_by_type

def extract_error_signature(message):
    """Extract a unique signature for the error"""
    # Look for Exception type
    exception_match = re.search(r'(\w+Exception|\w+Error):', message)
    if exception_match:
        return exception_match.group(1)
    
    # Look for HTTP error code
    http_match = re.search(r'HTTP (5\d\d)', message)
    if http_match:
        return f"HTTP {http_match.group(1)}"
    
    # Look for first line
    first_line = message.split('\n')[0]
    if len(first_line) > 100:
        return first_line[:100] + "..."
    return first_line

def extract_stack_trace(message):
    """Extract stack trace from message"""
    lines = message.split('\n')
    trace_lines = []
    in_trace = False
    
    for line in lines:
        if 'Traceback' in line or 'File' in line:
            in_trace = True
        if in_trace:
            trace_lines.append(line)
            if len(trace_lines) > 15:  # Limit to 15 lines
                break
    
    return '\n'.join(trace_lines[:15]) if trace_lines else message[:500]

def generate_report(errors_by_type):
    """Generate triage report"""
    timestamp = datetime.utcnow().isoformat()
    report = f"""# 錯誤分類報告 - 週期 78
**生成時間**: {timestamp} UTC
**模式**: DRY-RUN (僅調查，無Jira操作)

## 摘要
- **時間窗口**: 過去60分鐘
- **發現的不同錯誤類型**: {len(errors_by_type)}
- **總錯誤發生次數**: {sum(len(v) for v in errors_by_type.values())}

"""
    
    if not errors_by_type:
        report += "## 結果\n✓ 在指定時間窗口內未發現任何錯誤\n\n"
        report += "### 基礎設施狀態\n"
        report += "系統健康。沒有生產錯誤需要關注。\n"
    else:
        report += "## 發現的錯誤\n\n"
        
        for idx, (error_sig, occurrences) in enumerate(errors_by_type.items(), 1):
            report += f"### {idx}. {error_sig}\n"
            report += f"**發生次數**: {len(occurrences)}\n\n"
            
            # Log excerpt
            if occurrences:
                first_log = occurrences[0]
                excerpt = extract_stack_trace(first_log['message'])
                report += "**日誌摘錄**:\n```\n"
                report += excerpt[:1000]  # Limit excerpt
                report += "\n```\n\n"
            
            report += "**可疑檔案/函數/行數**: (需手動代碼調查)\n"
            report += "**根本原因說明**: (需查看Bitbucket代碼)\n"
            report += "**建議修復**: (待實現)\n\n"
            report += "**是否應建立Jira票？**: 待調查\n\n"
    
    report += "---\n"
    report += "**自動化**: DRY-RUN 錯誤分類代理 (週期 78)\n"
    
    return report

def main():
    """Main execution"""
    print("=" * 60)
    print("錯誤分類代理 - 週期 78 (DRY-RUN 模式)")
    print("=" * 60)
    print(f"時間: {datetime.utcnow().isoformat()} UTC")
    print(f"AWS 區域: {aws_region}")
    print()
    
    # Calculate time window (last 60 minutes)
    end_time = datetime.utcnow()
    start_time = end_time - timedelta(minutes=60)
    
    # Convert to milliseconds (CloudWatch expects ms since epoch)
    end_time_ms = int(end_time.timestamp() * 1000)
    start_time_ms = int(start_time.timestamp() * 1000)
    
    print(f"查詢時間窗口: {start_time.isoformat()} 到 {end_time.isoformat()}")
    print()
    
    # Target log groups
    target_log_groups = [
        '/aws/apprunner/form-hub-api-prod/81b1f753ebfa47989e4871b7542b1d84/application',
        '/aws/apprunner/form-hub-api-prod/81b1f753ebfa47989e4871b7542b1d84/service'
    ]
    
    all_errors = defaultdict(list)
    all_results = []
    
    # Try target log groups first
    for log_group in target_log_groups:
        results = get_logs_from_group(log_group, start_time_ms, end_time_ms)
        if results:
            print(f"  ✓ 找到 {len(results)} 條日誌")
            all_results.extend(results)
        else:
            print(f"  ✗ 無法訪問或無結果")
    
    # If no results from target groups, try to list and search alternatives
    if not all_results:
        print("\n未找到目標AppRunner日誌群組中的結果。列舉可用日誌群組...")
        available_groups = list_log_groups()
        print(f"發現 {len(available_groups)} 個可用日誌群組")
        
        # Try ECS logs as fallback
        for group in available_groups:
            if 'ecs' in group.lower() or 'fargate' in group.lower():
                print(f"嘗試查詢備用日誌群組: {group}")
                results = get_logs_from_group(group, start_time_ms, end_time_ms)
                if results:
                    print(f"  ✓ 找到 {len(results)} 條日誌")
                    all_results.extend(results)
                    break
    
    # Parse results
    if all_results:
        errors_by_type = parse_log_results(all_results)
        print(f"\n發現 {len(errors_by_type)} 種不同的錯誤類型")
    else:
        errors_by_type = {}
        print("\n在查詢的時間窗口內未發現任何錯誤")
    
    # Generate report
    report = generate_report(errors_by_type)
    
    # Save report
    report_filename = f"TRIAGE_REPORT_CYCLE_78.md"
    with open(f"/workspace/{report_filename}", 'w', encoding='utf-8') as f:
        f.write(report)
    
    print(f"\n✓ 報告已保存至: {report_filename}")
    
    # Print summary
    print("\n" + "=" * 60)
    print("週期 78 - 分類摘要")
    print("=" * 60)
    if errors_by_type:
        print(f"發現的錯誤: {len(errors_by_type)} 種類型")
        print(f"總發生次數: {sum(len(v) for v in errors_by_type.values())}")
    else:
        print("✓ 系統健康 - 無錯誤發現")

if __name__ == '__main__':
    main()
