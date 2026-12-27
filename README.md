# Production-Ready EKS Clusters

[![CI](https://github.com/denisbandurin/Production-Ready-EKS-Clusters/actions/workflows/ci.yml/badge.svg)](https://github.com/denisbandurin/Production-Ready-EKS-Clusters/actions/workflows/ci.yml)

An EKS platform in one repository: Terraform/OpenTofu infrastructure, a GitOps
delivery pipeline with security gates and observability, and a small AWS audit CLI.

| Path | What it is |
|---|---|
| `deployment/terraform/bootstrap` | One-time stack: state bucket, GitHub OIDC, CI roles |
| `deployment/terraform/modules` | `vpc` and `eks` modules |
| `deployment/terraform/eks` | Root stack, configured by `dev.tfvars` / `prod.tfvars` |
| `app` | Demo Go service instrumented with OpenTelemetry |
| `deployment/charts/demo-app` | Helm chart, alert rules with unit tests, Grafana dashboard |
| `deployment/argocd` | Argo CD app-of-apps and Helm values |
| `tools/aws_audit` | Read-only AWS audit CLI (Python) |

## Architecture

```mermaid
flowchart LR
  dev([Developer]) -->|push / PR| repo[(GitHub repo)]

  subgraph gha[GitHub Actions]
    ci[Test and build] --> trivy{Trivy scan}
    trivy -->|clean| push[Push image]
    push --> bump[Commit image tag]
    tf[Terraform plan / apply]
  end

  repo --> ci
  repo -->|manual run| tf
  push --> ghcr[(GHCR)]
  bump --> repo

  subgraph aws[AWS eu-central-1]
    state[(S3 state, native locking)]
    subgraph vpc[VPC, 3 AZs]
      nat[NAT gateway, public subnets]
      subgraph eks[EKS, nodes in private subnets]
        argo[Argo CD]
        app[demo-app]
        otel[OTel Collector]
        prom[Prometheus]
        am[Alertmanager]
        graf[Grafana]
      end
    end
  end

  tf -->|OIDC, no stored keys| state
  tf --> vpc
  argo -->|pulls| repo
  argo -->|syncs| app
  ghcr -->|image| app
  app -->|OTLP| otel --> prom
  prom --> am
  prom --> graf
```

CI has no access to the cluster: it writes to Git, and Argo CD pulls from Git.

## Delivery pipeline

Every pull request runs, and `main` must pass before anything is released:

1. **Infrastructure:** `terraform fmt`, `validate` and `terraform test` (both
   environments planned against a mocked AWS), then OpenTofu `validate`.
2. **Security:** Trivy scans Terraform, Dockerfile, rendered Helm chart and secrets,
   then the built image. Fixable HIGH/CRITICAL findings fail the build.
3. **Chart:** `helm lint`, `kubeconform` schema check, `promtool` alert unit tests.
4. **Release (`main` only):** the scanned image is pushed to GHCR and its commit SHA is
   written to the chart's `values.yaml`, which Argo CD picks up.

Alerts: 5xx rate above 5%, p95 latency above 500 ms, no available replicas, OTel
Collector down, plus the kube-prometheus-stack defaults.

## IAM

| Role | Who can assume it | What it can do |
|---|---|---|
| `gha-eks-plan` | Workflows on `main` | Describe resources, read and lock state |
| `gha-eks-apply-dev`, `-prod` | Jobs in that GitHub environment | Manage only its own `eks-<env>` stack |
| `eks-<env>-cluster`, `-node` | EKS, EC2 | AWS managed policies for that purpose |
| `eks-<env>-ebs-csi` | The EBS CSI pod, through Pod Identity | Manage EBS volumes |

- An apply role can change or delete only network resources tagged with its own stack.
  The one exception is `ec2:DisassociateAddress`, limited only by region.
- It can attach only five named AWS policies, so it cannot create an admin role for itself.
- It can grant cluster access, which it needs for access entries. Treat approval of an
  apply run as cluster-admin approval.
- Nodes require IMDSv2 with hop limit 1, so regular pods cannot read the node role credentials.

## Setup

Needs Terraform or OpenTofu 1.10+, Helm, kubectl, the AWS CLI and an AWS admin login.

### 1. Bootstrap AWS (once)

```bash
cd deployment/terraform/bootstrap
terraform init && terraform apply
```

The state of this stack stays in a local file. Back it up; losing it means importing
the resources again. If the account already has the GitHub OIDC provider, import it first:
`terraform import aws_iam_openid_connect_provider.github <provider-arn>`.

### 2. Configure GitHub

Create the environments `dev` and `prod`. For each one, add **required reviewers** and
limit **deployment branches to `main`**. Without these two settings anyone with write
access can run `apply` from any branch.

| Name | Kind | Value |
|---|---|---|
| `TF_STATE_BUCKET` | Repository variable | Bootstrap output `state_bucket` |
| `AWS_PLAN_ROLE_ARN` | Repository variable | Bootstrap output `role_arns.plan` |
| `AWS_APPLY_ROLE_ARN` | Environment variable | Bootstrap output `role_arns.apply-<env>` |
| `ADMIN_PRINCIPAL_ARNS` | Repository secret | JSON list of IAM ARNs that get cluster-admin |
| `PUBLIC_ACCESS_CIDRS` | Repository secret, optional | JSON list of CIDRs that may reach the API |

Without `PUBLIC_ACCESS_CIDRS` the API endpoint is private, and `kubectl` needs a VPN or
a host inside the VPC.

### 3. Create the cluster

Run the **Terraform** workflow with `plan`, review it, then run `apply`.

### 4. Start GitOps (once per cluster)

```bash
aws eks update-kubeconfig --region eu-central-1 --name eks-dev

kubectl create namespace monitoring
kubectl -n monitoring create secret generic grafana-admin \
  --from-literal=admin-user=admin \
  --from-literal=admin-password="$(openssl rand -base64 24)"

helm repo add argo https://argoproj.github.io/argo-helm
helm install argocd argo/argo-cd --version 10.20.14 \
  --namespace argocd --create-namespace -f deployment/argocd/values/argocd.yaml
kubectl apply -f deployment/argocd/root.yaml
```

The GHCR package `eks-demo-app` must be public, or the nodes cannot pull it. Check its
visibility after the first release.

### 5. Look at it

```bash
kubectl -n monitoring port-forward svc/monitoring-grafana 3000:80
kubectl -n demo-app port-forward svc/demo-app 8080:80
curl localhost:8080/fail   # repeat for 5 minutes to fire DemoAppHighErrorRate
```

Alerts show up in Alertmanager, but no receiver is configured. Add Slack, email or
PagerDuty under `alertmanager.config` in `deployment/argocd/values/monitoring.yaml`.

## Cost estimate

USD per month (730 h) in `eu-central-1`, AWS list prices of December 2026, without tax.

| Item | Unit price | dev | prod |
|---|---|---:|---:|
| EKS control plane | $0.10/h | 73.00 | 73.00 |
| NAT gateway | $0.052/h | 37.96 (1) | 113.88 (3) |
| Public IPv4 for NAT | $0.005/h | 3.65 (1) | 10.95 (3) |
| On-demand `t3a.large` | $0.0864/h | 63.07 (1) | 189.22 (3) |
| Spot `t3a.large`, estimated 54% off | ~$0.040/h | 29.01 (1) | 58.03 (2) |
| EBS gp3 (30 GB per node, 20 GB Prometheus) | $0.0952/GB | 7.62 | 16.18 |
| **Total** | | **~$214** | **~$461** |

Not included: NAT traffic ($0.052/GB), internet egress, cross-AZ traffic and CloudWatch
audit logs. The spot price changes constantly. A cluster in extended support costs $0.60/h
instead of $0.10/h, so `upgrade_policy` is set to `STANDARD`: AWS upgrades the cluster
when standard support ends.

### Tearing a cluster down

Terraform does not manage the EBS volume behind Prometheus. Delete it first, or it keeps
billing after the cluster is gone:

```bash
kubectl -n argocd delete application root         # stop Argo CD from recreating things
kubectl -n argocd delete application monitoring
kubectl -n monitoring delete prometheus monitoring-prometheus
kubectl -n monitoring delete pvc --all
kubectl get pv                                    # wait until the list is empty
```

Then run the **Terraform** workflow with `destroy`.

## AWS audit CLI

Reports EKS versions out of standard support, API endpoints and sensitive ports open to
the internet, IAM policies with full wildcards, old access keys and unattached volumes.

```bash
cd tools/aws_audit
pip install -r requirements.txt
python aws_audit.py --region eu-central-1 > report.md
python aws_audit.py --format json --fail-on high
```

Exit codes: `0` clean, `1` findings, `2` a check could not run. The permissions it needs
are in [`iam-policy.json`](tools/aws_audit/iam-policy.json).

## Known limits

- **No node autoscaling.** Node groups have a fixed size; add Karpenter when load varies.
- **No ingress.** Services are reached with `port-forward`; add the AWS Load Balancer
  Controller to expose them.
- **Metrics only.** The Collector has no traces pipeline until there is a backend for it.
- **One GitOps target.** Every cluster follows `main`, with no dev-to-prod promotion.
- **Dev Prometheus volume is tied to one AZ.** If its node is replaced in another AZ,
  the pod stays pending until the volume is recreated.

## Upgrading from the 2024 version

This version renames every resource and uses a new state location. If a cluster from the
old code still exists, destroy it with the old code first (last commit: `2b178e3`), or it
keeps running and billing outside of Terraform.
