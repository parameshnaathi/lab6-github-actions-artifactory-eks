# Lab 6 — GitHub Actions + JFrog Artifactory + Amazon EKS CI/CD

## Objective

This lab builds an end-to-end CI/CD system where a Python application is:

1. Stored in GitHub.
2. Validated by GitHub Actions.
3. Packaged as a Docker image.
4. Pushed to a private JFrog Artifactory Docker repository.
5. Deployed to Amazon EKS using GitHub OIDC authentication.
6. Pulled securely from JFrog by Kubernetes using an `imagePullSecret`.
7. Exposed internally through a Kubernetes `ClusterIP` Service.
8. Validated using rollout checks, Kubernetes endpoints, health probes, and an in-cluster smoke test.
9. Unit-tested with `pytest` and measured with `pytest-cov`.
10. Analyzed by SonarQube Cloud with a CI-based Quality Gate.
11. Scanned by Trivy after the Docker build and before the JFrog push.
12. Validated after deployment with an in-cluster end-to-end test.

The lab is written so that another engineer can recreate the complete environment from scratch.

---

# 1. What This Lab Builds

```text
Developer Laptop
      |
      | git push
      v
GitHub Repository
      |
      v
GitHub Actions
Ubuntu Hosted Runner
      |
      +--> Checkout code
      |
      +--> Validate Python
      |
      +--> Run unit tests and create coverage.xml
      |
      +--> SonarQube Cloud analysis + Quality Gate
      |
      +--> Docker build
      |
      +--> Trivy image vulnerability scan
      |
      +--> Login to JFrog
      |
      +--> Push versioned Docker image
      |
      +--> GitHub OIDC
      v
AWS IAM
arrise-lab6-github-actions-role
      |
      v
Amazon EKS
arrise-lab6-eks
      |
      v
Managed Node Group
arrise-lab6-ng
      |
   +--+--+
   |     |
   v     v
Node-1  Node-2
   |
   v
Kubernetes Deployment
      |
      v
ReplicaSet
      |
   +--+--+
   |     |
   v     v
 Pod-1  Pod-2
   |     |
   +--+--+
      ^
      |
Kubernetes Service
arrise-cicd
      |
      v
Python Application
      |
      v
Post-deployment E2E validation
```

---

# 2. Technology Stack

| Component | Purpose |
|---|---|
| GitHub | Source-code repository |
| GitHub Actions | CI/CD orchestration |
| Docker | Application packaging |
| JFrog Artifactory | Private Docker image repository |
| GitHub OIDC | Short-lived AWS authentication |
| AWS IAM | AWS authorization |
| Amazon EKS | Managed Kubernetes control plane |
| EKS Managed Node Group | EC2 worker-node management |
| Kubernetes Deployment | Application lifecycle and desired state |
| ReplicaSet | Maintains Pod replica count |
| Kubernetes Service | Stable application endpoint |
| EndpointSlice | Tracks Service backend Pod IPs |
| Readiness Probe | Determines whether a Pod receives traffic |
| Liveness Probe | Determines whether a container should restart |
| Kubernetes Secret | Stores private-registry pull credentials |
| pytest | Unit-test execution |
| pytest-cov | Generates Python coverage and `coverage.xml` |
| SonarQube Cloud | Static code-quality/security analysis and Quality Gate |
| Trivy | Container-image vulnerability scanning |
| In-cluster E2E test | Verifies the deployed Service, health endpoint, application response, and release version |

---

# 3. Lab Resource Naming

Use the following names consistently.

```text
AWS Region:
us-east-1

EKS Cluster:
arrise-lab6-eks

EKS Cluster IAM Role:
arrise-lab6-eks-cluster-role

EKS Node IAM Role:
arrise-lab6-node-role

EKS Managed Node Group:
arrise-lab6-ng

GitHub Actions IAM Role:
arrise-lab6-github-actions-role

Kubernetes Namespace:
arrise-dev

Application:
arrise-cicd

Kubernetes Service:
arrise-cicd

Kubernetes Registry Secret:
jfrog-registry-secret
```

For JFrog, this lab uses the repository-path Docker access pattern:

```text
<JFROG_HOST>/<DOCKER_REPOSITORY>/<IMAGE>:<TAG>
```

Example:

```text
trial-example.jfrog.io/docker-local-docker/arrise-cicd:13
```

Do not include `https://` in the Docker registry variable.

---

# 4. Repository Structure

```text
lab6-github-actions-artifactory-eks/
│
├── .github/
│   └── workflows/
│       └── deploy.yaml
│
├── app/
│   └── app.py
│
├── k8s/
│   ├── deployment.yaml
│   ├── namespace.yaml
│   └── service.yaml
│
├── Dockerfile
└── README.md
```

Each file has a separate responsibility:

```text
app/app.py
    =
Application source code

Dockerfile
    =
Packages the Python application into a container image

k8s/namespace.yaml
    =
Creates the arrise-dev namespace

k8s/deployment.yaml
    =
Runs and manages application Pods

k8s/service.yaml
    =
Provides a stable Kubernetes endpoint

.github/workflows/deploy.yaml
    =
Builds, publishes, deploys, and validates the application
```

---


# 4A. Repository Structure After Adding Quality and Security Gates

Keep the original repository layout above. Add these files for the extended pipeline:

```text
lab6-github-actions-artifactory-eks/
│
├── app/
│   ├── __init__.py
│   └── app.py
│
├── tests/
│   └── test_app.py
│
├── requirements-dev.txt
├── sonar-project.properties
│
└── .github/
    └── workflows/
        └── deploy.yaml
```

Responsibilities:

```text
app/__init__.py
    =
Makes app importable as a Python package for testing


tests/test_app.py
    =
Unit tests for application response behavior


requirements-dev.txt
    =
Development/test dependencies such as pytest and pytest-cov


sonar-project.properties
    =
SonarQube Cloud project identity, source/test scope, Python version, and coverage path
```

The repository files are the source of truth. The README shows only the important snippets needed to explain each stage rather than repeating every file in full.

---

# 4B. Repository Code Reference Convention

This README intentionally avoids duplicating complete source files and CI/CD manifests. The repository is the source of truth for code.

Whenever a section says **Refer to**, open that exact file in the repository:

| What you need | Repository source of truth |
|---|---|
| Python application | `app/app.py` |
| Python package marker | `app/__init__.py` |
| Unit tests | `tests/test_app.py` |
| Test dependencies | `requirements-dev.txt` |
| Container definition | `Dockerfile` |
| Kubernetes namespace | `k8s/namespace.yaml` |
| Kubernetes Deployment | `k8s/deployment.yaml` |
| Kubernetes Service | `k8s/service.yaml` |
| SonarQube project configuration | `sonar-project.properties` |
| CI/CD stages and exact commands | `.github/workflows/deploy.yaml` |

The documentation may still show:

- Small code fragments when they explain a specific behavior or failure.
- CLI commands required to create, validate, troubleshoot, or clean up infrastructure.
- IAM policies or AWS configuration that are not stored as repository source files.
- Expected outputs and architecture diagrams.

This keeps the README readable and prevents the documentation from drifting away from the actual implementation.

---

# 5. Prerequisites

Before starting, you need:

