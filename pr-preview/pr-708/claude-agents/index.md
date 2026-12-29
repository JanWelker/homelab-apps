# Claude agents

Each session is a coding agent that keeps running when the laptop is closed: a pod with `sshd`, a Rex or tmux session and a volume, reached at `<session>.ssh.wlkr.ch`. The agent is the session's harness module: Claude Code, which is also driven from the Claude apps through Remote Control, or the [OpenCode](<#opencode>) server, as on `claude-homelab`. The image and the Helm chart are the user's own, built in the [`agent-mooring`](<https://github.com/JanWelker/agent-mooring>) repository, which [Conventions → Official upstream sources only](<https://homelab-apps.wlkr.ch/conventions/index.md#2-official-upstream-sources-only>) allows for the same reason as the Flowscape image. This repository holds one directory per session; the `claude-<session>` namespace itself is the platform's.

## At a glance

|  |  |
| --- | --- |
| Hostname | `<session>.ssh.wlkr.ch`, a passthrough `TLSRoute` on `apps-gateway` that the chart renders; external-dns publishes it |
| Authentication | SSH public keys only; no password, no root |
| Storage | One PVC per session: `$HOME`, the clone, the Claude login and the conversation history |
| Database | None |
| Namespace | `claude-<session>`, one per session, declared in the platform repository |
| Secrets | `kv/claude-<session>/github`, and `kv/claude-<session>/argocd` where `modules.argocd.enabled`, in OpenBao |
| Files | One `claude-<session>/` per session, see [Sessions](<#sessions>) |

## Configuration

| Setting | Why |
| --- | --- |
| Each session is its own namespace, and an Application on the OCI chart plus a directory source for what the chart does not render | A session's token, host name and network reach are its own, so another session's pod or `ExternalSecret` gets none of them. The platform refuses a `claude-*` namespace from this repository ([Security Policies](<https://homelab.wlkr.ch/platform/security-policies/#agent-rbac>)), so a new session starts with a platform pull request and removing one cannot prune another's volume |
| Only the directory source has a `directory.exclude` | `exclude` filters a Git directory source. An OCI chart has none, so there is nothing for `application.yaml` to be excluded from |
| The namespace enforces `restricted` | The image runs as uid 1000 with every capability dropped and a read-only root filesystem |
| `secrets.yaml` holds `external-secrets-vault`, the identity the `openbao-apps` store logs in as | The store then reaches `kv/claude-<session>/` and no other prefix; it grants create, read and update there, so an `ExternalSecret` or `PushSecret` in the namespace could rewrite the session's token. The pod itself has no login to the store |
| `claude-reader` and `claude-writer` are created in `claude-homelab` with `automountServiceAccountToken: false` | The platform binds both to the read ClusterRole cluster-wide and the write role nowhere ([Agent RBAC](<https://homelab.wlkr.ch/platform/security-policies/#agent-rbac>)). A pod gets a token only by setting `rbac.access`, which keeps the choice visible in the session's own file |
| `rbac.access` | The cluster session investigates as `claude-reader`. Keep contributions and deployment authority outside the diagnostic session |
| `modules.argocd.enabled`, per session | On for the cluster session only. Lets the agent read applications with the `claude` account's token instead of guessing from the Git side. The platform binds that account to `role:readonly`, so it cannot sync. Through `argo-grpc` it also needs the `homelab-session` rule to the server pod; the chart's name rule alone gets a 403 ([agent-mooring\#3](<https://github.com/JanWelker/agent-mooring/issues/3>)) |
| `modules.repos.list` set per session, with `modules.github` | Clones each repository once into `$HOME` and creates the GitHub token `ExternalSecret`; one token covers the list. Without the `repos`, `skills` and `github` modules there is no clone, no token and no GitHub egress |
| `modules.skills.repo: JanWelker/claude-skills` | Read-only checkout of the laptop's shared skills, refreshed at startup |
| `modules.rex.enabled: true` on `claude-homelab` | Rex opens `main` over SSH. On a cold start the fetch container downloads the pinned build from `blob.superlogical.com`, which redirects to `dl.superlogical.com`. Both need HTTPS or the pod stays in Init. |
| `modules.openappa.enabled: false` on `claude-homelab` | Off: on start the pod removes OpenAPPA's hooks, MCP server and skill and runs plain `claude`. `modules.openappa.policy` keeps the last tuned policy, so turning it back on starts from there. When on: the session reads cluster state, secrets paths and private repositories and can push and post to GitHub. [OpenAPPA](<https://openappa.com>) checks each tool call against what the session has read, so private data does not flow to public sinks. Only the main session (and its Remote Control) runs under `clappa`; ACP and hand-started `claude` are not gated. Tune the policy with `/appa-guide` in the session, then copy it into `appa.policy` with the `appa-sync` skill: the pod installs that file over `~/.config/appa/appa.toml` on every start, so a change made only on the PVC lasts until the next restart |
| `modules.opencode.enabled: true` on `claude-homelab`, `modules.claude-code.enabled: false` | The chart runs one harness per session. The pod and both workers run the OpenCode server in `main` and no Claude Code, so no Remote Control and none of Claude Code's push and merge deny rules. See [OpenCode](<#opencode>) |
| `modules.opencode.https.enabled: true` | The server answers at `https://homelab.ssh.wlkr.ch` without an SSH port forward: the TLS sidecar passes a connection on to it unless it opens as SSH. No second host name, certificate or route. The listener is on the public Gateway, so the server's password is then the only control; it is 256 random bits on the volume and is read over SSH |
| `modules.egm.enabled: false` on `claude-homelab` | Off while the harness is OpenCode: the plugin needs `claude-code`. When on: the [Elephant-Goldfish Model](<https://egm.dev>) plugin (`/egm:egm-brainstorm`, `/egm:egm-draft`, `/egm:egm-review`, `/egm:egm-drift-report`) for designing changes and reviewing them with fresh-context subagents. The pod installs the release the image pins on start, so the version moves with the chart |
| `extraEgress` per session | Adds approved destinations to the [network policy](<#network-policy>) without changing the chart |
| `extraEnv` sets `DISABLE_TELEMETRY` | The Claude Code that OpenCode starts for an Anthropic model reports usage metrics to Datadog, a name the [network policy](<#network-policy>) leaves out; switched off at the source, the reports are not attempted and do not fill the drop log. The switch also stops feature-flag evaluation, which [Remote Control needs](<https://code.claude.com/docs/en/data-usage#telemetry-services>), so remove it before going back to the `claude-code` harness |
| `targetRevision` is the chart and image version | From 1.0 the chart version is the image version, and its packaged values pin the image by digest, so a re-pushed tag cannot change a running session. Claude Code is fetched and verified at pod start in the version of `modules.claude-code.version`, by default the one the chart release was tested with |
| `persistence.existingClaim: claude-homelab`, declared in `pvc.yaml` | The home volume of the 0.x release, which the 1.0 chart no longer renders; `pvc.yaml` keeps it in Git with `Prune=false,Delete=false`. The 1.0 chart names its objects `mooring-<session>`; the claim keeps the old name, so the repositories, the login and the SSH host keys carry over |
| `workers.names` on `claude-homelab` | Each [worker](<#workers>) has a separate pod with the session's tools, tokens and ServiceAccount. |
| TLS ends in a proxy sidecar from the same image, with a per-session `Certificate` | Cilium's Gateway only passes `TLSRoute` traffic through, it cannot terminate it; sshd itself listens on loopback only |
| `resources` in each session's values | The request covers a session's measured p95, so busy sessions do not stack on one worker. The limit leaves room for builds and subagents |
| `ssh.authorizedKeys` holds one key per session, used for nothing else | The listener is on the public Gateway, so a key is a login from the Internet; a leaked key opens its own session only, with every token that session holds. Public keys are not secret; the private ones are guarded like the laptop itself |

### Sessions

| Session | Repositories | Cluster access | Why it is its own session |
| --- | --- | --- | --- |
| [`homelab`](<https://github.com/JanWelker/homelab-apps/tree/main/claude-homelab>) | See `modules.repos.list` | read, Argo CD, Prometheus, Loki, Hubble, OpenBao | Diagnose both sides of a rollout |

### Network policy

Every rule in `claude-<session>/networkpolicy.yaml`, and why it is there. The shape is [Conventions → Ship a `CiliumNetworkPolicy`](<https://homelab-apps.wlkr.ch/conventions/index.md#5-ship-a-ciliumnetworkpolicy>); rollout and debugging are in [Security Policies](<https://homelab.wlkr.ch/platform/security-policies/#network-policies>). The chart renders the session and worker policies from the enabled modules and [`extraEgress`](<https://github.com/JanWelker/homelab-apps/blob/main/claude-homelab/application.yaml>). The activator has a separate policy.

| Rule | Why |
| --- | --- |
| Ingress on 2222 from the `ingress` entity | The Gateway passes the TLS stream through by SNI to the pod's TLS sidecar, so the Gateway is the only way in |
| Ingress on 2222 from `host` and `remote-node` | The kubelet's probes, the pair every policy names ([Conventions → rule 5](<https://homelab-apps.wlkr.ch/conventions/index.md#5-ship-a-ciliumnetworkpolicy>)). The only network probe is the TLS sidecar's; the agent's probes run inside the container, so no other port is open to the nodes |
| Ingress and egress within the namespace | The chart's pod and its sidecar; no other session shares it |
| Default egress to the namespace only | A session reaches nothing else unless its own policy says so. Those names (the Claude API, GitHub when `repos` or `skills.repo` is set, the Argo CD server) are the agent's reach, so adding one is reviewed like a firewall change |
| Public destinations | The homelab session can verify the agent image's Wolfi packages and pinned Claude Code release, and render the Dependency-Track and cert-manager charts for manifest checks. It can also fetch documentation, Go modules, Python packages, tool releases, Playwright browsers, GitHub archives and Actions results. Hostname rules cannot limit access to one storage bucket or distinguish sites sharing an IP address. |
| `usage-metrics`: ingress from Prometheus | Opens only the metrics port on the session and workers. The existing same-namespace rule still applies |
| `homelab-session`: Prometheus, Loki, Hubble Relay, the Argo CD server and OpenBao | The APIs the session diagnoses with; each service's own policy admits the session in the platform repository. The Argo CD server pod is needed for `argo-grpc` too, because the Gateway checks the caller's egress against the backend |

## Usage

### SSH config

One block covers every session, because the hostname is the only thing that differs:

```text
Host *.ssh.wlkr.ch
  User agent
  ProxyCommand openssl s_client -quiet -verify_return_error -servername %h -connect %h:443
```

`sshd` admits only the user `agent`. Add the per-session `Host` block from [SSH keys](<#ssh-keys>). A tmux session attaches with `ssh <session>.ssh.wlkr.ch`. Rex has no in-terminal attach: `rex hosts add <session> ssh://agent@<session>.ssh.wlkr.ch` once, then open `main` from a Rex client; a plain `ssh` gets a shell. With a command, `ssh homelab.ssh.wlkr.ch <command>` runs it directly, so `scp` and `rsync` work.

### SSH keys

One key pair per session, generated on the laptop and used for nothing else, so one leaked key opens one session:

1. `ssh-keygen -t ed25519 -f ~/.ssh/claude-<session> -C claude-<session>`.
2. Put the content of `~/.ssh/claude-<session>.pub` into that session's `ssh.authorizedKeys`, replacing any other line, and merge.
3. Above the `Host *.ssh.wlkr.ch` block of `~/.ssh/config`:

   ```text
   Host <session>.ssh.wlkr.ch
     IdentityFile ~/.ssh/claude-<session>
     IdentitiesOnly yes
   ```

### First login

Once per session, after the first start:

1. Open `main` (see [SSH config](<#ssh-config>)).
2. Claude Code asks how to log in: pick **Claude account with subscription** and finish the browser flow.

The login lives on the volume and survives restarts. Remote Control is on for every session through the managed settings the chart renders into the session's ConfigMap; the session appears in the Claude apps as `claude-<session>`.

### OpenCode

`claude-homelab` runs the OpenCode server instead of Claude Code. Work from an OpenCode client on the laptop; the password and a pairing link come over SSH:

```bash
# A one-time link for a browser or the desktop app
ssh homelab.ssh.wlkr.ch opencode pair --url https://homelab.ssh.wlkr.ch
# The terminal client
OPENCODE_PASSWORD="$(ssh homelab.ssh.wlkr.ch opencode service get password)" \
  opencode --server https://homelab.ssh.wlkr.ch
```

A worker has its own server and password at `https://<worker>.ssh.wlkr.ch`. A worker whose agent works is not stopped as idle, with no client connected.

Sign in to a model provider once per volume with `opencode auth login` in a shell of the pod. The chart allows OpenCode's own hosts; a provider's hosts go in `extraEgress`: the API and the OAuth token host for Anthropic, and for OpenAI also `chatgpt.com`, which serves a ChatGPT subscription. The module's [README](<https://github.com/JanWelker/agent-mooring/blob/main/modules/opencode/README.md>) has the rest.

### Workers

Add `magni.ssh.wlkr.ch` and `modi.ssh.wlkr.ch` to the homelab key's `Host` line in your workstation's [SSH config](<#ssh-config>). The workers inherit the session's authorized keys. The session pod has no dispatch key.

`ssh magni.ssh.wlkr.ch` wakes the worker and waits for its shell. Each worker has its own home volume, [first login](<#first-login>) and clones.

A worker stays up while a connection is open or Claude Code is in a turn. A build left running in a shell after the connection closed does not keep it up. A new worker name is added to `workers.names` and to the `workers` list of both admission policies in the platform repository ([Route hostnames](<https://homelab.wlkr.ch/platform/gateway-api/#route-hostnames>)).

### Usage metrics

Enable `modules.opencode.usageMetrics.enabled` in `claude-homelab` only after the pinned chart supports it. An older schema rejects the setting and blocks the entire sync.

The [AI subscriptions dashboard](<https://monitoring.infra.k8s.wlkr.ch/d/ai-subscriptions>) uses the latest account reading for each window across running pods. Use the same account for each provider on every pod. Claude updates on replies that report limits. OpenAI token sharing needs a [manual reading](<https://github.com/JanWelker/agent-mooring/blob/main/modules/opencode/README.md#usage-metrics>) on the main pod if the provider shows the percentage used and reset time.

**Model activity** ranks OpenCode steps and output tokens for both providers. It excludes sleeping workers and activity in other clients. Prometheus [scrapes](<https://homelab.wlkr.ch/platform/monitoring/#scrape-targets>) the `mooring_*` gauges directly from the pods. Anyone with datasource access can see these aggregates.

### Secrets

None is generated: each comes from an account outside the cluster. In the platform repository, `make claude-session-pat SESSION=<session>` writes a session's token and `make bao-secrets` the Argo CD one. Both are read through the `openbao-apps` store (`secrets.externalSecrets.store` in each session's values) as the session's own namespace, which reaches `kv/claude-<session>/` and nothing else — see [Kubernetes auth](<https://homelab.wlkr.ch/platform/openbao/#kubernetes-auth>).

| Path | Key | Read as |
| --- | --- | --- |
| `kv/claude-<session>/github` | `token` | `GH_TOKEN`: the fine-grained token for that session's repositories and `skills.repo`. Only when either is set |
| `kv/claude-<session>/argocd` | `token` | A separate [Argo CD agent token](<https://homelab.wlkr.ch/platform/argocd/#agent-account>) per session. Only when `argocd.enabled` |

A rotated token needs no pod restart: the chart mounts both as files and the `gh`, `git` and `argocd` wrappers read them on every call. The `ExternalSecret` refreshes hourly, so force-sync it for an immediate switch; a login shell opened before keeps the old `GH_TOKEN` in its environment.

### Creating the GitHub token

A fine-grained personal access token, one per session, so a leak costs that session's repositories and the shared skills only:

1. GitHub → Settings → Developer settings → Fine-grained tokens → Generate. A session that gains a repository keeps its token: edit it and add the repository.
2. Resource owner `JanWelker`; **Only select repositories**, and pick the session's `repos` plus `claude-skills`.
3. Repository permissions:

   | Permission | Access | Why |
   | --- | --- | --- |
   | Contents | Read | Clone and fetch |
   | Pull requests | Read | Inspect changes |
   | Actions, Checks, Commit statuses | Read | `gh run` and `gh pr checks` |
   | Metadata | Read | Mandatory, added automatically |

   Leave workflow and write permissions off. Use a separate contributor identity outside the session to propose changes; the owner merges them.
4. Set an expiry and put the date in a calendar: the session reports an expired token only at its next start, and tokens created on the same day expire together.
5. Put the token into `kv/claude-<session>/github` (see above).

### Adding a session

1. In the platform repository, add `claude-<session>` as a Namespace in `pod-security.yaml` and to the `openbao-apps` list in `cluster-secret-store.yaml`; after the merge run `make bao-policies`.
2. Create the token and write it to OpenBao (`make claude-session-pat`), so the `ExternalSecret` resolves on the first sync.
3. Copy `claude-homelab/` to `claude-<session>/` without the legacy `pvc.yaml` or `serviceaccounts.yaml`. Update the name in `secrets.yaml` and `networkpolicy.yaml`.
4. In `application.yaml`, change `metadata.name`, `session`, `modules.repos.list`, the access toggles, `extraEgress`, `persistence.existingClaim` (drop it for a new session), the `remoteKey` paths, the directory source's `path` and `destination.namespace`, keep `modules.skills.repo`, and put the session's own key into `ssh.authorizedKeys` (see [SSH keys](<#ssh-keys>)).
5. Update `SESSIONS` in `tests/test_conventions.py` and [Sessions](<#sessions>). Merge. It answers at `<session>.ssh.wlkr.ch` once the Application is Healthy; then do the [first login](<#first-login>).

### Removing a session

1. Remove `claude-<session>/`, its `SESSIONS` entry in `tests/test_conventions.py` and its [Sessions](<#sessions>) row, then merge.
2. The ApplicationSet preserves resources, so delete them by hand: `kubectl -n claude-<session> delete all,configmap,externalsecret,certificate,secret,tlsroute,ciliumnetworkpolicy,serviceaccount --all`; `pvc` is left out.
3. The volume is kept on purpose (`helm.sh/resource-policy: keep`). Delete `pvc/claude-<session>` once nothing on it is needed.
4. Remove the token: `make claude-session-pat SESSION=<session> DELETE=1` in the platform repository, and revoke it on GitHub.
5. In the platform repository, remove the Namespace and the `openbao-apps` entry and merge. The Namespace has `Prune=false`: delete it after step 3, once the `security` Application runs that commit, or Argo recreates it. Then run `make bao-policies`.

### Sessions without a repository

Leave the `repos`, `skills` and `github` modules off. The pod then has no clone, no GitHub token and no GitHub egress, and the `kv/claude-<session>/github` path is not read. Use it for a scratch session that only needs the Claude API.

### ACP from Zed

Set `acp.enabled: true` in the session's values. Zed then starts the agent over the same SSH connection (`ssh <session>.ssh.wlkr.ch claude-code-acp`), which works because a command bypasses the multiplexer.

### Hosted side checklist

What lives on Anthropic's and GitHub's side, not in this repository:

- \[ \] The Claude GitHub App is installed on all repositories the sessions touch.
- \[ \] Auto-fix is enabled for pull requests the sessions open.
- \[ \] Cloud environments exist for the repositories that need a hosted run.
- \[ \] Routines run the sweeps that need no cluster access: Renovate pull requests and merge conflicts.

## Health check

```bash
kubectl get pods,statefulsets,tlsroute -A -l app.kubernetes.io/name=agent-mooring
kubectl -n monitoring get podmonitor agent-mooring-usage
openssl s_client -quiet -servername homelab.ssh.wlkr.ch -connect homelab.ssh.wlkr.ch:443 </dev/null 2>&1 | head -1
```

The last command prints the SSH banner (`SSH-2.0-OpenSSH_...`) when the whole path works: DNS, certificate, Gateway, policy and `sshd`.

## Pitfalls

- **An update restarts the pod and ends the running turn.** A new chart version is a new pod. The conversation survives on the volume: the start script runs `claude --continue`, which resumes it, but a turn in flight is lost. Renovate therefore opens chart bumps only at night and automerges only a patch; merge a minor between turns.
- **A chart that changes its selector labels cannot update the StatefulSet.** `spec.selector` is immutable, so the sync fails and the old pod keeps labels that neither the chart's policy nor `homelab-session` selects: its Service has no endpoints and its egress drops. Delete `statefulset/mooring-<session>` and let Argo CD recreate it; the PVC is a separate chart resource and stays.
- **GitHub permissions live outside Git.** Replace any write token with the read-only token above, wait for ESO, restart existing shells and revoke the old token. Verify clone and PR inspection work and the session has no write access. Command filters cannot enforce that boundary.
- **Remote Control needs a full subscription login.** `claude auth login` works; a `setup-token` or an API key does not, and the session then shows up nowhere in the apps.
