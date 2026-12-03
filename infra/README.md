# Sundew on AWS (eu-north-1 by default, the Free plan region; ECS Fargate ARM64)

Validate and plan are free. `apply` costs about $3 a day (eu-north-1 prices, checked in November 2026) and needs the
user's explicit yes. Destroy when done.

```bash
export AWS_PROFILE=sundew
```

`terraform.tfvars` (gitignored) holds `operator_cidr` (your public IP as a /32), `budget_email` and `image_tag`.
`image_tag` has no default, so every plan and apply uses the tag that was pushed. Set it, without printing the file:

```bash
SHA=$(git rev-parse HEAD)
sed -i '' '/^image_tag/d' infra/terraform.tfvars && printf 'image_tag = "%s"\n' "$SHA" >> infra/terraform.tfvars && terraform fmt infra/terraform.tfvars >/dev/null
```

## Layout

- **Public subnets** (two AZs, route to an internet gateway): the `api`, `worker` and `proxy` services with public IPs,
  and RDS. Nothing accepts inbound traffic except the API on 8000 and RDS on 5432 from `operator_cidr`, and RDS from
  the API and worker groups. No NAT gateway, no load balancer.
- **Sandbox subnet** (one AZ, no internet route): one Fargate task per run. It reaches only the ECR and logs interface
  endpoints, the S3 gateway (ECR layers) and the proxy on 3128 (`proxy.sundew.local`, Cloud Map). The worker reaches it on 3000.
  The S3 gateway's policy allows only `s3:GetObject` on ECR's layer bucket, and the interface endpoints accept only this
  account's principals, so none of them is a way out around the proxy.
- **Secrets** are SSM SecureStrings under `/sundew/`. `anthropic_api_key`, `qa_api_key` and `proxy_secret` start as
  `placeholder` and Terraform never overwrites them. `db_password` and `database_url` come from `random_password`:
  the app reads a full `DATABASE_URL` (`postgresql://…@<rds>:5432/sundew?sslmode=require`), so Terraform writes one.
- **State holds secrets.** After any refresh (every plan, apply or destroy), `terraform.tfstate*` and `tfplan` hold every
  `/sundew/*` value in plain text, including the real API keys and proxy secret set below. Both are gitignored. Delete
  them together after the final destroy.

## Apply

```bash
terraform -chdir=infra plan -out=tfplan
terraform -chdir=infra apply tfplan
```

## Push the images (ARM64, built natively on an Apple Silicon Mac)

```bash
REG=$(terraform -chdir=infra output -raw registry)
aws ecr get-login-password | docker login --username AWS --password-stdin "$REG"
docker/build.sh "$REG/sundew-qa:$SHA" && docker push "$REG/sundew-qa:$SHA"
docker build -f docker/sandbox.Dockerfile -t "$REG/qa-sandbox:$SHA" docker && docker push "$REG/qa-sandbox:$SHA"
docker build -t "$REG/shop:$SHA" apps/shop && docker push "$REG/shop:$SHA"
```

## Set the secrets (from the environment, never on the command line)

```bash
uv run --env-file .env python -c '
import os, boto3
ssm = boto3.client("ssm")
for name, var in [("anthropic_api_key", "ANTHROPIC_API_KEY"), ("qa_api_key", "QA_API_KEY"), ("proxy_secret", "PROXY_SECRET")]:
    ssm.put_parameter(Name=f"/sundew/{name}", Value=os.environ[var], Type="SecureString", Overwrite=True)'
```

## Migrate

A one-off task from the worker's definition (it has `DATABASE_URL`), in a public subnet so it can reach SSM:

```bash
SUBNET=$(terraform -chdir=infra output -raw public_subnet); SG=$(terraform -chdir=infra output -raw worker_sg)
aws ecs run-task --cluster sundew --launch-type FARGATE --task-definition sundew-worker \
  --network-configuration "awsvpcConfiguration={subnets=[$SUBNET],securityGroups=[$SG],assignPublicIp=ENABLED}" \
  --overrides '{"containerOverrides":[{"name":"worker","command":["alembic","upgrade","head"]}]}'
```

## Start the services

Terraform creates them at 0 tasks and then ignores the count.

```bash
for s in proxy worker api; do aws ecs update-service --cluster sundew --service $s --desired-count 1 >/dev/null; done
```

## Find the API

There is no load balancer, so the address changes whenever the task restarts.

```bash
TASK=$(aws ecs list-tasks --cluster sundew --service-name api --query 'taskArns[0]' --output text)
ENI=$(aws ecs describe-tasks --cluster sundew --tasks "$TASK" \
  --query "tasks[0].attachments[0].details[?name=='networkInterfaceId'].value" --output text)
aws ec2 describe-network-interfaces --network-interface-ids "$ENI" --query 'NetworkInterfaces[0].Association.PublicIp' --output text
```

Write the laptop runner's `.env.aws` from `.env`, pointing `QA_API_URL` and `DATABASE_URL` at AWS, without printing
anything (`IP` is the address above). Check first that `git check-ignore .env.aws` names it; `.gitignore` ignores `.env` and `.env.*`.

```bash
( umask 077
  { grep -v -e '^DATABASE_URL=' -e '^QA_API_URL=' -e '^SQS_' .env
    printf 'QA_API_URL=http://%s:8000\n' "$IP"
    printf 'DATABASE_URL=%s\n' "$(aws ssm get-parameter --name /sundew/database_url --with-decryption --query Parameter.Value --output text)"
  } > .env.aws )
```

## Destroy

Sandboxes are started by the worker, outside Terraform. Scale the services to 0 and stop every task left in the
cluster first, or their network interfaces block deleting the subnets and security groups.

```bash
for s in api worker proxy; do aws ecs update-service --cluster sundew --service $s --desired-count 0 >/dev/null; done
TASKS=$(aws ecs list-tasks --cluster sundew --desired-status RUNNING --query 'taskArns[]' --output text)
for t in $TASKS; do aws ecs stop-task --cluster sundew --task "$t" --reason "sundew: destroy" >/dev/null; done
[ -n "$TASKS" ] && aws ecs wait tasks-stopped --cluster sundew --tasks $TASKS
terraform -chdir=infra destroy
aws resourcegroupstaggingapi get-resources --tag-filters Key=project,Values=sundew   # expect nothing
```

After the final destroy: `rm -f infra/terraform.tfstate* infra/tfplan` (they hold every `/sundew/*` secret).
