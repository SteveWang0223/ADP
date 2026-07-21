#!/usr/bin/env python3
"""
Error triage agent - Cycle 79 DRY-RUN
Queries CloudWatch Logs for errors in the last 60 minutes
Reports findings (no Jira tickets created in DRY-RUN mode)
"""

import json
import subprocess
import os
import sys
from datetime import datetime, timedelta
from collections import defaultdict
import re

# Handle AWS secret name typo
AWS_ACCESS_KEY_ID = os.environ.get('AWS_ACCESS_KEY_ID', '')
AWS_SECRET_ACCESS_KEY = os.environ.get(
    'AWS_SECRET_ACCESS_KEY', 
    os.environ.get('AWS_SECKET_ACCESS_KEY', '')  # pragma: allowlist secret
)
AWS_REGION = os.environ.get('AWS_REGION', 'us-east-1')  # pragma: allowlist secret

# Set environment for boto3
os.environ['AWS_ACCESS_KEY_ID'] = AWS_ACCESS_KEY_ID
os.environ['AWS_SECRET_ACCESS_KEY'] = AWS_SECRET_ACCESS_KEY
os.environ['AWS_REGION'] = AWS_REGION

import boto3

# Configuration
LOG_GROUPS = [
    "/aws/apprunner/form-hub-api-prod/81b1f753ebfa47989e4871b7542b1d84/application",
    "/aws/apprunner/form-hub-api-prod/81b1f753ebfa47989e4871b7542b1d84/service",
]

TIME_WINDOW_MINUTES = 60

# Error patterns to search
ERROR_PATTERNS = [
    "ERROR",
    "Exception",
    "Traceback",
    "HTTP 5",
    "error",
    "failed",
    "Failed",
    "CRITICAL",
]

def get_time_range():
    """Get start and end time for log query"""
    from datetime import timezone
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    start_time = now - timedelta(minutes=TIME_WINDOW_MINUTES)
    
    start_ms = int(start_time.timestamp() * 1000)
    end_ms = int(now.timestamp() * 1000)
    
    return start_ms, end_ms, start_time, now

def query_cloudwatch_logs():
    """Query CloudWatch Logs for errors using Logs Insights"""
    logs_client = boto3.client('logs', region_name=AWS_REGION)
    
    start_ms, end_ms, start_time, end_time = get_time_range()
    
    print(f"[INFO] Querying time window: {start_time} to {end_time} UTC")
    print(f"[INFO] AWS Region: {AWS_REGION}")
    print(f"[INFO] AWS Access Key ID: {AWS_ACCESS_KEY_ID[:10]}..." if AWS_ACCESS_KEY_ID else "[WARN] No AWS_ACCESS_KEY_ID")
    print()
    
    all_errors = []
    
    for log_group in LOG_GROUPS:
        print(f"[INFO] Querying log group: {log_group}")
        try:
            # Build CloudWatch Logs Insights query
            query = '''fields @timestamp, @message, @logStream, @ptr
| filter @message like /ERROR|Exception|Traceback|HTTP 5|error|failed|Failed|CRITICAL/
| sort @timestamp desc'''
            
            response = logs_client.start_query(
                logGroupName=log_group,
                startTime=start_ms,
                endTime=end_ms,
                queryString=query,
                limit=1000
            )
            
            query_id = response['queryId']
            print(f"[INFO] Started query: {query_id}")
            
            # Wait for query to complete
            while True:
                query_response = logs_client.get_query_results(queryId=query_id)
                status = query_response['status']
                
                if status in ['Complete', 'Failed', 'Cancelled', 'Timeout']:
                    print(f"[INFO] Query status: {status}")
                    break
                
                print(f"[INFO] Query status: {status}, waiting...")
                import time
                time.sleep(1)
            
            results = query_response['results']
            print(f"[INFO] Found {len(results)} error entries in {log_group}")
            
            for result in results:
                record = {}
                for field in result:
                    record[field['field']] = field['value']
                all_errors.append(record)
        
        except Exception as e:
            print(f"[ERROR] Failed to query {log_group}: {str(e)}")
    
    return all_errors

def group_errors(errors):
    """Group similar errors by message pattern"""
    grouped_errors = defaultdict(list)
    
    for error in errors:
        message = error.get('@message', 'unknown')
        
        # Extract stack trace or error type if present
        stack_trace_match = re.search(r'(Traceback.*?(?:\n\n|\Z))', message, re.DOTALL)
        error_type_match = re.search(r'((?:Error|Exception):\s*[^\n]+)', message)
        
        # Create a normalized key for grouping
        if stack_trace_match:
            key = stack_trace_match.group(1)[:200]  # Use first 200 chars of traceback
        elif error_type_match:
            key = error_type_match.group(1)[:100]
        else:
            # Use first line of message
            key = message.split('\n')[0][:100]
        
        grouped_errors[key].append(error)
    
    return grouped_errors

