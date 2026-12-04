---
description: "Dependency-Track on the cluster: the official chart, an external CloudNativePG database, Authentik OIDC, and a nightly job that feeds it every SBOM Trivy Operator already produces."
---

# Dependency-Track

[Dependency-Track](https://dependencytrack.org/) keeps a software bill of
materials for every image the cluster runs and re-checks each one against the
vulnerability feeds every day, so a new CVE shows up against images that were
already scanned, not only the next time Trivy looks. Upstream publishes the
[`dependency-track` chart](https://github.com/DependencyTrack/helm-charts/tree/main/charts/dependency-track),
so this is that chart with an external database, per
[Conventions → Official upstream sources only](conventions.md#2-official-upstream-sources-only);
the network policy, the database and the upload job
come from a second source pointing at this repository.

The SBOMs are not generated here. The platform's
[Trivy Operator](https://homelab.wlkr.ch/platform/trivy-operator/) writes one
CycloneDX `SbomReport` per running container, and the [upload job](#sbom-upload)
hands them over once a night. Trivy answers what is in the images today;
Dependency-Track answers what changed, which images share a component, and
whether a policy holds across the portfolio.

## At a glance

| | |
| --- | --- |
| URL | [sbom.infra.k8s.wlkr.ch](https://sbom.infra.k8s.wlkr.ch), LAN and VPN only |
| Authentication | Authentik OIDC, code flow with PKCE; `admin` suspended, kept as break-glass |
| Storage | A PVC for uploaded BOM files and the mirrored feeds |
| Database | CloudNativePG `Cluster` `dependency-track-db` |
| Secrets | `kv/dependency-track/config` and `kv/dependency-track/sbom-upload` in OpenBao |
| Files | [`dependency-track/`](https://github.com/JanWelker/homelab-apps/tree/main/dependency-track) |

## Configuration

The chart values in `application.yaml` that are not defaults:

| Setting | Why |
| --- | --- |
| `database.existingSecret: dependency-track-db-app` | CloudNativePG's generated credentials carry the `username` and `password` keys the chart mounts as files; see [the contract](https://homelab.wlkr.ch/platform/cloudnative-pg/#the-contract). The JDBC URL names the `-rw` Service |
| `secretManagement.database.kek` from `dependency-track-config` | The key that encrypts every secret Dependency-Track stores in its database, API tokens for the feeds included. It must survive a rebuild, so it is generated into OpenBao, never by the chart. See [Secrets](#secrets) |
| `fileStorage.local.existingClaim` | The chart's own PVC carries only `helm.sh/resource-policy: keep`, which a prune ignores; `pvc.yaml` carries `Prune=false` like every other volume here |
| `DT_TELEMETRY_SUBMISSION_DEFAULT_ENABLED: "false"` | No phone-home. The property seeds the setting once, so it has to be off before the first start; the egress policy would drop the request anyway |
| `DT_OIDC_*` and the frontend's `OIDC_*` | Both halves must name the same issuer and client ID; the API server validates the ID token the browser obtained. `preferred_username` is Authentik's username claim, which is safe only while users cannot change it (see [Conventions → Authentication](conventions.md#6-authentication-is-authentiks-not-the-applications)); Dependency-Track also stores each account's first `sub` and refuses a later login under another, so a rename could only claim an account that has never logged in. `groups` arrives with the `profile` scope, so team membership follows Authentik's groups. See [OIDC](#oidc) |
| `apiServer.web.resources`, below upstream's advice | The JVM sizes its heap from the limit, and upstream's production advice is for a far larger portfolio than this cluster's |
| `dependency-track-db` resources and parameters | The largest database here, holding the vulnerability data; the request is the measured median and the limit 2.5x the peak, per the [platform rule](https://homelab.wlkr.ch/platform/#components). The parameters are upstream's [tuning recommendations](https://dependencytrack.github.io/docs/next/reference/configuration/database/#tuning-parameters) without a size-dependent trade-off |
| `serviceMonitor.namespace: dependency-track` | The chart defaults to the `monitoring` namespace, which the `apps` project may not write to. Prometheus reads it from here like every other application's |
| `httpRoute.enabled: false`; `httproute.yaml` on `infra-gateway`, not `apps-gateway` | The whole vulnerability portfolio sits behind one login, so it is not on the Internet; the upload job uses the Service, and only `apps-gateway` gets a public DNS record. Our route replaces the chart's, which takes no header filters, and sends `/api` to the API server and everything else to the frontend on one hostname, so the frontend's `API_BASE_URL` stays empty and the browser uses relative URLs |
| `apiServer.image.tag` and `frontend.image.tag` pinned by digest, though the chart derives both from its `appVersion` | A tag re-pushed upstream would otherwise change what runs without a commit, and Renovate sees a rebuild only through a digest. The chart and the two pins are one Renovate group, so a chart bump cannot leave a pod on the previous release. |
| `revisionHistoryLimit: 2` on both Deployments | Superseded ReplicaSets keep their Trivy config-audit reports until garbage collection; the chart keeps five |

### Network policy

Every rule in `dependency-track/networkpolicy.yaml`, and why it is there. The
shape is [Conventions → Ship a `CiliumNetworkPolicy`](conventions.md#5-ship-a-ciliumnetworkpolicy).

| Rule | Why |
| --- | --- |
| Ingress on 8080 from `ingress` | The Gateway reaches the API server and the frontend directly; the login is OIDC, so no outpost sits in front |
| Ingress from Prometheus on 9000 and 9187, `GET /metrics` only | The API server's management port and the database's exporter |
| Ingress from `cnpg-system` on 8000 | The operator polls the instance manager there; without the rule the `Cluster` never goes Healthy. See [Sync stuck on the database](conventions.md#sync-stuck-on-the-database) |
| Egress from the API server to Authentik | Discovery, the signing keys and the userinfo endpoint, on the public name, because the `iss` claim is that name |
| Egress from the API server to the feeds' names | The feeds the internal analyzer mirrors: NVD, OSV, GitHub Advisories, EPSS, and the CISA and ENISA known-exploited lists (ENISA publishes on GitHub). GitHub stays off until a token is entered in the UI; the rule is there so entering one is the only step |
| Egress from the API server to the package registries' names | The registries Dependency-Track asks for the latest version of a component, for the ecosystems the images here contain. The other default repositories are disabled at [first login](#first-login) rather than allowed |
| Egress from the upload job to `kube-apiserver` | It lists the `SbomReport` objects; the API it posts to is in the namespace |
| Egress from the database's pods to `kube-apiserver` | The instance manager reports its status there, and its liveness check fails otherwise; the operator's join and initdb Jobs read the `Cluster` before they start, see [Sync stuck on the database](conventions.md#sync-stuck-on-the-database) |

### SBOM upload

`sbom-upload.yaml` is a CronJob, a ConfigMap holding the script, and a
ServiceAccount. Nightly, on the CronJob's `schedule`, it lists every
`SbomReport` in the cluster and sends
each distinct image that is running, once, to `PUT /api/v1/bom` with
`autoCreate`.

| Detail | Why |
| --- | --- |
| Project name is the image reference without its tag, version is the tag | A project's version history is then Renovate's bump history, and two namespaces running the same image share one project |
| Namespaces become `namespace:<name>` tags on the project | Where a finding runs is the first question when it fires |
| Reports owned by a ReplicaSet scaled to zero are skipped | A report outlives its workload until the ReplicaSet is garbage-collected, and a superseded revision is not part of what runs. If the platform's grant lacks `replicasets`, the job says so and uploads everything |
| Reports owned by a finished Job, or by a Job that no longer exists, are skipped | Rook keeps its finished `osd-prepare` Jobs and their reports for weeks, and a report without an owner is never collected; neither image runs. A CronJob's runs are reported as the CronJob and stay. Without `jobs` in the grant the job says so and uploads them |
| `isLatest` goes to the highest version that is running | Two versions of one image can run at once, and the flag otherwise lands on whichever was uploaded last |
| Two digests under one tag are one upload | They are one project version; the namespaces of both become its tags |
| Reads `report.components` from the report, unchanged | Trivy Operator already writes CycloneDX; Dependency-Track accepts the same document, `specVersion` 1.7 included |
| The `ClusterRole` that lets it list reports, ReplicaSets and Jobs is the platform's | The `apps` project may not create cluster-scoped RBAC, and who may read Trivy's findings is the platform's call. It is `sbom-readers.yaml` next to the operator in the homelab repository |
| The API key is `optional` on the container, and its `ExternalSecret` is at sync wave 1 | A missing Secret would leave the pod in `CreateContainerConfigError`, and a `Forbid` CronJob never runs again behind a Job that never finishes; the script exits 1 with the reason instead. The wave is the same argument one level up: this is the one secret only a running Dependency-Track can issue, so it is fetched after the application, never in a wave that gates it. |
| Runs before the platform's [`findings-history`](https://homelab.wlkr.ch/platform/trivy-operator/#history) job | Both read the same reports; neither depends on the other |
| `activeDeadlineSeconds` ends the Job before `findings-history` starts | `concurrencyPolicy: Forbid` never starts tonight's run behind one still hanging on a request, and the later job reads the same reports; a run that overran is killed in time for both |

### Analyses

`analyses.json` in the same ConfigMap carries the triage's dispositions:
per rule a project (a list, or `*` for all), advisories, a component, a
state, justification, response and the reason. The job records them as
analyses after the uploads.

| Detail | Why |
| --- | --- |
| The job records them, not a person | An analysis belongs to one project version, so every new tag of the image arrives with the finding open again |
| A rule names the component by PURL without its version | The version moves with the image; the name is what collides |
| `FALSE_POSITIVE` and `NOT_AFFECTED` are suppressed, the rest stay visible | Unaudited then means unread, and a finding that waits on a release keeps counting |
| An unchanged analysis is recorded again each night | Dependency-Track writes no audit trail and no notification for it |
| A finding raised by tonight's upload is analysed tomorrow | Dependency-Track analyses a BOM after it has accepted it, and the job does not wait |
| Without `VULNERABILITY_ANALYSIS_UPDATE` the job says so and succeeds | The uploads are what the job is for |

### Retired projects

A project the job created and did not upload in a run is marked inactive,
since its image no longer runs. Administration → Configuration →
Maintenance then deletes it: retention there only ever acts on inactive
projects.

| Detail | Why |
| --- | --- |
| Only after a run with no failed upload and no skipped report | A run that found nothing to upload would retire the portfolio |
| Only projects with a `namespace:` tag | That is the job's mark; a project created by hand is not the job's to retire |
| Every upload asks for an active project | An image that runs again after a rollback is part of the portfolio again |
| Without `PORTFOLIO_MANAGEMENT_UPDATE` the job says so and succeeds | The uploads are what the job is for |

### OIDC

The provider's blueprint is in the platform repository, per
[Conventions → Authentication](conventions.md#6-authentication-is-authentiks-not-the-applications).
What the workload side has to match:

| Provider setting | Why |
| --- | --- |
| `client_type: public`, no `client_secret` | The frontend is a browser application and authenticates with authorization code plus PKCE; there is nowhere to keep a secret and the API server only validates the resulting ID token |
| `redirect_uris` ends in `/static/oidc-callback.html` | The page the frontend ships for the return leg |
| `client_id` from `!Env` | Authentik reads it from its own `ExternalSecret` on `kv/dependency-track/config`, the same value both Deployments read |
| A `dependency-track-admins` group | Mapped to the `Administrators` team, so the `groups` claim is what grants admin, in the shape [ArgoCD and Grafana](https://homelab.wlkr.ch/platform/authentik/#groups-and-roles) already use. The blueprint declares the group because it is the contract; who is in it stays in Authentik and out of Git |

The issuer is `https://auth.k8s.wlkr.ch/application/o/dependency-track/`,
trailing slash included: Dependency-Track compares the discovered issuer
with the configured one character for character, and Authentik's carries
the slash. Use `auth.k8s.wlkr.ch`, Authentik's only hostname; see
[One hostname](https://homelab.wlkr.ch/platform/authentik/#one-hostname).

### Secrets

Two paths. `kv/dependency-track/config` is written once by the `PushSecret`
in `secrets.yaml` and never overwritten — see [Generated secrets](https://homelab.wlkr.ch/platform/openbao/#generated-secrets); its template turns 32
generated characters into the base64 the chart wants for `kek`.
`kv/dependency-track/sbom-upload` is written by `make bao-secrets` in the
platform repository.

| Path | Key | Read by |
| --- | --- | --- |
| `kv/dependency-track/config` | `kek` | The API server, as the key encryption key for the secrets it stores |
| `kv/dependency-track/config` | `oidc-client-id` | The API server, the frontend **and** Authentik, through two `ExternalSecret`s |
| `kv/dependency-track/sbom-upload` | `api-key` | The upload job |

The API key is its own path because Dependency-Track issues it, after the
first start, and a `bao kv put` replaces a path wholesale: writing it later
into the first path would have deleted the KEK. The database password is not here; CloudNativePG generates it.

## Usage

### First login

The first start seeds `admin` with the password `admin` and asks for a new
one. The account stays as break-glass, suspended once OIDC works; everything
after is Authentik.

1. Add yourself to `dependency-track-admins` in Authentik. The blueprint
   creates the group; the mapping to the `Administrators` team is under
   Administration → Access Management → OpenID Connect Groups; team
   synchronization grants it on the next login.

    !!! danger "A team with no mapped group is emptied at every login"
        `synchronizeTeamMembership` removes an OIDC user from every team
        that has no mapped OpenID Connect group, so adding someone to a team
        by hand holds only until they log in again. The mapping, not the
        membership, is what lasts.
2. Administration → Access Management → Teams: a team `sbom-upload` with the
   `BOM_UPLOAD`, `PROJECT_CREATION_UPLOAD`, `VIEW_PORTFOLIO`,
   `VULNERABILITY_ANALYSIS_UPDATE` and `PORTFOLIO_MANAGEMENT_UPDATE`
   permissions, and an API key on
   it. `make bao-secrets` in the platform repository writes it to
   `kv/dependency-track/sbom-upload`; the job picks it up at its next run,
   or sooner:

    ```bash
    kubectl -n dependency-track create job --from=cronjob/sbom-upload sbom-upload-now
    kubectl -n dependency-track logs job/sbom-upload-now
    ```

3. Administration → Vulnerability Sources: OSV is off by default. Enable it
   with the `Debian`, `Alpine`, `Go`, `npm`, `PyPI`, `Maven`, `NuGet`,
   `crates.io` and `RubyGems` ecosystems; NVD and EPSS are on already.
   GitHub Advisories needs a token.

    !!! warning "Without OSV the portfolio has components and no findings"
        NVD describes what a vulnerability affects as a CPE, and the internal
        analyzer skips any component without one. Trivy's SBOMs are mostly
        operating-system and language packages, which carry a PURL and no
        CPE, so NVD alone matches almost nothing here however many hundred
        thousand advisories it has mirrored. OSV and GitHub Advisories are
        the ones that match on PURL. A full portfolio reporting zero
        vulnerabilities is this, not a clean estate.

    OSV mirrors at 03:00 and NVD at 04:00, so findings appear the morning
    after the source is switched on, not the minute it is.
4. Administration → Configuration → Maintenance: enable inactive project
   deletion, by versions. Without it a [retired](#retired-projects) project
   stays forever.
5. Administration → Repositories: disable the repositories the
   [egress policy](#network-policy) does not allow, or every analysis logs a
   failed lookup for them.
6. Log in through Authentik as a member of `dependency-track-admins`, then
   Administration → Access Management → Managed Users → `admin`: tick
   Suspended. Dependency-Track has no second factor
   for managed users, so an active `admin` is an administrator login with a
   password alone.

    With Authentik down there is no UI to lift the suspension, so the
    break-glass login starts in the database; tick Suspended again once OIDC
    is back:

    ```bash
    kubectl -n dependency-track exec -c postgres "$(kubectl -n dependency-track get pod \
      -l cnpg.io/cluster=dependency-track-db,cnpg.io/instanceRole=primary -o name)" -- \
      psql -d dtrack -c "UPDATE \"USER\" SET \"SUSPENDED\" = false WHERE \"USERNAME\" = 'admin'"
    ```

### Reading it

The portfolio is one project per image; the `namespace:` tags say where it
runs. A vulnerability's Affected Projects view is the cross-image question
Trivy's per-container reports cannot answer directly. The same objects are
in the API, with `$KEY` an API key of a team created under Administration →
Access Management → Teams, or the upload job's:

```bash
KEY="$(kubectl -n dependency-track get secret sbom-upload -o jsonpath='{.data.api-key}' | base64 -d)"

# Every project and its version, newest upload first
curl -s -H "X-Api-Key: $KEY" "https://sbom.infra.k8s.wlkr.ch/api/v1/project?sortName=lastBomImport&sortOrder=desc" \
  | jq -r '.[] | [.name, .version, .lastBomImport] | @tsv'

# Findings for one project; /finding/ needs VIEW_VULNERABILITY, which the job's team lacks
curl -s -H "X-Api-Key: $KEY" "https://sbom.infra.k8s.wlkr.ch/api/v1/vulnerability/project/<uuid>?pageSize=5000" \
  | jq -r '.[] | . as $v | .components[] | [$v.severity, $v.vulnId, .purl] | @tsv'

# Portfolio totals per day, with the per-project average the chart does not show
curl -s -H "X-Api-Key: $KEY" "https://sbom.infra.k8s.wlkr.ch/api/v1/metrics/portfolio/60/days" \
  | jq -r '.[] | select(.projects > 0) | [(.firstOccurrence / 1000 | strftime("%F")), .projects, .vulnerabilities, (.vulnerabilities / .projects | floor)] | @tsv'
```

The Dashboard's Portfolio Vulnerabilities chart rarely goes down, however
current the images are:

| Behaviour | Why |
| --- | --- |
| It sums findings over every active project | It grows with the number of images that run; the per-project average is the trend that shows patching |
| One advisory counts once per image that contains the component | A Go standard library advisory lands in every image built with an affected Go version |
| A bump clears findings while new advisories add them | Go's security releases add advisories against every binary built with an older toolchain, so third-party images only lose them when upstream rebuilds |
| Most findings are Unassigned | They come from the Go vulnerability database (`GO-` ids via OSV), which publishes no severity; they are real, but neither Trivy nor Dependency-Track checks whether the vulnerable code is reachable |

## Health check

```bash
kubectl -n dependency-track get pods,cronjob
kubectl -n dependency-track get cluster dependency-track-db
curl -s https://sbom.infra.k8s.wlkr.ch/api/version | jq .version
```

The database should report `Cluster in healthy state`, the version endpoint
answers without a login, and the last `sbom-upload` job should have
succeeded with its closing line of images uploaded, failed, reports skipped,
superseded revisions and finished Jobs, the first three of which should read `0`. In the
UI, the Dashboard's portfolio count should match the images number.

## Pitfalls

!!! warning "The KEK is the database"
    Every secret Dependency-Track stores, feed tokens and notification
    credentials among them, is encrypted with the key in
    `kv/dependency-track/config`. Deleting that path makes the `PushSecret`
    write a new key and leaves the database unreadable in those places. A
    restore of the database is only a restore together with the key.

- **A login that fails on `iss`** is a mismatch between the issuer in
  `application.yaml` and Authentik's, usually the trailing slash. The value
  is written twice there, as `DT_OIDC_ISSUER` and the frontend's
  `OIDC_ISSUER`; change both.
- **A first login that lands nowhere** is a user with no team. Provisioning
  creates the account; the group mapping in [First login](#first-login) is
  what grants it anything.
- **A job that reports `no API key yet`** is the [first-login](#first-login)
  step not done, or the `ExternalSecret` not refreshed since it was; the
  Secret carries a `data-hash` annotation that moves when the value does.
- **A sync that fails at the `sbom-upload` `ExternalSecret`** with `could
  not get secret data from provider` is `kv/dependency-track/sbom-upload`
  missing entirely. Run `make bao-secrets` in the platform repository, which
  writes the path empty when there is no key yet. It sits at wave 1, so
  Dependency-Track itself is up, only the job's key is not.
- **A KEV mirror that fails with 404** is a feed URL that moved upstream.
  The URLs live in the database under Administration → KEV Sources, and an
  upgrade does not change them
  ([5.2.2 upgrade guide](https://dependencytrack.github.io/docs/next/guides/upgrading/v5.2.2/)).
- **Old image versions pile up as projects** when inactive project
  deletion is off under Maintenance, or the team lacks the permission to
  [retire](#retired-projects) them. The job never deletes.