- An AWS account.
- AWS CLI configured locally.
- `kubectl` installed locally.
- Git installed.
- A GitHub repository.
- A JFrog Cloud/Artifactory account.
- Permission to create IAM roles, an EKS cluster, managed nodes, and EKS access entries.
- Python 3.13 available locally for unit-test validation.
- A SonarQube Cloud account connected to GitHub for CI-based analysis.
- GitHub repository Settings access so `SONAR_TOKEN` can be stored as an Actions secret.
- No separate Trivy account or Trivy server is required for this lab; the GitHub Action installs/runs the scanner on the hosted runner.

Verify AWS:

```powershell
aws sts get-caller-identity
```

Set the lab Region:

```powershell
aws configure set region us-east-1
```

Verify:

```powershell
aws configure get region
```

Expected:

```text
us-east-1
```

Save your AWS account ID:

```powershell
aws sts get-caller-identity `
  --query Account `
  --output text
```

You will use it later as:

```text
<AWS_ACCOUNT_ID>
```

---

# 6. AWS Networking for the Lab

For a learning environment, the AWS default VPC can be used.

Find it:

```powershell
aws ec2 describe-vpcs `
  --filters "Name=is-default,Values=true" `
  --query "Vpcs[].{VpcId:VpcId,CIDR:CidrBlock}" `
  --output table
```

Save the VPC ID.

List its subnets:

```powershell
aws ec2 describe-subnets `
  --filters "Name=vpc-id,Values=<VPC_ID>" `
  --query "Subnets[].{SubnetId:SubnetId,AZ:AvailabilityZone,CIDR:CidrBlock,PublicIP:MapPublicIpOnLaunch}" `
  --output table
```

Select two subnets in different Availability Zones.

Example:

```text
Subnet-A -> us-east-1a
Subnet-B -> us-east-1b
```

Lab architecture:

```text
Default VPC
     |
     +-------------------------+
     |                         |
     v                         v
Subnet-A                    Subnet-B
us-east-1a                  us-east-1b
     |                         |
     +------------+------------+
                  |
                  v
                EKS
```

For production environments, worker nodes are commonly placed in private subnets. Public/default subnets are used here to keep the lab focused on CI/CD.

---

# 7. Create the EKS Cluster IAM Role

Open:

```text
AWS Console
  -> IAM
  -> Roles
  -> Create role
```

Select:

```text
Trusted entity:
AWS service

Use case:
EKS
```

Role name:

```text
arrise-lab6-eks-cluster-role
```

Attach:

```text
AmazonEKSClusterPolicy
```

Relationship:

```text
arrise-lab6-eks-cluster-role
             |
             v
       EKS Control Plane
```

---

# 8. Create the EKS Cluster

Open:

```text
AWS Console
  -> Amazon EKS
  -> Clusters
  -> Create cluster
```

Use custom configuration.

Configure:

```text
Cluster name:
arrise-lab6-eks

Cluster IAM role:
arrise-lab6-eks-cluster-role

EKS Auto Mode:
OFF
```

Use a currently supported Kubernetes version shown by AWS.

Networking:

```text
VPC:
Default VPC

Subnets:
Two subnets in different AZs
```

Because this lab uses a GitHub-hosted runner, keep the Kubernetes API reachable through a public endpoint:

```text
Public endpoint:
Enabled
```

For cluster authentication, use an authentication mode that supports EKS access entries:

```text
API
```

or:

```text
API_AND_CONFIG_MAP
```

Keep cluster creator administrative access enabled for the lab.

Create the cluster.

Wait until:

```text
Status = ACTIVE
```

Verify:

```powershell
aws eks describe-cluster `
  --name arrise-lab6-eks `
  --query "cluster.status" `
  --output text
```

Expected:

```text
ACTIVE
```

---

# 9. Create the EKS Node IAM Role

Open:

```text
AWS Console
  -> IAM
  -> Roles
  -> Create role
```

Trusted entity:

```text
AWS service
```

Use case:

```text
EC2
```

Role name:

```text
arrise-lab6-node-role
```

Attach:

```text
AmazonEKSWorkerNodePolicy
AmazonEC2ContainerRegistryPullOnly
```

For this learning lab, also attach:

```text
AmazonEKS_CNI_Policy
```

Production environments should normally give the VPC CNI its own IAM permissions rather than expanding the node role.

Remember:

```text
Cluster IAM Role
      !=
Node IAM Role
```

---

# 10. Create the 2-Node Managed Node Group

After the EKS cluster is `ACTIVE`:

```text
EKS
  -> arrise-lab6-eks
  -> Compute
  -> Node groups
  -> Add node group
```

Configure:

```text
Node group:
arrise-lab6-ng

Node IAM role:
arrise-lab6-node-role

AMI:
Amazon Linux 2023 x86_64 Standard

Capacity:
On-Demand

Instance type:
t3.medium
```

Scaling:

```text
Minimum:
2

Desired:
2

Maximum:
3
```

Use the same two subnets.

Wait until:

```text
Node group status = ACTIVE
```

Architecture:

```text
arrise-lab6-eks
       |
       v
arrise-lab6-ng
       |
       v
EC2 Auto Scaling Group
       |
    +--+--+
    |     |
    v     v
 Node-1  Node-2
```

---

# 11. Configure Local kubectl Access

Run:

```powershell
aws eks update-kubeconfig `
  --region us-east-1 `
  --name arrise-lab6-eks
```

Verify context:

```powershell
kubectl config current-context
```

Verify nodes:

```powershell
kubectl get nodes
```

Expected:

```text
2 Ready nodes
```

Detailed view:

```powershell
kubectl get nodes -o wide
```

Verify Kubernetes system Pods:

```powershell
kubectl get pods -n kube-system
```

In a standard managed-node-group setup you should normally see components such as:

```text
aws-node
coredns
kube-proxy
```

---

# 12. Create the Application

The application source is maintained in the repository. Use the repository file as the source of truth rather than copying the implementation from this README.

**Refer to:** `app/app.py`

When reviewing that file, confirm these behaviors:

- The application listens on `0.0.0.0:8080`.
- `GET /health` returns HTTP `200` with `healthy`.
- `GET /` returns JSON containing the application name, Pod hostname, and deployed version.
- Unknown paths return HTTP `404`.

Example runtime behavior:

```text
GET /
    -> Application details

GET /health
    -> Health response
```

Example `/` response:

```json
{
  "application": "arrise-cicd",
  "hostname": "arrise-cicd-xxxxxxxxxx-xxxxx",
  "version": "13"
}
```

Example `/health` response:

```text
healthy
```

The README explains the behavior; `app/app.py` contains the implementation.

---

# 12A. Make the Application Testable Without Starting the Server During Import

For unit testing, use the current repository implementation rather than duplicating the Python source in this README.

**Refer to:**

- `app/app.py` — application and testable response logic.
- `app/__init__.py` — makes `app` importable as a Python package.
- `tests/test_app.py` — unit tests that import the application logic.

When reviewing `app/app.py`, look specifically for:

- A response-building function that can be called directly by tests.
- A server-start function that is separated from response logic.
- The `__main__` guard so importing the module during pytest does not start the HTTP server.

Why this design matters:

```text
pytest imports app.app
        |
        +--> response logic can be tested directly
        |
        +--> HTTP server does NOT start during import
