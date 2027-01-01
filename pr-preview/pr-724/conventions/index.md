# Conventions

Rules every directory in this repository follows, each with its reason. [Adding a Workload](<https://homelab.wlkr.ch/development/add-workload/>) in the platform documentation has the step-by-step; an existing application directory is the template. `tests/test_conventions.py` holds the render to the rules it can check on every pull request, each failure naming its rule; review holds the rest. The platform's admission policies judge the render in the same `Server Dry Run` workflow.

## Structure

One directory per application, named after it, containing exactly one `application.yaml` — a complete ArgoCD `Application`, not a fragment. The `apps` ApplicationSet in the [homelab](<https://github.com/JanWelker/homelab>) repository generates one Application per `*/application.yaml` it finds here, so adding a directory adds an application.

Everything beside `application.yaml` is what that Application deploys, which is why every Application excludes it from its own source:

```yaml
    directory:
      exclude: "application.yaml"
```

When an Application combines a directory and a chart, only the directory source carries the exclusion.

## The rules

### 1\. `project: apps`

The ApplicationSet fails the whole set rather than generate a workload in the `infra` or `system` project, which are authorised against destinations a workload has no business reaching. A `claude-<session>` directory names `sessions` instead: that project deploys into the `claude-*` namespaces and nowhere else, and `apps` cannot reach them ([Claude agents](<https://homelab-apps.wlkr.ch/claude-agents/index.md>)).

### 2\. Official upstream sources only

The vendor's own Helm chart, or the vendor's own container image, never a repackager's. Dependency-Track publishes its own chart; Umami publishes none, so it is plain manifests around the official `ghcr.io/umami-software/umami` image. A chart from a new repository needs the `apps` project's `sourceRepos` and the repo-server's egress policy extended in the platform first, or the Application reads `ComparisonError` ([Projects](<https://homelab.wlkr.ch/platform/argocd/#projects>)).

The repository owner's own charts and images are allowed, including those published from `somuch-cloud/extractor.cafe`, as with the Flowscape images and the `agent-mooring` chart.

Pin every version. No `latest`, no floating tags. Renovate moves them; release age and schedule come from the shared preset `renovate.json` extends (`github>JanWelker/renovate-config`), which a fork inherits unless it replaces that line, and the owner's own images move at once. `image-scan.yaml` is the [platform's image gate](<https://homelab.wlkr.ch/development/maintenance/#ci-workflows>).

An own image moves without a person reading the change, so `image-provenance.yaml` refuses a bump whose build provenance attestation does not name the `main` branch of its source repository. A new own image is added to `SOURCES` in [`scripts/image-provenance.py`](<https://github.com/JanWelker/homelab-apps/blob/main/scripts/image-provenance.py>) with its build workflow, which must attest; a test fails until it is.

> [!WARNING]
>
> **Renovate and image fields**
>
> A custom regex manager for an image field needs `autoReplaceStringTemplate`, or digest pinning fails with `update failure` and takes the shared `renovate/pin-dependencies` branch down with it. A field holding a bare tag has no room for a digest and needs `pinDigests: false` instead. See [Manager rules](<https://homelab.wlkr.ch/development/maintenance/#manager-rules>) and [renovate\#24942](<https://github.com/renovatebot/renovate/issues/24942>).

### 3\. PostgreSQL is always a CloudNativePG `Cluster`

Never the database a chart bundles. Disable it (`internalDatabase.enabled: false`, `postgresql.enabled: false`) and point the chart at a `Cluster` in the same namespace through its external-database settings.

A single-instance `Cluster` sets `enablePDB: false`: the operator's `<cluster>-primary` PodDisruptionBudget otherwise never allows an eviction, so a drain of that node hangs until Kured's timeout and the node is never rebooted.

Every `Cluster` sets `smartShutdownTimeout: 15`, one with replicas `primaryUpdateMethod: switchover`, and each runs the `minimal-trixie` image flavour; the reasoning is in [the contract](<https://homelab.wlkr.ch/platform/cloudnative-pg/#the-contract>).

Ship a `PodMonitor` instead of the deprecated `monitoring.enablePodMonitor`.

Every `Cluster` gets a `backup.yaml` beside it, the [stanza from the platform](<https://homelab.wlkr.ch/platform/cloudnative-pg/#backing-up-a-database>) with the `Cluster`'s name and namespace filled in, and the `plugins` entry in the `Cluster`. Name its S3 user `<namespace>.<purpose>` and give it the matching Ceph prefix. Set `velero.io/exclude-from-backup: "true"` under `spec.secretTemplate.labels` on the `CephObjectStoreUser` so only its generated Secret is excluded. A `Cluster` without the plugin needs a `homelab.wlkr.ch/backup-exempt` reason. Point-in-time recovery needs Ceph; after cluster loss use the [nightly volumes](<https://homelab.wlkr.ch/operations/backups/#backup-chain>).

The operator writes a `<cluster-name>-app` Secret with `username`, `password`, `host`, `port`, `dbname` and a ready-assembled `uri`. Consume those keys; never copy the value into Git or OpenBao.

Give the `Cluster` an earlier sync wave than the application. ArgoCD has a health check for `postgresql.cnpg.io/Cluster`, so the wave waits for a working database, not merely a created one:

```yaml
  annotations:
    argocd.argoproj.io/sync-wave: "-1"
```

Annotate it `Prune=false`, as the PVC and the namespace are: deleting a `Cluster` deletes the volumes it owns. A chart-rendered PVC needs the same annotation through the chart's values; `helm.sh/resource-policy: keep` only survives deleting the Application, not a prune.

### 4\. Own your namespace

Ship a `namespace.yaml` at sync wave `-2` carrying the three [Pod Security Admission](<https://homelab.wlkr.ch/platform/security-policies/#pod-security-admission>) labels; `CreateNamespace=true` alone leaves an unlabelled namespace that runs at `privileged`. Set `enforce` to what the application needs and `audit`/`warn` stricter, so the violations a tighter level would catch stay visible.

Annotate it `Prune=false`: pruning a `Namespace` deletes every PVC inside it.

Exception: the `claude-*` sessions ship no namespace: the platform declares each `claude-<session>` and refuses it from here; see [Claude agents](<https://homelab-apps.wlkr.ch/claude-agents/index.md#configuration>).

### 5\. Ship a `CiliumNetworkPolicy`

A plain `NetworkPolicy` blocks kubelet probes. Allow probes with `fromEntities: [host, remote-node]`, user traffic as below, and the namespace itself in both directions (`fromEndpoints: [{}]`, `toEndpoints: [{}]`), as two policies named exactly `default-ingress` and `default-egress`. Use `toFQDNs` for named external destinations. Omit DNS rules: the platform already sends every pod's lookups through the proxy — see [Security Policies → Cluster-wide rules](<https://homelab.wlkr.ch/platform/security-policies/#cluster-wide-rules>). The arrival rule depends on rule 6: `fromEntities: [ingress]` where the Gateway reaches the pod directly, or the Authentik server pods and nothing else where the outpost sits in front, so a request cannot skip it.

Put it at sync wave `-2`, with the namespace:

```yaml
  annotations:
    argocd.argoproj.io/sync-wave: "-2"
```

At the default wave it lands after the `Cluster` from rule 3, and a rule the `Cluster` needs in order to go Healthy can never unblock the wave it is stuck behind — see [Sync stuck on the database](<#sync-stuck-on-the-database>).

The agent chart renders named destinations from its values. The [homelab agents](<https://homelab-apps.wlkr.ch/claude-agents/index.md#network-policy>) also use `toCIDRSet` for public web access because sites and redirects vary by task.

### 6\. Authentication is Authentik's, not the application's

Which shape applies is decided by what the application supports:

- **It speaks OIDC.** Configure it against Authentik, hide the local login form, and keep at most one local admin as break-glass. Dependency-Track is the worked example.
- **It does not.** Point its `HTTPRoute` at `authentik-server` in the `authentik` namespace. Where the application also has its own login, as [Umami](<https://homelab-apps.wlkr.ch/umami/index.md#configuration>) does, the outpost adds a second check.
- **It has no browser session.** An API carries its own credential, since an outpost would answer its caller with a login page: [Knead Time](<https://homelab-apps.wlkr.ch/kneadtime/index.md>) has none and CORS admits one origin, the [Shot Timer bridge](<https://homelab-apps.wlkr.ch/shot-bridge/index.md>) checks its own bearer key, and the [Claude agents](<https://homelab-apps.wlkr.ch/claude-agents/index.md>) admit SSH keys on a TLS passthrough.

The OIDC provider's blueprint lives in the platform repository, because a blueprint has full access to Authentik; see [Authentik → Where a blueprint lives](<https://homelab.wlkr.ch/platform/authentik/#where-a-blueprint-lives>). The client credentials are generated here, by the generator and `PushSecret` in the application's `secrets.yaml` (rule 7), so going behind SSO is deliberately two pull requests; the platform side is [Authentik → Adding an application](<https://homelab.wlkr.ch/platform/authentik/#adding-an-application>).

Because blueprint discovery is asynchronous, anything that configures itself against the provider must tolerate it not existing yet: fail soft and log. Watch for SSRF guards, too: `auth.k8s.wlkr.ch` resolves to a private address, which an application that refuses local addresses rejects.

**Account keys rest on usernames staying put.** Dependency-Track keys an account on `preferred_username`, which is the Authentik username, so a user who could rename themselves to someone else's name would log in as that account. The platform's Authentik brand therefore uses a user settings flow without a username field; see [User settings flow](<https://homelab.wlkr.ch/platform/authentik/#user-settings-flow>). A new application keys on `sub` instead. An existing one stays on `preferred_username`, because switching gives every account a new ID and orphans its data.

**Use `auth.k8s.wlkr.ch`**, Authentik's only hostname, for the discovery URI and the redirect alike: the `iss` claim is the name the token was issued through, and a client that mixes names fails every login — see [One hostname](<https://homelab.wlkr.ch/platform/authentik/#one-hostname>).

### 7\. Real secrets come from OpenBao

An `ExternalSecret` reading `kv/<app>/config`, with a comment at the top of the file naming what writes it. It and any `PushSecret` name the `openbao-apps` store, and `secrets.yaml` starts with an `external-secrets-vault` ServiceAccount at sync wave `-2`: the store logs in as it and reaches `kv/<namespace>/` only, so `<app>` is the namespace — see [Kubernetes auth](<https://homelab.wlkr.ch/platform/openbao/#kubernetes-auth>). The store admits only the namespaces listed in the platform's `cluster-secret-store.yaml`, so a new application's `ExternalSecret` and `PushSecret` fail until a platform pull request adds the namespace and `make bao-policies` runs. Random values — session keys, admin passwords, OIDC client pairs — come from a `Password` generator and a `PushSecret` at the end of the same `secrets.yaml`, at sync wave `-2` so they land before the `ExternalSecret` at `-1` — see [Generated secrets](<https://homelab.wlkr.ch/platform/openbao/#generated-secrets>). A value from an account outside the cluster, such as a model API key, is typed in with `make bao-secrets` in the platform repository, into a path of its own: a `bao kv put` replaces a path wholesale and would take the generated keys with it. Database passwords are neither, because CloudNativePG generates them (rule 3).

Share only OIDC fields at `kv/<app>/oidc`. A `PushSecret` copying an existing ID follows its source `ExternalSecret` at wave `0`.

Exception: the `claude-*` sessions' `ExternalSecret`s come from the chart and read `kv/claude-<session>/github`, the prefix of their own namespace; see [Claude agents → Secrets](<https://homelab-apps.wlkr.ch/claude-agents/index.md#secrets>).

### 8\. The shared `syncPolicy`

`automated` with `prune` and `selfHeal`, plus `retry` with a limit of 10 and a 30s backoff up to 5m, and `syncOptions` with `ServerSideApply=true`, copied from any sibling but the `claude-*` Applications, which leave the option out. ArgoCD never re-attempts a failed sync of the same revision without `retry`, and a workload that lands a minute before the platform resource it names would otherwise stay failed until someone ran `argocd app sync`. Server-side apply is what every platform Application uses, so the two repositories diff and apply the same way.

### 9\. Pods

- **No CPU limit**, as on the [platform](<https://homelab.wlkr.ch/platform/#resource-sizing>): a limit throttles the pod even on an idle node, and the request already ranks it under contention.
- **`automountServiceAccountToken: false`**, on the pod or its ServiceAccount, unless it calls the API server: an unused token is only a credential for whoever gets into the pod; see [Default ServiceAccount tokens](<https://homelab.wlkr.ch/platform/security-policies/#default-serviceaccount-tokens>).
- **A Job sets `activeDeadlineSeconds` and `ttlSecondsAfterFinished`**: a hung run otherwise holds its sync or skips the CronJob's next run, and a failed Job keeps `KubeJobFailed` firing after later runs succeed.
- **A Deployment lowers `revisionHistoryLimit`** below the default: superseded ReplicaSets keep their Trivy config-audit reports until garbage collection, so fewer kept means fewer stale findings.

## What you do not have to write

The platform handles all of this; adding your own is the usual mistake:

| You want | You write | The platform does |
| --- | --- | --- |
| A hostname | An `HTTPRoute` on `apps-gateway`, or on `infra-gateway` for LAN and VPN only, which admits named namespaces, so a platform pull request first | external-dns publishes the `apps-gateway` record to Route53 |
| HTTPS | Nothing | Each listener holds a wildcard certificate; see [Gateway API](<https://homelab.wlkr.ch/platform/gateway-api/#configuration>) |
| Storage | `storageClassName: rook-ceph-block` | Rook-Ceph replicates it three ways |
| Logs | Nothing | Alloy ships stdout to Loki |
| Backups of a PVC | Nothing | Velero snapshots it nightly; restoring is in [Backups & Recovery](<https://homelab.wlkr.ch/operations/backups/>) |
| Backups of a database | `backup.yaml` and a `plugins` entry (rule 3) | WAL archived continuously, a base backup nightly, to the database's own prefix of `offsite` |
| Metrics | A `ServiceMonitor` or `PodMonitor` | Prometheus scrapes it |
| Priority under memory pressure | Nothing for a service, `priorityClassName: batch` for a Job or CronJob | Services rank below the platform and above its monitoring; any other class is refused, see [Priority classes](<https://homelab.wlkr.ch/platform/#priority-classes>) |

## Writing an `HTTPRoute`

The API server fills in defaults for what a route leaves out, and ArgoCD reports every filled-in field as drift unless the platform tells it to look away, which covers less than you might expect:

| Write out | Because ArgoCD |
| --- | --- |
| `group: gateway.networking.k8s.io` and `kind: Gateway` on each `parentRefs` entry | ignores neither |
| Every rule's `matches`, the catch-all's `PathPrefix /` included, once a route has more than one rule | forgives a missing `matches` only on the first rule |

A route that leaves either out reports `OutOfSync` forever while working fine. Every `parentRefs` entry also names a `sectionName`, which picks the listener, and a listener pins one hostname pattern, so the wollbi sites name their own; the table is [Gateway API → Configuration](<https://homelab.wlkr.ch/platform/gateway-api/#configuration>).

Every route, on either Gateway, also carries a `ResponseHeaderModifier` that sets `Strict-Transport-Security`, `X-Content-Type-Options: nosniff` and `X-Frame-Options: SAMEORIGIN`; copy it from [`flowscape/httproute.yaml`](<https://github.com/JanWelker/homelab-apps/blob/main/flowscape/httproute.yaml>). It `set`s rather than `add`s, since the Authentik outpost already sends them and a duplicated frame header is invalid. HSTS names no `includeSubDomains` or `preload`, because other names under these domains are not served from here. A chart route takes it as `httpRoute.filters`, or is replaced by a plain one.

## Behind the Gateway

Traffic arrives from Cilium's Envoy, not the client, and TLS ends at the Gateway. Set the application's trusted-proxies and overwrite-protocol settings, or it sees the proxy's address, builds `http://` links and loops on the login redirect.

## Sync stuck on the database

The default-deny policy must allow the `cnpg-system` namespace to reach the database pod on port 8000, the instance manager's status endpoint the operator polls, and the policy must sit at sync wave `-2` with the namespace. Its `kube-apiserver` egress selects `cnpg.io/cluster: <cluster>`, not `cnpg.io/podRole: instance`: the operator's `join` and `initdb` Jobs carry `cnpg.io/jobRole` instead, and without the API they wait forever, so a new replica stays at `Creating a new replica`. At the default wave it lands after the `Cluster` at `-1`, and a wave that never finishes never applies the rule that would unblock it.

1. **Symptom.** Postgres serves the application and `kubectl get cluster` reads `1/1`, but the phase is `Instance Status Extraction Error: HTTP    communication issue`. The Application is `Synced` with health `Unknown` and every entry in `status.resources` lacks a health field: a genuinely unhealthy workload names the failing resource.

   ```text
   $ kubectl get application -n argocd <app> -o jsonpath='{.status.operationState.message}'
   waiting for healthy state of postgresql.cnpg.io/Cluster/<app>-db
   ```
2. **Confirm the drop** from the node running the database:

   ```bash
   pod="$(kubectl -n kube-system get pod -l k8s-app=cilium --field-selector spec.nodeName=<node> -o name)"
   kubectl -n kube-system exec "$pod" -c cilium-agent -- \
     hubble observe --verdict DROPPED --from-namespace cnpg-system --last 20
   ```
3. **Check which waves ran.** If `CiliumNetworkPolicy` is missing while `Cluster` reads `Running`, the policy is behind the thing it should unblock:

   ```bash
   kubectl get application -n argocd <app> \
     -o jsonpath='{range .status.operationState.syncResult.resources[*]}{.kind}{"\t"}{.hookPhase}{"\n"}{end}'
   ```
4. **Fix.** Put the policy at wave `-2`, then terminate the stuck operation, which never picks up the new revision on its own:

   ```bash
   argocd app terminate-op <app>
   ```

   The CLI login is [Argo CD → CLI access](<https://homelab.wlkr.ch/platform/argocd/#cli-access>). The next sync applies the policy first and the `Cluster` goes Healthy.

## Removing an application

Deleting the directory alone orphans everything: the generated Application has no resources finalizer, and Argo CD reads `Prune=false` off the live Namespace. Removal takes three merges, each synced before the next, then the backups are deleted by hand.

1. **Cascade.** Add the finalizer to `application.yaml` and drop `Prune=false` from `namespace.yaml`; the rule 4 test lets an application that carries the finalizer through.

   ```yaml
   metadata:
     finalizers:
       - resources-finalizer.argocd.argoproj.io
   ```
2. **Delete the directory**, its `docs/` page and its entries in `zensical.toml`, `docs/index.md` and `renovate.json`. The Namespace, its PVCs and the CloudNativePG `Cluster` go with it.

   ```bash
   kubectl get application -n argocd <app>; kubectl get namespace <app>   # both NotFound
   ```
3. **Remove the platform side** in `homelab`: the Authentik provider and application turn `state: absent`, and the outpost entry, the `ReferenceGrant` namespace, the outpost's egress rule, the OpenBao paths and any Tetragon or Trivy exception written for the application go, and its namespace leaves the `openbao-apps` list in `payload/platform/openbao/cluster-secret-store.yaml`, after which the operator runs `make bao-policies`. A later PR drops the `state: absent` entries once Authentik no longer has the objects.

   ```bash
   kubectl -n authentik exec deploy/authentik-worker -- ak shell -c \
     "from authentik.core.models import Application; print(Application.objects.filter(slug='<app>').count())"
   ```
4. **Delete the backups**, which nothing prunes and no merge covers: the database prefix in `offsite` here, and Velero's Kopia data per [Velero → Removing a deleted workload](<https://homelab.wlkr.ch/platform/velero/#removing-a-deleted-workload>). The prefix user's keys went with the namespace, so run the [Ceph S3 access](<https://homelab.wlkr.ch/operations/backups/#ceph-s3-access>) block, which takes the keys of `offsite-reader`, the bucket's owner. Owner deletion of another writer's objects still needs an isolated rehearsal against the deployed RGW version ([\#723](<https://github.com/JanWelker/homelab-apps/issues/723>)). Until it passes, retain the prefix; do not test permissions by deleting production backup objects. List the retained data:

   ```bash
   ceph_s3 s3 ls s3://offsite/<app>.db/ --recursive
   ```
