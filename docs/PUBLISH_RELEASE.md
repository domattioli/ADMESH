# Publish a release

`scripts/publish_release.py` creates a GitHub release with the `gh` CLI and
uploads the files in `dist/` to PyPI with `twine`.

## Prepare

1. Install the tools:

   ```bash
   brew install gh          # macOS
   sudo apt-get install gh  # Ubuntu/Debian
   pip install twine build
   ```

2. Set the version in `pyproject.toml` and add a section for it to
   `CHANGELOG.md`, for example `## [0.2.0] - 2026-04-27`.
3. Run `pytest`.
4. Commit all changes. The script stops if the working tree is not clean.
5. Build the files in `dist/`:

   ```bash
   python -m build
   ```

## Publish

```bash
python scripts/publish_release.py --version 0.2.0
```

| Option | Effect |
|---|---|
| `--version X.Y.Z` | the version to release; the tag is `vX.Y.Z` |
| `--draft` | create a draft release on GitHub |
| `--no-pypi` | skip the PyPI upload |
| `--repo owner/repo` | use another GitHub repository |

The script exits with 0 on success and 1 on failure.

A published GitHub release also starts `.github/workflows/publish.yml`, which
builds the package and uploads it to PyPI.

## Known problems of the script

- Always give `--version`. The script does not find the version in
  `pyproject.toml`.
- It does not find the text of the `CHANGELOG.md` section either, so the
  release notes say only "Release X.Y.Z". Add the notes on GitHub.
- The PyPI address it prints at the end is the page of another package.

## Check

- <https://github.com/domattioli/ADMESH/releases>
- <https://pypi.org/project/admesh2D/>
