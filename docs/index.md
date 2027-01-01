---
description: "The applications running on the homelab cluster, how they get deployed, and what they all have in common."
---

# Homelab Applications

The applications the [homelab cluster](https://homelab.wlkr.ch/) exists to
run. The cluster itself is a
[separate repository](https://github.com/JanWelker/homelab) with
[its own documentation](https://homelab.wlkr.ch/); this site covers only what
runs on top. New to these terms: read
[Core Concepts](https://homelab.wlkr.ch/concepts/) first, then
[Conventions](conventions.md).

## Applications

| Application | URL | Storage | Database | Authentication |
| --- | --- | --- | --- | --- |
| [Claude agents](claude-agents.md) | `<session>.ssh.wlkr.ch` | One PVC per session: `$HOME`, clone and login | None | SSH public keys |
| [Dependency-Track](dependency-track.md) | [sbom.infra.k8s.wlkr.ch](https://sbom.infra.k8s.wlkr.ch) | A PVC for uploaded BOMs and mirrored feeds | CloudNativePG | Authentik OIDC |
| [Extractor admin UI](extractor-admin.md) | [extractor-admin.k8s.wlkr.ch](https://extractor-admin.k8s.wlkr.ch) | None | None | Authentik proxy |
| [Flowscape](flowscape.md) | [flowscape.k8s.wlkr.ch](https://flowscape.k8s.wlkr.ch) | None | None | Authentik proxy |
| [Knead Time](kneadtime.md) | [kneadtime.k8s.wlkr.ch](https://kneadtime.k8s.wlkr.ch/v1/vapid) | None | CloudNativePG | None; CORS admits kneadtime.pizza only |
| [OpenCloud](opencloud.md) | [cloud.infra.k8s.wlkr.ch](https://cloud.infra.k8s.wlkr.ch) | A PVC for the files, metadata and index | None | Authentik OIDC, web and native clients |
| [Shot Timer bridge](shot-bridge.md) | [shot.k8s.wlkr.ch](https://shot.k8s.wlkr.ch/healthz) | A PVC for the La Marzocco installation key | CloudNativePG | The bridge's own bearer key |
| [Umami](umami.md) | [analytics.k8s.wlkr.ch](https://analytics.k8s.wlkr.ch) | None | CloudNativePG | Authentik proxy, in front of its own login; the tracker paths are public |
| [Vaultwarden](vaultwarden.md) | [vaultwarden.infra.k8s.wlkr.ch](https://vaultwarden.infra.k8s.wlkr.ch) | A PVC for attachments and Sends | CloudNativePG | Authentik OIDC; the master password for the vault |
| [wlkr.ch](wlkr-ch.md) | [wlkr.ch](https://wlkr.ch) | None | None | None; public |
| [Wollbi Adventsfenster](advent-wollbi.md) | [advent.wollbi.ch](https://advent.wollbi.ch) | A PVC for uploads | CloudNativePG | Public; editors sign in on `/admin` over Authentik OIDC |
| [Wollbi-Fescht](fest-wollbi.md) | [fest.wollbi.ch](https://fest.wollbi.ch) | A PVC for uploads | CloudNativePG | Public; editors sign in on `/admin` over Authentik OIDC |

Dependency-Track, OpenCloud, Umami and Vaultwarden are upstream software a
fork can copy, and wlkr.ch is upstream nginx serving the owner's page; the rest run the repository owner's own images, some built
from private repositories.

## How a directory becomes an application

The `apps` ApplicationSet in the platform repository watches this one and
generates an ArgoCD Application from every `*/application.yaml` it finds.
Pushing a directory deploys an application; there is no list to register it in.

```text
homelab (platform)                    homelab-apps (this repository)
  Application argocd
    └── ApplicationSet platform
          └── Application workloads     ──▶  ApplicationSet apps
                                                └── one Application per directory
```

The platform names this repository in two places, the ApplicationSet's
`repoURL` and the `apps` project's `sourceRepos`, and never reads what is in
it; it does list workload namespaces by name for secrets, sign-in, the
outpost and `infra-gateway`, which a fork changes too (rules
[6](conventions.md#6-authentication-is-authentiks-not-the-applications) and
[7](conventions.md#7-real-secrets-come-from-openbao)). Nothing orders a workload after the platform it
uses: each Application syncs as soon as it exists and retries until the
Gateway, StorageClass or `ClusterSecretStore` it names is there — the
[sync policy](conventions.md#8-the-shared-syncpolicy) is the same one every
platform Application carries. Why the split exists is in
[GitOps Strategy](https://homelab.wlkr.ch/architecture/gitops/#workloads-live-in-a-second-repository).

## Authentication

Every browser login goes through
[Authentik](https://homelab.wlkr.ch/platform/authentik/): over OIDC where the
application speaks it, otherwise through the outpost, which in front of an
application's own login means signing in twice. The shapes, the API exception
and the one hostname are
[Conventions → rule 6](conventions.md#6-authentication-is-authentiks-not-the-applications).

## Adding one

Read [Conventions](conventions.md) first. The step-by-step is
[Adding a Workload](https://homelab.wlkr.ch/development/add-workload/) in the
platform documentation; an existing application directory is the template.