```

The Docker behavior is unchanged: when the container executes the application, the HTTP server starts on port `8080`.

---

# 13. Understand How the Code Gets the Version

The running application gets its release version from the `APP_VERSION` container environment variable.

**Refer to:**

- `app/app.py` — reads `APP_VERSION`.
- `k8s/deployment.yaml` — defines the application environment variable using the version placeholder.
- `.github/workflows/deploy.yaml` — replaces the placeholder with the current GitHub Actions run number.

The complete flow is:

```text
GitHub Actions Run Number
        |
        v
IMAGE_TAG=13
        |
        v
Deployment APP_VERSION=13
        |
        v
Container environment
        |
        v
Python application reads APP_VERSION
        |
        v
"version": "13"
```

This allows the running application to identify the exact deployed release.

---

# 14. Create the Dockerfile

The Dockerfile is maintained in the repository and should be used directly rather than copied from this README.

**Refer to:** `Dockerfile`

When reviewing it, confirm that it:

1. Uses the required Python runtime image.
2. Sets the application working directory.
3. Copies the application source into the image.
4. Exposes application port `8080`.
5. Starts the Python application when the container runs.

Conceptually:

```text
Python base image
      |
      v
Application working directory
      |
      v
Copy application source
      |
      v
Expose 8080
      |
      v
Start Python application
```

The repository Dockerfile is the source of truth for the exact image definition.

---

# 15. Create the Kubernetes Namespace Manifest

The namespace manifest is maintained in the repository.

**Refer to:** `k8s/namespace.yaml`

Verify that it creates the namespace:

```text
arrise-dev
```

The namespace logically separates the Lab 6 application resources from other Kubernetes workloads.

---

# 16. Create the Kubernetes Deployment

The Deployment manifest is maintained in the repository.

**Refer to:** `k8s/deployment.yaml`

Do not duplicate the full manifest in the README. When reviewing the file, focus on these production-relevant fields:

- Deployment name and `arrise-dev` namespace.
- `replicas: 2`.
- RollingUpdate strategy with zero planned unavailability.
- Pod label and Deployment selector alignment.
- `jfrog-registry-secret` under `imagePullSecrets`.
- Container image placeholder used by GitHub Actions.
- `APP_VERSION` placeholder used by GitHub Actions.
- CPU and memory requests/limits.
- Readiness and liveness probes against `/health` on port `8080`.

The placeholders are intentionally stored in Git and rendered by the pipeline:

```text
IMAGE_PLACEHOLDER
    -> exact JFrog image URI for this run

VERSION_PLACEHOLDER
    -> current GitHub Actions run number
```

**Also refer to:** `.github/workflows/deploy.yaml`, especially the deployment-rendering and Kubernetes deployment steps, to see how these placeholders are replaced before `kubectl apply`.

---

# 17. Deployment Responsibilities

The Deployment controls:

```text
Container image
Replica count
Rolling-update behavior
CPU requests
Memory requests
CPU limits
Memory limits
Readiness probe
Liveness probe
Pod labels
Registry imagePullSecret
Application version variable
```

Relationship:

```text
Deployment
    |
    v
ReplicaSet
    |
    +-----------+
    |           |
    v           v
  Pod-1       Pod-2
```

---

# 18. Readiness vs Liveness

Remember:

```text
READINESS
    =
Should this Pod receive Service traffic?


LIVENESS
    =
Should kubelet restart this container?
```

Both probes call:

```text
/health
```

The Python application returns:

```text
HTTP 200
healthy
```

A readiness failure can keep a Pod out of Service endpoints.

Repeated liveness failures cause the container to restart.

---

# 19. Create the Kubernetes Service

The Service manifest is maintained in the repository.

**Refer to:** `k8s/service.yaml`

When reviewing it, confirm:

- Service name: `arrise-cicd`.
- Namespace: `arrise-dev`.
- Service type: `ClusterIP`.
- Selector matches the application Pod label.
- Service port `80` forwards to container port `8080`.

Relationship:

```text
Service
arrise-cicd
    |
selector: app=arrise-cicd
    |
    +-------------+
    |             |
    v             v
 Pod-1          Pod-2
 :8080          :8080
```

The Service manifest in the repository is the source of truth for the exact YAML.

---

# 20. Create a JFrog Docker Repository

Log in to JFrog.

Create a local Docker repository.

Example:

```text
Repository type:
Local

Package type:
Docker

Repository key:
docker-local-docker
```

After creation, JFrog may display an API URL similar to:

```text
https://<instance>.jfrog.io/artifactory/api/docker/docker-local-docker
```

Do not use that complete API URL as the Docker image registry.

For repository-path access, use:

```text
Registry host:
<instance>.jfrog.io

Repository:
docker-local-docker
```

The final image name becomes:

```text
<instance>.jfrog.io/docker-local-docker/arrise-cicd:<TAG>
```

Example:

```text
trial-example.jfrog.io/docker-local-docker/arrise-cicd:13
```

---

# 21. Create JFrog Credentials

You need:

```text
JFROG_USER
JFROG_ACCESS_TOKEN
```

Use your JFrog username.

Generate a JFrog access token from the JFrog administration/user interface.

The token must have permission to:

```text
Push/write images
Pull/read images
```

for:

```text
docker-local-docker
```

Never commit the access token into:

```text
Git
Dockerfile
Kubernetes YAML
deploy.yaml
README
```

---

# 22. Configure GitHub Variables and Secrets

Open:

```text
GitHub Repository
  -> Settings
  -> Secrets and variables
  -> Actions
```

Create repository variables:

```text
AWS_REGION
=
us-east-1
```

```text
EKS_CLUSTER
=
arrise-lab6-eks
```

```text
AWS_ROLE_ARN
=
arn:aws:iam::<AWS_ACCOUNT_ID>:role/arrise-lab6-github-actions-role
```

```text
JFROG_REGISTRY
=
<instance>.jfrog.io
```

```text
JFROG_DOCKER_REPO
=
docker-local-docker
```

Create repository secrets:

```text
JFROG_USER
```

and:

```text
JFROG_ACCESS_TOKEN
```

Do not create long-lived AWS credentials in GitHub.

Do not use:

```text
AWS_ACCESS_KEY_ID
AWS_SECRET_ACCESS_KEY
```

as permanent repository secrets.

AWS authentication will use GitHub OIDC.

---

# 23. Create the GitHub OIDC Identity Provider in AWS

In AWS:

```text
IAM
  -> Identity providers
  -> Add provider
```

Configure:

```text
Provider type:
OpenID Connect

Provider URL:
https://token.actions.githubusercontent.com

Audience:
sts.amazonaws.com
```

Verify later:

```powershell
aws iam list-open-id-connect-providers
```

You should have:

```text
arn:aws:iam::<AWS_ACCOUNT_ID>:oidc-provider/token.actions.githubusercontent.com
```

---

# 24. Get the Exact GitHub OIDC Subject (`sub`)

The AWS trust policy must match the exact GitHub OIDC subject.

For newer GitHub repositories, the subject can use immutable owner and repository IDs.

Example format:

```text
repo:OWNER@OWNER_ID/REPOSITORY@REPOSITORY_ID:ref:refs/heads/main
```

Do not guess it.

The workflow must contain:

```yaml
permissions:
  contents: read
  id-token: write
