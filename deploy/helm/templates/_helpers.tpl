{{/*
AgentMesh Helm chart — template helpers.

All optional values are read with `dig` so that a minimal values.yaml (the one
shipped with this chart) renders without nil-pointer errors.
*/}}

{{/*
Chart name, overridable with nameOverride.
*/}}
{{- define "agentmesh.name" -}}
{{- default .Chart.Name .Values.nameOverride | trunc 63 | trimSuffix "-" }}
{{- end }}

{{/*
Fully qualified app name.
Truncated at 63 chars because some Kubernetes name fields are limited to that.
*/}}
{{- define "agentmesh.fullname" -}}
{{- if .Values.fullnameOverride }}
{{- .Values.fullnameOverride | trunc 63 | trimSuffix "-" }}
{{- else }}
{{- $name := default .Chart.Name .Values.nameOverride }}
{{- if contains $name .Release.Name }}
{{- .Release.Name | trunc 63 | trimSuffix "-" }}
{{- else }}
{{- printf "%s-%s" .Release.Name $name | trunc 63 | trimSuffix "-" }}
{{- end }}
{{- end }}
{{- end }}

{{/*
Chart name and version, as used by the helm.sh/chart label.
*/}}
{{- define "agentmesh.chart" -}}
{{- printf "%s-%s" .Chart.Name .Chart.Version | replace "+" "_" | trunc 63 | trimSuffix "-" }}
{{- end }}

