# portal-backend Terraform

ECS Fargate service for portal-backend behind the shared ALB (`af-load-balancer`). Staging and prod are the same code with their own state and `envs/*.tfvars`. Layout and conventions follow db-service's `terraform/`.

## Layout

- `main.tf`, `backend.tf`, `variables.tf`, `outputs.tf`: provider, S3 backend (key given at init), inputs.
- `ecr.tf`, `ecs.tf`, `alb.tf`, `security.tf`, `iam.tf`, `logs.tf`, `secrets.tf`, `dynamodb.tf`, `deploy_role.tf`: the AWS resources. The ALB, VPC and wildcard cert already exist; we only add a target group and a listener rule.
- `envs/staging.tfvars`, `envs/prod.tfvars`: non-secret values (hostname, listener priority, capacity).
- `dns/`: a separate root that owns the Cloudflare CNAME for the hostname. Kept apart because pointing the name at the ALB is the cutover step.

## Secrets

All app values are in one Secrets Manager secret per environment, `portal-backend/<env>/app`. It's a JSON object with one key per env var, and the container gets them as normal env vars (`secrets` in `ecs.tf`). Terraform creates only the empty secret, so the values never appear in state, plans or the task definition. Only `WEB_CONCURRENCY`, `AWS_DEFAULT_REGION` and `LOGIN_ATTEMPTS_TABLE` are plain `environment` entries.

Keys (the list is `local.secret_keys` in `secrets.tf`): `JWT_SECRET_KEY`, `DB_SERVICE_URL`, `DB_SERVICE_TOKEN`, `AWS_SQS_URL`, `OTP_SERVICE_URL`, `SASHAKT_API_URL`, `SASHAKT_WEBAPP_URL`, `SASHAKT_ADMIN_EMAIL`, `SASHAKT_ADMIN_PASSWORD`. There are no AWS keys: the app sends to SQS and counts failed logins in DynamoDB with its task role (`iam.tf`).

The Lambda still gets the same values from GitHub secrets (environment `Staging` / `Production`). GitHub secrets can't be read back, so fill the secret from the Lambda for that environment. That also keeps `JWT_SECRET_KEY` the same, so tokens stay valid on both.

```sh
umask 077
aws lambda get-function-configuration --function-name PortalBackendStaging \
  --query 'Environment.Variables.{JWT_SECRET_KEY:JWT_SECRET_KEY,DB_SERVICE_URL:DB_SERVICE_URL,DB_SERVICE_TOKEN:DB_SERVICE_TOKEN,AWS_SQS_URL:AWS_SQS_URL,OTP_SERVICE_URL:OTP_SERVICE_URL,SASHAKT_API_URL:SASHAKT_API_URL,SASHAKT_WEBAPP_URL:SASHAKT_WEBAPP_URL,SASHAKT_ADMIN_EMAIL:SASHAKT_ADMIN_EMAIL,SASHAKT_ADMIN_PASSWORD:SASHAKT_ADMIN_PASSWORD}' \
  > app.json
jq -e 'length == 9 and all(.[]; type == "string" and length > 0)' app.json > /dev/null   # every key present and non-empty
aws secretsmanager put-secret-value --secret-id portal-backend/staging/app --secret-string file://app.json
rm app.json
```

For prod use `PortalBackendProd` and `portal-backend/prod/app`.

## Apply

```sh
cd terraform
terraform init -reconfigure -backend-config="key=portal-backend/staging/terraform.tfstate"
terraform plan  -var-file=envs/staging.tfvars
terraform apply -var-file=envs/staging.tfvars
```

For prod use `portal-backend/prod/terraform.tfstate` and `envs/prod.tfvars`.

## First-time order

`prod.tfvars` starts with `desired_count` and `min_capacity` at `0`, so no task starts before there is an image and a filled secret. Do the same for any new environment.

1. Apply. This creates everything, including the empty secret and the deploy role.
2. Fill the secret (see "Secrets"). Tasks can't start until it has every key.
3. Run the deploy workflow to build and push the first image.
4. Raise `min_capacity` in the tfvars in a reviewed change and apply. Autoscaling brings the service up to it.

For prod, do steps 1 and 2 before merging anything to `release`: that merge runs the ECS prod deploy, which needs both.

## Scaling

Tasks are added when either average CPU passes `cpu_target` or requests per task pass `requests_per_task_target` a minute, and removed only when both are low. The second rule matters when db-service is slow: requests pile up while CPU stays low. Before a very large test, raise `min_capacity` ahead of time, since new tasks take a minute or two.

## Changing a value or the container

**A secret value:** `put-secret-value` with the full JSON (see "Secrets"), then force a new deployment so every task picks it up:

```sh
aws ecs update-service --cluster portal-backend-staging --service portal-backend-staging --force-new-deployment
```

Tasks read the secret when they start. So until the redeploy, tasks started by autoscaling get the new value and older ones keep the old one. Change the matching GitHub secret too, or the Lambda and ECS drift apart.

**Anything else in the container** (cpu, memory, plain env, health check, a new secret key): change `ecs.tf`/`secrets.tf` and apply. The deploy workflow reads the task definition from this Terraform state, so the change goes live on the next deploy. Merge to `main` and apply from `main`; an apply from an older branch would put the old definition back.

## How the deploy workflow reads the task definition

`deploy_ecs_staging.yml` (manual) and `deploy_ecs_prod.yml` (on `release`, after CI passes) both call `deploy_ecs.yml`, which has no `ecs:DescribeTaskDefinition`, because that permission can't be limited to one family and would expose every task definition in the account. Instead it reads `aws_ecs_task_definition.this` and the `alb_dns_name` output from `s3://111766607077-dbservice-test-terraform-state/portal-backend/<env>/terraform.tfstate`, swaps in the new image, registers it and updates the service. It fails without printing anything if the state has plain-text env vars other than the three above, or secrets outside `portal-backend/<env>/app`.

It runs as the IAM role `portal-backend-ecs-<env>-deploy` (`deploy_role.tf`) via GitHub OIDC (environment `Staging` or `Production`). That role can read only that state file (the current version), push to and pull from this ECR repo, register this family, update this service, and pass the execution role and the task role. ECR tags are immutable, so a re-run of the same commit reuses its image.

## DNS

```sh
cd terraform/dns
terraform init -reconfigure -backend-config="key=portal-backend/dns-staging/terraform.tfstate"
export TF_VAR_cloudflare_api_token=...   # scoped token: Zone > DNS > Edit
terraform apply -var cloudflare_zone_id=<zone id> -var name=staging-portal-backend
```

By default the record points at the ALB (ECS).

For prod, use `portal-backend/dns-prod/terraform.tfstate` and `-var-file=prod.tfvars`. While `on_lambda = true` the name goes to the Lambda. Set it to `false` and apply to move everyone to ECS; set it back to undo. Either takes about a minute, plus a few for browsers that remember the old answer. Once the Lambda is gone, remove `lambda_api_id` and `on_lambda`.
