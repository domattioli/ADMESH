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

2. Set the version in `pyproject.toml`, `src/admesh/__init__.py`,
   `CITATION.cff`, `.zenodo.json`, `README.md` and `docs/index.md`. Add a
   section for it to `CHANGELOG.md`, for example `## [0.2.0] - 2026-04-27`. Its
   text becomes the text of the GitHub release.
3. Run `pytest`.
4. Commit all changes. The script stops if the working tree is not clean.
5. Merge `development` into `main` with a pull request. The tag goes on `main`.
6. Build the files in `dist/`:

   ```bash
   python -m build
   ```

## Publish

```bash
python scripts/publish_release.py --version 0.2.0 --no-pypi
```

| Option | Effect |
|---|---|
| `--version X.Y.Z` | the version to release, by default the one in `pyproject.toml`; the tag is `vX.Y.Z` |
| `--draft` | create a draft release on GitHub, without the PyPI upload |
| `--no-pypi` | skip the PyPI upload |
| `--repo owner/repo` | use another GitHub repository |

The script exits with 0 on success and 1 on failure.

Use `--no-pypi`: a published GitHub release starts
`.github/workflows/publish.yml`, which builds the wheels and uploads them to
PyPI. Without the option the script uploads everything in `dist/` as well. An
upload to PyPI cannot be undone.

## Check

- <https://github.com/domattioli/ADMESH/releases>
- <https://pypi.org/project/admesh2D/>