```

Temporarily add this diagnostic step:

```yaml
- name: Show GitHub OIDC claims
  shell: bash

  run: |

    TOKEN_JSON=$(curl -sSf \
      -H "Authorization: Bearer $ACTIONS_ID_TOKEN_REQUEST_TOKEN" \
      "${ACTIONS_ID_TOKEN_REQUEST_URL}&audience=sts.amazonaws.com")

    ID_TOKEN=$(echo "$TOKEN_JSON" | jq -r '.value')

    python - "$ID_TOKEN" <<'PY'
    import base64
    import json
    import sys

    token = sys.argv[1]

    payload = token.split(".")[1]

    payload += "=" * (-len(payload) % 4)

    claims = json.loads(
        base64.urlsafe_b64decode(payload)
    )

    for key in [
        "sub",
        "aud",
        "repository",
        "repository_id",
        "repository_owner",
        "repository_owner_id",
        "ref"
    ]:
        print(f"{key}: {claims.get(key)}")

    PY
```

Run the workflow from:

```text
main
```

Copy the complete:

```text
sub:
```

value.

Example:

```text
repo:myuser@123456789/lab6-github-actions-artifactory-eks@987654321:ref:refs/heads/main
```

Remove the diagnostic step after the trust relationship is working.

---

# 25. Create the GitHub Actions IAM Role

Recommended console flow:

```text
IAM
  -> Roles
  -> Create role
  -> Web identity
```

Select:

```text
Identity provider:
token.actions.githubusercontent.com

Audience:
sts.amazonaws.com
```

Role name:

```text
arrise-lab6-github-actions-role
```

After creation, open:

```text
IAM
  -> Roles
  -> arrise-lab6-github-actions-role
  -> Trust relationships
  -> Edit trust policy
```

Use:

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Principal": {
        "Federated": "arn:aws:iam::<AWS_ACCOUNT_ID>:oidc-provider/token.actions.githubusercontent.com"
      },
      "Action": "sts:AssumeRoleWithWebIdentity",
      "Condition": {
        "StringEquals": {
          "token.actions.githubusercontent.com:aud": "sts.amazonaws.com",
          "token.actions.githubusercontent.com:sub": "<EXACT_GITHUB_OIDC_SUB>"
        }
      }
    }
  ]
}
```

Replace:

```text
<AWS_ACCOUNT_ID>
```

and:

```text
<EXACT_GITHUB_OIDC_SUB>
```

with real values.

The trust policy answers:

```text
Who is allowed to become this IAM role?
```

---

# 26. Give the GitHub IAM Role AWS Permission

Add an inline IAM permission policy to:

```text
arrise-lab6-github-actions-role
```

Use:

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "eks:DescribeCluster"
      ],
      "Resource": "arn:aws:eks:us-east-1:<AWS_ACCOUNT_ID>:cluster/arrise-lab6-eks"
    }
  ]
}
```

Example policy name:

```text
arrise-lab6-eks-describe
```

Difference:

```text
Trust Policy
    =
Who may become the role?


Permission Policy
    =
What the role may do after assumption?
```

---

# 27. Give the GitHub Role Kubernetes/EKS Access

Verify the authentication mode:

```powershell
aws eks describe-cluster `
  --name arrise-lab6-eks `
  --query "cluster.accessConfig.authenticationMode" `
  --output text
```

Use:

```text
API
```

or:

```text
API_AND_CONFIG_MAP
```

Create an EKS access entry:

```powershell
aws eks create-access-entry `
  --cluster-name arrise-lab6-eks `
  --principal-arn arn:aws:iam::<AWS_ACCOUNT_ID>:role/arrise-lab6-github-actions-role `
  --type STANDARD
```

For the lab, associate cluster-admin access:

```powershell
aws eks associate-access-policy `
  --cluster-name arrise-lab6-eks `
  --principal-arn arn:aws:iam::<AWS_ACCOUNT_ID>:role/arrise-lab6-github-actions-role `
  --policy-arn arn:aws:eks::aws:cluster-access-policy/AmazonEKSClusterAdminPolicy `
  --access-scope type=cluster
```

Verify:

```powershell
aws eks list-access-entries `
  --cluster-name arrise-lab6-eks
```

Verify policy:

```powershell
aws eks list-associated-access-policies `
  --cluster-name arrise-lab6-eks `
  --principal-arn arn:aws:iam::<AWS_ACCOUNT_ID>:role/arrise-lab6-github-actions-role
```

Production environments should use narrower permissions.

---

# 28. Understand the Three Authentication Relationships

```text
1. GitHub Actions -> JFrog

JFROG_USER
JFROG_ACCESS_TOKEN
      |
      v
docker login
      |
      v
docker push


2. GitHub Actions -> AWS

GitHub OIDC
      |
      v
AWS IAM Trust Policy
      |
      v
Temporary AWS credentials


3. Kubernetes -> JFrog

jfrog-registry-secret
      |
      v
imagePullSecrets
      |
      v
Authenticated image pull
```

A successful push from GitHub does not mean Kubernetes automatically has permission to pull the image.

---


# 28A. Add Unit Testing and Coverage

The unit-test implementation is maintained in the repository.

**Refer to:**

- `requirements-dev.txt` — test dependencies.
- `tests/test_app.py` — unit-test cases.
- `app/app.py` — testable application logic.
- `.github/workflows/deploy.yaml` — test installation, execution, and coverage-generation steps.

The unit tests should cover at least:

```text
GET /health
    -> 200 + healthy

GET /
    -> 200 + application/version JSON

Unknown path
    -> 404
```

Run locally from the repository root, not from inside the `tests` directory:

```powershell
python -m pip install -r requirements-dev.txt
python -m pytest -v
```

Generate the coverage report required by SonarQube:

```powershell
python -m pytest `
  -v `
  --cov=app `
  --cov-report=term-missing `
  --cov-report=xml
```

Expected artifact:

```text
coverage.xml
```

Relationship:

```text
pytest
   |
   v
pytest-cov
   |
   v
coverage.xml
   |
   v
SonarQube imports coverage data
```

SonarQube does not execute these tests. GitHub Actions must generate `coverage.xml` before starting the SonarQube scan.

---

# 28B. Configure SonarQube Cloud Properly

This lab uses **CI-based SonarQube Cloud analysis from GitHub Actions** so source-code quality becomes a required pipeline gate.

## Step 1 — Sign in and import the GitHub repository

1. Sign in to SonarQube Cloud using GitHub.
2. If SonarQube Cloud reports that the GitHub email is not verified, verify the primary email in GitHub and sign in again.
3. Create/import the GitHub organization in SonarQube Cloud.
4. Import the repository `lab6-github-actions-artifactory-eks`.
5. Open the imported project.

## Step 2 — Disable Automatic Analysis

This lab intentionally uses:

```text
GitHub Actions
      |
      v
SonarScanner
      |
      v
SonarQube Cloud
```

Open the project and go to **Administration / Project Settings → Analysis Method** and turn **Automatic Analysis OFF**.

Do not run Automatic Analysis and CI-based scanner analysis for the same project simultaneously. If both are enabled, the CI scan fails with an analysis-method conflict.

## Step 3 — Copy the exact Project Key and Organization Key

Open **Project Information** in SonarQube Cloud and copy the exact **Project Key**. Copy the exact **Organization Key** from the organization/project information shown by SonarQube Cloud.

Do not guess either value from the display name.

These values belong in the repository file `sonar-project.properties`.

