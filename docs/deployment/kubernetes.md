# Kubernetes deployment

Raw manifests for running AgentMesh on a cluster. Two files in
[`deploy/kubernetes/`](../../deploy/kubernetes) cover the application and its
data stores.

For a parameterised install, prefer [Helm](helm.md) — these manifests are the
reference for what the chart generates.

---

## What is in the manifests

### `infrastructure.yaml`

| Resource | Kind | Notes |
| --- | --- | --- |
| `agentmesh` | Namespace | Also declared in `deployment.yaml`; applying both is idempotent |
| `postgres` | StatefulSet | 1 replica, `pgvector/pgvector:pg16`, 20Gi `volumeClaimTemplates` on `/var/lib/postgresql/data` |
| `postgres` | Service | ClusterIP :5432 |
| `redis` | Deployment | 1 replica, `redis:7-alpine` — no persistence |
| `redis` | Service | ClusterIP :6379 |

### `deployment.yaml`

| Resource | Kind | Notes |
| --- | --- | --- |
| `agentmesh` | Namespace | |
| `agentmesh-secrets` | Secret | `jwt-secret`, `openai-api-key`, `anthropic-api-key`, `deepseek-api-key` |
| `agentmesh-config` | ConfigMap | `AGENTMESH_ENV`, `AGENTMESH_LOG_LEVEL` |
| `agentmesh-api` | Deployment | 3 replicas, `agentmesh/api:latest`, port 8000, probes on `/health` and `/health/ready` |
| `agentmesh-api` | Service | ClusterIP :8000 |
| `agentmesh-dashboard` | Deployment | 2 replicas, `agentmesh/dashboard:latest`, port 80 |
| `agentmesh-dashboard` | Service | ClusterIP :80 |
| `agentmesh-ingress` | Ingress | Host `agentmesh.local`; `/api` → api:8000, `/` → dashboard:80 |

```mermaid
flowchart TB
    ING["Ingress<br/>agentmesh.local"]
    ING -->|"/api"| SVCA["Service<br/>agentmesh-api :8000"]
    ING -->|"/"| SVCD["Service<br/>agentmesh-dashboard :80"]

    SVCA --> API["Deployment agentmesh-api<br/>replicas: 3"]
    SVCD --> DASH["Deployment agentmesh-dashboard<br/>replicas: 2"]

    API --> SVCP["Service postgres :5432"]
    API --> SVCR["Service redis :6379"]
    SVCP --> PG["StatefulSet postgres<br/>PVC 20Gi"]
    SVCR --> RD["Deployment redis"]

    CM["ConfigMap<br/>agentmesh-config"] -.->|envFrom| API
    SEC["Secret<br/>agentmesh-secrets"] -.->|secretKeyRef| API
    SEC -.->|postgres-password| PG
```

---

## Known issues in the raw manifests

Read these before applying. All three are fixed in the [Helm chart](helm.md).

> [!WARNING]
> **1. Missing `postgres-password` key.** `infrastructure.yaml` mounts
> `secretKeyRef: {name: agentmesh-secrets, key: postgres-password}`, but the
> Secret defined in `deployment.yaml` does not contain that key. The Postgres
> pod will stay in `CreateContainerConfigError` until you add it.

> [!WARNING]
> **2. No database or Redis URL is passed to the API.** The ConfigMap sets only
> `AGENTMESH_ENV` and `AGENTMESH_LOG_LEVEL`, so the API falls back to the
> `localhost` defaults in `config/default.yaml` and cannot reach the cluster
> services. You must add `AGENTMESH_DATABASE__URL` and `AGENTMESH_REDIS__URL`.
> Without the Redis URL the message bus silently degrades to its in-memory
> backend, and **messages will not route between the three API replicas**.

> [!WARNING]
> **3. `AGENTMESH_LOG_LEVEL` has no effect.** The config key is `app.log_level`,
> so the variable must be `AGENTMESH_APP__LOG_LEVEL` — double underscore for
> nesting. The single-level name is ignored.

### Corrected ConfigMap and Secret

Apply this patch before or instead of the shipped versions:

```yaml
apiVersion: v1
kind: ConfigMap
metadata:
  name: agentmesh-config
  namespace: agentmesh
data:
  AGENTMESH_ENV: "production"
  AGENTMESH_APP__LOG_LEVEL: "INFO"
  AGENTMESH_DATABASE__URL: "postgresql+asyncpg://agentmesh:CHANGE_ME@postgres:5432/agentmesh"
  AGENTMESH_REDIS__URL: "redis://redis:6379/0"
  AGENTMESH_MESSAGE_BUS__BACKEND: "redis"
```

