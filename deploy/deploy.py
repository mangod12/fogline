"""Deploy Fogline with boto3 alone: no SAM CLI, no container, no API Gateway.

Creates a DynamoDB table for the cache, an IAM role for the function, the Lambda
itself from a zip of this repo, and a public Function URL. Idempotent: run it
again to ship a new version.

    python3 deploy/deploy.py --dry-run          # print what it would do
    python3 deploy/deploy.py --region ap-south-1

Everything it creates stays inside the AWS free tier at demo traffic: Lambda
requests and GB-seconds, a 5 RCU / 5 WCU DynamoDB table, a Function URL. No NAT
gateway, no fixed-hourly-price database, nothing that bills while idle.
"""
from __future__ import annotations

import argparse
import io
import json
import os
import time
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROLE_NAME = "fogline-lambda-role"
POLICY_NAME = "fogline-cache-access"
FUNCTION_NAME = "fogline"
HANDLER = "fogline.aws.handler.lambda_handler"
RUNTIME = "python3.12"


def zip_package() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for base, dirs, files in os.walk(os.path.join(ROOT, "fogline")):
            dirs[:] = [d for d in dirs if d != "__pycache__"]
            for name in files:
                if name.endswith(".pyc"):
                    continue
                path = os.path.join(base, name)
                zf.write(path, os.path.relpath(path, ROOT))
    return buf.getvalue()


class _Stub:
    """Just enough of a client for --dry-run to walk the same code path."""

    class exceptions:
        class ResourceNotFoundException(Exception):
            pass

        class NoSuchEntityException(Exception):
            pass


def ensure_table(ddb, name: str, dry: bool) -> str:
    try:
        table = ddb.describe_table(TableName=name)["Table"]
        print(f"  table {name}: exists ({table['TableStatus']})")
        return table["TableArn"]
    except Exception:
        if dry:
            print(f"  table {name}: would be created")
            return f"arn:aws:dynamodb:dry-run:table/{name}"
        print(f"  table {name}: creating")
        ddb.create_table(
            TableName=name,
            BillingMode="PROVISIONED",
            ProvisionedThroughput={"ReadCapacityUnits": 5, "WriteCapacityUnits": 5},
            AttributeDefinitions=[{"AttributeName": "pk", "AttributeType": "S"}],
            KeySchema=[{"AttributeName": "pk", "KeyType": "HASH"}],
        )
        ddb.get_waiter("table_exists").wait(TableName=name)
        ddb.update_time_to_live(
            TableName=name, TimeToLiveSpecification={"AttributeName": "expires_at", "Enabled": True}
        )
        return ddb.describe_table(TableName=name)["Table"]["TableArn"]


def ensure_role(iam, table_arn: str, dry: bool) -> str:
    trust = {
        "Version": "2012-10-17",
        "Statement": [{"Effect": "Allow", "Principal": {"Service": "lambda.amazonaws.com"},
                       "Action": "sts:AssumeRole"}],
    }
    try:
        role = iam.get_role(RoleName=ROLE_NAME)["Role"]
        print(f"  role {ROLE_NAME}: exists")
    except Exception:
        if dry:
            print(f"  role {ROLE_NAME}: would be created")
            return "arn:aws:iam::dry-run:role/" + ROLE_NAME
        print(f"  role {ROLE_NAME}: creating")
        role = iam.create_role(
            RoleName=ROLE_NAME,
            AssumeRolePolicyDocument=json.dumps(trust),
            Description="Fogline Lambda execution role",
        )["Role"]
        time.sleep(8)  # IAM is eventually consistent; Lambda rejects a fresh role otherwise
    policy = {
        "Version": "2012-10-17",
        "Statement": [
            {
                "Effect": "Allow",
                "Action": ["logs:CreateLogGroup", "logs:CreateLogStream", "logs:PutLogEvents"],
                "Resource": "arn:aws:logs:*:*:*",
            },
            {
                "Effect": "Allow",
                "Action": ["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem"],
                "Resource": table_arn,
            },
        ],
    }
    if not dry:
        iam.put_role_policy(RoleName=ROLE_NAME, PolicyName=POLICY_NAME, PolicyDocument=json.dumps(policy))
    return role["Arn"]


def _error_code(exc: Exception) -> str:
    resp = getattr(exc, "response", None)
    if isinstance(resp, dict):
        return ((resp.get("Error") or {}).get("Code") or "")
    return ""


