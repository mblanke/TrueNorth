# TrueNorth on Kubernetes (Helm)

`helm/truenorth-range` installs the application: api, three Celery worker pools, Celery
beat, the AI orchestrator and the web app, plus a pre-install/pre-upgrade migration Job.
It does **not** run PostgreSQL, Redis, MinIO, OpenSearch or Keycloak. Bring those (a
managed service or an in-cluster operator) and point `config.*` at them.

CI proves the chart on every PR: `.github/workflows/helm-kind.yml` installs it into kind
with production settings and runs `kind/smoke.sh` (migrations, rollouts, `/health/ready`,
worker pings, `helm test`).

## Install

1. **Pin the images to a release.** Each release publishes `release-manifest.json`
   (docs/release.md). Turn it into values, checking it against the release's
   `SHA256SUMS` first:

   ```bash
   V=v1.2.3
   gh release download "$V" -R mblanke/TrueNorth -p release-manifest.json -p SHA256SUMS
   python3 infra/k8s/scripts/values_from_manifest.py release-manifest.json \
       --sums SHA256SUMS > "images-$V.yaml"
   ```

   This sets `images.<service>.repository` and `.digest` (digest wins over tag) and
   `version` (`TN_VERSION`). Install the chart from the release's `git_sha`, so the
   templates match the images.

