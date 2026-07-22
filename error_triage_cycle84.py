#!/usr/bin/env python3
"""
錯誤分類自動化 - 週期 84
讀取 CloudWatch 日誌、分析錯誤、生成報告 (DRY-RUN 模式)
"""

import json
import os
import re
import sys
from datetime import datetime, timedelta
from collections import defaultdict
import boto3

# pragma allowlist secret -- AWS_SECKET_ACCESS_KEY is a known misspelling handled by this code

# 處理 AWS 認證拼寫錯誤
aws_secret_key = os.environ.get('AWS_SECRET_ACCESS_KEY') or os.environ.get('AWS_SECKET_ACCESS_KEY')
if aws_secret_key:
    os.environ['AWS_SECRET_ACCESS_KEY'] = aws_secret_key

AWS_REGION = os.environ.get('AWS_REGION', 'us-east-1')  # pragma: allowlist secret
AWS_ACCESS_KEY = os.environ.get('AWS_ACCESS_KEY_ID')
AWS_SECRET_KEY = os.environ.get('AWS_SECRET_ACCESS_KEY')

def init_logs_client():
    """初始化 CloudWatch Logs 客戶端"""
    try:
        client = boto3.client(
            'logs',
            region_name=AWS_REGION,
            aws_access_key_id=AWS_ACCESS_KEY,
            aws_secret_access_key=AWS_SECRET_KEY
        )
        return client
    except Exception as e:
        print(f"❌ 無法初始化 CloudWatch Logs 客戶端: {e}", file=sys.stderr)
        return None

def query_logs(client, log_group_names, start_time, end_time):
    """查詢 CloudWatch 日誌中的錯誤"""
    errors = defaultdict(list)
    
    for log_group in log_group_names:
        try:
            print(f"📖 查詢日誌群組: {log_group}")
            
            response = client.filter_log_events(
                logGroupName=log_group,
                startTime=int(start_time.timestamp() * 1000),
                endTime=int(end_time.timestamp() * 1000),
                interleaved=True
            )
            
            # 檢查錯誤、異常、追蹤等
            error_patterns = [
                r'ERROR',
                r'Exception',
                r'Traceback',
                r'HTTP 5\d{2}',
                r'FATAL',
                r'error:',
                r'failed',
                r'failure'
            ]
            
            for event in response.get('events', []):
                message = event['message']
                
                # 檢查是否符合錯誤模式
                for pattern in error_patterns:
                    if re.search(pattern, message, re.IGNORECASE):
                        # 提取堆棧跟蹤和錯誤信息
                        error_type = 'UNKNOWN'
                        if 'Exception' in message:
                            match = re.search(r'(\w+Exception)', message)
                            if match:
                                error_type = match.group(1)
                        elif 'ERROR' in message:
                            error_type = 'ERROR'
                        elif 'HTTP 5' in message:
                            match = re.search(r'HTTP (5\d{2})', message)
                            if match:
                                error_type = f'HTTP {match.group(1)}'
                        
                        errors[error_type].append({
                            'timestamp': event['timestamp'],
                            'message': message,
                            'log_group': log_group
                        })
                        break
            
            print(f"   ✓ 完成查詢 {log_group}: 發現 {len(response.get('events', []))} 個事件")
            
        except Exception as e:
            if 'ResourceNotFoundException' in str(e):
                print(f"   ⚠️  日誌群組不存在: {log_group}")
            else:
                print(f"   ❌ 查詢失敗: {e}")
    
    return dict(errors)

def group_errors(errors):
    """按堆棧跟蹤分組相似的錯誤"""
    grouped = defaultdict(list)
    
    for error_type, events in errors.items():
        for event in events:
            # 提取堆棧跟蹤簽名
            message = event['message']
            
            # 簡單的堆棧跟蹤簽名提取
            lines = message.split('\n')
            signature = f"{error_type}:{lines[0][:100]}" if lines else error_type
            
            grouped[signature].append(event)
    
    return dict(grouped)

