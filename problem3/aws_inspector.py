#!/usr/bin/env python3
"""
AWS Resource Inspector
Lists and inspects IAM users, EC2 instances, S3 buckets, and security groups.
"""

import boto3
import json
import sys
import argparse
import datetime
import os
from botocore.exceptions import ClientError, NoCredentialsError, EndpointConnectionError
from botocore.config import Config

def verify_auth(session):
    try:
        sts = session.client('sts')
        identity = sts.get_caller_identity()
        return identity['Arn'], identity['Account']
    except (ClientError, NoCredentialsError) as e:
        print(f"[ERROR] Authentication failed: {e}", file=sys.stderr)
        sys.exit(1)

def get_iam_users(iam_client):
    users = []
    try:
        paginator = iam_client.get_paginator('list_users')
        for page in paginator.paginate():
            for user in page['Users']:
                user_detail = iam_client.get_user(UserName=user['UserName'])
                user_info = user_detail['User']
                policies = []
                attached_policies = iam_client.list_attached_user_policies(UserName=user['UserName'])
                for policy in attached_policies['AttachedPolicies']:
                    policies.append({
                        "policy_name": policy['PolicyName'],
                        "policy_arn": policy['PolicyArn']
                    })
                last_activity = user_info.get('PasswordLastUsed', None)
                if last_activity:
                    last_activity = last_activity.isoformat() + 'Z'
                users.append({
                    "username": user_info['UserName'],
                    "user_id": user_info['UserId'],
                    "arn": user_info['Arn'],
                    "create_date": user_info['CreateDate'].isoformat() + 'Z',
                    "last_activity": last_activity,
                    "attached_policies": policies
                })
        print(f"[INFO] Collected {len(users)} IAM users")
    except ClientError as e:
        print(f"[WARNING] Access denied for IAM operations - skipping user enumeration: {e}", file=sys.stderr)
    return users

def get_ec2_instances(ec2_client):
    instances = []
    try:
        describe_images = ec2_client.get_paginator('describe_images')
        ami_map = {}
        for page in describe_images.paginate(Owners=['amazon', 'self', 'aws-marketplace']):
            for image in page['Images']:
                ami_map[image['ImageId']] = image['Name']

        paginator = ec2_client.get_paginator('describe_instances')
        for page in paginator.paginate():
            for reservation in page['Reservations']:
                for instance in reservation['Instances']:
                    ami_name = ami_map.get(instance['ImageId'], 'Unknown')
                    tags = {tag['Key']: tag['Value'] for tag in instance.get('Tags', [])}
                    instances.append({
                        "instance_id": instance['InstanceId'],
                        "instance_type": instance['InstanceType'],
                        "state": instance['State']['Name'],
                        "public_ip": instance.get('PublicIpAddress', None),
                        "private_ip": instance['PrivateIpAddress'],
                        "availability_zone": instance['Placement']['AvailabilityZone'],
                        "launch_time": instance['LaunchTime'].isoformat() + 'Z',
                        "ami_id": instance['ImageId'],
                        "ami_name": ami_name,
                        "security_groups": [sg['GroupId'] for sg in instance['SecurityGroups']],
                        "tags": tags
                    })
        print(f"[INFO] Collected {len(instances)} EC2 instances")
    except ClientError as e:
        print(f"[WARNING] Access denied for EC2 operations - skipping instance enumeration: {e}", file=sys.stderr)
    return instances

