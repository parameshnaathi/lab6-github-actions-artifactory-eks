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
      +--> Docker build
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

# 5. Prerequisites

Before starting, you need:

- An AWS account.
- AWS CLI configured locally.
- `kubectl` installed locally.
- Git installed.
- A GitHub repository.
- A JFrog Cloud/Artifactory account.
- Permission to create IAM roles, an EKS cluster, managed nodes, and EKS access entries.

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

Create:

```text
app/app.py
```

Contents:

```python
from http.server import BaseHTTPRequestHandler, HTTPServer
import socket
import os
import json


class Handler(BaseHTTPRequestHandler):

    def do_GET(self):

        if self.path == "/health":
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"healthy")
            return

        if self.path == "/":

            response = {
                "application": "arrise-cicd",
                "hostname": socket.gethostname(),
                "version": os.getenv("APP_VERSION", "unknown")
            }

            body = json.dumps(response).encode()

            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body)
            return

        self.send_response(404)
        self.end_headers()


HTTPServer(
    ("0.0.0.0", 8080),
    Handler
).serve_forever()
```

The application listens on:

```text
0.0.0.0:8080
```

Endpoints:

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

---

# 13. Understand How the Code Gets the Version

This code:

```python
os.getenv("APP_VERSION", "unknown")
```

reads an environment variable from the container.

The value is not hard-coded.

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
Python os.getenv()
        |
        v
"version": "13"
```

This allows the running application to identify the deployed release.

---

# 14. Create the Dockerfile

Create:

```text
Dockerfile
```

Contents:

```dockerfile
FROM python:3.13-alpine

WORKDIR /app

COPY app/app.py .

EXPOSE 8080

CMD ["python", "app.py"]
```

Meaning:

```text
Python base image
      |
      v
Create /app
      |
      v
Copy app.py
      |
      v
Expose 8080
      |
      v
python app.py
```

The Docker image therefore contains both:

```text
Python runtime
+
Application source code
```

---

# 15. Create the Kubernetes Namespace Manifest

Create:

```text
k8s/namespace.yaml
```

Contents:

```yaml
apiVersion: v1
kind: Namespace

metadata:
  name: arrise-dev
```

This gives the application its own logical Kubernetes namespace.

---

# 16. Create the Kubernetes Deployment

Create:

```text
k8s/deployment.yaml
```

Contents:

```yaml
apiVersion: apps/v1
kind: Deployment

metadata:
  name: arrise-cicd
  namespace: arrise-dev

spec:

  replicas: 2

  strategy:
    type: RollingUpdate

    rollingUpdate:
      maxUnavailable: 0
      maxSurge: 1

  selector:
    matchLabels:
      app: arrise-cicd

  template:

    metadata:
      labels:
        app: arrise-cicd

    spec:

      imagePullSecrets:
        - name: jfrog-registry-secret

      containers:

        - name: arrise-cicd

          image: IMAGE_PLACEHOLDER

          ports:
            - containerPort: 8080

          env:
            - name: APP_VERSION
              value: "VERSION_PLACEHOLDER"

          resources:

            requests:
              cpu: "50m"
              memory: "64Mi"

            limits:
              cpu: "200m"
              memory: "128Mi"

          readinessProbe:

            httpGet:
              path: /health
              port: 8080

            initialDelaySeconds: 5
            periodSeconds: 5

          livenessProbe:

            httpGet:
              path: /health
              port: 8080

            initialDelaySeconds: 10
            periodSeconds: 10
```

The placeholders are intentionally kept in Git:

```text
IMAGE_PLACEHOLDER
VERSION_PLACEHOLDER
```

GitHub Actions replaces them with the exact release values.

Example rendered values:

```text
IMAGE_PLACEHOLDER
    ->
trial-example.jfrog.io/docker-local-docker/arrise-cicd:13

VERSION_PLACEHOLDER
    ->
13
```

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

Create:

```text
k8s/service.yaml
```

Contents:

```yaml
apiVersion: v1
kind: Service

metadata:
  name: arrise-cicd
  namespace: arrise-dev

spec:

  type: ClusterIP

  selector:
    app: arrise-cicd

  ports:

    - name: http
      port: 80
      targetPort: 8080
```

Relationship:

```text
Service
arrise-cicd
    |
selector:
app=arrise-cicd
    |
    +-------------+
    |             |
    v             v
 Pod-1          Pod-2
 :8080          :8080
```

The Service listens on port:

```text
80
```

and sends traffic to the application container on:

```text
8080
```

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

# 29. Create the GitHub Actions Workflow

Create:

```text
.github/workflows/deploy.yaml
```

Contents:

```yaml
name: Build and Deploy to EKS

on:

  push:
    branches:
      - main

  workflow_dispatch:


permissions:
  contents: read
  id-token: write


concurrency:

  group: arrise-dev-deployment

  cancel-in-progress: false


