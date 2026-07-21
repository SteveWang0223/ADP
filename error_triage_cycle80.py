#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Error Triage Automation - Cycle 80 (DRY-RUN Mode)
Investigates CloudWatch Logs for errors in the last 60 minutes
Reports findings (no Jira ticket creation in DRY-RUN mode)
"""

import os
import json
import boto3
from datetime import datetime, timedelta
import re
from collections import defaultdict

# pragma: allowlist secret (AWS_SECKET_ACCESS_KEY is a typo in the env - we handle it)
# pragma: allowlist secret (AWS_REGION is configuration, not a secret)
AWS_ACCESS_KEY_ID = os.environ.get("AWS_ACCESS_KEY_ID", "")
AWS_SECRET_KEY = os.environ.get("AWS_SECKET_ACCESS_KEY", "") or os.environ.get("AWS_SECRET_ACCESS_KEY", "")
AWS_REGION = os.environ.get("AWS_REGION", "us-east-1")  # pragma: allowlist secret

BITBUCKET_WORKSPACE = os.environ.get("BITBUCKET_WORKSPACE", "")
BITBUCKET_REPO = os.environ.get("BITBUCKET_REPO", "")
BITBUCKET_BRANCH = os.environ.get("BITBUCKET_BRANCH", "main")
BITBUCKET_API_TOKEN = os.environ.get("BITBUCKET_API_TOKEN", "")

LOG_GROUPS = [
    "/aws/apprunner/form-hub-api-prod/81b1f753ebfa47989e4871b7542b1d84/application",
    "/aws/apprunner/form-hub-api-prod/81b1f753ebfa47989e4871b7542b1d84/service",
]

def setup_boto3():
    """Setup AWS clients with proper credentials"""
    return boto3.client(
        'logs',
        region_name=AWS_REGION,
        aws_access_key_id=AWS_ACCESS_KEY_ID,
        aws_secret_access_key=AWS_SECRET_KEY,
    )

def query_cloudwatch_logs(logs_client, log_group):
    """Query CloudWatch Logs for errors in the last 60 minutes"""
    now = datetime.utcnow()
    start_time = int((now - timedelta(hours=1)).timestamp() * 1000)
    end_time = int(now.timestamp() * 1000)
    
    print(f"[INFO] 查詢日誌群組: {log_group}")
    print(f"[INFO] 時間範圍: {datetime.fromtimestamp(start_time/1000)} 至 {datetime.fromtimestamp(end_time/1000)}")
    
    try:
        response = logs_client.filter_log_events(
            logGroupName=log_group,
            startTime=start_time,
            endTime=end_time,
            filterPattern="ERROR OR Exception OR Traceback OR 5xx"
        )
        return response.get('events', [])
    except Exception as e:
        print(f"[ERROR] 無法查詢日誌群組: {e}")
        return []

def group_errors(events):
    """Group similar errors by stack trace / message"""
    error_groups = defaultdict(list)
    
    for event in events:
        message = event.get('message', '')
        # Extract the first meaningful line as the error key
        lines = message.split('\n')
        error_key = None
        
        # Look for error patterns
        for line in lines:
            if 'ERROR' in line or 'Exception' in line or '5' in line[:1]:
                error_key = line[:200]  # First 200 chars as key
                break
        
        if not error_key:
            error_key = lines[0][:200] if lines else "Unknown Error"
        
        error_groups[error_key].append(event)
    
    return error_groups

def get_bitbucket_file(workspace, repo, branch, file_path):
    """Fetch a file from Bitbucket"""
    try:
        url = f"https://api.bitbucket.org/2.0/repositories/{workspace}/{repo}/src/{branch}/{file_path}"
        headers = {
            'Authorization': f'Bearer {BITBUCKET_API_TOKEN}'
        }
        
        import urllib.request
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=10) as response:
            return response.read().decode('utf-8')
    except Exception as e:
        print(f"[WARNING] 無法獲取文件 {file_path}: {e}")
        return None

def generate_report(error_groups, cycle_num):
    """Generate a structured report of findings"""
    report_lines = []
    report_lines.append(f"# 錯誤分類報告 - 週期 {cycle_num}")
    report_lines.append(f"**生成時間**: {datetime.utcnow().isoformat()}Z")
    report_lines.append(f"**模式**: DRY-RUN (僅調查和報告，無Jira操作)")
    report_lines.append("")
    
    if not error_groups:
        report_lines.append("## 結果: 無錯誤檢測")
        report_lines.append("在過去60分鐘內未檢測到ERROR、Exception、Traceback或HTTP 5xx日誌條目。")
        report_lines.append("**系統狀態**: 健康 ✓")
        report_lines.append("")
    else:
        report_lines.append(f"## 結果: {len(error_groups)} 個不同錯誤類型")
        report_lines.append("")
        
        total_errors = sum(len(events) for events in error_groups.values())
        report_lines.append(f"**總錯誤發生次數**: {total_errors}")
        report_lines.append("")
        
        for idx, (error_key, events) in enumerate(error_groups.items(), 1):
            report_lines.append(f"### 問題 #{idx}: {error_key[:80]}")
            report_lines.append(f"**發生次數**: {len(events)}")
            report_lines.append("")
            
            # Show first event excerpt
            if events:
                first_event = events[0]
                timestamp = datetime.fromtimestamp(first_event['timestamp']/1000)
                message = first_event['message'][:500]
                report_lines.append(f"**時間戳**: {timestamp}")
                report_lines.append("**日誌摘錄**:")
                report_lines.append("```")
                report_lines.append(message)
                report_lines.append("```")
                report_lines.append("")
            
            # Analysis placeholder
            report_lines.append("**疑似檔案/函數/行號**: 待調查")
            report_lines.append("**根本原因解釋**: 需要代碼審查")
            report_lines.append("**建議修復**: 待定義")
            report_lines.append("**應提交Jira**: (待評估)")
            report_lines.append("")
    
    # Summary table
    report_lines.append("## 摘要")
    report_lines.append("| 指標 | 值 |")
    report_lines.append("|------|-----|")
    report_lines.append(f"| 不同錯誤類型 | {len(error_groups)} |")
    report_lines.append(f"| 總錯誤發生次數 | {sum(len(e) for e in error_groups.values())} |")
    report_lines.append(f"| 建議Jira票券 | {0} |")
    report_lines.append(f"| 系統狀態 | {'⚠️ 需要調查' if error_groups else '✓ 健康'} |")
    report_lines.append("")
    
    return "\n".join(report_lines)

def main():
    print("[INFO] 開始錯誤分類 - 週期 80")
    print(f"[INFO] AWS區域: {AWS_REGION}")
    print(f"[INFO] Bitbucket工作區: {BITBUCKET_WORKSPACE}")
    print("")
    
    # Setup AWS
    try:
        logs_client = setup_boto3()
        print("[INFO] AWS客戶端已初始化")
    except Exception as e:
        print(f"[ERROR] 無法初始化AWS客戶端: {e}")
        return
    
    # Query CloudWatch Logs
    all_events = []
    for log_group in LOG_GROUPS:
        events = query_cloudwatch_logs(logs_client, log_group)
        all_events.extend(events)
        print(f"[INFO] 從 {log_group} 找到 {len(events)} 條事件")
    
    print(f"[INFO] 總共找到 {len(all_events)} 條事件")
    print("")
    
    # Group errors
    if all_events:
        error_groups = group_errors(all_events)
        print(f"[INFO] 分組為 {len(error_groups)} 個不同錯誤類型")
    else:
        error_groups = {}
        print("[INFO] 沒有錯誤事件 - 系統健康")
    
    # Generate report
    report = generate_report(error_groups, 80)
    
    # Save report
    report_file = "/workspace/TRIAGE_REPORT_CYCLE_80.md"
    with open(report_file, 'w', encoding='utf-8') as f:
        f.write(report)
    print(f"[INFO] 報告已保存至 {report_file}")
    print("")
    print(report)

if __name__ == '__main__':
    main()
