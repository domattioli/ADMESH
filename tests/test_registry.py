"""Tests for the token-gated Valence registry adapter (client mocked)."""

import io

import numpy as np
import pytest

import admesh
from admesh import _registry_client as rc
from admesh.api import Domain
from admesh.registry import (
    list_available_domains,
    load_domain_from_registry,
    load_domain_with_metadata,
)

HASHES = {"sha256": "b" * 64}


@pytest.fixture
def fort14_bytes():
    from admesh.fort14 import write_fort14

    from admesh.domains import ALL

    d = ALL["unit_square"]
    domain = Domain(sdf=d.fd, bbox=d.bbox)
    mesh = admesh.triangulate(domain, h_max=0.4, max_iter=50, seed=0)
    buf = io.StringIO()
    write_fort14(mesh, buf)
    return buf.getvalue().encode("utf-8")


@pytest.fixture
def fake_client(monkeypatch, fort14_bytes):
    monkeypatch.setattr(rc, "fetch_mesh", lambda name: (fort14_bytes, dict(HASHES)))
    monkeypatch.setattr(rc, "list_names", lambda: ["Zed", "Alpha"])


def test_load_domain_from_registry(fake_client):
    assert isinstance(load_domain_from_registry("X"), Domain)


def test_metadata_keys(fake_client):
    domain, meta = load_domain_with_metadata("X")
    assert isinstance(domain, Domain)
    assert meta == {"name": "X", **HASHES}


def test_mesh_id_deprecation(fake_client):
    with pytest.warns(DeprecationWarning):
        load_domain_from_registry("X", mesh_id="other@v2")


def test_list_available_domains(fake_client):
    assert list(list_available_domains().items()) == [("Alpha", ""), ("Zed", "")]


def test_no_token_raises(monkeypatch):
    monkeypatch.delenv("VALENCE_TOKEN", raising=False)
    for fn in (load_domain_from_registry, load_domain_with_metadata):
        with pytest.raises(rc.RegistryAuthError, match="needs a token"):
            fn("test-mesh")
    with pytest.raises(rc.RegistryAuthError, match="needs a token"):
        list_available_domains()


def test_triangulate_slug_without_token_names_slug(monkeypatch):
    monkeypatch.delenv("VALENCE_TOKEN", raising=False)
    with pytest.raises(rc.RegistryAuthError, match="some-slug"):
        admesh.triangulate("some-slug", h_max=0.5)


def test_registry_mesh_with_mixed_element_winding(monkeypatch, fort14_bytes):
    """The boundary walk failed: "Mesh has no boundary"."""
    lines = fort14_bytes.decode().splitlines()
    n_elements, n_nodes = map(int, lines[1].split())
    for k in range(2 + n_nodes, 2 + n_nodes + n_elements, 2):
        eid, three, a, b, c = lines[k].split()
        lines[k] = f"{eid} {three} {c} {b} {a}"
    mixed = "\n".join(lines).encode()

    monkeypatch.setattr(rc, "fetch_mesh", lambda name: (fort14_bytes, dict(HASHES)))
    want = load_domain_from_registry("X")
    monkeypatch.setattr(rc, "fetch_mesh", lambda name: (mixed, dict(HASHES)))
    got = load_domain_from_registry("X")
    pts = np.random.default_rng(0).uniform(-0.5, 1.5, (200, 2))
    np.testing.assert_allclose(got.sdf(pts), want.sdf(pts), rtol=0, atol=1e-9)
    assert len(got.pts) == len(want.pts)
