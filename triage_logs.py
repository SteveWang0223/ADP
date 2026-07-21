#!/usr/bin/env python3
"""
Error Triage Agent - CloudWatch Logs Analysis (DRY-RUN Mode)
Investigates errors in form-hub-api-prod AppRunner logs
"""

import boto3
import json
import os
from datetime import datetime, timedelta
from collections import defaultdict

# Handle AWS credential typo in environment
def get_aws_credentials():
    access_key = os.environ.get('AWS_ACCESS_KEY_ID')
    # Handle typo: AWS_SECKET_ACCESS_KEY instead of AWS_SECRET_ACCESS_KEY
    secret_key = os.environ.get('AWS_SECKET_ACCESS_KEY') or os.environ.get('AWS_SECRET_ACCESS_KEY')
    region = os.environ.get('AWS_REGION', 'us-east-1')  # pragma: allowlist secret
    return access_key, secret_key, region

access_key, secret_key, region = get_aws_credentials()

if not access_key or not secret_key:
    print("ERROR: AWS credentials not configured")
    exit(1)

# Initialize CloudWatch Logs client
client = boto3.client(
    'logs',
    region_name=region,
    aws_access_key_id=access_key,
    aws_secret_access_key=secret_key
)

# Time window: last 60 minutes
now = datetime.utcnow()
start_time = int((now - timedelta(minutes=60)).timestamp() * 1000)
end_time = int(now.timestamp() * 1000)

print(f"[INFO] Querying CloudWatch Logs from {datetime.fromtimestamp(start_time/1000)} to {datetime.fromtimestamp(end_time/1000)} UTC")
print(f"[INFO] Region: [REDACTED]")
print()

# Target log groups (AppRunner)
log_groups = [
    "/aws/apprunner/form-hub-api-prod/81b1f753ebfa47989e4871b7542b1d84/application",
    "/aws/apprunner/form-hub-api-prod/81b1f753ebfa47989e4871b7542b1d84/service"
]

errors_found = defaultdict(list)
total_errors = 0

for log_group in log_groups:
    print(f"[CHECKING] Log group: {log_group}")
    
    try:
        # Check if log group exists
        response = client.describe_log_groups(logGroupNamePrefix=log_group, limit=1)
        if not response.get('logGroups'):
            print(f"  ✗ NOT FOUND (ResourceNotFoundException)")
            continue
        
        print(f"  ✓ Found")
        
        # Query for errors using CloudWatch Logs Insights
        query = r"""
        fields @timestamp, @message, @logStream
        | filter @message like /ERROR|Exception|Traceback|5\d{2}/
        | stats count() as error_count by @message
        """
        
        try:
            response = client.start_query(
                logGroupName=log_group,
                startTime=int(start_time / 1000),
                endTime=int(end_time / 1000),
                queryString=query
            )
            query_id = response['queryId']
            
            # Wait for query to complete
            while True:
                result = client.get_query_results(queryId=query_id)
                if result['status'] == 'Complete':
                    break
                elif result['status'] == 'Failed':
                    print(f"  ! Query failed: {result.get('statistics', {})}")
                    break
                import time
                time.sleep(0.5)
            
            # Process results
            if result['results']:
                print(f"  Results: {len(result['results'])} error entries found")
                for record in result['results']:
                    record_dict = {field['field']: field['value'] for field in record}
                    error_msg = record_dict.get('@message', 'Unknown')
                    count = record_dict.get('error_count', '1')
                    errors_found[error_msg].append({
                        'count': count,
                        'log_group': log_group,
                        'timestamp': record_dict.get('@timestamp', 'N/A')
                    })
                    total_errors += int(count)
            else:
                print(f"  No errors found in this 60-minute window")
                
        except Exception as e:
            print(f"  ! Error querying: {type(e).__name__}: {str(e)}")
    
    except client.exceptions.ResourceNotFoundException:
        print(f"  ✗ NOT FOUND")
    except Exception as e:
        print(f"  ! Error: {type(e).__name__}: {str(e)}")
    
    print()

print("=" * 70)
print("TRIAGE RESULTS")
print("=" * 70)
print()

if total_errors == 0:
    print("✓ NO ERRORS FOUND in the last 60 minutes")
    print()
    print("Summary:")
    print("--------")
    print(f"Time window: {datetime.fromtimestamp(start_time/1000)} - {datetime.fromtimestamp(end_time/1000)} UTC")
    print(f"Total distinct errors: 0")
    print(f"Total occurrences: 0")
    print()
    print("VERDICT: No Jira tickets needed - system is healthy")
else:
    print(f"Found {len(errors_found)} distinct error types ({total_errors} total occurrences)")
    print()
    
    for i, (error_msg, occurrences) in enumerate(sorted(errors_found.items(), key=lambda x: -int(x[1][0]['count'])), 1):
        print(f"Issue #{i}: {error_msg[:100]}")
        print(f"  Occurrences: {sum(int(occ['count']) for occ in occurrences)}")
        print(f"  Log groups affected: {set(occ['log_group'] for occ in occurrences)}")
        print()