## Step 4 — Generate the SonarQube token

In SonarQube Cloud go to **My Account → Security → Generate Token**.

For this lab, a personal token is sufficient. For a team/production implementation, prefer the narrowest scoped token supported by your plan and organization policy.

Copy the token when generated. Never store the token in Git.

## Step 5 — Store the token in GitHub

In the repository go to **Settings → Secrets and variables → Actions → Secrets → New repository secret**.

Create the secret named:

```text
SONAR_TOKEN
```

Do not place its value in `README.md`, `sonar-project.properties`, or `deploy.yaml`.

## Step 6 — Configure the Sonar project file

**Refer to:** `sonar-project.properties`

Do not duplicate the full properties file in the README. Verify that the repository file defines:

- `sonar.projectKey` using the exact key copied from SonarQube Cloud.
- `sonar.organization` using the exact organization key.
- Project name.
- `app` as the source directory.
- `tests` as the test directory.
- Python version used by the project.
- `coverage.xml` as the Python coverage-report path.

This file contains project configuration only; the Sonar token remains a GitHub Secret.

## Step 7 — Configure the GitHub Actions SonarQube stage

**Refer to:** `.github/workflows/deploy.yaml`

Review these parts of the workflow:

1. **Checkout repository** — full Git history is enabled for Sonar analysis.
2. **Run unit tests with coverage** — creates `coverage.xml` first.
3. **SonarQube Scan and Quality Gate** — runs immediately after tests and before the Docker build.
4. The Sonar step reads `SONAR_TOKEN` from GitHub Secrets.
5. The Quality Gate is configured to wait for the SonarQube result and stop the workflow when the gate fails.

Pipeline behavior:

```text
Unit Tests
    |
    v
coverage.xml
    |
    v
SonarQube Scan
    |
    v
Quality Gate
    |
    +--> PASS -> Docker Build
    |
    +--> FAIL -> Stop workflow
```

## Step 8 — Validate the integration

After pushing the configuration:

1. Open the GitHub Actions run and confirm the SonarQube step completes successfully.
2. Open the SonarQube Cloud project.
3. Confirm the Quality Gate is computed.
4. Confirm coverage data appears.
5. Review reliability, maintainability, security, hotspots, and duplication findings.

If the scan reports missing mandatory properties, verify `sonar.projectKey` and `sonar.organization` in `sonar-project.properties` and make sure the file was committed and pushed.

If the scan reports that Automatic Analysis is enabled, disable Automatic Analysis and rerun the workflow.

Official references used for this lab:

- SonarQube Cloud GitHub setup: https://docs.sonarsource.com/sonarqube-cloud/getting-started/github
- CI-based analysis: https://docs.sonarsource.com/sonarqube-cloud/analyzing-source-code/ci-based-analysis/overview-of-integrated-cis
- Token management: https://docs.sonarsource.com/sonarqube-cloud/managing-your-account/managing-tokens
- Official scan action: https://github.com/SonarSource/sonarqube-scan-action

---

# 28C. Add Trivy Container Image Scanning

Trivy is the container-image security gate in this lab. No separate Trivy account, token, or server is required for this GitHub-hosted-runner implementation.

**Refer to:** `.github/workflows/deploy.yaml`

Locate the workflow step named **Trivy vulnerability scan**. It must run after **Build Docker image** and before **Login to JFrog Artifactory / Push Docker image**.

Placement:

```text
Docker Build
    |
    v
Trivy Image Scan
    |
    +--> PASS -> JFrog Push
    |
    +--> FAIL -> Stop workflow
```

When reviewing the Trivy step in the repository, confirm that it:

- Scans the exact image URI produced by the current workflow run.
- Reports HIGH and CRITICAL vulnerabilities.
- Scans both operating-system packages and application libraries.
- Ignores findings that currently have no vendor fix for this lab.
- Uses a failing exit code in enforcement mode so a rejected image is not pushed to JFrog.

For the first learning run, the exit code may temporarily be non-blocking so findings can be inspected. After validation, restore enforcement mode in `.github/workflows/deploy.yaml`.

Production hardening note: third-party security actions should ideally be pinned according to the organization's software-supply-chain policy.

Official Trivy action reference:

https://github.com/aquasecurity/trivy-action

---

# 28D. Add Post-Deployment End-to-End Testing

The rollout check proves Kubernetes reached the desired Deployment state. It does not prove that the deployed application returns the expected runtime response.

The E2E stage therefore runs after the EKS rollout and tests the application through the Kubernetes Service.

**Refer to:** `.github/workflows/deploy.yaml`, step **End-to-End application test**.

Validation path:

```text
GitHub Actions
      |
      v
Temporary curl Pod
      |
      v
arrise-cicd Service
      |
      v
EndpointSlice
      |
      v
Ready application Pod
      |
      v
Python application
```

The E2E test validates:

```text
1. Service is reachable from inside the cluster.
2. GET /health returns healthy.
3. GET / returns application=arrise-cicd.
4. GET / returns version=<current GitHub run number>.
```

When reviewing the repository workflow, note that the temporary test Pod receives the application name and expected release version so the test validates the exact deployment created by the current run.

## Intentional E2E failure exercise

After the E2E stage succeeds, deliberately prove that the gate can detect incorrect application behavior.

In `.github/workflows/deploy.yaml`, locate the application-name assertion inside **End-to-End application test** and temporarily change the expected value from `arrise-cicd` to `wrong-app`.

Expected result:

```text
Deployment       PASS
Rollout          PASS
Pods             Running
Service          Available
E2E Test         FAIL
Workflow         FAIL
```

This demonstrates:

```text
Successful deployment
        !=
Correct application behavior
```

Restore the expected application name to `arrise-cicd` immediately after proving the gate.

---

# 29. Create the GitHub Actions Workflow

The complete workflow is maintained in the repository and should not be duplicated in the README.

**Refer to:** `.github/workflows/deploy.yaml`

Treat that file as the source of truth for action versions, exact shell commands, environment variables, and step syntax.

All major stages are steps in the same `build-and-deploy` job, so they run sequentially. By default, if a required step fails, later steps are skipped. Cleanup steps may use `if: always()` where appropriate.

Review the workflow in this order:

```text
Checkout repository
    -> Setup Python
    -> Validate Python application
    -> Install test dependencies
    -> Unit tests + coverage.xml
    -> SonarQube Scan + Quality Gate
    -> Set release/image variables
    -> Docker Build
    -> Trivy vulnerability scan
    -> JFrog login
    -> JFrog push
    -> AWS OIDC authentication
    -> EKS kubeconfig / access verification
    -> Namespace + JFrog imagePullSecret
    -> Render Kubernetes Deployment
    -> Deploy Service + Deployment
    -> Verify rollout/resources
    -> Smoke test
    -> End-to-End application test
    -> JFrog logout/cleanup
```

Use the README to understand **why** each stage exists. Use `.github/workflows/deploy.yaml` whenever exact workflow code is required.

---

# 30. Pipeline Flow