2. **Secrets.** Every one is required; a render without it fails and names it. Known
   defaults (`changeme`, `minioadmin`, ...) and keys under 32 characters are refused.
   Either set `secrets.*` (quote every value: a hex string like `1234e567` is otherwise
   read as a number and refused), or create a Secret yourself and set
   `secrets.existingSecret` to its name. Its keys:

   | Key | Notes |
   |---|---|
   | `DATABASE_PASSWORD`, `REDIS_PASSWORD` | URL-safe (`openssl rand -hex 32`): they go into `DATABASE_URL` / `REDIS_URL` |
   | `MINIO_ACCESS_KEY`, `MINIO_SECRET_KEY` | |
   | `CSRF_SECRET`, `TN_SECRETS_KEY` | >= 32 chars. `TN_SECRETS_KEY` seals stored credentials: back it up with the database; rotate as `new,old` |
   | `AI_SERVICE_TOKEN` | >= 32 chars; api, workers and the AI orchestrator share it |
   | `METRICS_SCRAPE_TOKEN` | Prometheus sends it as a bearer token to the api's `/metrics` |
   | `OPENSEARCH_USER`, `OPENSEARCH_PASS` | empty only with `opensearch.securityDisabled` (lab only) |
   | optional | `KEYCLOAK_ADMIN_CLIENT_SECRET` (with `config.keycloak.adminClientId`: /ad-sync's service-account client, realm-management `view-realm` + `manage-users` only — never the master admin), `KEYCLOAK_CLIENT_SECRET`, `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`; `FLOWER_BASIC_AUTH` (`user:pass`) with `flower.enabled` (read from the environment, never a process argument) |

3. **Required settings** (`my-values.yaml`): `ingress.host`, `config.database.host`,
   `config.redis.host`, `config.minio.endpoint`, `opensearch.url` (https),
   `config.enclaveId` (the deployment's stable identity), `config.classificationLevel`
   (`unclassified`, `secret` or `top_secret`),
   `config.keycloak.url`, `.audience` and `.issuer` (the realm's public issuer, e.g.
   `https://<host>/auth/realms/truenorth`), `aiOrchestrator.env.OPENAI_BASE_URL` (no
   default), and `config.trustedProxyCidrs` (the ingress
   controller's pod CIDR: the API believes `X-Forwarded-For` only from there). Anything
   else compose.prod.yml sets (vSphere, LRS, LDAP, registration) goes in
   `config.extraEnv` / `secrets.extraEnv`.

4. ```bash
   helm upgrade --install tn infra/k8s/helm/truenorth-range -n truenorth --create-namespace \
       -f my-values.yaml -f "images-$V.yaml" --wait --timeout 15m
   helm test tn -n truenorth
   ```

## What the chart does

- **Migrations** run once per install/upgrade in the `<release>-migrate` Job (a Helm hook,
  before anything rolls), never in the api pods. A failed migration fails the
  `helm upgrade`, and the old pods keep serving. The Job is kept for a day for its log.
- **Security context** everywhere: non-root (uid 10001; web 101), read-only root
  filesystem with emptyDir `/tmp` and `$HOME`, no privilege escalation, all
  capabilities dropped, seccomp `RuntimeDefault`, no service-account token.
- **Probes**: api startup and liveness on `/health/live`, readiness on `/health/ready`
  (database, Redis, OpenSearch). Workers: `celery inspect ping -d <node>@$HOSTNAME`,
  where `<node>` is `provision`, `scenario` or `telemetry` (their `-n` names). The AI
  orchestrator's only public route is `/health`.
- **Exposure**: the Ingress publishes `/` (web), `/api` (rewritten to `/`, as the compose
  edge does) and `/ws`, and `/auth` when `ingress.keycloak` names an in-namespace
  Keycloak. The AI orchestrator and Flower are never published. NetworkPolicies admit
  the api and web from the ingress controller's namespace and the release's own pods,
  the AI orchestrator from the api and workers only, and nothing to workers, beat, the
  migration Job or Flower. Egress is open unless `networkPolicy.egress.enabled`, then
  limited to DNS, the release and `networkPolicy.egress.to`.
- **Beat** is one replica with the `Recreate` strategy: two would double every periodic
  task. **Flower** is off; when on, reach it with `kubectl port-forward`.
- The api image also carries `content/wiki` (the built-in wiki documentation); the api and worker images carry `content/catalogue` and `content/mitre` at
  `/app/content` (a named `content` build context), so the software catalogue and ATT&CK
  id checks work without a checkout; compose runs the same copy.
- The **scenario-engine** image is not a service: an init container copies it into the
  api pod's `SCENARIO_ENGINE_DIR`.

## MFA: the chart configures the realm (v1.2.0)

From v1.2.0 the API refuses admin, instructor, range_ops and observer sign-ins that carry
no second factor (`docs/identity.md` "MFA"), and in production refuses to start against a
realm not configured for it. The chart's `keycloak-mfa` pre-install/pre-upgrade hook
(`keycloakMfa`, on by default) configures it before any api pod starts: give it a Keycloak
admin (`secrets.keycloakMfaAdminPassword` with `keycloakMfa.adminUser`, or
`keycloakMfa.adminSecret`) and set `config.keycloak.adminClientId` (e.g.
`truenorth-api-admin`) with `secrets.keycloakAdminClientSecret`: the hook creates that
client with exactly `view-realm` and `manage-users`, which the api's startup check and
`/ad-sync` use. The admin credential is in a hook-scoped Secret deleted after success; the
api pods never see it. The kind smoke (`infra/k8s/kind/smoke.sh`) installs this way, with
the check in `refuse` mode.

With `keycloakMfa.enabled: false`, run the same script yourself **before** installing or
upgrading, with a realm-admin token on stdin (never on the command line):

```bash
python3 scripts/keycloak_mfa.py --base https://<keycloak>/auth --realm truenorth \
    --spec install/roles/tn_keycloak/files/mfa-spec.json --rp-id <your host> < admin-token
```

It builds and binds the `tn-browser` flow (OTP for the privileged groups, step-up),
gives those groups the `tn-mfa-required` role, puts the AMR mapper on the
`truenorth-identity` scope of `truenorth-web` and `truenorth-api`, and writes the realm
attribute `tn.mfa.configured`. Every privileged user then enrols an authenticator at
the next sign-in. Group names other than the shipped `TN-*` ones: pass `--groups`.

At startup the API checks the realm through `config.keycloak.adminClientId` (a
service account with realm-management `view-realm`). In production it **refuses to start**
when the realm answers without `tn-browser`, `acr.loa.map` "mfa" or `tn.mfa.configured`,
when no admin client is configured, or when Keycloak refuses that client (401/403: wrong
secret, or no `view-realm`), and its log names what is wrong; a Keycloak that does not
answer only logs a warning. `config.mfaKeycloakCheck: warn` starts anyway (staff
will then be refused at sign-in until the realm is configured). Proven on the pinned
Keycloak by `scripts/check_keycloak_mfa.sh`.

## Known gaps

- The ingress is written for ingress-nginx (`rewrite-target`, `use-regex`). The compose
  edge also hides `/api/docs`, `/api/metrics` and `/api/health/deep`; here the api's own
  controls apply (docs off in production, `/metrics` needs the token).
