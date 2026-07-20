#!/usr/bin/env python3
"""
CloudWatch Logs fetcher for error triage (DRY-RUN mode)
Fetches logs from the last 60 minutes and filters for errors
"""

import boto3
import json
from datetime import datetime, timedelta
import os
import re

# Initialize CloudWatch Logs client
region = os.environ.get('AWS_REGION')  # pragma: allowlist secret
client = boto3.client('logs', region_name=region)

# Time range: last 60 minutes
end_time = datetime.utcnow()
start_time = end_time - timedelta(minutes=60)

start_ms = int(start_time.timestamp() * 1000)
end_ms = int(end_time.timestamp() * 1000)

print(f"🔍 CloudWatch Logs Triage - DRY-RUN Mode")
print(f"📊 Time window: {start_time.isoformat()}Z - {end_time.isoformat()}Z (60 min)")
print(f"🔎 Filtering for: ERROR, Exception, Traceback, HTTP 5xx\n")

# Target log groups
log_groups = [
    '/aws/apprunner/form-hub-api-prod/81b1f753ebfa47989e4871b7542b1d84/application',
    '/aws/apprunner/form-hub-api-prod/81b1f753ebfa47989e4871b7542b1d84/service',
    '/aws/ecs/default/agentic-cicd-demo-034d',  # Fallback from previous cycle
]

# Error patterns to match
error_patterns = [
    r'ERROR',
    r'Exception',
    r'Traceback',
    r'HTTP/1\.[01] 5\d{2}',  # 5xx status codes
    r'\[5\d{2}\]',  # Alternative 5xx format
]

error_query = ' or '.join(error_patterns)

all_errors = {}
found_any = False

for log_group in log_groups:
    try:
        print(f"\n📂 Querying log group: {log_group}")
        
        # Use filter_log_events with simple pattern matching
        response = client.filter_log_events(
            logGroupName=log_group,
            startTime=start_ms,
            endTime=end_ms,
            interleaved=True,
        )
        
        if not response['events']:
            print(f"   ✓ No events in this log group")
            continue
        
        print(f"   Found {len(response['events'])} total events")
        
        # Filter for errors
        error_events = []
        for event in response['events']:
            message = event['message']
            if any(re.search(pattern, message, re.IGNORECASE) for pattern in error_patterns):
                error_events.append(event)
        
        if error_events:
            found_any = True
            print(f"   🚨 Found {len(error_events)} error events:")
            
            for event in error_events:
                timestamp = datetime.fromtimestamp(event['timestamp'] / 1000)
                message = event['message'][:200] + ('...' if len(event['message']) > 200 else '')
                print(f"      [{timestamp.isoformat()}Z] {message}")
                
                # Group by error message (simplified grouping)
                key = message[:100]
                if key not in all_errors:
                    all_errors[key] = {
                        'count': 0,
                        'events': [],
                        'first_time': timestamp,
                        'last_time': timestamp,
                        'log_group': log_group,
                    }
                
                all_errors[key]['count'] += 1
                all_errors[key]['events'].append(event)
                all_errors[key]['last_time'] = timestamp
        else:
            print(f"   ✓ No error patterns matched")
    
    except client.exceptions.ResourceNotFoundException:
        print(f"   ⚠️  Log group not found: {log_group}")
    except Exception as e:
        print(f"   ❌ Error querying log group: {e}")

# Summary
print(f"\n{'='*80}")
print(f"SUMMARY - Error Triage (60-minute window)")
print(f"{'='*80}\n")

if not found_any:
    print("✅ NO ERRORS DETECTED in the past 60 minutes")
    print(f"   System is stable. Last checked: {end_time.isoformat()}Z\n")
else:
    print(f"🚨 Found {len(all_errors)} distinct error patterns:\n")
    
    for idx, (key, data) in enumerate(all_errors.items(), 1):
        print(f"\n[ERROR #{idx}]")
        print(f"Count: {data['count']} occurrences")
        print(f"First seen: {data['first_time'].isoformat()}Z")
        print(f"Last seen: {data['last_time'].isoformat()}Z")
        print(f"Log group: {data['log_group']}")
        print(f"Sample:\n{data['events'][0]['message'][:500]}")

print(f"\n{'='*80}\n")