Better still, keep the password out of the ConfigMap and assemble the URL from a
Secret in the pod spec:

```yaml
env:
  - name: POSTGRES_PASSWORD
    valueFrom:
      secretKeyRef:
        name: agentmesh-secrets
        key: postgres-password
  - name: AGENTMESH_DATABASE__URL
    value: "postgresql+asyncpg://agentmesh:$(POSTGRES_PASSWORD)@postgres:5432/agentmesh"
```

Kubernetes expands `$(VAR)` from earlier entries in the same `env` list, so
order matters — `POSTGRES_PASSWORD` must be declared first.

---

## Prerequisites

- Kubernetes 1.25+
- An ingress controller (the Ingress annotation targets `ingress-nginx`)
- A default StorageClass supporting `ReadWriteOnce`
- Images reachable by the cluster:
  - `agentmesh/api:latest`
  - `agentmesh/dashboard:latest`

Build and push first — see [Docker deployment](docker.md#building):

```bash
docker build -f deploy/docker/Dockerfile -t <registry>/agentmesh/api:1.0.0 .
docker build -t <registry>/agentmesh/dashboard:1.0.0 src/agentmesh/web
docker push <registry>/agentmesh/api:1.0.0
docker push <registry>/agentmesh/dashboard:1.0.0
```

Then update the `image:` fields, or patch them after applying.

---

## Installing

### 1. Create the namespace and secrets first

Order matters: Postgres needs `agentmesh-secrets` to exist before it starts.

```bash
kubectl create namespace agentmesh --dry-run=client -o yaml | kubectl apply -f -

kubectl create secret generic agentmesh-secrets \
  --namespace agentmesh \
  --from-literal=jwt-secret="$(openssl rand -hex 32)" \
  --from-literal=postgres-password="$(openssl rand -hex 24)" \
  --from-literal=openai-api-key="${OPENAI_API_KEY:-}" \
  --from-literal=anthropic-api-key="${ANTHROPIC_API_KEY:-}" \
  --from-literal=deepseek-api-key="${DEEPSEEK_API_KEY:-}" \
  --dry-run=client -o yaml | kubectl apply -f -
```

This replaces the placeholder Secret in `deployment.yaml` and supplies the
missing `postgres-password`.

### 2. Apply infrastructure

```bash
kubectl apply -f deploy/kubernetes/infrastructure.yaml
kubectl -n agentmesh rollout status statefulset/postgres --timeout=180s
kubectl -n agentmesh rollout status deployment/redis --timeout=120s
```

### 3. Apply the application

```bash
kubectl apply -f deploy/kubernetes/deployment.yaml
```

Re-apply your corrected ConfigMap so the shipped one does not win:

```bash
kubectl apply -f my-configmap.yaml
kubectl -n agentmesh rollout restart deployment/agentmesh-api
```

### 4. Verify

```bash
kubectl -n agentmesh get pods,svc,ingress
kubectl -n agentmesh rollout status deployment/agentmesh-api --timeout=180s
```

Expected:

```text
NAME                                       READY   STATUS    RESTARTS   AGE
pod/agentmesh-api-7c9f8d5b4-2xk9p          1/1     Running   0          45s
pod/agentmesh-api-7c9f8d5b4-6mqzr          1/1     Running   0          45s
pod/agentmesh-api-7c9f8d5b4-l8vnt          1/1     Running   0          45s
pod/agentmesh-dashboard-5d7b6c9f8-jh4kx    1/1     Running   0          45s
pod/agentmesh-dashboard-5d7b6c9f8-w2ptc    1/1     Running   0          45s
pod/postgres-0                             1/1     Running   0          2m
pod/redis-6f8c7d5b9-nq3xz                  1/1     Running   0          2m
```

Smoke test without ingress:

```bash
kubectl -n agentmesh port-forward svc/agentmesh-api 8000:8000
curl -s localhost:8000/health/ready | jq
```

`message_bus` and `orchestrator` must both be `true`.

### 5. Reach it

Add a hosts entry for the default `agentmesh.local`:

```bash
kubectl -n agentmesh get ingress agentmesh-ingress \
  -o jsonpath='{.status.loadBalancer.ingress[0].ip}'
```

```text
<ingress-ip>  agentmesh.local
```

Change the host to a real DNS name for anything beyond a local cluster.

---

## Probes and resources

The API container is configured as:

```yaml
livenessProbe:
  httpGet: {path: /health, port: 8000}
  initialDelaySeconds: 10
  periodSeconds: 30
readinessProbe:
  httpGet: {path: /health/ready, port: 8000}
  initialDelaySeconds: 5
  periodSeconds: 10
resources:
  requests: {cpu: 250m, memory: 512Mi}
  limits:   {cpu: 1000m, memory: 1Gi}
```

`/health` returns as soon as the process is up; `/health/ready` only reports
`ready` once the message bus and orchestrator have initialised in the lifespan
hook. Using the readiness endpoint for the readiness probe is what keeps traffic
off a pod whose bus is not yet connected.

Dashboard requests 100m/128Mi and is limited to 500m/256Mi — appropriate for an
nginx serving static assets.

### Sizing

The memory limit matters more than CPU. Each session holds an `asyncio.Queue`
with `maxsize=1000`, and the message persistence store has no eviction, so
memory grows with traffic until the pod restarts. Watch
`agentmesh_messages_stored` and alert on its growth rate — see
[Observability](../guides/observability.md#suggested-alerts).

---

## Scaling

```bash
kubectl -n agentmesh scale deployment/agentmesh-api --replicas=5
```

Safe only with Redis as the bus backend. Also keep in mind that the following
are **per-replica, in-memory** state:

| State | Consequence of scaling |
| --- | --- |
| Orchestrator agent registry | An agent created via `POST /api/v1/agents` exists on one pod only |
| Workflow executions | `GET /api/v1/workflows/executions` differs between pods |
| Audit records | Split across pods; lost on restart |
| Rate-limit counters | Effective limit is N × `requests_per_minute` |
| `/metrics` gauges | Per pod — aggregate with `sum()` |

### Sticky sessions for WebSocket

`/ws/{session_id}` is a long-lived connection. Without affinity, a reconnect may
land on a different pod that has no record of the session. Add to the Ingress:

```yaml
metadata:
  annotations:
    nginx.ingress.kubernetes.io/affinity: "cookie"
    nginx.ingress.kubernetes.io/session-cookie-name: "agentmesh-affinity"
    nginx.ingress.kubernetes.io/proxy-read-timeout: "3600"
    nginx.ingress.kubernetes.io/proxy-send-timeout: "3600"
```

The two timeout annotations are required regardless of affinity — the nginx
default of 60s will otherwise sever idle WebSocket connections.

### Autoscaling

The raw manifests contain no HPA. Add one:

```yaml
apiVersion: autoscaling/v2
kind: HorizontalPodAutoscaler
metadata:
  name: agentmesh-api
  namespace: agentmesh
spec:
  scaleTargetRef:
    apiVersion: apps/v1
    kind: Deployment
    name: agentmesh-api
  minReplicas: 2
  maxReplicas: 10
  metrics:
    - type: Resource
      resource:
        name: cpu
        target:
          type: Utilization
          averageUtilization: 80
```

The Helm chart templates this from `autoscaling.*`.

---

## Ingress routing

```yaml
rules:
  - host: agentmesh.local
    http:
      paths:
        - path: /api      → agentmesh-api:8000
        - path: /         → agentmesh-dashboard:80
```

> [!NOTE]
> The Ingress sets `nginx.ingress.kubernetes.io/rewrite-target: /`. With a plain
> prefix path and no capture group this strips the matched prefix, so a request
> to `/api/v1/agents` can arrive at the API as `/v1/agents` and 404. The API
> serves its routes at `/api/v1/...` already, so the rewrite is unnecessary —
> remove the annotation, or use a capture:
>
> ```yaml
> annotations:
>   nginx.ingress.kubernetes.io/use-regex: "true"
>   nginx.ingress.kubernetes.io/rewrite-target: /$1
> # path: /api/(.*)  with pathType: ImplementationSpecific
> ```
>
> Simplest correct form: delete the `rewrite-target` annotation and leave
> `path: /api` as `Prefix`.

Also note that `/health`, `/metrics`, `/docs`, and `/ws` are **not** under
`/api`, so with this Ingress they route to the dashboard. Add explicit paths if
you need them externally — and gate `/metrics` and `/docs` behind auth or an
internal-only ingress.

---

## TLS

```yaml
metadata:
  annotations:
    cert-manager.io/cluster-issuer: letsencrypt-prod
spec:
  tls:
    - hosts:
        - agentmesh.example.com
      secretName: agentmesh-tls
  rules:
    - host: agentmesh.example.com
      ...
```

---

## Operations

### Logs

```bash
kubectl -n agentmesh logs -l component=api --tail=100 -f
kubectl -n agentmesh logs -l component=api --since=15m | jq -c 'select(.level=="error")'
```

### Rolling update

```bash
kubectl -n agentmesh set image deployment/agentmesh-api api=<registry>/agentmesh/api:1.1.0
kubectl -n agentmesh rollout status deployment/agentmesh-api
kubectl -n agentmesh rollout undo deployment/agentmesh-api   # if needed
```

Avoid the `:latest` tag the manifests ship with — `kubectl set image` with an
unchanged tag is a no-op, so rollouts become unpredictable. Pin a version.

### Database access

```bash
kubectl -n agentmesh exec -it postgres-0 -- psql -U agentmesh -d agentmesh
```

### Backup

```bash
kubectl -n agentmesh exec postgres-0 -- \
  pg_dump -U agentmesh agentmesh | gzip > agentmesh-$(date +%F).sql.gz
```

### Uninstall

```bash
kubectl delete -f deploy/kubernetes/deployment.yaml
kubectl delete -f deploy/kubernetes/infrastructure.yaml
kubectl -n agentmesh delete pvc -l app=postgres     # destroys data
kubectl delete namespace agentmesh
```

PVCs created by `volumeClaimTemplates` are **not** removed with the StatefulSet
— delete them explicitly, and only when you intend to lose the data.

---

## Production hardening

The shipped manifests are a starting point. Before serving real traffic:

- [ ] Replace `:latest` with pinned image tags
- [ ] Generate a real `jwt-secret`; never keep `change-me-in-production`
- [ ] Add `postgres-password` to the Secret
- [ ] Set `AGENTMESH_DATABASE__URL` and `AGENTMESH_REDIS__URL`
- [ ] Fix `AGENTMESH_LOG_LEVEL` → `AGENTMESH_APP__LOG_LEVEL`
- [ ] Remove or correct the Ingress `rewrite-target`
- [ ] Enable persistence for Redis, or accept that queued messages are lost on restart
- [ ] Add a `PodDisruptionBudget` (`minAvailable: 2`) for the API
- [ ] Add `securityContext`: `runAsNonRoot: true`, `readOnlyRootFilesystem: true`, `allowPrivilegeEscalation: false`, `capabilities.drop: [ALL]`
- [ ] Add a `NetworkPolicy` restricting egress to Postgres, Redis, and LLM endpoints
- [ ] Add `topologySpreadConstraints` so replicas span nodes
- [ ] Terminate TLS at the Ingress
- [ ] Restrict `/ws` at the ingress — the WebSocket endpoint has no auth
- [ ] Review [Security architecture](../architecture/security.md#hardening-checklist)

Example `securityContext` for the API container:

```yaml
spec:
  template:
    spec:
      securityContext:
        runAsNonRoot: true
        runAsUser: 1000
        fsGroup: 1000
        seccompProfile:
          type: RuntimeDefault
      containers:
        - name: api
          securityContext:
            allowPrivilegeEscalation: false
            readOnlyRootFilesystem: true
            capabilities:
              drop: ["ALL"]
          volumeMounts:
            - name: tmp
              mountPath: /tmp
      volumes:
        - name: tmp
          emptyDir: {}
```

`readOnlyRootFilesystem: true` requires the writable `/tmp` mount, and is
incompatible with the `execute_python` / `execute_shell` tools unless they are
sandboxed elsewhere.

---

## Troubleshooting

| Symptom | Cause | Fix |
| --- | --- | --- |
| `postgres-0` in `CreateContainerConfigError` | Missing `postgres-password` in the Secret | Recreate the Secret with that key |
| API `CrashLoopBackOff` | Cannot reach Postgres | Check `AGENTMESH_DATABASE__URL` uses `postgres`, not `localhost` |
| Pods `Running` but never `Ready` | `/health/ready` returns `message_bus: false` | Verify `AGENTMESH_REDIS__URL`; `kubectl exec` into a pod and curl Redis |
| Messages lost between replicas | In-memory bus fallback | Set `AGENTMESH_REDIS__URL` and `AGENTMESH_MESSAGE_BUS__BACKEND=redis` |
| `ImagePullBackOff` | Image not in a reachable registry | Push and update `image:`, add `imagePullSecrets` if private |
| 404 on `/api/v1/agents` through ingress | `rewrite-target` stripping the prefix | Remove the annotation |
| WebSocket drops after ~60s | nginx default read timeout | Add `proxy-read-timeout: "3600"` |
| `Pending` PVC | No default StorageClass | Set `storageClassName` in `volumeClaimTemplates` |
| Metrics differ per request | Per-pod gauges behind a Service | Expected; aggregate with `sum()` |

---

## Related

- [Helm deployment](helm.md) — the same topology, parameterised
- [Terraform deployment](terraform.md) — provisioning this from IaC
- [Docker deployment](docker.md) — building the images
- [Observability](../guides/observability.md) — probes, metrics, logs
- [Security architecture](../architecture/security.md)