```text
git push
   |
   v
Checkout
   |
   v
Validate Python
   |
   v
Unit Tests + coverage.xml
   |
   v
SonarQube Quality Gate
   |
   v
Set release number
   |
   v
Docker build
   |
   v
Trivy image scan
   |
   v
JFrog login
   |
   v
Docker push
   |
   v
GitHub OIDC
   |
   v
AWS temporary credentials
   |
   v
EKS kubeconfig
   |
   v
kubectl authentication
   |
   v
Namespace
   |
   v
JFrog imagePullSecret
   |
   v
Render Deployment
   |
   v
kubectl apply
   |
   v
Rolling Deployment
   |
   v
Readiness
   |
   v
EndpointSlice
   |
   v
Smoke Test
   |
   v
End-to-End Test
   |
   v
Successful release
```

---

# 31. CI vs CD

## CI

```text
Checkout
    |
Validate Python
    |
Unit Tests + Coverage
    |
SonarQube Quality Gate
    |
Docker Build
    |
Trivy Image Scan
    |
Push image to JFrog
```

CI answers:

```text
Can we produce a valid deployable artifact?
```

## CD

```text
AWS OIDC
    |
EKS authentication
    |
Deploy Kubernetes resources
    |
Wait for rollout
    |
Smoke test
    |
End-to-End test
```

CD answers:

```text
Can we safely run that artifact?
```

---

# 32. Versioned Images

The pipeline uses:

```text
github.run_number
```

Example:

```text
GitHub Run #13
       |
       v
arrise-cicd:13
```

This gives:

```text
Pipeline Run
    =
Container Image
    =
Deployment Version
```

---

# 33. How the Code Becomes a Container

```text
GitHub Runner
      |
      v
Dockerfile
      |
      +--> Python base image
      |
      +--> COPY app/app.py
      |
      +--> CMD python app.py
      |
      v
Docker Image
```

At this point the Python application source is physically packaged inside the Docker image.

---

# 34. Why JFrog Is Used

The GitHub runner is temporary.

JFrog stores the artifact permanently:

```text
GitHub Runner
      |
      | docker push
      v
JFrog
      |
      +-- arrise-cicd:12
      +-- arrise-cicd:13
      +-- arrise-cicd:14
```

Principle:

```text
Build once
Store once
Deploy exact version
```

---

# 35. How GitHub OIDC Works

```text
GitHub Workflow
      |
      | OIDC JWT
      v
AWS STS
      |
      | Trust policy validation
      v
arrise-lab6-github-actions-role
      |
      v
Temporary AWS credentials
```

No long-lived AWS credentials need to be stored in GitHub.

---

# 36. How EKS Authorization Works

```text
AWS IAM
    |
    | eks:DescribeCluster
    v
Can discover EKS


EKS Access Entry
    |
    v
Can authenticate/authorize to Kubernetes
```

Without an access entry, OIDC can succeed while `kubectl` still fails with:

```text
You must be logged in to the server
```

---

# 37. Why Kubernetes Needs `imagePullSecret`

Without it:

```text
EKS Node
    |
    v
JFrog
    |
anonymous pull
    |
401
    |
ImagePullBackOff
```

With it:

```text
Pod
 |
 | imagePullSecret
 v
JFrog registry credentials
 |
 v
Authenticated pull
 |
 v
Image downloaded
 |
 v
Container starts
```

---

# 38. Why the Registry Secret Is Created in the Pipeline

```text
GitHub Secrets
      |
      v
GitHub Actions
      |
      v
kubectl create secret docker-registry
      |
      v
jfrog-registry-secret
```

This avoids committing sensitive registry credentials to Git.

---

# 39. How Kubernetes Runs the Application

```text
kubectl
   |
   v
EKS API Server
   |
   v
Deployment Controller
   |
   v
ReplicaSet
   |
   v
Scheduler
   |
   v
Worker Node
   |
   v
kubelet
   |
   v
containerd
   |
   v
JFrog image pull
   |
   v
Container
   |
   v
python app.py
```

The actual source code begins executing at:

```text
python app.py
```

inside the container.

---

# 40. Service and Endpoint Flow

```text
Service
    |
selector:
app=arrise-cicd
    |
    v
EndpointSlice
    |
    +------------+
    |            |
    v            v
  Pod-1        Pod-2
```

Clients use:

```text
arrise-cicd
```

instead of temporary Pod IPs.

---

# 41. Runtime Request Flow

```text
Client
  |
  v
CoreDNS
  |
  v
Service
arrise-cicd
  |
  v
EndpointSlice
  |
  +-------------+
  |             |
  v             v
Pod-1         Pod-2
  |
  v
Container :8080
  |
  v
Python app.py
  |
  v
JSON response
```

---

# 42. Push the Code

```powershell
git status
```

```powershell
git add .
```

```powershell
git commit -m "Add Lab 6 GitHub Actions JFrog EKS pipeline"
```

```powershell
git push origin main
```

This triggers:

```text
.github/workflows/deploy.yaml
```

---

# 43. Validate GitHub Actions

Expected stages:

```text
Checkout                    PASS
Setup Python                PASS
Validate                    PASS
Unit Tests                  PASS
SonarQube Quality Gate       PASS
Set Image Variables         PASS
Docker Build                PASS
Trivy Scan                  PASS
JFrog Login                 PASS
JFrog Push                  PASS
AWS OIDC                    PASS
AWS Identity                PASS
EKS kubeconfig              PASS
kubectl get nodes           PASS
Namespace                   PASS
JFrog imagePullSecret       PASS
Render Deployment           PASS
Deploy                      PASS
Rollout                     PASS
Show Resources              PASS
Smoke Test                  PASS
End-to-End Test             PASS
```

---

# 44. Validate the Deployment

```powershell
kubectl get deployment -n arrise-dev
```

Expected:

```text
READY = 2/2
```

Pods:

```powershell
kubectl get pods -n arrise-dev -o wide
```

Expected:

```text
1/1 Running
1/1 Running
```

Check image:

```powershell
kubectl get deployment arrise-cicd `
  -n arrise-dev `
  -o jsonpath='{.spec.template.spec.containers[0].image}'
```

---

# 45. Validate the Service

```powershell
kubectl get svc -n arrise-dev
```

Expected:

```text
arrise-cicd   ClusterIP
```

Describe:

```powershell
kubectl describe svc arrise-cicd -n arrise-dev
```

Look for:

```text
Selector:
app=arrise-cicd
```

---

# 46. Validate EndpointSlices

```powershell
kubectl get endpointslice `
  -n arrise-dev `
  -l kubernetes.io/service-name=arrise-cicd `
  -o wide
```

Compare with:

```powershell
kubectl get pods -n arrise-dev -o wide
```

The Pod IPs should correspond to Service backend addresses.

Detailed:

```powershell
kubectl describe endpointslice `
  -n arrise-dev `
  -l kubernetes.io/service-name=arrise-cicd
```

---

# 47. Validate the Application Inside Kubernetes

Health:

```powershell
kubectl run curl-test `
  -n arrise-dev `
  --image=curlimages/curl:latest `
  --restart=Never `
  --rm -it `
  -- curl -i http://arrise-cicd/health
```

Expected:

```text
HTTP/1.0 200 OK

healthy
```

Application:

```powershell
kubectl run curl-test `
  -n arrise-dev `
  --image=curlimages/curl:latest `
  --restart=Never `
  --rm -it `
  -- curl -s http://arrise-cicd/
```

---

# 48. Test From Your Laptop

Start:

```powershell
kubectl port-forward `
  service/arrise-cicd `
  8080:80 `
  -n arrise-dev
```

In another terminal:

