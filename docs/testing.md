# Testing

```bash
# Fast tests: the default, as in .github/workflows/tests.yml
pytest -q

# All tests, as in .github/workflows/tests-slow.yml
pytest -q -o "addopts=-ra"

# Coverage
pytest --cov=admesh --cov-report=term-missing
```

`slow` is the only marker. It is for tests that need real coastal fixtures or a
long time. Tests that need MATLAB `.npz` fixtures or `chilmesh` skip themselves
when these are missing.

Fixtures and CI are described in
[tests/TESTING.md](https://github.com/domattioli/ADMESH/blob/main/tests/TESTING.md).
