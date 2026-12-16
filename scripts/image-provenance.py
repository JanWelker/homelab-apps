#!/usr/bin/env python3
"""Fail a pull request that moves one of our own images to an unproven build.

The images in SOURCES are built in a repository of our own and their tags are
merged here without a person reading the change. This checks the rendered
manifests, not the source files, so chart output and init containers are part
of the image set too. For each reference to one of them that the pull request
changes, this verifies the build provenance attestation: the image must have
been built by the named workflow from the main branch of its source repository.
A build from a pull request, a branch or a tag of that repository carries
another ref and is refused.

    image-provenance.py <base-checkout> <head-checkout>

Requires Helm, cosign and gh on PATH and a token in GH_TOKEN.
"""

import os
import pathlib
import re
import subprocess
import sys
import tempfile

MAIN = "refs/heads/main"
# image repository -> (source repository, workflow that builds it)
SOURCES = {
    "ghcr.io/janwelker/advent-wollbi-ch": (
        "JanWelker/advent.wollbi.ch",
        ".github/workflows/push-image.yml",
    ),
    "ghcr.io/janwelker/fest-wollbi-ch": (
        "JanWelker/fest.wollbi.ch",
        ".github/workflows/push-image.yml",
    ),
    "ghcr.io/janwelker/agent-mooring": (
        "JanWelker/agent-mooring",
        ".github/workflows/release.yml",
    ),
    "ghcr.io/janwelker/agent-mooring-tls-proxy": (
        "JanWelker/agent-mooring",
        ".github/workflows/release.yml",
    ),
    "ghcr.io/janwelker/flowscape": (
        "JanWelker/flowscape",
        ".github/workflows/release.yaml",
    ),
    "ghcr.io/janwelker/knead-time-push": (
        "JanWelker/knead-time",
        ".github/workflows/push-image.yml",
    ),
}
OWNED_PREFIX = "ghcr.io/janwelker/"
IMAGE_RE = re.compile(r"""^\s*(?:-\s+)?image:\s*["']?([^\s"'#]+)""", re.MULTILINE)


def repository(image):
    name = image.split("@", 1)[0]
    return name.rsplit(":", 1)[0] if ":" in name.rsplit("/", 1)[-1] else name


def render_checkout(renderer_root, checkout_root, out):
    """Render one checkout with the trusted renderer from renderer_root."""
    env = {key: value for key, value in os.environ.items() if key != "GH_TOKEN"}
    subprocess.run(
        [
            sys.executable,
            "-I",
            str((renderer_root / "scripts" / "render-charts.py").resolve()),
            "--out",
            str(out),
        ],
        cwd=checkout_root,
        env=env,
        check=True,
    )


def rendered_images(renderer_root, checkout_root):
    """Every image reference in a checkout's rendered manifests."""
    with tempfile.TemporaryDirectory() as tmp:
        out = pathlib.Path(tmp)
        render_checkout(renderer_root, checkout_root, out)
        found = set()
        for file in sorted(out.glob("*.yaml")):
            found |= set(IMAGE_RE.findall(file.read_text()))
    return found


def tracked_images(renderer_root, checkout_root):
    """Every rendered reference under checkout_root to an image in SOURCES."""
    return {i for i in rendered_images(renderer_root, checkout_root) if repository(i) in SOURCES}


def unreviewed_owner_repositories(images):
    """Owner repositories that appear in rendered output but have no review entry."""
    reviewed = set(SOURCES)
    return sorted(
        {
            repository(image)
            for image in images
            if repository(image).startswith(OWNED_PREFIX) and repository(image) not in reviewed
        }
    )


def verify(image):
    """None when the attestation holds, else the reason it does not."""
    if "@sha256:" not in image:
        return "no digest to verify; pin the image by digest"
    source, workflow = SOURCES[repository(image)]
    subject = f"{repository(image)}@{image.split('@', 1)[1]}"
    # Agent releases sign both OCI indexes with Sigstore, not GitHub attestations.
    if source == "JanWelker/agent-mooring":
        command = [
            "cosign",
            "verify",
            "--certificate-identity",
            f"https://github.com/{source}/{workflow}@{MAIN}",
            "--certificate-oidc-issuer",
            "https://token.actions.githubusercontent.com",
            subject,
        ]
    else:
        command = [
            "gh",
            "attestation",
            "verify",
            f"oci://{subject}",
            "--repo",
            source,
            "--signer-workflow",
            f"{source}/{workflow}",
            "--source-ref",
            MAIN,
            "--deny-self-hosted-runners",
            "--format",
            "json",
        ]
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        return (result.stderr.strip() or result.stdout.strip())[-600:]
    return None


def main(argv):
    base_root, head_root = pathlib.Path(argv[1]), pathlib.Path(argv[2])
    base_images = rendered_images(base_root, base_root)
    head_images = rendered_images(base_root, head_root)
    unknown = unreviewed_owner_repositories(head_images)
    base = {i for i in base_images if repository(i) in SOURCES}
    head = {i for i in head_images if repository(i) in SOURCES}
    changed = sorted(head - base)
    summary = ["## Image provenance\n", f"{len(head)} own images, {len(changed)} changed.\n"]
    failed = False
    if unknown:
        failed = True
        summary.append("### Unreviewed owner images\n")
        for repo in unknown:
            summary.append(f"- `{repo}`: add it to `SOURCES` or document an exception\n")
    for image in changed:
        reason = verify(image)
        if reason is None:
            summary.append(f"- `{image}`: built from `{MAIN}`\n")
            continue
        failed = True
        summary.append(f"- `{image}`: not verified\n")
        print(f"::error title={image}::no provenance from {MAIN}: {reason}")
    text = "".join(summary)
    print(text)
    if "GITHUB_STEP_SUMMARY" in os.environ:
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as handle:
            handle.write(text)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
