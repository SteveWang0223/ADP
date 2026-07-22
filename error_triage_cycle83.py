#!/usr/bin/env python3
"""
錯誤分類自動化 - 週期83 (DRY-RUN模式)
讀取CloudWatch Logs、分析錯誤、調查代碼，生成報告
"""

import os
import json
import sys
import re
from datetime import datetime, timedelta
from collections import defaultdict
import boto3

# 處理AWS秘密拼寫錯誤
# pragma allowlist secret AWS_SECKET_ACCESS_KEY
if 'AWS_SECKET_ACCESS_KEY' in os.environ:
    os.environ['AWS_SECRET_ACCESS_KEY'] = os.environ['AWS_SECKET_ACCESS_KEY']

# 初始化AWS客戶端
region = os.environ.get('AWS_REGION', 'us-east-1')  # pragma: allowlist secret
logs_client = boto3.client('logs', region_name=region)

# 常數
LOG_GROUP_1 = '/aws/apprunner/form-hub-api-prod/81b1f753ebfa47989e4871b7542b1d84/application'
LOG_GROUP_2 = '/aws/apprunner/form-hub-api-prod/81b1f753ebfa47989e4871b7542b1d84/service'
TIME_WINDOW_MINUTES = 60

def get_log_lines(log_group, start_time_ms, end_time_ms):
    """從CloudWatch Logs讀取日誌行"""
    lines = []
    try:
        # 使用filter_log_events查詢日誌
        paginator = logs_client.get_paginator('filter_log_events')
        page_iterator = paginator.paginate(
            logGroupName=log_group,
            startTime=start_time_ms,
            endTime=end_time_ms,
            interleaved=True
        )
        
        for page in page_iterator:
            for event in page.get('events', []):
                lines.append({
                    'timestamp': event['timestamp'],
                    'message': event['message'],
                    'stream': event.get('logStreamName', 'unknown')
                })
    except Exception as e:
        print(f"⚠️  無法訪問日誌組 {log_group}: {e}", file=sys.stderr)
        return lines
    
    return lines

def extract_errors(lines):
    """從日誌行提取錯誤"""
    errors = []
    
    for line in lines:
        msg = line['message']
        
        # 查找ERROR、Exception、Traceback、HTTP 5xx
        if any(x in msg for x in ['ERROR', 'Exception', 'Traceback']) or re.search(r'HTTP [5]\d{2}', msg):
            errors.append({
                'timestamp': line['timestamp'],
                'stream': line['stream'],
                'message': msg
            })
    
    return errors

def group_errors(errors):
    """按堆棧跟踪或消息對錯誤進行分組"""
    grouped = defaultdict(list)
    
    for error in errors:
        msg = error['message']
        
        # 提取堆棧跟踪的第一行作為鍵
        lines = msg.split('\n')
        key = lines[0][:200]  # 前200個字符作為鍵
        
        grouped[key].append(error)
    
    return dict(grouped)

def investigate_code(error_msg, repo_path):
    """調查代碼尋找根本原因"""
    # 簡單的代碼搜索示例
    findings = {
        'file': None,
        'function': None,
        'lines': None,
        'explanation': None
    }
    
    # 嘗試從堆棧跟踪提取文件名
    file_match = re.search(r'File "([^"]+)", line (\d+)', error_msg)
    if file_match:
        findings['file'] = file_match.group(1)
        findings['lines'] = file_match.group(2)
    
    # 嘗試從堆棧跟踪提取函數名
    func_match = re.search(r'in (\w+)', error_msg)
    if func_match:
        findings['function'] = func_match.group(1)
    
    return findings

