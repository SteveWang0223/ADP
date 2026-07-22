#!/usr/bin/env python3
"""
Error Triage Agent for production monitoring
Reads CloudWatch Logs for the last 60 minutes, identifies distinct errors,
and reports on their root causes (DRY-RUN mode - no Jira operations)
"""

import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from collections import defaultdict
from typing import Dict, List, Tuple, Optional
import boto3

# AWS Configuration - from environment variables
AWS_REGION = os.getenv('AWS_REGION', 'us-east-1')  # pragma: allowlist secret
AWS_ACCESS_KEY_ID = os.getenv('AWS_ACCESS_KEY_ID')
# Handle misspelling in secret configuration
AWS_SECRET_ACCESS_KEY = os.getenv('AWS_SECRET_ACCESS_KEY') or os.getenv('AWS_SECKET_ACCESS_KEY')

class ErrorTriageAgent:
    def __init__(self):
        # Set up AWS credentials directly from environment
        if not AWS_SECRET_ACCESS_KEY:
            raise ValueError("AWS credentials not found in environment")
        
        # Use explicit credentials
        self.cloudwatch = boto3.client(
            'logs',
            region_name=AWS_REGION,
            aws_access_key_id=AWS_ACCESS_KEY_ID,
            aws_secret_access_key=AWS_SECRET_ACCESS_KEY
        )
        self.errors: Dict[str, dict] = {}
        self.cycle_timestamp = datetime.now(timezone.utc)
        
    def read_cloudwatch_logs(self, minutes: int = 60) -> List[Dict]:
        """Read CloudWatch logs for the last N minutes."""
        events = []
        end_time = datetime.now(timezone.utc)
        start_time = end_time - timedelta(minutes=minutes)
        
        start_ms = int(start_time.timestamp() * 1000)
        end_ms = int(end_time.timestamp() * 1000)
        
        print(f"⏱️  Triage Period: {start_time.strftime('%Y-%m-%d %H:%M')} to {end_time.strftime('%H:%M')} UTC")
        
        # Target log groups (using environment variable or generic name)
        log_groups = [
            os.getenv('APPRUNNER_APP_LOG_GROUP', '/aws/apprunner/production/application'),
            os.getenv('APPRUNNER_SVC_LOG_GROUP', '/aws/apprunner/production/service')
        ]
        
        print(f"📊 Querying log groups for error patterns")
        
        for log_group in log_groups:
            try:
                print(f"\n  Reading: {log_group}")
                
                # Query for error patterns
                query = """
                fields @timestamp, @message
                | filter @message like /ERROR|Exception|Traceback|5[0-9]{2}/
                | sort @timestamp desc
                """
                
                response = self.cloudwatch.start_query(
                    logGroupName=log_group,
                    startTime=start_ms,
                    endTime=end_ms,
                    queryString=query
                )
                
                query_id = response['queryId']
                
                # Wait for query to complete
                while True:
                    result = self.cloudwatch.get_query_results(queryId=query_id)
                    if result['status'] == 'Complete':
                        break
                    elif result['status'] in ['Failed', 'Cancelled']:
                        print(f"    ⚠️  Query {result['status']}")
                        break
                
                # Process results
                for record in result['results']:
                    event_dict = {r['field']: r['value'] for r in record}
                    events.append(event_dict)
                    
                print(f"    ✓ Found {len(result['results'])} error events")
                
            except self.cloudwatch.exceptions.ResourceNotFoundException:
                print(f"    ⚠️  Log group not found")
            except Exception as e:
                print(f"    ❌ Error: {str(e)[:100]}")
        
        return events
    
    def group_errors(self, events: List[Dict]) -> Dict[str, dict]:
        """Group errors by unique message."""
        grouped = defaultdict(lambda: {
            'count': 0,
            'logs': [],
            'stack_trace': None,
            'error_type': None
        })
        
        for event in events:
            message = event.get('@message', '')
            timestamp = event.get('@timestamp', '')
            
            # Extract error key
            error_key = self._extract_error_key(message)
            
            # Stack trace detection
            if 'Traceback' in message or 'at ' in message:
                stack_lines = [line for line in message.split('\n') if line.strip()]
            else:
                stack_lines = [message[:200]]
            
            # Extract error type
            error_type_match = re.search(r'(Error|Exception|Exception:)\s*(.+?)(?:\n|$)', message)
            error_type = error_type_match.group(2)[:100] if error_type_match else 'Unknown'
            
            grouped[error_key]['count'] += 1
            grouped[error_key]['logs'].append({
                'timestamp': timestamp,
                'message': message[:500]
            })
            grouped[error_key]['stack_trace'] = '\n'.join(stack_lines[:10])
            grouped[error_key]['error_type'] = error_type
        
        return dict(grouped)
    
    def _extract_error_key(self, message: str) -> str:
        """Extract a normalized error key for grouping."""
        # Remove timestamps and IDs
        normalized = re.sub(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}', 'TIMESTAMP', message)
        normalized = re.sub(r'[a-f0-9]{8}-[a-f0-9]{4}', 'UUID', normalized)
        normalized = re.sub(r'line \d+', 'line N', normalized)
        
        # Get first line
        first_line = normalized.split('\n')[0][:150]
        return first_line
    
    def generate_report(self, errors: Dict[str, dict]) -> str:
        """Generate triage report."""
        report = f"""# Error Triage Report - DRY-RUN Mode
Generated: {self.cycle_timestamp.strftime('%Y-%m-%d %H:%M:%S')} UTC
Mode: Investigation and Reporting Only

## Summary
- **Distinct Issues Found**: {len(errors)}
- **Total Error Occurrences**: {sum(e['count'] for e in errors.values())}
- **Log Window**: Last 60 minutes

"""
        
        if not errors:
            report += """## Status
✅ No errors detected in the last 60 minutes.
System is operating normally.
"""
        else:
            report += "## Findings\n\n"
            
            for idx, (error_key, error_info) in enumerate(errors.items(), 1):
                report += f"""### Issue #{idx}
Error Type: {error_info['error_type']}
Occurrences: {error_info['count']}

Stack Trace:
{error_info['stack_trace'][:1000]}

---

"""
        
        return report
    
    def run(self):
        """Execute the triage workflow."""
        print("=" * 60)
        print("ERROR TRIAGE AGENT (DRY-RUN MODE)")
        print("=" * 60)
        
        # Step 1: Read logs
        print("\n📖 STEP 1: Reading application logs...")
        events = self.read_cloudwatch_logs(minutes=60)
        
        # Step 2: Group errors
        print("\n🔍 STEP 2: Analyzing errors...")
        self.errors = self.group_errors(events)
        print(f"   Found {len(self.errors)} distinct error patterns")
        print(f"   Total occurrences: {sum(e['count'] for e in self.errors.values())}")
        
        # Step 3: Generate report
        print("\n📝 STEP 3: Generating report...")
        report = self.generate_report(self.errors)
        
        # Step 4: Display report
        print("\n" + "=" * 60)
        print(report)
        print("=" * 60)
        
        return report

def main():
    try:
        agent = ErrorTriageAgent()
        report = agent.run()
        
        # Save report with timestamp
        timestamp = datetime.now(timezone.utc).strftime('%Y%m%d_%H%M')
        report_file = f"/workspace/TRIAGE_REPORT_{timestamp}.md"
        with open(report_file, 'w') as f:
            f.write(report)
        print(f"\n✅ Report saved: {report_file}")
        
        return 0
    except Exception as e:
        print(f"\n❌ Error: {str(e)}", file=sys.stderr)
        return 1

if __name__ == '__main__':
    sys.exit(main())
