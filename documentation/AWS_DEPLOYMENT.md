# AWS Demonstration Deployment

> **Status:** demonstration profile for synthetic data only. It is **not an approved defence
> deployment**, has not been security-accredited, and must not process classified, restricted or
> operational data. `terraform validate` / `plan` / `apply` were **NOT RUN** for this release (the
> build environment could not run the Terraform binary); the HCL was parsed for syntax only.
> Review and test it in your own account before use.

## Topology

```mermaid
flowchart LR
  OP[Operator networks only] -- HTTPS 443 --> ALB[Application Load Balancer<br/>TLS 1.3 policy, ACM certificate]
  subgraph VPC[VPC 10.42.0.0/16]
    ALB -- 8000 --> EC2[EC2 m7i.xlarge, private subnet<br/>docker compose: app + PostgreSQL 16]
    EC2 -- NAT --> OUT[ECR, SSM, S3 endpoints]
  end
  EC2 -- nightly pg_dump --> S3[(S3 backups: private, versioned, SSE-KMS)]
  SSM[(SSM SecureString: db_password, keystore_key)] --> EC2
```

Files: `infrastructure/aws/{versions,variables,main,outputs}.tf`, `user_data.sh.tftpl`,
`terraform.tfvars.example`.

## Controls

* ALB ingress only from `operator_cidrs`; the variable has no default and rejects `0.0.0.0/0`.
* App host in a private subnet; no SSH key or port 22 — administer with SSM Session Manager.
* IMDSv2 required; encrypted gp3 root volume; least-privilege instance role (own SSM path, own
  bucket, ECR read).
* Secrets are created **out of band** as SSM SecureString parameters and read at boot into a
  root-only 0600 env file; they never enter Terraform state or the console log.
* Backups: private bucket with public-access block, versioning and SSE-KMS.
* ALB idle timeout 300 s for WebSocket telemetry; sticky sessions keep a browser on the one host.
* PQC operations run in-process; AWS KMS is **not** used for ML-DSA/ML-KEM and its PQC support was
  not verified for this release.

## Steps

```bash
# 1. image
aws ecr create-repository --repository-name prism-lab
docker build -f deployment/docker/Dockerfile -t <acct>.dkr.ecr.<region>.amazonaws.com/prism-lab:1.0.0 .
aws ecr get-login-password | docker login --username AWS --password-stdin <acct>.dkr.ecr.<region>.amazonaws.com
docker push <acct>.dkr.ecr.<region>.amazonaws.com/prism-lab:1.0.0

# 2. secrets (never in tfvars)
aws ssm put-parameter --name /prism-lab-demo/db_password --type SecureString --value "$(python3 -c 'import secrets;print(secrets.token_urlsafe(24))')"
aws ssm put-parameter --name /prism-lab-demo/keystore_key --type SecureString --value "$(python3 -c 'import secrets,base64;print(base64.b64encode(secrets.token_bytes(32)).decode())')"

# 3. infrastructure
cd infrastructure/aws && cp terraform.tfvars.example terraform.tfvars   # edit CIDRs, image, certificate
terraform init && terraform plan -out plan.bin && terraform apply plan.bin

# 4. first administrator (via Session Manager)
aws ssm start-session --target $(terraform output -raw instance_id)
sudo docker compose -f /opt/prism/docker-compose.yml --env-file /opt/prism/.env run --rm app bootstrap-admin --username admin
```

Point a DNS name covered by the ACM certificate at the ALB (`terraform output url`). The UI and API
are served from the same origin, so no CORS configuration is needed.

## Cost and teardown

The stack runs one NAT gateway, one ALB and one EC2 instance continuously. Destroy it after the
demonstration: `terraform destroy` (the backup bucket is protected by `force_destroy = false`;
empty it deliberately if the backups are no longer needed).
