# Deploy Fogline in five minutes

You need an AWS account and a browser. Nothing to install, nothing to read.

## 1. Open CloudShell

Sign in at https://console.aws.amazon.com, then click the CloudShell icon in the
top bar (a square with `>_` in it) and wait for the prompt.

Use whichever region you like, but the `--region` in the command must be the
same one: **ap-south-1** is Mumbai, **ap-southeast-2** is Sydney.

## 2. Paste this

```bash
git clone https://github.com/mangod12/fogline.git && cd fogline && python3 deploy/deploy.py --region ap-south-1
```

It takes a minute or two, and prints, at the end:

```
Fogline is at https://<something>.lambda-url.ap-south-1.on.aws/
```

Open that link. It is the live page.

If it stops with "The role defined for the function cannot be assumed by
Lambda", that is IAM taking a few seconds to catch up. The script now waits and
retries that for up to a minute by itself. If it still fails, run the same line
again: the table and role already exist, so the second run picks up where the
first stopped.

## 3. Paste this back to me

The line that starts with `Fogline is at`. If it fails instead, paste the last
twenty lines and I will read them.

## What it creates

| Resource | Detail |
| --- | --- |
| DynamoDB table `fogline-cache` | 5 read / 5 write units, TTL on `expires_at`, holds forecast cache for 30 minutes |
| IAM role `fogline-lambda-role` | logs, plus get/put on that one table, nothing else |
| Lambda `fogline` | Python 3.12, arm64, 512 MB, 30 s timeout |
| Function URL | public, no auth, so the page opens in a browser |

No API Gateway, no NAT gateway, no database with an hourly price, no container
registry. Nothing here bills while idle.

## What it costs

At demo traffic this is inside the AWS free tier: Lambda gives 1M requests and
400,000 GB-seconds a month, Function URLs are free, DynamoDB gives 25 GB and 25
read/write units, CloudWatch Logs a few hundred MB. If the account is on the
6-month free plan, AWS charges nothing until that plan is upgraded.

## Turn on the spend guard

Console → **Billing and Cost Management** → **Budgets** → **Create budget** →
**Zero-Spend budget**. Pick your email, leave the threshold at zero, create it.
Any charge at all then emails you the same day.

## Undo, if you want it gone

```bash
aws lambda delete-function-url-config --function-name fogline --region ap-south-1
aws lambda delete-function --function-name fogline --region ap-south-1
aws dynamodb delete-table --table-name fogline-cache --region ap-south-1
aws iam delete-role-policy --role-name fogline-lambda-role --policy-name fogline-cache-access
aws iam delete-role --role-name fogline-lambda-role
```

That removes everything the deploy created.