def get_s3_buckets(s3_client):
    buckets = []
    try:
        response = s3_client.list_buckets()
        for bucket in response['Buckets']:
            bucket_name = bucket['Name']
            creation_date = bucket['CreationDate'].isoformat() + 'Z'

            try:
                region_response = s3_client.get_bucket_location(Bucket=bucket_name)
                region = region_response['LocationConstraint'] or 'us-east-1'
            except ClientError as e:
                if e.response['Error']['Code'] == 'AccessDenied':
                    print(f"[ERROR] Failed to access S3 bucket '{bucket_name}': {e}", file=sys.stderr)
                    region = 'us-east-1'
                else:
                    continue

            object_count = 0
            size_bytes = 0
            try:
                paginator = s3_client.get_paginator('list_objects_v2')
                for page in paginator.paginate(Bucket=bucket_name):
                    if 'Contents' in page:
                        object_count += len(page['Contents'])
                        size_bytes += sum(obj['Size'] for obj in page['Contents'])
            except ClientError as e:
                print(f"[ERROR] Failed to access S3 bucket '{bucket_name}': {e}", file=sys.stderr)

            buckets.append({
                "bucket_name": bucket_name,
                "creation_date": creation_date,
                "region": region,
                "object_count": object_count,
                "size_bytes": size_bytes
            })
        print(f"[INFO] Collected {len(buckets)} S3 buckets")
    except ClientError as e:
        print(f"[WARNING] Access denied for S3 operations - skipping bucket enumeration: {e}", file=sys.stderr)
    return buckets

def get_security_groups(ec2_client):
    groups = []
    try:
        paginator = ec2_client.get_paginator('describe_security_groups')
        for page in paginator.paginate():
            for group in page['SecurityGroups']:
                inbound_rules = []
                for perm in group['IpPermissions']:
                    protocol = perm['IpProtocol']
                    from_port = perm['FromPort'] if 'FromPort' in perm else None
                    to_port = perm['ToPort'] if 'ToPort' in perm else None
                    port_range = f"{from_port}-{to_port}" if from_port and to_port else "all"
                    source = perm['IpRanges'][0]['CidrIp'] if perm['IpRanges'] else "unknown"
                    inbound_rules.append({
                        "protocol": protocol,
                        "port_range": port_range,
                        "source": source
                    })

                outbound_rules = []
                for perm in group.get('IpPermissionsEgress', []):
                    protocol = perm['IpProtocol']
                    from_port = perm['FromPort'] if 'FromPort' in perm else None
                    to_port = perm['ToPort'] if 'ToPort' in perm else None
                    port_range = f"{from_port}-{to_port}" if from_port and to_port else "all"
                    dest = perm['IpRanges'][0]['CidrIp'] if perm['IpRanges'] else "unknown"
                    outbound_rules.append({
                        "protocol": protocol,
                        "port_range": port_range,
                        "destination": dest
                    })

                groups.append({
                    "group_id": group['GroupId'],
                    "group_name": group['GroupName'],
                    "description": group['Description'],
                    "vpc_id": group['VpcId'],
                    "inbound_rules": inbound_rules,
                    "outbound_rules": outbound_rules
                })
        print(f"[INFO] Collected {len(groups)} security groups")
    except ClientError as e:
        print(f"[WARNING] Access denied for EC2 security groups - skipping: {e}", file=sys.stderr)
    return groups

def output_json(account_info, resources, summary, output_file):
    output = {
        "account_info": account_info,
        "resources": resources,
        "summary": summary
    }
    result = json.dumps(output, indent=2, default=str)
    if output_file:
        with open(output_file, 'w') as f:
            f.write(result)
    else:
        print(result)

