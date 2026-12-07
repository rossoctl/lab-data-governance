{{- define "sentry-dam.labels" -}}
app.kubernetes.io/name: {{ .Values.name }}
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/part-of: sentry
app.kubernetes.io/managed-by: {{ .Release.Service }}
helm.sh/chart: {{ printf "%s-%s" .Chart.Name .Chart.Version | replace "+" "_" }}
{{- end }}

{{- define "sentry-dam.selectorLabels" -}}
app.kubernetes.io/name: {{ .Values.name }}
app.kubernetes.io/instance: {{ .Release.Name }}
{{- end }}

{{- /* DAM's in-cluster Sentry API. */ -}}
{{- define "sentry-dam.damApiUrl" -}}
{{- if .Values.dam.apiUrl -}}
{{- .Values.dam.apiUrl -}}
{{- else -}}
{{- printf "http://%s.%s.svc.cluster.local:%v" .Values.dam.apiServer.service .Values.dam.namespace .Values.dam.apiServer.sentryPort -}}
{{- end -}}
{{- end }}

{{- define "sentry-dam.dgApiUrl" -}}
{{- default (printf "http://data-governance-ui.%s:8080" .Values.dg.namespace) .Values.dg.apiUrl -}}
{{- end }}

{{- /* The data check's address, as DAM's apiServer.sentry.dataCheck.url. */ -}}
{{- define "sentry-dam.dataCheckUrl" -}}
{{- printf "http://%s.%s.svc.cluster.local:%v" .Values.name .Release.Namespace .Values.dataCheck.port -}}
{{- end }}

{{- /* The Keycloak client secret's Secret and key. */ -}}
{{- define "sentry-dam.kcSecretName" -}}
{{- default .Values.keycloak.client.secretName .Values.keycloak.client.existingSecret -}}
{{- end }}
{{- define "sentry-dam.kcSecretKey" -}}
{{- ternary .Values.keycloak.client.existingSecretKey "secret" (not (empty .Values.keycloak.client.existingSecret)) -}}
{{- end }}

{{- define "sentry-dam.kcAdminNamespace" -}}
{{- default .Values.dam.namespace .Values.keycloak.admin.existingSecret.namespace -}}
{{- end }}

{{- /* Whether the DAM copies of the tokens are separate objects. */ -}}
{{- define "sentry-dam.damCopies" -}}
{{- if and .Values.dam.createSecrets (ne .Values.dam.namespace .Release.Namespace) }}true{{ end -}}
{{- end }}

{{- /*
A kept value: key `key` of the first Secret `name` found in `namespaces`, else
a new random one. Pass (dict "name" N "key" K "namespaces" (list ...) "length" L).
*/ -}}
{{- define "sentry-dam.keptSecret" -}}
{{- $val := "" -}}
{{- $key := .key -}}
{{- $name := .name -}}
{{- range .namespaces -}}
{{- if not $val -}}
{{- $s := lookup "v1" "Secret" . $name -}}
{{- if and $s $s.data (hasKey $s.data $key) -}}
{{- $val = index $s.data $key | b64dec -}}
{{- end -}}
{{- end -}}
{{- end -}}
{{- if not $val -}}
{{- $val = randAlphaNum (int .length) -}}
{{- end -}}
{{- $val -}}
{{- end }}

{{- define "sentry-dam.onboarderImage" -}}
{{- printf "%s:%s" .Values.onboarder.image.repository .Values.onboarder.image.tag -}}
{{- end }}
