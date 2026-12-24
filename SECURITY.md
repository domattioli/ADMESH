# Security Policy

This policy covers the `admesh2D` package on PyPI.

## Supported versions

| Version | Supported |
|---|---|
| `1.x` (current release: 1.3.0) | yes |
| before 1.0.0 | best effort only |

Versions before 1.0.0 receive fixes only for critical supply-chain
security issues (e.g., malicious dependency uploads). For all other fixes,
upgrade to the current release.

## Reporting a vulnerability

**Do not open a public issue for security problems.** Report privately
through GitHub's
[private vulnerability reporting](https://github.com/domattioli/ADMESH/security/advisories/new)
for this repository. If that is unavailable to you, contact the maintainer
via their GitHub profile ([@domattioli](https://github.com/domattioli)) and
request a private channel.

Include:

- The issue and its impact.
- Steps to reproduce, with a minimal proof of concept where practical.
- The affected paths or components (package, tests, dependencies).
- Any suggested fix.

We will coordinate the fix and the disclosure timeline with you.

## Scope notes

- **Secrets.** No tokens, database URLs, API keys, or production credentials
  are committed. Secrets are read from the environment only.
- **Input files.** The library accepts domain files (TOML, JSON,
  fort.14) and polygons from user code. Malformed input that crashes the
  solver is a normal bug, not a security vulnerability, unless it enables
  arbitrary code execution or bypasses intended access controls.
- **Dependencies.** ADMESH depends on NumPy, SciPy, Numba, and Shapely.
  We monitor their releases for security issues. A malicious upload to PyPI or a supply-chain compromise of a dependency is
  in scope.
- **Numerical bugs.** Incorrect mesh generation, negative element areas, or
  convergence failures are normal bugs. Report them as public issues.

## Out of scope

- Findings that require a compromised maintainer machine or PyPI account.
- Denial of service against test or demo deployments.
