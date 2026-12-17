# SPMS Kubernetes Kustomize Configuration

Declarative management of SPMS Kubernetes objects using Kustomize.

## Structure

```
kustomize/
├── base/                    # Base configuration (shared)
│   ├── deployment.yaml      # Deployment with frontend + backend containers
│   ├── service.yaml         # Service configuration
│   ├── deployment_hpa.yaml  # Horizontal Pod Autoscaler
│   ├── networkpolicy.yaml   # Allowed traffic in and out of the pods
│   └── kustomization.yaml   # Base kustomization
└── overlays/
    ├── prod/                # Production overlay
    │   ├── kustomization.yaml
    │   ├── ingress.yaml
    │   ├── deployment_patch.yaml
    │   └── ...
    └── test/                # Staging/test overlay
        ├── kustomization.yaml
        ├── ingress.yaml
        ├── deployment_patch.yaml
        └── ...
```

## Container Images

The deployment includes two containers:
- **Frontend**: `ghcr.io/dbca-wa/science-projects-frontend`
- **Backend**: `ghcr.io/dbca-wa/science-projects-backend`

Image tags are automatically updated by GitHub Actions when a new version is tagged.

## How to Use

### 1. Secrets

The overlays do not generate secrets. The application secrets
(`spms-env-test`, `spms-env-prod`) and the storage account secrets
(`spms-azure-storage-secret-test`, `spms-azure-storage-secret-prod`) are
managed in Rancher, so applying an overlay never overwrites them. See
`backend/.env.example` for the variables the application reads.

After changing a secret in Rancher, restart the deployment so the pods pick up
the new values:

```bash
kubectl rollout restart deployment/spms-deployment-test --namespace spms
```

### 2. Review Configuration

Review the built resource output using `kustomize`:

```bash
# Review staging/test configuration
kustomize build kustomize/overlays/test/ | less

# Review production configuration
kustomize build kustomize/overlays/prod/ | less
```

### 3. Deploy to Kubernetes

Run `kubectl` with the `-k` flag to generate resources for a given overlay:

```bash
# Dry run (staging/test)
kubectl apply -k kustomize/overlays/test/ --namespace spms --dry-run=client

# Apply (staging/test)
kubectl apply -k kustomize/overlays/test/ --namespace spms

# Apply (production)
kubectl apply -k kustomize/overlays/prod/ --namespace spms
```

## Automatic Updates

When a new version is tagged (e.g., `v1.2.3`), GitHub Actions automatically:
1. Builds and pushes Docker images with the version tag
2. Updates the image tags in `kustomize/overlays/prod/kustomization.yaml` and commits the change to `main`
3. Resets `staging` to `main`

The test overlay keeps the `test` tag, which the staging workflow rebuilds on every push to `staging`. The cluster is not updated automatically: apply the overlay once the workflow has finished.

## References

- [Kubernetes Kustomize Documentation](https://kubernetes.io/docs/tasks/manage-kubernetes-objects/kustomization/)
- [Kustomize GitHub Repository](https://github.com/kubernetes-sigs/kustomize)
- [Kustomize Examples](https://github.com/kubernetes-sigs/kustomize/tree/master/examples)