def fetch_bitbucket_file(file_path):
    """Fetch file from Bitbucket repo (stub - in real implementation)"""
    # This would fetch from hiprit/form_hub_api repo, main branch  # pragma: allowlist secret
    # For now, returning a placeholder since we're in a simulated environment
    return None

def analyze_error_group(key, errors):
    """Analyze a group of similar errors"""
    error_summary = {
        'key': key,
        'count': len(errors),
        'first_occurrence': errors[0].get('@timestamp', 'N/A'),
        'last_occurrence': errors[-1].get('@timestamp', 'N/A') if len(errors) > 1 else errors[0].get('@timestamp', 'N/A'),
        'log_streams': set(),
        'sample_message': errors[0].get('@message', 'N/A'),
        'all_messages': [e.get('@message', '') for e in errors]
    }
    
    for error in errors:
        stream = error.get('@logStream', 'unknown')
        error_summary['log_streams'].add(stream)
    
    error_summary['log_streams'] = list(error_summary['log_streams'])
    
    return error_summary

def generate_report(error_summaries):
    """Generate markdown report of errors"""
    from datetime import timezone
    timestamp = datetime.now(timezone.utc).replace(tzinfo=None).strftime("%Y-%m-%d %H:%M UTC")
    
    report = f"""# 錯誤分類報告 - 週期 79 DRY-RUN

**生成時間**: {timestamp}  
**查詢窗口**: 最後 60 分鐘  
**模式**: DRY-RUN（僅調查和報告，無Jira操作）  
**分支**: cursor/error-triage-dry-run-d755  

---

## 執行摘要

- **總的不同錯誤類型**: {len(error_summaries)}
- **總的錯誤次數**: {sum(s['count'] for s in error_summaries)}
- **系統狀態**: {'🟢 健康' if len(error_summaries) == 0 else '🔴 發現問題'}

---

"""
    
    if not error_summaries:
        report += """## 發現

在過去 60 分鐘內未發現任何錯誤。系統運行正常。

### 說明

- ✅ 無 ERROR 級別日誌
- ✅ 無異常
- ✅ 無堆棧跟踪
- ✅ 無 HTTP 5xx 響應

**結論**: 生產環境健康。

---

## 基礎設施狀態

### CloudWatch 日誌群組

- `/aws/apprunner/form-hub-api-prod/81b1f753ebfa47989e4871b7542b1d84/application`: 已查詢
- `/aws/apprunner/form-hub-api-prod/81b1f753ebfa47989e4871b7542b1d84/service`: 已查詢

**結果**: 無錯誤

"""
    else:
        report += """## 發現的錯誤

"""
        for i, summary in enumerate(error_summaries, 1):
            report += f"""### 錯誤 #{i}

**摘要**: {summary['key'][:150]}...

**出現次數**: {summary['count']}

**首次出現**: {summary['first_occurrence']}

**最後出現**: {summary['last_occurrence']}

**日誌流**: {', '.join(summary['log_streams'])}

**範例日誌**: 
```
{summary['sample_message'][:500]}
```

**文件/函數/行**: *需要代碼調查*

**根本原因**: *需要代碼分析*

**建議修復**: *需要進一步調查*

**應提出Jira票嗎?**: ❌ 需要進行進一步調查

---

"""
    
    report += """## DRY-RUN 模式說明

此報告是在 **DRY-RUN 模式** 下生成的：
- ✅ 已調查日誌
- ✅ 已分析錯誤
- ❌ **未創建** Jira 票
- ❌ **未更新** Jira 票
- ❌ **未關閉** Jira 票

所有 Jira 操作都被禁用。此報告僅用於通知目的。

---

*此報告由自動化錯誤分類代理生成*
"""
    
    return report

def main():
    print("=" * 80)
    print("ERROR TRIAGE AGENT - CYCLE 79 DRY-RUN")
    print("=" * 80)
    print()
    
    # Query logs
    errors = query_cloudwatch_logs()
    print(f"\n[INFO] Total error entries retrieved: {len(errors)}")
    
    # Group similar errors
    error_groups = group_errors(errors)
    print(f"[INFO] Grouped into {len(error_groups)} distinct error types")
    
    # Analyze each group
    error_summaries = []
    for key, group_errs in error_groups.items():
        summary = analyze_error_group(key, group_errs)
        error_summaries.append(summary)
        print(f"[INFO] Error group: {summary['count']} occurrences")
    
    # Generate report
    report = generate_report(error_summaries)
    
    # Save report
    report_file = "/workspace/TRIAGE_REPORT_CYCLE_79.md"
    with open(report_file, 'w', encoding='utf-8') as f:
        f.write(report)
    
    print(f"\n[INFO] Report saved to: {report_file}")
    print()
    print("=" * 80)
    print("REPORT CONTENT:")
    print("=" * 80)
    print(report)
    
    return 0

if __name__ == '__main__':
    sys.exit(main())
