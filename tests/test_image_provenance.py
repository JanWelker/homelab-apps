"""Tests for scripts/image-provenance.py; gh is never run."""

import importlib.util
import pathlib

SCRIPT = pathlib.Path(__file__).parents[1] / "scripts" / "image-provenance.py"
spec = importlib.util.spec_from_file_location("image_provenance", SCRIPT)
image_provenance = importlib.util.module_from_spec(spec)
spec.loader.exec_module(image_provenance)

OWN = "ghcr.io/janwelker/advent-wollbi-ch"


def checkout(tmp_path, name, image):
    app = tmp_path / name / "advent-wollbi"
    app.mkdir(parents=True)
    (app / "deployment.yaml").write_text(
        f"containers:\n  - name: app\n    image: {image}\n  - image: docker.io/library/busybox:1\n"
    )
    return tmp_path / name


def test_repository_strips_tag_and_digest():
    assert image_provenance.repository(f"{OWN}:1.0.21@sha256:abc") == OWN
    assert image_provenance.repository("localhost:5000/app") == "localhost:5000/app"


def test_only_images_with_a_source_are_tracked(tmp_path):
    root = checkout(tmp_path, "head", f"{OWN}:1.0.22@sha256:abc")
    assert image_provenance.tracked_images(root) == {f"{OWN}:1.0.22@sha256:abc"}


def test_every_tracked_image_in_the_repository_names_a_source():
    root = pathlib.Path(__file__).parents[1]
    assert {image_provenance.repository(i) for i in image_provenance.tracked_images(root)} == set(
        image_provenance.SOURCES
    )


def test_a_main_build_is_held_to_main_and_a_tag_build_to_its_version():
    assert image_provenance.source_ref(f"{OWN}:1.0.22@sha256:abc") == "refs/heads/main"
    flowscape = "ghcr.io/janwelker/flowscape:0.5.1@sha256:abc"
    assert image_provenance.source_ref(flowscape) == "refs/tags/v0.5.1"


def test_an_image_without_a_digest_is_refused():
    assert "digest" in image_provenance.verify(f"{OWN}:1.0.22")


def test_an_unchanged_image_is_not_verified(tmp_path, monkeypatch):
    image = f"{OWN}:1.0.21@sha256:abc"
    base, head = checkout(tmp_path, "base", image), checkout(tmp_path, "head", image)
    monkeypatch.setattr(image_provenance, "verify", lambda _: "must not be called")
    assert image_provenance.main(["", str(base), str(head)]) == 0


def test_a_changed_image_without_provenance_fails(tmp_path, monkeypatch):
    base = checkout(tmp_path, "base", f"{OWN}:1.0.21@sha256:abc")
    head = checkout(tmp_path, "head", f"{OWN}:1.0.22@sha256:def")
    monkeypatch.setattr(image_provenance, "verify", lambda _: "no attestations found")
    assert image_provenance.main(["", str(base), str(head)]) == 1