```powershell
curl.exe -i http://localhost:8080/health
```

Expected:

```text
HTTP/1.0 200 OK

healthy
```

Application:

```powershell
curl.exe http://localhost:8080/
```

Or browse:

```text
http://localhost:8080/
```

---

# 49. Validate Load Distribution

```powershell
1..10 | ForEach-Object {

    curl.exe -s http://localhost:8080/

    Write-Host ""

}
```

You may see different Pod hostnames.

---

# 50. Validate Logs

```powershell
kubectl get pods -n arrise-dev
```

```powershell
kubectl logs -f `
  <POD_NAME> `
  -n arrise-dev
```

Send requests while logs are being followed.

---

# 51. Rolling Update Behavior

```text
Before:

Pod :13
Pod :13


During:

Pod :13
Pod :13
Pod :14


Then:

Pod :13
Pod :14


Finally:

Pod :14
Pod :14
```

Verify:

```powershell
kubectl rollout status `
  deployment/arrise-cicd `
  -n arrise-dev
```

History:

```powershell
kubectl rollout history `
  deployment/arrise-cicd `
  -n arrise-dev
```

---

# 52. Rollback

```powershell
kubectl rollout undo `
  deployment/arrise-cicd `
  -n arrise-dev
```

Verify:

```powershell
kubectl rollout status `
  deployment/arrise-cicd `
  -n arrise-dev
```

---

# 53. Troubleshooting Flow

```text
GitHub Actions stage
        |
        v
Unit tests / coverage
        |
        v
SonarQube Quality Gate
        |
        v
Docker build
        |
        v
Trivy image scan
        |
        v
JFrog push
        |
        v
AWS OIDC
        |
        v
EKS authentication
        |
        v
kubectl apply
        |
        v
Pod scheduling
        |
        v
Image pull
        |
        v
Container startup
        |
        v
Readiness
        |
        v
Service selector
        |
        v
EndpointSlice
        |
        v
Application response
        |
        v
E2E assertions
```

Useful Kubernetes sequence:

```text
kubectl get pods
        |
        v
kubectl describe pod
        |
        v
kubectl get events
        |
        v
kubectl logs
        |
        v
kubectl get svc
        |
        v
kubectl get endpointslice
```

---

# 54. Common Failure — Invalid Docker Image Tag

Symptom:

```text
invalid reference format
```

Wrong:

```text
https://example.jfrog.io/docker-local-docker/arrise-cicd:2
```

Correct:

```text
example.jfrog.io/docker-local-docker/arrise-cicd:2
```

`JFROG_REGISTRY` must not contain `https://`.

---

# 55. Common Failure — JFrog Repository Not Found

Symptom:

```text
Repository 'arrise-docker-local' not found
```

Cause:

```text
JFROG_DOCKER_REPO
```

does not match the real JFrog repository key.

Use the exact repository key, for example:

```text
docker-local-docker
```

---

# 56. Common Failure — OIDC AssumeRole Denied

Symptom:

```text
Not authorized to perform
sts:AssumeRoleWithWebIdentity
```

Check:

1. `AWS_ROLE_ARN` uses the correct AWS account.
2. GitHub OIDC provider exists.
3. Trust policy uses the correct provider ARN.
4. `aud` equals `sts.amazonaws.com`.
5. `sub` exactly matches the GitHub token.
6. Workflow contains `id-token: write`.

Inspect:

```powershell
aws iam get-role `
  --role-name arrise-lab6-github-actions-role `
  --query "Role.AssumeRolePolicyDocument" `
  --output json
```

---

# 57. Common Failure — kubectl Requests Credentials

Symptom:

```text
the server has asked for the client to provide credentials

You must be logged in to the server
```

If OIDC succeeded, verify the EKS access entry:

```powershell
aws eks list-access-entries `
  --cluster-name arrise-lab6-eks
```

---

# 58. Common Failure — ImagePullBackOff / JFrog 401

Symptom:

```text
ImagePullBackOff
```

Events may show:

```text
failed to fetch anonymous token
401
```

Check:

```powershell
kubectl get secrets -n arrise-dev
```

Expected:

```text
jfrog-registry-secret
```

Check Deployment:

```powershell
kubectl get deployment arrise-cicd `
  -n arrise-dev `
  -o jsonpath='{.spec.template.spec.imagePullSecrets}'
```

Expected:

```text
[{"name":"jfrog-registry-secret"}]
```

---

# 59. Common Failure — Rollout Timeout

Symptom:

```text
timed out waiting for the condition
```

Treat this as a symptom.

Run:

```powershell
kubectl get pods -n arrise-dev
```

```powershell
kubectl describe pod <POD_NAME> -n arrise-dev
```

```powershell
kubectl logs <POD_NAME> -n arrise-dev
```

Possible root causes:

```text
ImagePullBackOff
Readiness failure
CrashLoopBackOff
FailedScheduling
Application startup failure
```

---


# 59A. Common Failure — SonarQube Mandatory Properties Missing

Symptom:

```text
You must define the following mandatory properties:
sonar.projectKey, sonar.organization
```

Check that the repository-root file exists:

```text
sonar-project.properties
```

and contains the exact values copied from SonarQube Cloud:

```properties
sonar.projectKey=<EXACT_PROJECT_KEY>
sonar.organization=<EXACT_ORGANIZATION_KEY>
```

Also confirm the file was committed and pushed to GitHub.

---

# 59B. Common Failure — Automatic Analysis Conflicts With CI Analysis

Symptom:

```text
You are running CI analysis while Automatic Analysis is enabled.
```

Fix in the SonarQube Cloud project:

```text
Administration
    -> Analysis Method
    -> Automatic Analysis OFF
```

Use either Automatic Analysis or CI-based SonarScanner analysis for the project, not both.

---

# 59C. Common Failure — Trivy Blocks the Pipeline

Symptom:

```text
Trivy reports HIGH or CRITICAL vulnerabilities
and the step exits non-zero.
```

Check the Trivy table for:

```text
Package
CVE
Severity
Installed version
Fixed version
```

Typical remediation:

```text
Update the base image
        or
Update the vulnerable dependency
        |
        v
Rebuild image
        |
        v
Run Trivy again
```

Do not bypass the gate permanently. Any exception should be explicit, reviewed, time-bounded, and documented according to the organization's security policy.

---

# 59D. Common Failure — E2E Test Fails After a Successful Rollout

A successful Deployment rollout does not guarantee the application response is correct.

Check in this order:

```powershell
kubectl get pods -n arrise-dev -o wide
```

```powershell
kubectl get svc arrise-cicd -n arrise-dev
```

```powershell
kubectl get endpointslice `
  -n arrise-dev `
  -l kubernetes.io/service-name=arrise-cicd `
  -o wide
```

Then test manually:

```powershell
kubectl run e2e-debug `
  -n arrise-dev `
  --image=curlimages/curl:latest `
  --restart=Never `
  --rm -it `
  -- curl -s http://arrise-cicd/
```

Compare the response with the E2E assertions for:

```text
application
health
version
```

---

# 60. Quick Command Reference

