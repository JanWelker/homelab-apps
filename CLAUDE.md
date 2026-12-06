# Homelab applications

The workloads that run on the Flatcar homelab cluster. The cluster itself is
the separate `homelab` repository; this one holds only what runs on top.

## Deployment model

A directory with one `application.yaml` is an application; the `apps`
ApplicationSet in `homelab` generates the ArgoCD Application and nothing else
registers it. Everything an application must do is in `docs/conventions.md`,
numbered and checked by `tests/test_conventions.py`; read it before adding or
changing one. Rule 1 fails the whole set when missed, rule 4 leaves a
privileged namespace or deletes the PVCs, rule 5 blocks the probes or sticks a
sync, and rule 6 means going behind SSO is two PRs across two repositories.
Deleting a directory without the cascade PR first orphans everything it
deployed (`docs/conventions.md#removing-an-application`). How the platform syncs and retries is in the
platform docs ([GitOps Strategy](https://homelab.wlkr.ch/architecture/gitops/)).

- Long explanations belong in `docs/`, not in YAML comments.
- Changes land through PRs off `main`.

## Reading the docs

`docs/` is the reference for this repository. The platform docs are one fetch
away at <https://homelab.wlkr.ch/llms.txt> (page index) or
<https://homelab.wlkr.ch/llms-full.txt> (every page). This site publishes the
same two at <https://homelab-apps.wlkr.ch/llms.txt> and
<https://homelab-apps.wlkr.ch/llms-full.txt>.

## Checks before pushing

```bash
uv run yamllint --strict -f github .
uv run zensical build --clean --strict        # docs site; validates links and anchors
npx --package markdownlint-cli2 markdownlint-cli2 '**/*.md' '!**/.venv' '!site'
npx --package renovate@latest renovate-config-validator
uv run ruff check . && uv run ruff format --check .   # python only
uv run pytest -q                              # python only
shellcheck -x --severity=warning scripts/*.sh   # shell only
actionlint && uvx zizmor .github/workflows   # workflows only
make dry-run-input && uv run pytest -q        # conventions over the render
make dry-run                                  # a kind cluster and ../homelab at main
```

## Writing docs

`docs/` is reference material, not an essay collection. One page per
application, registered in `zensical.toml` twice: in `nav` and in the
`plugins.llmstxt.sections` list that builds `llms.txt`, plus `conventions.md`.

- **Application pages share one skeleton:** intro, At a glance, Configuration,
  Usage, Health check, Pitfalls, and Recovery only where a real runbook exists.
- **Say each fact once.** The rules live in `conventions.md`; an application
  page states how it applies them in one clause and links. Platform facts live
  in the platform docs at `https://homelab.wlkr.ch/`; link, do not restate.
- **One sentence of why per rule.** No history, postmortems, measurements of
  the day, or "this page previously claimed".
- **Never restate values from the manifests.** Link the file and explain why the
  setting is what it is.
- **Tables and numbered steps over prose.** Headings are nouns a reader would
  search for, not essay titles.
- The build validates links and anchors. Grep for `#anchor` before renaming a
  heading, in this repository and in `homelab`.
- **A gap found is a gap closed now.** Whenever a question is answered from
  the manifests, a chart's values or the live cluster because the docs did not
  have it, write it into the page where a reader would look for it, in the
  same PR. The docs are the reference; a fact that only lives in a config file
  is the next lookup.
