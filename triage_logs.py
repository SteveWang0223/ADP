#!/usr/bin/env python3
"""
Error Triage Agent - CloudWatch Log Reader
Reads logs from AppRunner application for error patterns
"""

import boto3
import json
from datetime import datetime, timedelta
from collections import defaultdict
import re

def get_cloudwatch_logs(region=None, log_group_name=None):
    """Read CloudWatch logs from the last 60 minutes"""
    
    import os
    
    # Use provided region or fallback to environment variable
    if not region:
        region = os.environ.get('AWS_REGION')
    
    if not region:
        raise ValueError("AWS_REGION environment variable not set")
    
    # Fix AWS credential environment variable (typo in secret: SECKET instead of SECRET)
    if 'AWS_SECKET_ACCESS_KEY' in os.environ and 'AWS_SECRET_ACCESS_KEY' not in os.environ:
        os.environ['AWS_SECRET_ACCESS_KEY'] = os.environ['AWS_SECKET_ACCESS_KEY']
    
    client = boto3.client('logs', region_name=region)
    
    # Calculate time window (last 60 minutes)
    now = datetime.utcnow()
    start_time = int((now - timedelta(minutes=60)).timestamp() * 1000)
    end_time = int(now.timestamp() * 1000)
    
    print(f"[INFO] Querying logs from {datetime.fromtimestamp(start_time/1000)} to {datetime.fromtimestamp(end_time/1000)}")
    
    log_groups_to_try = [
        "/aws/apprunner/form-hub-api-prod/81b1f753ebfa47989e4871b7542b1d84/application",
        "/aws/apprunner/form-hub-api-prod/81b1f753ebfa47989e4871b7542b1d84/service",
    ]
    
    if log_group_name:
        log_groups_to_try = [log_group_name]
    
    events = []
    
    for log_group in log_groups_to_try:
        try:
            print(f"[INFO] Trying log group: {log_group}")
            
            # Create query for errors
            query = r"""
            fields @timestamp, @message, @logStream
            | filter @message like /ERROR|Exception|Traceback|HTTP [45]\d\d/
            | sort @timestamp desc
            """
            
            response = client.start_query(
                logGroupName=log_group,
                startTime=start_time,
                endTime=end_time,
                queryString=query
            )
            
            query_id = response['queryId']
            print(f"[INFO] Query started: {query_id}")
            
            # Wait for query to complete
            import time
            max_retries = 30
            retry_count = 0
            while retry_count < max_retries:
                response = client.get_query_results(queryId=query_id)
                status = response['status']
                
                if status == 'Complete':
                    print(f"[INFO] Query complete. Found {len(response['results'])} results")
                    events.extend(response['results'])
                    break
                elif status == 'Failed':
                    print(f"[ERROR] Query failed: {response.get('statistics', {})}")
                    break
                else:
                    time.sleep(1)
                    retry_count += 1
            
            if retry_count >= max_retries:
                print(f"[WARN] Query timeout after {max_retries} retries")
                
        except client.exceptions.ResourceNotFoundException:
            print(f"[WARN] Log group not found: {log_group}")
        except Exception as e:
            print(f"[ERROR] Failed to query log group {log_group}: {str(e)}")
    
    return events

def parse_cloudwatch_results(events):
    """Parse CloudWatch query results into structured format"""
    
    parsed = []
    for event in events:
        fields = {}
        for field in event:
            fields[field['field']] = field['value']
        
        if fields.get('@message'):
            parsed.append(fields)
    
    return parsed

def group_errors(events):
    """Group errors by type (same message/pattern)"""
    
    error_groups = defaultdict(list)
    
    for event in events:
        message = event.get('@message', '')
        timestamp = event.get('@timestamp', '')
        
        # Extract error key (first line or pattern)
        error_key = message.split('\n')[0][:200] if message else 'UNKNOWN'
        
        error_groups[error_key].append({
            'timestamp': timestamp,
            'message': message,
            'logStream': event.get('@logStream', '')
        })
    
    return error_groups

def format_report(error_groups):
    """Format error report"""
    
    report = []
    report.append("# Error Triage Report - DRY-RUN Mode")
    report.append(f"Generated: {datetime.utcnow().isoformat()}Z\n")
    
    if not error_groups:
        report.append("✓ No errors found in the last 60 minutes.")
        return '\n'.join(report)
    
    report.append(f"## Summary: {len(error_groups)} distinct error type(s) detected\n")
    
    for idx, (error_key, occurrences) in enumerate(sorted(error_groups.items(), key=lambda x: len(x[1]), reverse=True), 1):
        report.append(f"### Error #{idx}")
        report.append(f"**Occurrence count**: {len(occurrences)}")
        report.append(f"**Error summary**: {error_key}\n")
        
        # Show first occurrence
        if occurrences:
            first = occurrences[0]
            report.append("**Log excerpt**:")
            report.append("```")
            report.append(first['message'][:500])
            report.append("```\n")
        
        report.append("**File / Function Analysis**: Requires code investigation")
        report.append("**Root cause explanation**: Pending code review\n")
    
    return '\n'.join(report)

if __name__ == '__main__':
    print("=" * 60)
    print("CloudWatch Error Triage - DRY-RUN Mode")
    print("=" * 60)
    
    try:
        # Get logs (uses AWS_REGION env var automatically)
        events = get_cloudwatch_logs()
        
        # Parse results
        parsed_events = parse_cloudwatch_results(events)
        print(f"[INFO] Parsed {len(parsed_events)} events\n")
        
        # Group by error
        grouped = group_errors(parsed_events)
        
        # Generate report
        report = format_report(grouped)
        print(report)
        
        # Save report
        report_file = f'/workspace/TRIAGE_REPORT_CYCLE_{datetime.utcnow().strftime("%Y%m%d_%H%M")}.md'
        with open(report_file, 'w') as f:
            f.write(report)
        print(f"\n[INFO] Report saved to {report_file}")
        
    except Exception as e:
        print(f"[FATAL] {str(e)}")
        import traceback
        traceback.print_exc()
