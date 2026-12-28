# Homelab Applications

The workloads running on the [homelab
cluster](https://github.com/JanWelker/homelab) — one directory per application,
deployed by ArgoCD.

Documentation for these applications is published at
**[homelab-apps.wlkr.ch](https://homelab-apps.wlkr.ch/)**,
and built from `docs/` in this repository.

This repository holds only the applications. The cluster they run on — Flatcar,
Kubeadm, Cilium, Rook-Ceph, ArgoCD and everything under them — is in
[JanWelker/homelab](https://github.com/JanWelker/homelab), documented at
[homelab.wlkr.ch](https://homelab.wlkr.ch/). LLM clients can read this site as
[llms.txt](https://homelab-apps.wlkr.ch/llms.txt) or in full as
[llms-full.txt](https://homelab-apps.wlkr.ch/llms-full.txt); the platform site
publishes the same two files.

The applications, what each stores and how it signs in, and how a directory
becomes an ArgoCD Application are on the
[documentation home page](https://homelab-apps.wlkr.ch/).

## Forking

The platform names this repository twice, in the `apps` ApplicationSet's
`repoURL` and the `apps` project's `sourceRepos`, and lists workload
namespaces by name (rules 6 and 7 of [the conventions](docs/conventions.md)).
Here, the author's values sit in:

- every `*/application.yaml` `repoURL` that points at this repository
- `docs/CNAME`
- `zensical.toml`: `site_url`, `repo_url`, `copyright`, and the sibling site
  under `extra.federated_search`
- `.github/CODEOWNERS`
- the shared Renovate preset `renovate.json` extends
- the analytics partial in `overrides/partials/integrations/analytics/`

## Adding an application

Read [the conventions](docs/conventions.md) first. The step-by-step version is
[Adding a Workload](https://homelab.wlkr.ch/development/add-workload/) in the
platform documentation.

A new application needs a page in `docs/`, registered in `zensical.toml` under
`nav` and under `plugins.llmstxt.sections` (which builds `llms.txt` for LLM
clients). The site builds with `--strict`, so an unregistered page fails CI.

The search box also returns pages of the platform site, and the platform
site returns these. The script, the template that loads it and the setting are
the same in both repositories:
[Site Search](https://homelab.wlkr.ch/development/site-search/).

Coding agents: start with [AGENTS.md](AGENTS.md).

## Local checks

The same linters CI runs:

```bash
uv sync                      # once
uv run pre-commit install    # once; runs the linters below on every commit
uv run yamllint --strict -f github .
uv run zensical build --clean --strict
npm ci --ignore-scripts --prefix .github/tools
.github/tools/node_modules/.bin/markdownlint-cli2 '**/*.md' '!**/.venv' '!**/node_modules' '!site'
.github/tools/node_modules/.bin/renovate-config-validator --no-global renovate.json
make fonts-check             # vendored fonts only
uv run ruff check . && uv run ruff format --check .   # scripts/ and tests/
uv run pytest -q
shellcheck -x --severity=warning scripts/*.sh   # shell only
actionlint && uvx zizmor .github/workflows   # workflows only
```

`Lint Shell and Actions` runs the last two lines' tools from images pinned at
the pre-commit hooks' versions.

The `Secret Scan` workflow runs gitleaks over every pull request's commits, at the
version of the pre-commit hook; a manual run scans the whole history.

Previewing the docs site while writing:

```bash
uv run zensical serve
```

Rendering every application, charts with their values and directories
alike, the way ArgoCD and the `Render Charts` workflow do, into
`output/rendered/`:

```bash
make render
```

The `Server Dry Run` workflow sends that render to a kind cluster holding the
platform's CRDs, admission policies and namespaces, rendered from
[homelab](https://github.com/JanWelker/homelab) at `main` with its own
scripts, so an object the platform refuses fails the pull request under its
Application. Locally, with a `kind-*` kubeconfig context and the platform
checked out beside this repository (`HOMELAB=<path>` otherwise):

```bash
make dry-run
```

The same workflow holds the render to [the conventions](docs/conventions.md)
with `tests/test_conventions.py`, which skips its render checks until
`make dry-run-input` has run (no cluster needed):

```bash
make dry-run-input && uv run pytest -q tests/test_conventions.py
```