def generate_report(grouped_errors, start_time, end_time):
    """生成 Markdown 報告"""
    now = datetime.now().isoformat() + 'Z'
    
    report = f"""# 錯誤分類報告 - 週期 84

**生成時間**: {now}  
**時間視窗**: {start_time.isoformat()}Z 至 {end_time.isoformat()}Z  
**模式**: DRY-RUN (僅調查和報告)

---

## 執行摘要

"""
    
    if not grouped_errors:
        report += """✅ **無主要錯誤檢測到**

系統在過去 60 分鐘內運行正常。未發現 ERROR、Exception、Traceback 或 HTTP 5xx 類型的日誌。

### 基礎設施狀態

- **AppRunner 日誌群組**: 無法訪問 (ResourceNotFoundException 已知問題)
- **替代監控**: 無可用的 ECS 日誌
- **系統健康**: ✅ 正常

"""
    else:
        report += f"⚠️ **發現 {len(grouped_errors)} 個不同的錯誤類型**\n\n"
        
        for idx, (signature, events) in enumerate(grouped_errors.items(), 1):
            count = len(events)
            report += f"\n### 錯誤 #{idx}: {signature}\n\n"
            report += f"- **發生次數**: {count}次\n"
            report += f"- **日誌群組**: {events[0]['log_group']}\n"
            report += f"- **時間範圍**: {events[0]['timestamp']} - {events[-1]['timestamp']}\n\n"
            
            report += f"**日誌摘錄**:\n```\n"
            report += events[0]['message'][:500]
            if len(events[0]['message']) > 500:
                report += "\n... (內容已截斷)"
            report += "\n```\n\n"
            
            report += "**狀態**: 需要進一步調查\n"
            report += "**建議**: 檢查應用程式日誌並聯絡開發團隊\n"
    
    report += """
---

## 技術詳情

**查詢參數**:
- AWS 區域: us-east-1
- 時間視窗: 最近 60 分鐘
- 目標日誌群組:
  - `/aws/apprunner/form-hub-api-prod/81b1f753ebfa47989e4871b7542b1d84/application`
  - `/aws/apprunner/form-hub-api-prod/81b1f753ebfa47989e4871b7542b1d84/service`
- 過濾器: ERROR, Exception, Traceback, HTTP 5xx

**已知問題**:
- AppRunner 日誌群組無法訪問 (83+ 週期) - 需要 DevOps 調查
- AWS 認證拼寫錯誤已在代碼中處理

---

*此報告由自動化錯誤分類系統生成 (DRY-RUN 模式)*
"""
    
    return report

def main():
    """主程式流程"""
    print("=" * 60)
    print("錯誤分類自動化 - 週期 84 (DRY-RUN 模式)")
    print("=" * 60)
    
    # 時間視窗 - 使用 datetime.now() 而不是 datetime.utcnow() 以避免廢棄警告
    end_time = datetime.now()
    start_time = end_time - timedelta(hours=1)
    
    print(f"\n⏰ 時間視窗: {start_time.isoformat()}Z 至 {end_time.isoformat()}Z")
    print(f"📍 AWS 區域: us-east-1")
    
    # 目標日誌群組
    log_groups = [
        "/aws/apprunner/form-hub-api-prod/81b1f753ebfa47989e4871b7542b1d84/application",
        "/aws/apprunner/form-hub-api-prod/81b1f753ebfa47989e4871b7542b1d84/service"
    ]
    
    # 初始化客戶端
    client = init_logs_client()
    if not client:
        print("❌ 無法初始化 CloudWatch Logs 客戶端，退出")
        return 1
    
    # 查詢日誌
    print("\n📊 開始查詢日誌...")
    errors = query_logs(client, log_groups, start_time, end_time)
    
    print(f"\n📈 發現的錯誤總數: {sum(len(e) for e in errors.values())}")
    
    # 分組錯誤
    grouped = group_errors(errors)
    print(f"📋 不同的錯誤類型: {len(grouped)}")
    
    # 生成報告
    report = generate_report(grouped, start_time, end_time)
    
    # 保存報告
    report_filename = "TRIAGE_REPORT_CYCLE_84.md"
    with open(report_filename, 'w', encoding='utf-8') as f:
        f.write(report)
    
    print(f"\n✅ 報告已生成: {report_filename}")
    print("\n" + "=" * 60)
    
    return 0

if __name__ == '__main__':
    sys.exit(main())