env:

  APP_NAME: arrise-cicd

  K8S_NAMESPACE: arrise-dev


jobs:

  build-and-deploy:

    runs-on: ubuntu-latest

    steps:

      - name: Checkout repository
        uses: actions/checkout@v7


      - name: Setup Python
        uses: actions/setup-python@v7

        with:
          python-version: "3.13"


      - name: Validate Python application
        run: |
          python -m py_compile app/app.py


      - name: Set image variables
        run: |

          IMAGE_TAG="${{ github.run_number }}"

          IMAGE_URI="${{ vars.JFROG_REGISTRY }}/${{ vars.JFROG_DOCKER_REPO }}/${APP_NAME}:${IMAGE_TAG}"

          echo "IMAGE_TAG=${IMAGE_TAG}" >> "$GITHUB_ENV"

          echo "IMAGE_URI=${IMAGE_URI}" >> "$GITHUB_ENV"


      - name: Show release information
        run: |

          echo "GitHub Run Number = ${{ github.run_number }}"

          echo "Registry = ${{ vars.JFROG_REGISTRY }}"

          echo "Repository = ${{ vars.JFROG_DOCKER_REPO }}"

          echo "Image URI = ${IMAGE_URI}"


      - name: Build Docker image
        run: |

          docker build \
            -t "${IMAGE_URI}" \
            .


      - name: Login to JFrog Artifactory
        env:

          JFROG_USER: ${{ secrets.JFROG_USER }}

          JFROG_ACCESS_TOKEN: ${{ secrets.JFROG_ACCESS_TOKEN }}

        run: |

          echo "${JFROG_ACCESS_TOKEN}" |
          docker login \
            "${{ vars.JFROG_REGISTRY }}" \
            --username "${JFROG_USER}" \
            --password-stdin


      - name: Push Docker image
        run: |

          docker push "${IMAGE_URI}"


      - name: Configure AWS credentials using OIDC
        uses: aws-actions/configure-aws-credentials@v6.3.1

        with:

          role-to-assume: ${{ vars.AWS_ROLE_ARN }}

          aws-region: ${{ vars.AWS_REGION }}


      - name: Verify AWS identity
        run: |

          aws sts get-caller-identity


      - name: Configure EKS kubeconfig
        run: |

          aws eks update-kubeconfig \
            --region "${{ vars.AWS_REGION }}" \
            --name "${{ vars.EKS_CLUSTER }}"


      - name: Verify Kubernetes access
        run: |

          kubectl get nodes


      - name: Create namespace
        run: |

          kubectl apply \
            -f k8s/namespace.yaml


      - name: Create JFrog image pull secret
        env:

          JFROG_USER: ${{ secrets.JFROG_USER }}

          JFROG_ACCESS_TOKEN: ${{ secrets.JFROG_ACCESS_TOKEN }}

        run: |

          kubectl create secret docker-registry jfrog-registry-secret \
            --namespace "${K8S_NAMESPACE}" \
            --docker-server="${{ vars.JFROG_REGISTRY }}" \
            --docker-username="${JFROG_USER}" \
            --docker-password="${JFROG_ACCESS_TOKEN}" \
            --dry-run=client \
            -o yaml |
          kubectl apply -f -


      - name: Render Kubernetes deployment
        run: |

          mkdir -p rendered

          sed \
            -e "s|IMAGE_PLACEHOLDER|${IMAGE_URI}|g" \
            -e "s|VERSION_PLACEHOLDER|${IMAGE_TAG}|g" \
            k8s/deployment.yaml \
            > rendered/deployment.yaml


      - name: Deploy to Kubernetes
        run: |

          kubectl apply \
            -f k8s/service.yaml

          kubectl apply \
            -f rendered/deployment.yaml


      - name: Verify rollout
        run: |

          kubectl rollout status \
            deployment/${APP_NAME} \
            -n ${K8S_NAMESPACE} \
            --timeout=180s


      - name: Show deployed resources
        run: |

          kubectl get deployment \
            -n ${K8S_NAMESPACE}

          kubectl get pods \
            -n ${K8S_NAMESPACE} \
            -o wide

          kubectl get svc \
            -n ${K8S_NAMESPACE}

          kubectl get endpointslice \
            -n ${K8S_NAMESPACE}


      - name: Smoke test
        run: |

          kubectl run smoke-test-${{ github.run_number }} \
            -n ${K8S_NAMESPACE} \
            --image=curlimages/curl:latest \
            --restart=Never \
            --rm \
            -i \
            -- \
            curl -fsS \
            http://${APP_NAME}/health


      - name: Logout from JFrog
        if: always()

        run: |

          docker logout \
            "${{ vars.JFROG_REGISTRY }}" || true
```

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
Set release number
   |
   v
Docker build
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
Docker Build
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
Set Image Variables         PASS
Docker Build                PASS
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
Docker build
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
        +--> Dockerfile reads app.py
        |
        +--> Build Docker image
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
