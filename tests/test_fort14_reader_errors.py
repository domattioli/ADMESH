"""Reader-error tests across the malformed fixture corpus (T015).

Each fixture in ``tests/fixtures/fort14/malformed/`` violates exactly
one rule. ``read_fort14`` must raise :class:`Fort14ParseError` with
``line_no``, ``expected``, and ``actual`` populated.
"""

from __future__ import annotations

import pathlib

import pytest

from admesh import Fort14ParseError, read_fort14


_MALFORMED_DIR = (
    pathlib.Path(__file__).parent / "fixtures" / "fort14" / "malformed"
)
_FIXTURES = sorted(
    p for p in _MALFORMED_DIR.glob("*.14") if not p.name.startswith("_")
)


def test_at_least_ten_malformed_fixtures():
    assert len(_FIXTURES) >= 10, (
        f"expected ≥10 malformed fixtures, found {len(_FIXTURES)}: "
        f"{[p.name for p in _FIXTURES]}"
    )


@pytest.mark.parametrize("fixture", _FIXTURES, ids=lambda p: p.name)
def test_malformed_fort14_raises_parse_error(fixture: pathlib.Path):
    with pytest.raises(Fort14ParseError) as exc_info:
        read_fort14(fixture)
    err = exc_info.value
    assert err.line_no >= 1, f"{fixture.name}: line_no not populated"
    assert err.expected, f"{fixture.name}: expected not populated"
    # `actual` may be empty for EOF errors — but the attribute must exist.
    assert hasattr(err, "actual")


_GOOD = ["grid", "1 3", "1 0.0 0.0 1.0", "2 1.0 0.0 1.0", "3 0.0 1.0 1.0", "1 3 1 2 3", "0", "0", "0", "0"]


@pytest.mark.parametrize(
    "line, text, expected, actual",
    [
        (3, "1 nan 0.0 1.0", "finite x", "nan"),
        (4, "2 1.0 -inf 1.0", "finite y", "-inf"),
        (5, "3 0.0 1D999 1.0", "finite y", "1D999"),
        (6, "1 3 1 2 2", "three different vertex ids", "1 2 2"),
    ],
)
def test_unusable_numbers_name_their_line(tmp_path, line: int, text: str, expected: str, actual: str):
    """These files loaded and failed much later, with an error about something else."""
    path = tmp_path / "grid.14"
    path.write_text("\n".join(_GOOD) + "\n")
    assert read_fort14(path).n_elements == 1

    path.write_text("\n".join([*_GOOD[: line - 1], text, *_GOOD[line:]]) + "\n")
    with pytest.raises(Fort14ParseError) as exc_info:
        read_fort14(path)
    assert (exc_info.value.line_no, exc_info.value.expected, exc_info.value.actual) == (line, expected, actual)
