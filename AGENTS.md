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

- ArgoCD applies merged changes. Diagnose with read-only access; fix
  manifests in Git. Never expose credentials in output or commits.
- Pin official sources; Renovate moves the pins. Long explanations belong in
  `docs/`, not in YAML comments.
- Changes land through PRs off `main`.

## Reading the docs

Read `docs/` first. For platform changes, use the `homelab` checkout
(`HOMELAB`, default `../homelab`) and its `AGENTS.md`. Its `.agents/skills/`
runbooks are plain Markdown; run their commands from that repository's root.
Without a checkout, start at <https://homelab.wlkr.ch/llms.txt> and fetch
the relevant pages. Both sites also publish `/llms-full.txt`.

## Checks before pushing

Run the applicable [local checks](README.md#local-checks) from the repository
root. For manifest changes, run `make dry-run-input` before `uv run pytest -q`
or render-dependent checks skip. Only `make dry-run` needs a disposable
`kind-*` cluster. Report any skipped checks.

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
