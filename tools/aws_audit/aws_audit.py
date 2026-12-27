#!/usr/bin/env python3
"""Read-only AWS audit: prints a Markdown or JSON report, exits 1 on findings.

    python aws_audit.py --region eu-central-1 --format json --fail-on high

Exit codes: 0 clean, 1 findings at or above --fail-on, 2 a check could not run.
"""

import argparse
import json
import sys
from dataclasses import asdict, dataclass
from datetime import datetime, timezone

import boto3
from botocore.exceptions import BotoCoreError, ClientError

SEVERITIES = ["low", "medium", "high"]
SENSITIVE_PORTS = {22: "SSH", 3306: "MySQL", 3389: "RDP", 5432: "PostgreSQL", 6379: "Redis"}
WORLD = {"0.0.0.0/0", "::/0"}


@dataclass
class Finding:
    severity: str
    check: str
    resource: str
    detail: str


def as_list(value):
    """IAM JSON allows a scalar wherever it allows a list."""
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


# --- Checks: plain dicts in, findings out, so they are testable without AWS ---


def check_cluster(cluster, version_status):
    name, version = cluster["name"], cluster["version"]
    status = version_status.get(version, "UNSUPPORTED")
    if status != "STANDARD_SUPPORT":
        yield Finding("high", "eks-version", name, f"Kubernetes {version}: {status.lower().replace('_', ' ')}")
    vpc = cluster["resourcesVpcConfig"]
    if vpc.get("endpointPublicAccess") and WORLD & set(vpc.get("publicAccessCidrs", [])):
        yield Finding("high", "eks-public-endpoint", name, "API endpoint is open to the whole internet")


def check_security_group(group):
    for rule in group["IpPermissions"]:
        sources = {r["CidrIp"] for r in rule.get("IpRanges", [])}
        sources |= {r["CidrIpv6"] for r in rule.get("Ipv6Ranges", [])}
        if not WORLD & sources:
            continue
        if rule["IpProtocol"] == "-1":
            exposed = ["all traffic"]
        elif rule["IpProtocol"] == "tcp":
            exposed = [
                f"{service} ({port})"
                for port, service in SENSITIVE_PORTS.items()
                if rule["FromPort"] <= port <= rule["ToPort"]
            ]
        else:
            exposed = []
        if exposed:
            resource = f"{group['GroupId']} ({group['GroupName']})"
            yield Finding("high", "open-security-group", resource, f"{', '.join(exposed)} open to the internet")


def check_policy(owner, document):
    # ponytail: flags only Action "*" on Resource "*". Use IAM Access Analyzer
    # for service-level wildcards, NotAction and condition analysis.
    for statement in as_list(document.get("Statement")):
        if (
            statement.get("Effect") == "Allow"
            and "*" in as_list(statement.get("Resource"))
            and {"*", "*:*"} & set(as_list(statement.get("Action")))
        ):
            yield Finding("high", "iam-wildcard", owner, 'policy allows Action "*" on Resource "*"')
            return


def check_access_key(key, now, max_age_days):
    age = (now - key["CreateDate"]).days
    if key["Status"] == "Active" and age > max_age_days:
        resource = f"{key['UserName']}/…{key['AccessKeyId'][-4:]}"
        yield Finding("medium", "old-access-key", resource, f"active key is {age} days old")


def check_volume(volume):
    if volume["State"] == "available":
        yield Finding("low", "unattached-volume", volume["VolumeId"], f"{volume['Size']} GiB {volume['VolumeType']}, billed but unused")


# --- Collectors: talk to AWS, always through paginators ------------------------


def paginate(client, operation, key, **kwargs):
    for page in client.get_paginator(operation).paginate(**kwargs):
        yield from page[key]


def audit_eks(session, _args):
    eks = session.client("eks")
    versions = paginate(eks, "describe_cluster_versions", "clusterVersions", includeAll=True)
    status = {v["clusterVersion"]: v["versionStatus"] for v in versions}
    for name in paginate(eks, "list_clusters", "clusters"):
        yield from check_cluster(eks.describe_cluster(name=name)["cluster"], status)


def audit_security_groups(session, _args):
    for group in paginate(session.client("ec2"), "describe_security_groups", "SecurityGroups"):
        yield from check_security_group(group)


def audit_iam_policies(session, _args):
    # One paginated call covers customer managed policies and every inline policy.
    pages = session.client("iam").get_paginator("get_account_authorization_details").paginate(
        Filter=["User", "Role", "Group", "LocalManagedPolicy"]
    )
    for page in pages:
        for policy in page["Policies"]:
            for version in policy["PolicyVersionList"]:
                if version["IsDefaultVersion"]:
                    yield from check_policy(policy["Arn"], version["Document"])
        for details, inline in (
            ("UserDetailList", "UserPolicyList"),
            ("GroupDetailList", "GroupPolicyList"),
            ("RoleDetailList", "RolePolicyList"),
        ):
            for entity in page[details]:
                for policy in entity.get(inline, []):
                    yield from check_policy(f"{entity['Arn']} (inline {policy['PolicyName']})", policy["PolicyDocument"])


def audit_access_keys(session, args):
    iam = session.client("iam")
    now = datetime.now(timezone.utc)
    for user in paginate(iam, "list_users", "Users"):
        for key in paginate(iam, "list_access_keys", "AccessKeyMetadata", UserName=user["UserName"]):
            yield from check_access_key(key, now, args.max_key_age)


def audit_volumes(session, _args):
    for volume in paginate(session.client("ec2"), "describe_volumes", "Volumes"):
        yield from check_volume(volume)


AUDITS = [audit_eks, audit_security_groups, audit_iam_policies, audit_access_keys, audit_volumes]


def to_markdown(findings, errors, region):
    lines = [f"# AWS audit: {region}", ""]
    if findings:
        lines += ["| Severity | Check | Resource | Detail |", "|---|---|---|---|"]
        lines += [f"| {f.severity} | {f.check} | {f.resource} | {f.detail} |" for f in findings]
    else:
        lines.append("No findings in the checks that ran." if errors else "No findings.")
    if errors:
        lines += ["", "## Checks that could not run", ""] + [f"- {e}" for e in errors]
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--region", default="eu-central-1")
    parser.add_argument("--profile", help="AWS CLI profile name")
    parser.add_argument("--format", choices=["markdown", "json"], default="markdown")
    parser.add_argument("--fail-on", choices=SEVERITIES, default="low", help="lowest severity that exits 1")
    parser.add_argument("--max-key-age", type=int, default=90, metavar="DAYS")
    args = parser.parse_args(argv)

    findings, errors = [], []
    try:
        session = boto3.Session(profile_name=args.profile, region_name=args.region)
    except BotoCoreError as err:
        parser.error(str(err))
    for audit in AUDITS:
        # One missing permission must not hide the other results, nor look like "clean".
        try:
            findings.extend(audit(session, args))
        except (BotoCoreError, ClientError) as err:
            errors.append(f"{audit.__name__}: {err}")
    findings.sort(key=lambda f: -SEVERITIES.index(f.severity))

    if args.format == "json":
        print(json.dumps({"region": args.region, "findings": [asdict(f) for f in findings], "errors": errors}, indent=2))
    else:
        print(to_markdown(findings, errors, args.region))

    if errors:
        return 2
    threshold = SEVERITIES.index(args.fail_on)
    return int(any(SEVERITIES.index(f.severity) >= threshold for f in findings))


if __name__ == "__main__":
    sys.exit(main())