| Category | Command | Use |
|---|---|---|
| AWS Identity | `aws sts get-caller-identity` | Verify active AWS identity |
| EKS Status | `aws eks describe-cluster --name arrise-lab6-eks` | Inspect cluster |
| kubeconfig | `aws eks update-kubeconfig --region us-east-1 --name arrise-lab6-eks` | Configure kubectl |
| Nodes | `kubectl get nodes -o wide` | Verify worker nodes |
| Pods | `kubectl get pods -n arrise-dev -o wide` | Check Pods |
| Deployment | `kubectl get deployment -n arrise-dev` | Check Deployment |
| Service | `kubectl get svc -n arrise-dev` | Check Service |
| Endpoints | `kubectl get endpointslice -n arrise-dev` | Check Service backends |
| Describe | `kubectl describe pod <pod> -n arrise-dev` | Troubleshoot Pod |
| Logs | `kubectl logs <pod> -n arrise-dev` | Application logs |
| Events | `kubectl get events -n arrise-dev --sort-by=.lastTimestamp` | Recent events |
| Rollout | `kubectl rollout status deployment/arrise-cicd -n arrise-dev` | Verify rollout |
| History | `kubectl rollout history deployment/arrise-cicd -n arrise-dev` | Revisions |
| Rollback | `kubectl rollout undo deployment/arrise-cicd -n arrise-dev` | Roll back |
| Port Forward | `kubectl port-forward service/arrise-cicd 8080:80 -n arrise-dev` | Test locally |
| Secrets | `kubectl get secrets -n arrise-dev` | Verify registry Secret |
| Unit Tests | `python -m pytest -v` | Run local unit tests |
| Coverage | `python -m pytest --cov=app --cov-report=xml` | Generate `coverage.xml` for SonarQube |

---

# 61. Full End-to-End Communication

```text
Developer modifies app/app.py
        |
        v
git push origin main
        |
        v
GitHub Repository
        |
        v
GitHub Actions Runner
        |
        +--> Checkout code
        |
        +--> Validate app.py
        |
        +--> Run pytest and generate coverage.xml
        |
        +--> SonarQube Cloud Quality Gate
        |
        +--> Dockerfile reads app.py
        |
        +--> Build Docker image
        |
        +--> Trivy vulnerability scan
        |
        +--> Tag image with GitHub run number
        |
        v
JFrog Artifactory
        |
        | stores versioned image
        v
GitHub Actions
        |
        | GitHub OIDC
        v
AWS STS
        |
        v
arrise-lab6-github-actions-role
        |
        | eks:DescribeCluster
        v
Amazon EKS
        |
        | EKS Access Entry
        v
Kubernetes API
        |
        v
Deployment
        |
        v
ReplicaSet
        |
        v
Scheduler
        |
        v
Worker Node
        |
        v
kubelet/containerd
        |
        | jfrog-registry-secret
        v
JFrog
        |
        | authenticated image pull
        v
Docker Image
        |
        v
python app.py
        |
        v
Container :8080
        |
        | /health
        v
Readiness/Liveness
        |
        v
Pod Ready
        |
        v
Service selector
        |
        v
EndpointSlice
        |
        v
arrise-cicd Service
        |
        v
Client request
        |
        v
Python JSON response
```

---

# 62. Interview-Ready Explanation

> I built an end-to-end CI/CD pipeline using GitHub Actions, JFrog Artifactory, Docker, AWS IAM OIDC, and Amazon EKS. A code push to `main` triggers a GitHub-hosted runner, which validates the Python application, builds a Docker image, versions it with the GitHub run number, and pushes it to a private JFrog Docker repository.
>
> GitHub authenticates to AWS using OIDC and assumes a short-lived IAM role, so no permanent AWS access keys are stored in GitHub. The role has AWS permission to discover EKS and is authorized to Kubernetes using an EKS access entry.
>
> The workflow creates the application namespace and a Kubernetes Docker-registry Secret from GitHub Secrets, renders the Deployment with the exact JFrog image and version, and applies the Service and Deployment.
>
> Kubernetes creates a ReplicaSet and two Pods. Worker nodes use the `imagePullSecret` to authenticate to JFrog, pull the image, and start the Python HTTP application on port 8080. Readiness and liveness probes call `/health`. The ClusterIP Service selects healthy Pods using labels, and EndpointSlices maintain the active Pod IPs.
>
> Finally, GitHub Actions waits for the rollout to complete and performs an in-cluster smoke test against the Service. This ensures that a successful pipeline means the application is actually healthy at runtime, not only that `kubectl apply` succeeded.

---


# 62A. Interview Explanation for the Added Quality and Security Gates

A concise explanation:

```text
The pipeline is sequential inside one GitHub Actions job.

First, pytest validates application behavior and generates coverage.xml.
SonarQube Cloud then performs static analysis and waits for the Quality Gate.
If it passes, the Docker image is built.
Trivy scans that exact image for fixable HIGH/CRITICAL vulnerabilities before it can be pushed to JFrog.
After deployment to EKS, Kubernetes rollout and smoke checks validate infrastructure health, and the E2E test calls the application through the Kubernetes Service and verifies health, application identity, and the exact deployed version.

Any failed gate stops the later deployment stages by default.
```

Why the order matters:

```text
Unit Test
    -> Is the code behavior correct?

SonarQube
    -> Is source quality/security acceptable?

Trivy
    -> Is the built container artifact acceptable?

E2E
    -> Does the deployed release actually work through Kubernetes networking?
```

This creates defense in depth instead of relying on a single test or scanner.

---

# 63. Cleanup

## Kubernetes Application

```powershell
kubectl delete namespace arrise-dev
```

This removes the namespaced application resources.

## EKS Managed Node Group

Delete:

```text
arrise-lab6-ng
```

and wait for deletion to complete.

## EKS Cluster

Then delete:

```text
arrise-lab6-eks
```

## IAM Resources

After the AWS resources are no longer using them, remove:

```text
arrise-lab6-eks-cluster-role
arrise-lab6-node-role
arrise-lab6-github-actions-role
```

Delete the GitHub OIDC provider only if no other workloads use it.

## JFrog

Optionally remove old:

```text
arrise-cicd:<tags>
```

and the lab repository if it is no longer required.

---

# 64. Cost Warning

Amazon EKS and EC2 worker nodes are billable resources.

Do not leave the practice environment running unnecessarily.

Check for:

```text
EKS cluster
EC2 worker nodes
Managed node group
EBS volumes
Any accidental Load Balancers
Other lab-specific AWS resources
```

This lab uses a `ClusterIP` Service with `kubectl port-forward`, so an AWS Load Balancer is not required just to test the application.

---

# Final Mental Model

```text
CODE
 |
 v
GitHub
 |
 v
GitHub Actions
 |
 +--> Validate
 |
 +--> Docker Build
 |
 v
JFrog
 |
 | private image
 v
GitHub OIDC
 |
 v
AWS IAM
 |
 v
Amazon EKS
 |
 v
Deployment
 |
 v
ReplicaSet
 |
 v
Pods
 |
 | imagePullSecret -> JFrog
 |
 | readiness/liveness -> /health
 |
 v
Service
 |
 v
EndpointSlice
 |
 v
Python app.py
 |
 v
HTTP Response
```

Troubleshoot layer by layer:

```text
Source
 -> CI
 -> Artifact Registry
 -> Cloud Authentication
 -> Kubernetes Authentication
 -> Image Pull
 -> Container Start
 -> Readiness
 -> Service Endpoints
 -> Application Response
```

A failure at one layer should be isolated before changing another layer.
