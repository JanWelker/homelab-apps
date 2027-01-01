---
description: "wlkr.ch on the cluster: the owner's landing page, a static site in a ConfigMap served by the unprivileged nginx image at the domain apex."
---

# wlkr.ch

[wlkr.ch](https://wlkr.ch) is the owner's landing page: every public
repository with one sentence, a link to its source and, where one exists, to
the running application. It is plain HTML and CSS in a ConfigMap, served by
nginx's own unprivileged image, per
[Conventions → Official upstream sources only](conventions.md#2-official-upstream-sources-only).

## At a glance

| | |
| --- | --- |
| URL | [wlkr.ch](https://wlkr.ch) — public, no login |
| Authentication | None; there is nothing to sign in to |
| Storage | None |
| Database | None |
| Files | [`wlkr-ch/`](https://github.com/JanWelker/homelab-apps/tree/main/wlkr-ch) |

## Configuration

| Setting | Why |
| --- | --- |
| The site is a ConfigMap, not an image | Four small files change a few times a year; an image would need a repository, a build and a provenance entry to carry them |
| `wlkr-ch-site` is mounted as a directory | The kubelet swaps the files in place, so an edit is live about a minute after the sync without a rollout |
| The font is `binaryData` | A Latin subset of the `InterVariable.woff2` this repository vendors for its docs, so the page loads nothing from a third party; the command is under [Usage](#usage) |
| `Content-Security-Policy` in `default.conf` | `default-src 'none'` plus the page's own styles, font and icon, and [Umami](umami.md#usage)'s tracker and its send endpoint: no other script can run |
| `readOnlyRootFilesystem` with an `emptyDir` on `/tmp` | The unprivileged image keeps its pid file and temp paths there and writes nowhere else |
| More than one replica, spread over nodes | The page stays up through a node drain; it costs a few megabytes |
| `sectionName: https-apex` | The apex has a listener and certificate of its own, see [Gateway API](https://homelab.wlkr.ch/platform/gateway-api/#configuration); its DNS record is hand-made |
| No `ServiceMonitor` | nginx exposes no metrics without a sidecar; the probes and the Gateway's own metrics cover a static page |

### Network policy

The shape is
[Conventions → Ship a `CiliumNetworkPolicy`](conventions.md#5-ship-a-ciliumnetworkpolicy).

| Rule | Why |
| --- | --- |
| Ingress on 8080 from `ingress` | The Gateway reaches the pod directly; there is no outpost in front |
| No egress beyond the namespace | nginx serves files and dials nothing |

## Usage

Edit `index.html` or `style.css` in
[`wlkr-ch/site.yaml`](https://github.com/JanWelker/homelab-apps/blob/main/wlkr-ch/site.yaml)
and merge. A new repository is one `<article class="repo">` in its track.

Regenerating the font after `make fonts` moved the vendored file. The last
command prints the base64 that replaces the block under the `inter-latin.woff2`
key of `binaryData` in `site.yaml`, indented four spaces like the lines it
replaces; the `fold` and `sed` pair works with GNU and BSD tools alike:

```bash
uvx --from 'fonttools[woff]' pyftsubset docs/assets/fonts/InterVariable.woff2 \
  --unicodes="U+0020-007E,U+00A0-00FF,U+2013,U+2014,U+2018,U+2019,U+201C,U+201D,U+2026" \
  --layout-features='kern,liga,calt,ccmp,locl,mark,mkmk' --flavor=woff2 \
  --output-file=/tmp/inter-latin.woff2
base64 < /tmp/inter-latin.woff2 | tr -d '\n' | fold -w 76 | sed 's/^/    /'
```

## Health check

```bash
kubectl -n wlkr-ch get pods
curl -sI https://wlkr.ch/ | head -1
```

## Pitfalls

- **A change to `default.conf` needs a rollout.** nginx reads its
  configuration at start; only the site files are picked up in place. Bump
  the `wlkr.ch/nginx-config` annotation in `deployment.yaml` with it.
- **A character outside the subset falls back to the system font.** The font
  carries Latin-1 and common punctuation only.