def _role_not_ready(exc: Exception) -> bool:
    """IAM is eventually consistent: a role created seconds ago is not always assumable yet."""
    if _error_code(exc) != "InvalidParameterValueException":
        return False
    return "cannot be assumed by Lambda" in str(exc) or "role defined for the function" in str(exc)


def create_function_with_retry(lam, timeout_s: float = 60.0, **kwargs):
    """CreateFunction, retrying while IAM catches up. Anything else raises at once."""
    deadline = time.time() + timeout_s
    delay = 3.0
    attempt = 0
    while True:
        attempt += 1
        try:
            return lam.create_function(**kwargs)
        except Exception as exc:
            if not _role_not_ready(exc) or time.time() + delay > deadline:
                raise
            print(f"    role not assumable yet (attempt {attempt}), retrying in {delay:.0f}s")
            time.sleep(delay)
            delay = min(delay * 1.5, 15.0)


def ensure_function(lam, role_arn: str, table_name: str, dry: bool, zip_bytes: bytes) -> str:
    env = {"Variables": {"CACHE_TABLE": table_name}}
    try:
        current = lam.get_function_configuration(FunctionName=FUNCTION_NAME)
        print(f"  function {FUNCTION_NAME}: exists, updating code")
        if not dry:
            lam.update_function_code(FunctionName=FUNCTION_NAME, ZipFile=zip_bytes)
            lam.get_waiter("function_updated").wait(FunctionName=FUNCTION_NAME)
            lam.update_function_configuration(FunctionName=FUNCTION_NAME, Environment=env)
        return current["FunctionArn"]
    except Exception:
        if dry:
            print(f"  function {FUNCTION_NAME}: would be created")
            return "arn:aws:lambda:dry-run:function:fogline"
        print(f"  function {FUNCTION_NAME}: creating")
        created = create_function_with_retry(
            lam,
            FunctionName=FUNCTION_NAME,
            Runtime=RUNTIME,
            Architectures=["arm64"],
            Role=role_arn,
            Handler=HANDLER,
            Code={"ZipFile": zip_bytes},
            Timeout=30,
            MemorySize=512,
            Environment=env,
            Description="Fogline: departure windows that dodge winter fog",
        )
        lam.get_waiter("function_active").wait(FunctionName=FUNCTION_NAME)
        return created["FunctionArn"]


def ensure_url(lam, dry: bool) -> str:
    try:
        cfg = lam.get_function_url_config(FunctionName=FUNCTION_NAME)
        print("  function url: exists")
        return cfg["FunctionUrl"]
    except Exception:
        if dry:
            print("  function url: would be created")
            return "https://dry-run.lambda-url.ap-south-1.on.aws/"
        print("  function url: creating (public, no auth)")
        cfg = lam.create_function_url_config(FunctionName=FUNCTION_NAME, AuthType="NONE")
        try:
            lam.add_permission(
                FunctionName=FUNCTION_NAME,
                StatementId="FunctionURLAllowPublicAccess",
                Action="lambda:InvokeFunctionUrl",
                Principal="*",
                FunctionUrlAuthType="NONE",
            )
        except Exception:
            pass
        return cfg["FunctionUrl"]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--region", default=os.environ.get("AWS_REGION", "ap-south-1"))
    ap.add_argument("--table", default="fogline-cache")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    zip_bytes = zip_package()
    print(f"package: {len(zip_bytes)/1024:.0f} KB, region {args.region}")
    if args.dry_run:
        print("dry run: nothing that changes an account")
        stub = _Stub()
        ensure_table(stub, args.table, True)
        ensure_role(stub, f"arn:aws:dynamodb:dry-run:table/{args.table}", True)
        ensure_function(stub, "arn:aws:iam::dry-run:role/" + ROLE_NAME, args.table, True, zip_bytes)
        print("  function url: would be created")
        return 0

    import boto3

    session = boto3.session.Session(region_name=args.region)
    ddb = session.client("dynamodb")
    iam = session.client("iam")
    lam = session.client("lambda")

    table_arn = ensure_table(ddb, args.table, False)
    role_arn = ensure_role(iam, table_arn, False)
    ensure_function(lam, role_arn, args.table, False, zip_bytes)
    url = ensure_url(lam, False)
    print(f"\nFogline is at {url}")
    print(f"Try: {url}plan?from=Delhi&to=Agra&date=2026-12-23")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
