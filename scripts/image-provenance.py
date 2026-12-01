#!/usr/bin/env python3
"""Fail a pull request that moves one of our own images to an unproven build.

The images in SOURCES are built in a repository of our own and their tags are
merged here without a person reading the change. For each reference to one of
them that the pull request changes, this verifies the build provenance
attestation: the image must have been built by the named workflow from the
main branch of its source repository. A build from a pull request or a branch
of that repository carries another ref and is refused. A repository that
releases from a tag is held to the tag of the image's version, on a commit
that main contains.

    image-provenance.py <base-checkout> <head-checkout>

Requires gh on PATH and a token in GH_TOKEN.
"""

import json
import os
import pathlib
import re
import subprocess
import sys

MAIN = "refs/heads/main"
TAG = "refs/tags/v{version}"
# image repository -> (source repository, workflow that builds it, ref it builds from)
SOURCES = {
    "ghcr.io/janwelker/advent-wollbi-ch": (
        "JanWelker/advent.wollbi.ch",
        ".github/workflows/push-image.yml",
        MAIN,
    ),
    "ghcr.io/janwelker/fest-wollbi-ch": (
        "JanWelker/fest.wollbi.ch",
        ".github/workflows/push-image.yml",
        MAIN,
    ),
    "ghcr.io/janwelker/flowscape": (
        "JanWelker/flowscape",
        ".github/workflows/release.yaml",
        TAG,
    ),
    "ghcr.io/janwelker/knead-time-push": (
        "JanWelker/knead-time",
        ".github/workflows/push-image.yml",
        MAIN,
    ),
}
IMAGE_RE = re.compile(r"""^\s*(?:-\s+)?image:\s*["']?([^\s"'#]+)""", re.MULTILINE)


def repository(image):
    name = image.split("@", 1)[0]
    return name.rsplit(":", 1)[0] if ":" in name.rsplit("/", 1)[-1] else name


def tracked_images(root):
    """Every reference under root to an image in SOURCES."""
    found = set()
    for file in sorted(root.glob("*/*.yaml")):
        found |= {i for i in IMAGE_RE.findall(file.read_text()) if repository(i) in SOURCES}
    return found


def source_ref(image):
    """The git ref the image must have been built from."""
    template = SOURCES[repository(image)][2]
    version = image.split("@", 1)[0].rsplit(":", 1)[-1]
    return template.format(version=version)


def on_main(source, commit):
    """None when main contains the commit, else the reason it does not."""
    result = subprocess.run(
        ["gh", "api", f"repos/{source}/compare/main...{commit}", "--jq", ".status"],
        capture_output=True,
        text=True,
        check=False,
    )
    status = result.stdout.strip()
    if result.returncode != 0 or status not in ("behind", "identical"):
        return f"commit {commit} is not on main ({status or result.stderr.strip()[-200:]})"
    return None


def verify(image):
    """None when the attestation holds, else the reason it does not."""
    if "@sha256:" not in image:
        return "no digest to verify; pin the image by digest"
    source, workflow, _ = SOURCES[repository(image)]
    ref = source_ref(image)
    subject = f"oci://{repository(image)}@{image.split('@', 1)[1]}"
    result = subprocess.run(
        [
            "gh",
            "attestation",
            "verify",
            subject,
            "--repo",
            source,
            "--signer-workflow",
            f"{source}/{workflow}",
            "--source-ref",
            ref,
            "--deny-self-hosted-runners",
            "--format",
            "json",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        return (result.stderr.strip() or result.stdout.strip())[-600:]
    if ref == MAIN:
        return None
    # A tag can sit on any commit; the certificate names the one it was on.
    certificate = json.loads(result.stdout)[0]["verificationResult"]["signature"]["certificate"]
    return on_main(source, certificate["sourceRepositoryDigest"])


def main(argv):
    base, head = tracked_images(pathlib.Path(argv[1])), tracked_images(pathlib.Path(argv[2]))
    changed = sorted(head - base)
    summary = ["## Image provenance\n", f"{len(head)} own images, {len(changed)} changed.\n"]
    failed = False
    for image in changed:
        reason = verify(image)
        if reason is None:
            summary.append(f"- `{image}`: built from `{source_ref(image)}`\n")
            continue
        failed = True
        summary.append(f"- `{image}`: not verified\n")
        print(f"::error title={image}::no provenance from {source_ref(image)}: {reason}")
    text = "".join(summary)
    print(text)
    if "GITHUB_STEP_SUMMARY" in os.environ:
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as handle:
            handle.write(text)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
