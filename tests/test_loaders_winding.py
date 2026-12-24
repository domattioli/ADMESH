"""Element winding in a fort.14 file must not change the domain."""

from __future__ import annotations

import dataclasses

import numpy as np
import pytest

import admesh
from admesh import load_domain_from_fort14


@pytest.mark.parametrize("fraction", [0.02, 0.5, 1.0])
@pytest.mark.parametrize("name", ["fort14/adcirc_examples/wnat_test.14", "meshes/Block_O.14"])
def test_fort14_domain_ignores_element_winding(tmp_path, name, fraction):
    """Clockwise elements broke the boundary walk: rings were lost silently."""
    source = f"tests/fixtures/{name}"
    mesh = admesh.read_fort14(source)
    want = load_domain_from_fort14(source)

    elements = mesh.elements.copy()
    flip = np.random.default_rng(0).random(len(elements)) < fraction
    elements[flip] = elements[flip][:, ::-1]
    path = tmp_path / "mixed.14"
    admesh.write_fort14(dataclasses.replace(mesh, elements=elements), path, precision=12)
    got = load_domain_from_fort14(path)

    assert len(got.holes) == len(want.holes)
    inside = mesh.nodes[mesh.elements].mean(axis=1)
    assert (got.sdf(inside) < 0).all()
    np.testing.assert_allclose(got.sdf(inside), want.sdf(inside), rtol=0, atol=1e-9)