{{/*
Common labels applied to every resource.
*/}}
{{- define "agentmesh.labels" -}}
helm.sh/chart: {{ include "agentmesh.chart" . }}
{{ include "agentmesh.selectorLabels" . }}
{{- if .Chart.AppVersion }}
app.kubernetes.io/version: {{ .Chart.AppVersion | quote }}
{{- end }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
app.kubernetes.io/part-of: agentmesh
{{- end }}

{{/*
Selector labels — must remain stable across upgrades.
*/}}
{{- define "agentmesh.selectorLabels" -}}
app.kubernetes.io/name: {{ include "agentmesh.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
{{- end }}

{{/*
Per-component labels. Call as:
  {{- include "agentmesh.componentLabels" (dict "context" . "component" "api") }}
*/}}
{{- define "agentmesh.componentLabels" -}}
{{ include "agentmesh.labels" .context }}
app.kubernetes.io/component: {{ .component }}
{{- end }}

{{/*
Per-component selector labels.
*/}}
{{- define "agentmesh.componentSelectorLabels" -}}
{{ include "agentmesh.selectorLabels" .context }}
app.kubernetes.io/component: {{ .component }}
{{- end }}

{{/*
Resource names for each component.
*/}}
{{- define "agentmesh.api.fullname" -}}
{{- printf "%s-api" (include "agentmesh.fullname" .) | trunc 63 | trimSuffix "-" }}
{{- end }}

{{- define "agentmesh.dashboard.fullname" -}}
{{- printf "%s-dashboard" (include "agentmesh.fullname" .) | trunc 63 | trimSuffix "-" }}
{{- end }}

{{- define "agentmesh.postgresql.fullname" -}}
{{- printf "%s-postgresql" (include "agentmesh.fullname" .) | trunc 63 | trimSuffix "-" }}
{{- end }}

{{- define "agentmesh.redis.fullname" -}}
{{- printf "%s-redis" (include "agentmesh.fullname" .) | trunc 63 | trimSuffix "-" }}
{{- end }}

{{- define "agentmesh.configmapName" -}}
{{- printf "%s-config" (include "agentmesh.fullname" .) | trunc 63 | trimSuffix "-" }}
{{- end }}

{{/*
Secret name. Honours an externally managed secret via `existingSecret`.
*/}}
{{- define "agentmesh.secretName" -}}
{{- $existing := dig "existingSecret" "" (.Values.config | default dict) }}
{{- if $existing }}
{{- $existing }}
{{- else }}
{{- printf "%s-secrets" (include "agentmesh.fullname" .) | trunc 63 | trimSuffix "-" }}
{{- end }}
{{- end }}

{{/*
ServiceAccount name.
*/}}
{{- define "agentmesh.serviceAccountName" -}}
{{- $sa := .Values.serviceAccount | default dict }}
{{- if dig "create" false $sa }}
{{- default (include "agentmesh.fullname" .) (dig "name" "" $sa) }}
{{- else }}
{{- default "default" (dig "name" "" $sa) }}
{{- end }}
{{- end }}

{{/*
Fully qualified image references.
*/}}
{{- define "agentmesh.api.image" -}}
{{- $repo := .Values.image.repository -}}
{{- $tag := .Values.image.tag | default .Chart.AppVersion -}}
{{- $registry := .Values.global | default dict | dig "imageRegistry" "" -}}
{{- if $registry -}}
{{- printf "%s/%s:%s" $registry $repo $tag -}}
{{- else -}}
{{- printf "%s:%s" $repo $tag -}}
{{- end -}}
{{- end }}

{{- define "agentmesh.dashboard.image" -}}
{{- $img := dig "image" dict (.Values.dashboard | default dict) -}}
{{- $repo := dig "repository" "agentmesh/dashboard" $img -}}
{{- $tag := dig "tag" "" $img | default .Chart.AppVersion -}}
{{- $registry := .Values.global | default dict | dig "imageRegistry" "" -}}
{{- if $registry -}}
{{- printf "%s/%s:%s" $registry $repo $tag -}}
{{- else -}}
{{- printf "%s:%s" $repo $tag -}}
{{- end -}}
{{- end }}

{{/*
PostgreSQL connection details.
The chart's values.yaml only declares `enabled`, `image` and `storage`, so
credentials fall back to sensible defaults and may be overridden via
postgresql.auth.{username,password,database} or postgresql.externalUrl.
*/}}
{{- define "agentmesh.postgresql.username" -}}
{{- dig "auth" "username" "agentmesh" (.Values.postgresql | default dict) }}
{{- end }}

{{- define "agentmesh.postgresql.database" -}}
{{- dig "auth" "database" "agentmesh" (.Values.postgresql | default dict) }}
{{- end }}

{{- define "agentmesh.postgresql.password" -}}
{{- dig "auth" "password" "agentmesh" (.Values.postgresql | default dict) }}
{{- end }}

{{/*
SQLAlchemy async URL used for AGENTMESH_DATABASE__URL.
Uses the in-chart PostgreSQL service unless postgresql.externalUrl is set.
The password is injected at runtime via $(POSTGRES_PASSWORD) so it never
appears in the ConfigMap.
*/}}
{{- define "agentmesh.databaseUrl" -}}
{{- $pg := .Values.postgresql | default dict -}}
{{- $external := dig "externalUrl" "" $pg -}}
{{- if $external -}}
{{- $external -}}
{{- else -}}
{{- printf "postgresql+asyncpg://%s:$(POSTGRES_PASSWORD)@%s:5432/%s" (include "agentmesh.postgresql.username" .) (include "agentmesh.postgresql.fullname" .) (include "agentmesh.postgresql.database" .) -}}
{{- end -}}
{{- end }}

{{/*
Redis URL used for AGENTMESH_REDIS__URL.
*/}}
{{- define "agentmesh.redisUrl" -}}
{{- $redis := .Values.redis | default dict -}}
{{- $external := dig "externalUrl" "" $redis -}}
{{- if $external -}}
{{- $external -}}
{{- else -}}
{{- printf "redis://%s:6379/0" (include "agentmesh.redis.fullname" .) -}}
{{- end -}}
{{- end }}

{{/*
Message bus backend: redis when a Redis instance is available, otherwise the
in-memory fallback. Running more than one API replica without Redis breaks
cross-replica routing, which is validated below.
*/}}
{{- define "agentmesh.messageBusBackend" -}}
{{- $redis := .Values.redis | default dict -}}
{{- if or (dig "enabled" false $redis) (dig "externalUrl" "" $redis) -}}
redis
{{- else -}}
memory
{{- end -}}
{{- end }}

{{/*
Environment variables shared by the API pods.
*/}}
{{- define "agentmesh.api.env" -}}
- name: POSTGRES_PASSWORD
  valueFrom:
    secretKeyRef:
      name: {{ include "agentmesh.secretName" . }}
      key: postgres-password
- name: AGENTMESH_DATABASE__URL
  value: {{ include "agentmesh.databaseUrl" . | quote }}
- name: AGENTMESH_JWT_SECRET
  valueFrom:
    secretKeyRef:
      name: {{ include "agentmesh.secretName" . }}
      key: jwt-secret
{{- range $name, $cfg := (.Values.providers | default dict) }}
- name: {{ printf "%s_API_KEY" (upper $name) }}
  valueFrom:
    secretKeyRef:
      name: {{ include "agentmesh.secretName" $ }}
      key: {{ printf "%s-api-key" $name }}
      optional: true
{{- end }}
{{- with .Values.extraEnv }}
{{- toYaml . }}
{{- end }}
{{- end }}

{{/*
Fail fast on invalid combinations of values.
*/}}
{{- define "agentmesh.validateValues" -}}
{{- $messages := list -}}
{{- $redis := .Values.redis | default dict -}}
{{- $hasRedis := or (dig "enabled" false $redis) (dig "externalUrl" "" $redis) -}}
{{- $autoscaling := .Values.autoscaling | default dict -}}
{{- $replicas := int (.Values.replicaCount | default 1) -}}
{{- if and (not $hasRedis) (gt $replicas 1) -}}
{{- $messages = append $messages "redis.enabled is false but replicaCount > 1: the message bus falls back to an in-memory backend and messages cannot route between API replicas. Enable redis, set redis.externalUrl, or set replicaCount to 1." -}}
{{- end -}}
{{- if and (not $hasRedis) (dig "enabled" false $autoscaling) -}}
{{- $messages = append $messages "redis.enabled is false but autoscaling.enabled is true: horizontal scaling requires a shared Redis message bus." -}}
{{- end -}}
{{- $config := .Values.config | default dict -}}
{{- if and (not (dig "existingSecret" "" $config)) (not (dig "jwtSecret" "" $config)) -}}
{{- $messages = append $messages "config.jwtSecret is empty and config.existingSecret is not set. Provide one, e.g. --set config.jwtSecret=$(openssl rand -hex 32)." -}}
{{- end -}}
{{- if $messages -}}
{{- printf "\nVALUES VALIDATION FAILED:\n%s" (join "\n" $messages) | fail -}}
{{- end -}}
{{- end }}