def output_table(account_info, resources, summary):
    print(f"AWS Account: {account_info['account_id']} ({account_info['region']})")
    print(f"Scan Time: {account_info['scan_timestamp'][:-1]} UTC\n")

    print(f"IAM USERS ({summary['total_users']} total)")
    print("{:<20} {:<18} {:<18} {:<10}".format("Username", "Create Date", "Last Activity", "Policies"))
    for user in resources['iam_users']:
        create = user['create_date'][:-1].split('T')[0]
        last_act = user['last_activity'][:-1].split('T')[0] if user['last_activity'] else "-"
        pol_count = len(user['attached_policies'])
        print("{:<20} {:<18} {:<18} {:<10}".format(user['username'], create, last_act, pol_count))

    running = sum(1 for i in resources['ec2_instances'] if i['state'] == 'running')
    print(f"\nEC2 INSTANCES ({running} running, {len(resources['ec2_instances']) - running} stopped)")
    print("{:<20} {:<12} {:<8} {:<15} {:<18}".format("Instance ID", "Type", "State", "Public IP", "Launch Time"))
    for inst in resources['ec2_instances']:
        launch = inst['launch_time'][:-1].split('T')[0] + " " + inst['launch_time'][:-1].split('T')[1][:5]
        pub_ip = inst['public_ip'] or "-"
        print("{:<20} {:<12} {:<8} {:<15} {:<18}".format(inst['instance_id'][:17] + "...", inst['instance_type'], inst['state'], pub_ip, launch))

    print(f"\nS3 BUCKETS ({summary['total_buckets']} total)")
    print("{:<25} {:<10} {:<12} {:<8} {:<10}".format("Bucket Name", "Region", "Created", "Objects", "Size (MB)"))
    for bucket in resources['s3_buckets']:
        created = bucket['creation_date'][:-1].split('T')[0]
        size_mb = round(bucket['size_bytes'] / (1024 * 1024), 1) if bucket['size_bytes'] else 0
        print("{:<25} {:<10} {:<12} {:<8} {:<10}".format(bucket['bucket_name'][:22] + "...", bucket['region'], created, bucket['object_count'], f"~{size_mb}"))

    print(f"\nSECURITY GROUPS ({summary['security_groups']} total)")
    print("{:<15} {:<15} {:<12} {:<12}".format("Group ID", "Name", "VPC ID", "Inbound Rules"))
    for sg in resources['security_groups']:
        vpc = sg['vpc_id'][:11] + "..." if 'vpc_id' in sg else "-"
        inbound_count = len(sg['inbound_rules'])
        print("{:<15} {:<15} {:<12} {:<12}".format(sg['group_id'][:14] + "...", sg['group_name'][:12], vpc, inbound_count))

def main():
    parser = argparse.ArgumentParser(description='AWS Resource Inspector')
    parser.add_argument('--region', default=None, help='AWS region to inspect')
    parser.add_argument('--output', default=None, help='Output file path')
    parser.add_argument('--format', choices=['json', 'table'], default='json', help='Output format')
    args = parser.parse_args()

    if args.region:
        try:
            available_regions = boto3.session.Session().get_available_regions('ec2')
            if args.region not in available_regions:
                print(f"[ERROR] Invalid region: {args.region}", file=sys.stderr)
                sys.exit(1)
        except Exception as e:
            print(f"[ERROR] Failed to validate region: {e}", file=sys.stderr)
            sys.exit(1)

    # Initializing session
    config = Config(
        retries={'max_attempts': 2, 'mode': 'standard'},
        read_timeout=10,
        connect_timeout=10
    )
    session = boto3.Session(region_name=args.region)

    # Verifying auth and get account info
    user_arn, account_id = verify_auth(session)
    scan_timestamp = datetime.datetime.now(datetime.UTC).isoformat() + 'Z'
    account_info = {
        "account_id": account_id,
        "user_arn": user_arn,
        "region": session.region_name,
        "scan_timestamp": scan_timestamp
    }

    iam_client = session.client('iam', config=config)
    ec2_client = session.client('ec2', config=config)
    s3_client = session.client('s3', config=config)

    # Collecting resources
    resources = {
        "iam_users": get_iam_users(iam_client),
        "ec2_instances": get_ec2_instances(ec2_client),
        "s3_buckets": get_s3_buckets(s3_client),
        "security_groups": get_security_groups(ec2_client)
    }

    # Summary
    summary = {
        "total_users": len(resources['iam_users']),
        "running_instances": sum(1 for i in resources['ec2_instances'] if i['state'] == 'running'),
        "total_buckets": len(resources['s3_buckets']),
        "security_groups": len(resources['security_groups'])
    }

    # Output
    if args.format == 'json':
        output_json(account_info, resources, summary, args.output)
    else:
        output_table(account_info, resources, summary)

if __name__ == "__main__":
    main()