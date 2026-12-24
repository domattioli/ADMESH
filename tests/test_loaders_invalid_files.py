"""TOML and JSON domain files: every point is kept, bad content is a ValueError.

docs/DOMAIN_IO.md tells users to catch ``ValueError`` for an invalid file.
"""

from __future__ import annotations

import json

import pytest

from admesh import load_domain_from_json, load_domain_from_toml

_SQUARE = [[0, 0], [1, 0], [1, 1], [0, 1]]
_NAN = float("nan")


def _load(tmp_path, suffix, content):
    """Write ``content`` to a domain file and load it."""
    path = tmp_path / f"domain{suffix}"
    if suffix == ".json" and not isinstance(content, str):
        content = json.dumps(content)
    path.write_text(content, encoding="utf-8")
    load = load_domain_from_json if suffix == ".json" else load_domain_from_toml
    return load(path)


def _toml(rings=(_SQUARE,), extra=""):
    tables = "".join(f"[[domain.rings]]\ncoords = {json.dumps(r)}\n" for r in rings)
    return f"[domain]\n{tables}{extra}"


def test_toml_keeps_every_fixed_points_table(tmp_path):
    extra = (
        "[[domain.fixed_points]]\ncoords = [[0.5, 0.5]]\n"
        "[[domain.fixed_points]]\ncoords = [[0.25, 0.75], [0.75, 0.25]]\n"
    )
    domain = _load(tmp_path, ".toml", _toml(extra=extra))
    assert domain.pfix.tolist() == [[0.5, 0.5], [0.25, 0.75], [0.75, 0.25]]


@pytest.mark.parametrize("suffix", [".json", ".toml"])
def test_single_fixed_point_without_outer_list(tmp_path, suffix):
    content = (
        {"rings": [_SQUARE], "fixed_points": [0.5, 0.5]}
        if suffix == ".json"
        else _toml(extra="[[domain.fixed_points]]\ncoords = [0.5, 0.5]\n")
    )
    assert _load(tmp_path, suffix, content).pfix.tolist() == [[0.5, 0.5]]


@pytest.mark.parametrize("suffix", [".json", ".toml"])
def test_byte_order_mark_is_accepted(tmp_path, suffix):
    content = json.dumps({"rings": [_SQUARE]}) if suffix == ".json" else _toml()
    assert _load(tmp_path, suffix, "\ufeff" + content).bbox == (0.0, 0.0, 1.0, 1.0)


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ([_SQUARE], "JSON object"),
        ({"rings": 5}, "rings"),
        ({"rings": [{"coords": _SQUARE}]}, r"rings\[0\]"),
        ({"rings": [_SQUARE, []]}, r"rings\[1\]"),
        ({"rings": [_SQUARE, [[0, 0, 0], [1, 0, 0], [1, 1, 0]]]}, r"rings\[1\]"),
        ({"rings": [[[0, 0], [1], [1, 1]]]}, r"rings\[0\]"),
        ({"rings": [[[0, 0], [1, 0], [_NAN, 1]]]}, r"rings\[0\].*finite.*point 2"),
        ({"rings": [_SQUARE, [[0.4, 0.4], [float("inf"), 0.4], [0.5, 0.5]]]},
         r"rings\[1\].*finite.*point 1"),
        ({"rings": [_SQUARE], "fixed_points": [[0.5, _NAN]]}, "fixed_points.*finite"),
        ({"rings": [_SQUARE], "fixed_points": [[0.5, 0.5, 0.5]]}, "fixed_points"),
        ({"rings": [_SQUARE], "bbox": 5}, "bbox"),
        ({"rings": [_SQUARE], "bbox": [0, 0, None, 1]}, "bbox"),
        ({"rings": [_SQUARE], "bbox": [0, 0, _NAN, 1]}, "bbox"),
    ],
)
def test_invalid_json_domain_is_a_value_error(tmp_path, content, message):
    with pytest.raises(ValueError, match=message):
        _load(tmp_path, ".json", content)


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ('domain = "x"\n', "domain"),
        (f"[domain]\nrings = [{json.dumps(_SQUARE)}]\n", r"rings\[0\].*coords"),
        (_toml() + "[[domain.rings]]\ncoord = [[0.4, 0.4], [0.6, 0.4], [0.5, 0.6]]\n",
         r"rings\[1\].*coords"),
        (_toml() + "[[domain.rings]]\ncoords = [[0.4, 0.4], [nan, 0.4], [0.5, 0.6]]\n",
         r"rings\[1\].*finite.*point 1"),
        ("[domain]\nfixed_points = [[0.5, 0.5]]\n" + _toml().removeprefix("[domain]\n"),
         r"fixed_points\[0\].*coords"),
    ],
)
def test_invalid_toml_domain_is_a_value_error(tmp_path, content, message):
    with pytest.raises(ValueError, match=message):
        _load(tmp_path, ".toml", content)
