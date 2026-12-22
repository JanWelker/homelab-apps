"""Tests for scripts/image-provenance.py; gh is never run."""

import importlib.util
import pathlib

SCRIPT = pathlib.Path(__file__).parents[1] / "scripts" / "image-provenance.py"
spec = importlib.util.spec_from_file_location("image_provenance", SCRIPT)
image_provenance = importlib.util.module_from_spec(spec)
spec.loader.exec_module(image_provenance)

OWN = "ghcr.io/janwelker/advent-wollbi-ch"
MISSING = "ghcr.io/janwelker/not-yet-reviewed"


def checkout(tmp_path, name, image):
    app = tmp_path / name / "advent-wollbi"
    app.mkdir(parents=True)
    (app / "deployment.yaml").write_text(
        f"containers:\n  - name: app\n    image: {image}\n  - image: docker.io/library/busybox:1\n"
    )
    return tmp_path / name


def fake_render_checkout(renderer_root, checkout_root, out):
    (out / "advent-wollbi.yaml").write_text(
        "containers:\n"
        f"  - name: app\n    image: {OWN}:1.0.22@sha256:abc\n"
        "  - name: sidecar\n    image: docker.io/library/busybox:1\n"
        "initContainers:\n"
        "  - name: init\n    image: ghcr.io/janwelker/agent-mooring:2.1.2@sha256:def\n"
    )
    (out / "claude-homelab.yaml").write_text(
        "containers:\n"
        "  - name: app\n"
        "    image: ghcr.io/janwelker/agent-mooring:2.1.2@sha256:def\n"
        "  - name: tls\n    image: ghcr.io/janwelker/agent-mooring-tls-proxy:2.1.2@sha256:ghi\n"
        f"  - name: other\n    image: {MISSING}:1@sha256:ghi\n"
    )


def test_repository_strips_tag_and_digest():
    assert image_provenance.repository(f"{OWN}:1.0.21@sha256:abc") == OWN
    assert image_provenance.repository("localhost:5000/app") == "localhost:5000/app"


def test_only_images_with_a_source_are_tracked(tmp_path, monkeypatch):
    root = checkout(tmp_path, "head", f"{OWN}:1.0.22@sha256:abc")
    monkeypatch.setattr(image_provenance, "render_checkout", fake_render_checkout)
    assert image_provenance.tracked_images(root, root) == {
        f"{OWN}:1.0.22@sha256:abc",
        "ghcr.io/janwelker/agent-mooring:2.1.2@sha256:def",
        "ghcr.io/janwelker/agent-mooring-tls-proxy:2.1.2@sha256:ghi",
    }


def test_new_owner_repository_cannot_disappear_from_the_gate(tmp_path, monkeypatch):
    monkeypatch.setattr(image_provenance, "render_checkout", fake_render_checkout)
    assert image_provenance.main(["", str(tmp_path), str(tmp_path)]) == 1


def test_signed_chart_image_is_checked_against_release_identity(monkeypatch):
    def reject(args, **_kwargs):
        assert args[:2] == ["cosign", "verify"]
        assert args[args.index("--certificate-identity") + 1] == (
            "https://github.com/JanWelker/agent-mooring/.github/workflows/release.yml@refs/heads/main"
        )
        return image_provenance.subprocess.CompletedProcess(args, 1, "", "wrong identity")

    monkeypatch.setattr(image_provenance.subprocess, "run", reject)
    assert image_provenance.verify("ghcr.io/janwelker/agent-mooring@sha256:abc") == "wrong identity"


def test_rendered_owner_images_without_a_review_are_reported():
    assert image_provenance.unreviewed_owner_repositories(
        {
            f"{OWN}:1.0.22@sha256:abc",
            "ghcr.io/janwelker/agent-mooring@sha256:def",
            f"{MISSING}:1@sha256:ghi",
        }
    ) == [MISSING]


def test_an_image_without_a_digest_is_refused():
    assert "digest" in image_provenance.verify(f"{OWN}:1.0.22")


def test_an_unchanged_image_is_not_verified(tmp_path, monkeypatch):
    image = f"{OWN}:1.0.21@sha256:abc"
    base, head = checkout(tmp_path, "base", image), checkout(tmp_path, "head", image)
    monkeypatch.setattr(image_provenance, "verify", lambda _: "must not be called")
    monkeypatch.setattr(
        image_provenance,
        "rendered_images",
        lambda _renderer, _checkout: {image},
    )
    assert image_provenance.main(["", str(base), str(head)]) == 0


def test_a_changed_image_without_provenance_fails(tmp_path, monkeypatch):
    base = checkout(tmp_path, "base", f"{OWN}:1.0.21@sha256:abc")
    head = checkout(tmp_path, "head", f"{OWN}:1.0.22@sha256:def")
    monkeypatch.setattr(image_provenance, "verify", lambda _: "no attestations found")
    monkeypatch.setattr(
        image_provenance,
        "rendered_images",
        lambda _renderer, checkout: (
            {f"{OWN}:1.0.21@sha256:abc"}
            if checkout.name == "base"
            else {f"{OWN}:1.0.22@sha256:def"}
        ),
    )
    assert image_provenance.main(["", str(base), str(head)]) == 1
