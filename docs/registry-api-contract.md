# Registry API contract

How ADMESH uses the Valence mesh API. The client is `admesh/_registry_client.py`
and uses only the standard library.

## Configuration

| Variable | Use |
|---|---|
| `VALENCE_TOKEN` | Required. Sent as a bearer token. Never logged or echoed. Tokens expire after one year. |
| `VALENCE_API_URL` | Optional base URL override. Must be `https://`; `http://` works only for localhost and 127.0.0.1. Otherwise `RegistryError`. |

## Requests

| Request | Success | Errors handled |
|---|---|---|
| `GET /meshes` | JSON list of names | 401, 429, 5xx |
| `GET /meshes/{name}` | fort.14 bytes | 401, 404, 429, 5xx |
| `GET /meshes/{name}/hash` | JSON `{sha256}` | 401, 404, 429, 5xx |

Each request has a 30 s timeout. The API allows 500 downloads per token per day.
The payload must match `sha256`, or the mesh is rejected.

## Errors

| Condition | Exception |
|---|---|
| No token | `RegistryAuthError` ("Valence registry needs a token"), raised before any network call |
| 401 | `RegistryAuthError` (token invalid or expired) |
| 404 | `RegistryNotFoundError` (also a `ValueError`) |
| 429, 5xx, connection failure, timeout | `RegistryUnavailableError` ("Valence registry API unavailable") |
| Hash mismatch, malformed answer | `RegistryIntegrityError` |

All inherit from `RegistryError`.
