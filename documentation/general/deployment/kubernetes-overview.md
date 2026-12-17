# Kubernetes Deployment Overview

This document describes the Kubernetes deployment configuration for the Science Projects Management System (SPMS).

For general Kustomize concepts and patterns, see the [DBCA Kustomize Guide](https://github.com/dbca-wa/developer-guidance/blob/main/Kustomize.md).

This document focuses on SPMS-specific configuration and deployment processes.

## Kustomize Configuration

SPMS uses Kustomize for declarative Kubernetes deployments. The configuration is located in `kustomize/`.

### Directory Structure

```
kustomize/
├── base/                    # Base resources
│   ├── deployment.yaml      # Combined frontend + backend pod
│   ├── deployment_hpa.yaml  # Horizontal Pod Autoscaler
│   ├── service.yaml         # ClusterIP service
│   ├── networkpolicy.yaml   # Allowed traffic in and out of the pods
│   └── kustomization.yaml
└── overlays/
    ├── test/                # Test/staging environment
    │   ├── kustomization.yaml
    │   ├── ingress.yaml
    │   ├── deployment_patch.yaml
    │   ├── deployment_hpa_patch.yaml
    │   ├── service_patch.yaml
    │   ├── media_pvc.yaml
    │   └── pdb.yaml
    └── prod/                # Production environment
        ├── kustomization.yaml
        ├── ingress.yaml
        ├── deployment_patch.yaml
        ├── deployment_hpa_patch.yaml
        ├── service_patch.yaml
        ├── media_pvc.yaml
        └── pdb.yaml
```

### Key Configuration Files

View the actual configuration files:
- Base resources: [`kustomize/base/kustomization.yaml`](../../../kustomize/base/kustomization.yaml)
- Test overlay: [`kustomize/overlays/test/kustomization.yaml`](../../../kustomize/overlays/test/kustomization.yaml)
- Production overlay: [`kustomize/overlays/prod/kustomization.yaml`](../../../kustomize/overlays/prod/kustomization.yaml)

### SPMS-Specific Configuration

**Combined Pod Architecture**: SPMS uses a single pod with two containers (frontend + backend) for simplified deployment.

**Pod structure:**
```
spms-deployment-{prod|test}
├── spms-backend container (Django + Gunicorn)
│   ├── Port: 8000
│   ├── Image: ghcr.io/dbca-wa/science-projects-backend
│   └── Resources: 200Mi-2Gi memory, 5m-1000m CPU
└── spms-frontend container (React + Bun)
    ├── Port: 3000
    ├── Image: ghcr.io/dbca-wa/science-projects-frontend
    └── Resources: 64Mi-1Gi memory, 5m-1000m CPU
```

**Image Configuration**: Both overlays reference the same images:
- `ghcr.io/dbca-wa/science-projects-backend`
- `ghcr.io/dbca-wa/science-projects-frontend`

Image tags are managed automatically via GitHub Actions (see Automated Version Management below).

**Secrets**: Managed in Rancher; the overlays do not generate them (see Secrets Management below).

## Automated Version Management

When a new version is tagged (e.g., `v3.4.13`), the GitHub Actions workflow automatically updates the kustomize configurations.

### Workflow Process

1. **Tag pushed**: Developer pushes a version tag (e.g., `v3.4.13`)
2. **Build images**: GitHub Actions builds and pushes Docker images with the version tag
3. **Update kustomize**: The `update-kustomize` job updates the production overlay's image tags
4. **Commit changes**: Changes are committed directly to the main branch with `[skip ci]`
5. **Reset staging**: `staging` is reset to `main`

### Implementation Details

The workflow uses `sed` to update the image tags in the production overlay:

```bash
# From .github/workflows/deploy-prod.yml
sed -i "s|newTag: .*|newTag: ${VERSION}|g" kustomize/overlays/prod/kustomization.yaml
```

This updates the `images` section in `kustomize/overlays/prod/kustomization.yaml`:

```yaml
images:
  - name: ghcr.io/dbca-wa/science-projects-backend
    newTag: v3.4.13  # Updated automatically
  - name: ghcr.io/dbca-wa/science-projects-frontend
    newTag: v3.4.13  # Updated automatically
```

### Test Overlay

The test overlay keeps the `test` tag, which the staging workflow rebuilds from the `staging` branch on every push, so staging can run ahead of the latest release.

See the complete workflow: [`.github/workflows/deploy-prod.yml`](../../../.github/workflows/deploy-prod.yml)

## Deployment Process

For general Kustomize deployment patterns, see the [DBCA Kustomize Guide](https://github.com/dbca-wa/developer-guidance/blob/main/Kustomize.md).

### SPMS-Specific Deployment

**Review configuration before applying**:
```bash
kubectl kustomize kustomize/overlays/test/
kubectl kustomize kustomize/overlays/prod/
```

**Apply configuration**:
```bash
# Test environment
kubectl apply -k kustomize/overlays/test/

# Production environment
kubectl apply -k kustomize/overlays/prod/
```

**Note**: Namespace and cluster context must be configured before deployment. Contact OIM Infrastructure for access.

### Deployment Verification

After deployment, verify the rollout:
```bash
# Check deployment status
kubectl rollout status deployment/spms-deployment-test
kubectl rollout status deployment/spms-deployment-prod

# View pods
kubectl get pods -l app=spms-deployment

# View logs
kubectl logs -f deployment/spms-deployment-test -c spms-backend
kubectl logs -f deployment/spms-deployment-test -c spms-frontend
```

## Secrets Management

The overlays do not generate secrets. The application secrets (`spms-env-test`, `spms-env-prod`) and the storage account secrets (`spms-azure-storage-secret-test`, `spms-azure-storage-secret-prod`) are managed in Rancher, so applying an overlay never overwrites them. See [Environment Strategy](./environment-strategy.md) for the environment variables the application reads.

After changing a secret in Rancher, restart the deployment so the pods pick up the new values:

```bash
kubectl rollout restart deployment/spms-deployment-test --namespace spms
```

## Troubleshooting

For general Kubernetes troubleshooting, see the [DBCA Kustomize Guide](https://github.com/dbca-wa/developer-guidance/blob/main/Kustomize.md).

### SPMS-Specific Issues

**Image pull errors**:
- Verify image tags in `kustomize/overlays/{test|prod}/kustomization.yaml`
- Check that images exist in GitHub Container Registry: https://github.com/orgs/dbca-wa/packages
- Verify GitHub Actions workflow completed successfully

**Secret errors**:
- Check that the secret exists in Rancher and holds all required environment variables (see environment-strategy.md)
- Restart the deployment after changing a secret

**Combined pod issues**:
- Check both containers: `kubectl logs <pod> -c spms-backend` and `kubectl logs <pod> -c spms-frontend`
- Verify both containers are running: `kubectl describe pod <pod>`
- Check resource limits if pods are being evicted

**Version mismatch**:
- Verify the production overlay's image tags match the release tag
- Check GitHub Actions workflow logs for update failures
- Manually update tags if automated update failed

## Related Documentation

- [DBCA Kustomize Guide](https://github.com/dbca-wa/developer-guidance/blob/main/Kustomize.md) - Authoritative source for Kustomize patterns
- [CI/CD Overview](./ci-cd-overview.md) - GitHub Actions workflows
- [Docker Overview](./docker-overview.md) - Container image build process
- [Environment Strategy](./environment-strategy.md) - Environment configuration

## External Resources

- [Kubernetes Documentation](https://kubernetes.io/docs/)
- [Kustomize Documentation](https://kustomize.io/)
- [nginx Ingress Controller](https://kubernetes.github.io/ingress-nginx/)
