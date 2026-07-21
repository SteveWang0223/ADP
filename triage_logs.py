#!/usr/bin/env python3
"""
Error Triage Agent - DRY-RUN Mode
Investigates CloudWatch logs and reports issues without creating Jira tickets.
"""

import json
import os
import sys
import re
from datetime import datetime, timedelta
from collections import defaultdict

import boto3


def setup_aws_client():
    """Setup AWS CloudWatch Logs client with proper credential handling."""
    # Handle AWS_SECKET_ACCESS_KEY typo
    secret_key = os.environ.get('AWS_SECRET_ACCESS_KEY')
    if not secret_key:
        secret_key = os.environ.get('AWS_SECKET_ACCESS_KEY')
    
    region = os.environ.get('AWS_REGION', 'us-east-1')  # pragma: allowlist secret
    access_key = os.environ.get('AWS_ACCESS_KEY_ID')
    
    if not all([access_key, secret_key, region]):
        print("❌ 缺少AWS認證。請在Cursor Dashboard設置秘密。")
        print(f"   已設置: ACCESS_KEY={bool(access_key)}, SECRET_KEY={bool(secret_key)}, REGION={bool(region)}")
        sys.exit(1)
    
    return boto3.client(
        'logs',
        region_name=region,
        aws_access_key_id=access_key,
        aws_secret_access_key=secret_key
    )


def query_logs(client, log_group, hours=1):
    """Query CloudWatch logs for the last N hours."""
    end_time = datetime.utcnow()
    start_time = end_time - timedelta(hours=hours)
    
    start_ms = int(start_time.timestamp() * 1000)
    end_ms = int(end_time.timestamp() * 1000)
    
    print(f"\n🔍 查詢日誌群組: {log_group}")
    print(f"   時間範圍: {start_time.isoformat()}Z 到 {end_time.isoformat()}Z")
    
    # Query patterns for errors
    error_patterns = [
        "fields @timestamp, @message",
        "| filter @message like /ERROR|Exception|Traceback|5[0-9]{2}\\s+/",
        "| stats count() as count by @message"
    ]
    
    query = " ".join(error_patterns)
    
    try:
        # Start query execution
        response = client.start_query(
            logGroupName=log_group,
            startTime=start_ms,
            endTime=end_ms,
            queryString=query,
            limit=1000
        )
        
        query_id = response['queryId']
        print(f"   查詢ID: {query_id}")
        
        # Wait for query to complete
        import time
        max_attempts = 30
        for attempt in range(max_attempts):
            result = client.get_query_results(queryId=query_id)
            status = result['status']
            
            if status == 'Complete':
                print(f"   狀態: ✓ 完成 (嘗試 {attempt + 1})")
                return result['results']
            elif status in ['Failed', 'Cancelled']:
                print(f"   ❌ 查詢 {status}")
                return []
            
            time.sleep(1)
        
        print(f"   ⚠️ 查詢超時")
        return []
        
    except Exception as e:
        error_msg = str(e)
        if 'ResourceNotFoundException' in error_msg:
            print(f"   ❌ 日誌群組不存在或無法訪問")
        else:
            print(f"   ❌ 查詢錯誤: {error_msg}")
        return []


def parse_log_results(results):
    """Parse CloudWatch Logs Insights query results into structured format."""
    logs = []
    
    for result in results:
        log_entry = {}
        for field in result:
            log_entry[field['field']] = field['value']
        logs.append(log_entry)
    
    return logs


def group_errors(logs):
    """Group similar errors by message/stack trace."""
    error_groups = defaultdict(list)
    
    for log in logs:
        message = log.get('@message', '')
        
        # Normalize message for grouping (remove timestamps and variable parts)
        normalized = re.sub(r'\d{4}-\d{2}-\d{2}', '<DATE>', message)
        normalized = re.sub(r'\d{2}:\d{2}:\d{2}', '<TIME>', normalized)
        normalized = re.sub(r'0x[0-9a-f]+', '<HEX>', normalized)
        
        error_groups[normalized].append(log)
    
    return error_groups


def read_bitbucket_file(file_path):
    """Read a file from the Bitbucket repo (simulated for now)."""
    # In real scenario, would use Bitbucket API or git clone
    # For this DRY-RUN, we simulate or use available local info
    try:
        # Try to read from workspace if repo is cloned
        full_path = os.path.join('/workspace', file_path)
        if os.path.exists(full_path):
            with open(full_path, 'r') as f:
                return f.read()
    except:
        pass
    
    return None


def generate_report(error_groups):
    """Generate the triage report."""
    report = []
    report.append("# 錯誤分類報告 - DRY-RUN 模式\n")
    report.append(f"**時間**: {datetime.utcnow().isoformat()}Z\n")
    report.append(f"**模式**: DRY-RUN (僅報告，無Jira操作)\n\n")
    
    if not error_groups:
        report.append("## 結論\n")
        report.append("✅ **未發現任何錯誤** - 系統在本報告期間運行正常。\n")
        return "\n".join(report)
    
    report.append(f"## 摘要\n")
    report.append(f"發現 **{len(error_groups)}** 類不同錯誤\n\n")
    
    issue_num = 1
    for normalized_msg, logs in sorted(error_groups.items(), key=lambda x: len(x[1]), reverse=True):
        report.append(f"### 問題 #{issue_num}\n")
        report.append(f"**發生次數**: {len(logs)}\n\n")
        
        # Get the first log as representative
        sample_log = logs[0]
        report.append(f"**原始訊息**:\n```\n{sample_log.get('@message', 'N/A')[:500]}\n```\n\n")
        
        report.append(f"**根本原因**:\n")
        report.append(f"需要進一步調查代碼庫\n\n")
        
        report.append(f"**建議修復**:\n")
        report.append(f"待定\n\n")
        
        report.append(f"**是否開啟Jira票**:\n")
        report.append(f"❓ 待評估\n\n")
        
        issue_num += 1
    
    return "\n".join(report)


def main():
    """Main triage execution."""
    print("=" * 60)
    print("🚀 錯誤分類自動化 - DRY-RUN 模式")
    print("=" * 60)
    
    # Setup
    print("\n⚙️  環境設置...")
    client = setup_aws_client()
    print("   ✓ AWS客户端已初始化")
    
    # Query logs
    print("\n📊 收集日誌...")
    log_groups = [
        "/aws/apprunner/form-hub-api-prod/81b1f753ebfa47989e4871b7542b1d84/application",
        "/aws/apprunner/form-hub-api-prod/81b1f753ebfa47989e4871b7542b1d84/service"
    ]
    
    all_logs = []
    for log_group in log_groups:
        results = query_logs(client, log_group, hours=1)
        logs = parse_log_results(results)
        all_logs.extend(logs)
        print(f"   發現 {len(logs)} 筆日誌")
    
    # Group and analyze
    print("\n🔎 分析和分組...")
    error_groups = group_errors(all_logs)
    print(f"   發現 {len(error_groups)} 類不同錯誤")
    
    # Generate report
    print("\n📝 生成報告...")
    report = generate_report(error_groups)
    
    # Save report
    report_file = f"TRIAGE_REPORT_CYCLE_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}.md"
    with open(report_file, 'w') as f:
        f.write(report)
    print(f"   ✓ 報告已保存: {report_file}")
    
    print("\n" + "=" * 60)
    print("✅ 完成")
    print("=" * 60)
    
    return report


if __name__ == '__main__':
    main()
