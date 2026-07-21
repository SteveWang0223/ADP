#!/usr/bin/env python3
"""
CloudWatch 日誌分類腳本 (DRY-RUN 模式)
查詢 form-hub-api-prod AppRunner 應用程序日誌中的錯誤
"""

import os
import boto3
import json
import re
from datetime import datetime, timedelta
from collections import defaultdict
from typing import List, Dict, Tuple

# 處理AWS認證拼寫錯誤
os.environ['AWS_SECRET_ACCESS_KEY'] = os.environ.get(
    'AWS_SECRET_ACCESS_KEY',
    os.environ.get('AWS_SECKET_ACCESS_KEY', '')
)

class CloudWatchTriager:
    def __init__(self):
        self.region = os.environ.get('AWS_REGION', 'us-east-1')  # pragma: allowlist secret
        self.logs_client = boto3.client('logs', region_name=self.region)
        self.errors = defaultdict(lambda: {'count': 0, 'entries': []})
        
    def get_time_window(self) -> Tuple[int, int]:
        """獲取最後60分鐘的時間戳"""
        now = datetime.utcnow()
        start = now - timedelta(minutes=60)
        return int(start.timestamp() * 1000), int(now.timestamp() * 1000)
    
    def query_logs(self, log_group: str) -> List[Dict]:
        """查詢CloudWatch日誌"""
        start_time, end_time = self.get_time_window()
        
        try:
            # 先嘗試查詢所有事件，然後在客戶端進行過濾
            response = self.logs_client.filter_log_events(
                logGroupName=log_group,
                startTime=start_time,
                endTime=end_time,
                filterPattern='[ERROR, Exception, Traceback, error, 5xx, 500, 502, 503, 504]'
            )
            return response.get('events', [])
        except self.logs_client.exceptions.ResourceNotFoundException:
            print(f"❌ 日誌組不存在: {log_group}")
            return []
        except Exception as e:
            print(f"❌ 無法查詢日誌組 {log_group}: {str(e)}")
            return []
    
    def extract_error_signature(self, message: str) -> str:
        """提取錯誤簽名 (用於分組)"""
        # 移除時間戳和請求ID
        sig = re.sub(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}', '', message)
        sig = re.sub(r'(request-id|trace-id|session-id):\s*\S+', '', sig, flags=re.I)
        
        # 如果是棧跡，提取頂層函數
        if 'Traceback' in message or 'at ' in message:
            lines = message.split('\n')
            for line in lines[-5:]:
                if line.strip() and not line.startswith('Traceback'):
                    return line.strip()[:100]
        
        # 否則使用前100個字符
        return message.strip()[:100]
    
    def triage_logs(self):
        """分類日誌中的錯誤"""
        log_groups = [
            "/aws/apprunner/form-hub-api-prod/81b1f753ebfa47989e4871b7542b1d84/application",
            "/aws/apprunner/form-hub-api-prod/81b1f753ebfa47989e4871b7542b1d84/service"
        ]
        
        all_events = []
        
        for log_group in log_groups:
            print(f"\n📋 查詢日誌組: {log_group}")
            events = self.query_logs(log_group)
            print(f"   發現 {len(events)} 個可能的錯誤事件")
            all_events.extend(events)
        
        # 分組相似的錯誤
        for event in all_events:
            message = event.get('message', '')
            if not message:
                continue
            
            # 提取錯誤簽名
            signature = self.extract_error_signature(message)
            
            self.errors[signature]['count'] += 1
            if len(self.errors[signature]['entries']) < 3:  # 最多保存3條日誌
                self.errors[signature]['entries'].append({
                    'timestamp': event.get('timestamp'),
                    'message': message[:500]  # 限制長度
                })
        
        return len(self.errors)
    
    def generate_report(self) -> str:
        """生成分類報告"""
        report = []
        report.append("# 📊 CloudWatch 日誌分類報告\n")
        
        start_time, end_time = self.get_time_window()
        start_dt = datetime.utcfromtimestamp(start_time / 1000)
        end_dt = datetime.utcfromtimestamp(end_time / 1000)
        
        report.append(f"**時間視窗**: {start_dt.isoformat()}Z 到 {end_dt.isoformat()}Z (60分鐘)\n")
        report.append(f"**區域**: {self.region}\n")
        report.append(f"**模式**: DRY-RUN (調查和報告，不修改Jira)\n\n")
        
        if not self.errors:
            report.append("✅ **結果**: 在指定時間內未發現錯誤\n")
        else:
            report.append(f"⚠️ **發現** {len(self.errors)} **種不同的錯誤**\n\n")
            
            for idx, (signature, details) in enumerate(sorted(
                self.errors.items(),
                key=lambda x: x[1]['count'],
                reverse=True
            ), 1):
                report.append(f"\n## 錯誤 #{idx}\n")
                report.append(f"**發生次數**: {details['count']}\n")
                report.append(f"**簽名**: {signature}\n\n")
                
                if details['entries']:
                    report.append("**日誌樣本**:\n")
                    for entry in details['entries']:
                        dt = datetime.utcfromtimestamp(entry['timestamp'] / 1000)
                        report.append(f"```\n[{dt.isoformat()}Z]\n{entry['message']}\n```\n")
                
                report.append("\n**建議**: 需要進一步調查\n")
                report.append("**Jira票證**: 否 (需要確認調查)\n")
        
        return ''.join(report)

def main():
    print("\n🔍 CloudWatch 日誌分類代理 (DRY-RUN 模式)")
    print("=" * 60)
    
    triager = CloudWatchTriager()
    
    print(f"\n⚙️ 環境配置:")
    print(f"   AWS 區域: {triager.region}")
    print(f"   CloudWatch 客戶端: ✓")
    
    # 執行分類
    error_count = triager.triage_logs()
    
    print(f"\n✅ 分類完成: 發現 {error_count} 種不同的錯誤")
    
    # 生成報告
    report = triager.generate_report()
    print("\n" + "=" * 60)
    print("📄 分類報告:")
    print("=" * 60)
    print(report)
    
    # 保存報告
    with open('/workspace/TRIAGE_REPORT_CURRENT.md', 'w', encoding='utf-8') as f:
        f.write(report)
    
    print("\n💾 報告已保存到: /workspace/TRIAGE_REPORT_CURRENT.md")

if __name__ == '__main__':
    main()
