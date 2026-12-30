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

## Zenodo and the picture

`.github/workflows/zenodo-metadata.yml` puts each release on Zenodo with its
source archive and a picture. Zenodo shows the picture as the preview.

Once per repository:

1. Run the workflow **Zenodo** by hand with the mode `release-test` and an
   existing tag. It makes a draft on Zenodo, checks it and deletes it.
2. Switch off the repository in Zenodo under Account, GitHub. Otherwise each
   release gets two records.
3. Set the repository variable `ZENODO_UPLOAD` to `true`.

For each release:

1. Before the tag, add the picture as `zenodo/images/vX.Y.Z.jpg` (or `.png`).
   Without it, Zenodo shows the archive.
2. Set the version and the text in `.zenodo.json`.
3. Publish the GitHub release. The workflow does the rest.

To show the picture in the text of the GitHub release, use its address at the tag:
`https://raw.githubusercontent.com/domattioli/ADMESH/vX.Y.Z/zenodo/images/vX.Y.Z.jpg`

A published version on Zenodo cannot be deleted.

## Check

- <https://github.com/domattioli/ADMESH/releases>
- <https://pypi.org/project/admesh2D/>
