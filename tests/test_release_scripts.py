"""The release scripts find the version, the release notes and the built files."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

import admesh

ROOT = Path(__file__).resolve().parents[1]


def script(name: str):
    path = ROOT / "scripts" / f"{name}.py"
    if not path.is_file():
        pytest.skip("scripts/ not present (installed-package run)")
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_version_comes_from_pyproject(monkeypatch) -> None:
    monkeypatch.chdir(ROOT)
    assert script("publish_release").extract_version_from_pyproject() == admesh.__version__
    assert script("github_release").extract_version(None) == admesh.__version__
    assert script("pypi_publish").extract_pyproject_data(".") == ("admesh2D", admesh.__version__)


@pytest.mark.parametrize(
    "name, function", [("publish_release", "extract_release_notes"), ("github_release", "extract_changelog_section")]
)
def test_the_notes_are_one_section_of_the_changelog(name: str, function: str, monkeypatch, tmp_path: Path) -> None:
    section = "### Added\n- one\n\n### Fixed\n- two"
    (tmp_path / "CHANGELOG.md").write_text(f"# Changelog\n\n## [2.0.0] - today\n\n{section}\n\n## [1.0.0]\n- old\n")
    monkeypatch.chdir(tmp_path)
    notes = getattr(script(name), function)
    assert notes("2.0.0") == section
    assert notes("1.0.0") == "- old"


def test_the_upload_takes_the_files_of_one_version(tmp_path: Path) -> None:
    (tmp_path / "dist").mkdir()
    ours = ["admesh2d-1.3.0-cp311-cp311-linux_x86_64.whl", "admesh2d-1.3.0.tar.gz"]
    for name in [*ours, "admesh2d-1.3.0rc1.tar.gz", "admesh2d-1.2.0.tar.gz", "other-1.3.0.tar.gz"]:
        (tmp_path / "dist" / name).touch()
    files = script("pypi_publish").distributions(str(tmp_path), "admesh2D", "1.3.0")
    assert [Path(f).name for f in files] == ours


@pytest.mark.parametrize("option, uploads", [("--draft", False), ("--no-pypi", False), (None, True)])
def test_a_draft_release_uploads_nothing(option: str | None, uploads: bool, monkeypatch) -> None:
    module = script("publish_release")
    calls: list[list[str]] = []
    monkeypatch.setattr(module, "run_command", lambda cmd, check=True: (calls.append(cmd), (0, "", ""))[1])
    monkeypatch.setattr(module, "validate_prerequisites", lambda: (True, []))
    monkeypatch.setattr("sys.argv", ["publish_release.py", "--version", "9.9.9", *([option] if option else [])])
    assert module.main() == 0
    assert any(cmd[:2] == ["twine", "upload"] for cmd in calls) == uploads
