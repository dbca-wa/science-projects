# ADR-007: No Application-Level Nginx

## Context

Many Django applications deploy Nginx as a reverse proxy in front of the application server (Gunicorn) to handle HTTP caching, SSL/TLS termination, static file serving, request buffering, load balancing, and compression.

However, SPMS operates within organisational infrastructure that already provides these capabilities:

**Organisational Infrastructure** (managed by OIM Infrastructure team):
- **Fastly CDN**: Terminates the browser's TLS connection (TLS 1.3 with the hybrid post-quantum X25519MLKEM768 key exchange for clients that support it), redirects HTTP to HTTPS, sets the HSTS header and caches responses that allow it
- **OIM Nginx load balancers**: Receive traffic from Fastly over TLS, enforce SSO and forward requests to the AKS cluster over plain HTTP on the internal network
- **Kubernetes Ingress**: Nginx Ingress Controller in the AKS cluster routes requests to the frontend and backend services and load balances across pods. It does not terminate TLS.
- **Azure Blob Storage**: Holds user-uploaded media, mounted into the backend container

**Application Characteristics**:
- Primarily serves authenticated API requests (not HTTP-cacheable)
- Static files are collected into the backend image and served by WhiteNoise
- POST/PUT/DELETE operations (not cacheable)
- User-specific responses (require application-level caching via Redis)

The question is whether to add application-level Nginx despite existing infrastructure.

## Decision

We will NOT deploy application-level Nginx. The application runs Gunicorn directly behind the Kubernetes Ingress Controller.

**Rationale**:
1. **Redundant**: Fastly, the OIM load balancers and the Kubernetes Ingress already handle TLS, HTTP caching and load balancing
2. **Authenticated APIs**: Most requests are user-specific and not HTTP-cacheable
3. **Static Files In-Process**: WhiteNoise serves static files from Gunicorn, so no separate file server is needed
4. **Operational Simplicity**: Fewer components to configure and maintain (single maintainer philosophy)
5. **Application-Level Caching**: Redis provides caching for user-specific data (see ADR-008)

**Architecture**:
```
Browser → Fastly (TLS) → OIM Nginx (TLS, SSO) → AKS Ingress (HTTP) → Gunicorn → Django
```

## Consequences

### Positive Consequences

- **Operational Simplicity**: Fewer components to configure and maintain (single maintainer philosophy)
- **Faster Deployments**: Simpler container images
- **Clearer Architecture**: Separation of concerns (infrastructure vs application)
- **Easier Debugging**: Fewer layers to troubleshoot
- **Organisational Alignment**: Leverages existing infrastructure patterns

### Negative Consequences

- **No Application-Level HTTP Caching**: Cannot cache at application level (not needed for authenticated APIs)
- **Dependency on Infrastructure**: Relies on infrastructure team for HTTP caching
- **No Request Buffering**: Gunicorn handles slow clients directly (minor performance impact)

### Neutral Consequences

- **Different from Common Pattern**: Many Django apps use Nginx, we don't
- **Two-Tier Caching**: HTTP caching (edge) + Application caching (Redis)

## Alternatives Considered

### Application-Level Nginx

**Description**: Deploy Nginx in application container as reverse proxy to Gunicorn.

**Why Not Chosen**:
- Redundant with edge proxy and Kubernetes Ingress
- Adds configuration complexity and container image size
- HTTP caching ineffective for authenticated APIs
- Infrastructure team already manages HTTP caching

**Trade-offs**: Application-level Nginx offers more control but adds unnecessary complexity for our use case.

### Nginx Sidecar Container

**Description**: Run Nginx as sidecar container in Kubernetes pod.

**Why Not Chosen**:
- Same redundancy issues as application-level Nginx
- Increases pod resource usage
- No significant benefits over direct Gunicorn

**Trade-offs**: Sidecar pattern is cleaner than in-container Nginx but still redundant.

## Implementation Notes

### Deployment Architecture

**Request Flow**:
```
User Request → Fastly (TLS, HSTS, HTTP caching) → OIM Nginx (TLS, SSO) → AKS Ingress (HTTP routing, load balancing) → Gunicorn → Django (Redis caching)
```

### Gunicorn Configuration

Gunicorn's options are set in the `CMD` of `backend/Dockerfile`:

```bash
gunicorn config.wsgi --bind 0.0.0.0:8000 --timeout 300 --graceful-timeout 90 \
  --max-requests 2048 --workers 3 --preload --worker-tmp-dir /tmp --no-control-socket
```

### Kubernetes Deployment

Gunicorn runs directly in the application container, exposed via a ClusterIP Service and reached through the Nginx Ingress Controller over HTTP. TLS is terminated before traffic reaches the cluster, by Fastly and the OIM load balancers.

### HTTPS Handling in Django

Django receives plain HTTP from the ingress, so `request.is_secure()` is `False` and `SECURE_PROXY_SSL_HEADER` is not set.

- Fastly redirects HTTP to HTTPS and sets the HSTS header. Leave `SECURE_SSL_REDIRECT` and the `SECURE_HSTS_*` settings off: the redirect would send every request that reaches Django into a redirect loop, and Django never sends HSTS on requests it sees as HTTP.
- `CSRF_COOKIE_SECURE` and `SESSION_COOKIE_SECURE` still mark the cookies Secure, because they do not depend on the request scheme.
- `CSRF_TRUSTED_ORIGINS` lists the HTTPS origins. Django needs them because it compares the browser's `Origin` header with the scheme it sees, which is HTTP.

### Static Files Strategy

- `collectstatic` runs during the image build, and WhiteNoise serves `/static/` from the backend container
- User-uploaded media lives in Azure Blob Storage, mounted into the backend container through the Blob CSI driver, and Django serves it at `/files/`

### Caching Strategy

**Two-Tier Caching**:
1. **HTTP Caching (Fastly)**: Public content, static assets (managed by infrastructure team)
2. **Application Caching (Redis)**: User-specific data, computed results (see ADR-008)

### Performance Considerations

**Without Application-Level Nginx**:
- Gunicorn handles requests directly (no additional proxy latency)
- Slow clients may tie up workers (mitigated by Kubernetes Ingress buffering and adequate worker count)

**Monitoring**: Track Gunicorn worker utilisation, request queue depth, alert on worker saturation

### When to Reconsider

Add application-level Nginx if:
- Worker utilisation >80% sustained
- Request queue depth >10 sustained
- Slow client timeouts >5% of requests

## References

- [Gunicorn Documentation](https://docs.gunicorn.org/)
- [Kubernetes Ingress](https://kubernetes.io/docs/concepts/services-networking/ingress/)
- [Nginx Ingress Controller](https://kubernetes.github.io/ingress-nginx/)
- [WhiteNoise](https://whitenoise.readthedocs.io/)
- [Django: SECURE_PROXY_SSL_HEADER](https://docs.djangoproject.com/en/stable/ref/settings/#secure-proxy-ssl-header)
- Related ADRs:
  - ADR-002: Django REST Framework Choice
  - ADR-006: Azure Kubernetes Deployment
  - ADR-008: Redis Application-Level Caching
  - ADR-001: Single Maintainer Philosophy

---

**Date**: 10-02-2026  
**Author**: [idabblewith](https://github.com/idabblewith)