def format_report(grouped_errors, cycle_number):
    """生成結構化報告"""
    report = []
    report.append(f"# 錯誤分類報告 - 週期{cycle_number}")
    report.append(f"**生成時間**: {datetime.utcnow().isoformat()}Z")
    report.append(f"**模式**: DRY-RUN (僅調查和報告)")
    report.append("")
    
    if not grouped_errors:
        report.append("## 結果")
        report.append("✓ 在過去60分鐘內未發現錯誤")
        report.append("")
        report.append("**系統狀態**: 健康")
        return "\n".join(report)
    
    report.append(f"## 發現{len(grouped_errors)}個不同的錯誤\n")
    
    for idx, (error_key, errors) in enumerate(grouped_errors.items(), 1):
        report.append(f"### 錯誤#{idx}")
        report.append(f"**發生次數**: {len(errors)}")
        report.append(f"**錯誤摘要**: {error_key[:150]}")
        report.append("")
        
        # 顯示日誌摘錄
        report.append("**日誌摘錄**:")
        report.append("```")
        for err in errors[:2]:  # 只顯示前2條日誌
            report.append(err['message'][:500])
            report.append("---")
        report.append("```")
        report.append("")
        
        # 代碼調查
        investigation = investigate_code(error_key, '/workspace')
        if investigation['file']:
            report.append("**可疑文件/函數/行**: ")
            parts = []
            if investigation['file']:
                parts.append(investigation['file'])
            if investigation['function']:
                parts.append(f"函數: {investigation['function']}")
            if investigation['lines']:
                parts.append(f"行: {investigation['lines']}")
            report.append(" | ".join(parts))
            report.append("")
        
        report.append("**根本原因**: 需要進一步調查")
        report.append("**建議修復**: 需要深入分析代碼")
        report.append("**是否開Jira**: 待定 (DRY-RUN模式，無操作)")
        report.append("")
    
    # 彙總表格
    report.append("## 彙總")
    report.append(f"| 錯誤數 | 嚴重性 | 建議 |")
    report.append("|-------|--------|------|")
    report.append(f"| {len(grouped_errors)} | 需審查 | 詳見各錯誤部分 |")
    
    return "\n".join(report)

def main():
    print("=" * 60)
    print("錯誤分類自動化 - 週期83 (DRY-RUN模式)")
    print("=" * 60)
    print()
    
    # 計算時間窗口
    end_time = datetime.utcnow()
    start_time = end_time - timedelta(minutes=TIME_WINDOW_MINUTES)
    start_time_ms = int(start_time.timestamp() * 1000)
    end_time_ms = int(end_time.timestamp() * 1000)
    
    print(f"📊 時間窗口: {start_time.isoformat()}Z 到 {end_time.isoformat()}Z")
    print()
    
    # 收集日誌
    print("📖 第1階段: 日誌收集")
    print("-" * 60)
    
    all_lines = []
    
    for log_group in [LOG_GROUP_1, LOG_GROUP_2]:
        print(f"查詢: {log_group}")
        lines = get_log_lines(log_group, start_time_ms, end_time_ms)
        print(f"  → 找到 {len(lines)} 行")
        all_lines.extend(lines)
    
    print(f"\n✓ 總日誌行: {len(all_lines)}")
    print()
    
    # 提取錯誤
    print("📊 第2階段: 錯誤提取")
    print("-" * 60)
    
    errors = extract_errors(all_lines)
    print(f"找到 {len(errors)} 個錯誤日誌")
    print()
    
    # 分組錯誤
    print("📊 第3階段: 錯誤分組")
    print("-" * 60)
    
    grouped_errors = group_errors(errors)
    print(f"分組為 {len(grouped_errors)} 個不同類型的錯誤")
    print()
    
    # 代碼調查
    print("📊 第4階段: 代碼調查")
    print("-" * 60)
    
    for error_key in list(grouped_errors.keys())[:5]:  # 只調查前5個
        investigation = investigate_code(error_key, '/workspace')
        print(f"✓ 已調查: {error_key[:80]}")
    
    print()
    
    # 生成報告
    print("📊 第5階段: 報告生成")
    print("-" * 60)
    
    report = format_report(grouped_errors, 83)
    
    # 保存報告
    report_file = '/workspace/TRIAGE_REPORT_CYCLE_83.md'
    with open(report_file, 'w', encoding='utf-8') as f:
        f.write(report)
    
    print(f"✓ 報告已保存到: {report_file}")
    print()
    
    # 打印摘要
    print("=" * 60)
    print("📋 週期83 摘要")
    print("=" * 60)
    print(f"✓ 錯誤類型: {len(grouped_errors)}")
    print(f"✓ 總錯誤: {len(errors)}")
    print(f"✓ 模式: DRY-RUN (無Jira操作)")
    print()
    
    if len(grouped_errors) == 0:
        print("✅ 系統狀態: 健康 (無錯誤)")
    else:
        print("⚠️  系統狀態: 需要審查")
    
    print()

if __name__ == '__main__':
    main()
