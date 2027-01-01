# n-user-agent-pool

`n-user-agent-pool` is a small Python package for generating realistic desktop
Chrome user-agent strings from current Chrome versions. It uses official Chrome
for Testing data, keeps external calls behind proxy classes, and can optionally
persist cached state through a Keyval-style store.

The project is for legitimate browser compatibility testing, infrastructure-safe
test data generation, and reusable package architecture. It does not provide
scraping evasion, CAPTCHA bypass, rate-limit bypass, credential stuffing,
account abuse, spam automation, or stealth workflow logic.

## Quick Start

```python
from n_user_agent import ChromeUserAgentPoolService

service = ChromeUserAgentPoolService()

print(service.latest())
print(service.latest(5))
print(service.random())
print(service.random(resultCount=3))
```

`latest()` returns one latest generated Chrome user-agent string. `latest(5)`
returns up to five generated user-agent strings, ordered from newest to older
Chrome versions. `random()` chooses across current Chrome versions and desktop
platforms, saves the last returned value to configured state, and avoids
returning the exact same full user-agent twice in a row when alternatives exist.
`random(resultCount=3)` returns a list of up to three different random user-agent
strings that vary as much as possible.

Example output:

```text
Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/150.0.7871.46 Safari/537.36
```

## Installation

Install from GitHub:

```bash
python3 -m pip install "git+https://github.com/R4Ajeti/n-user-agent-pool.git"
```

For local development, set `ENVIRONMENT_PATH` in `.env` to your Python
activation script. Run the environment setup at the top of your local
`commands.txt`, or run the following from the repository root in zsh:

```zsh
set -a
for environment_file in "$PWD"/.env*(N.); do
  source "$environment_file" || { set +a; return 1; }
done
set +a
source "${ENVIRONMENT_PATH:?Set ENVIRONMENT_PATH in .env}"
python -m pip install --upgrade pip
python -m pip install -e .
```

The package requires Python 3.14 or newer and uses `n-log-forge` for centralized
structured logging and optional isolated Sentry delivery.

## Public API

Return one latest user-agent string:

```python
from n_user_agent import ChromeUserAgentPoolService

service = ChromeUserAgentPoolService()
userAgentStr = service.latest()
```

Return a list of generated user-agent strings:

```python
userAgentList = service.latest(5)
```

Return a random user-agent string:

```python
userAgentStr = service.random()
```

Return many different random user-agent strings from one lookup:

```python
userAgentList = service.random(resultCount=1000)
```

The list varies as much as possible. A single `random()` value comes from the 24
newest Chrome builds, but a list draws from every build in the feed, back to
Chrome 113:

- Each build is used once before any build is used again.
- Major versions take turns, so ten values have ten different major versions.
- Windows, macOS, and Linux get equal shares while there are enough combinations.

The list holds no duplicates, which calling `random()` in a loop does not
guarantee. Ask for more than exist and you get every combination once: each build
on 15 platforms, about 32,000 user agents in January 2027.

To narrow the list, combine `resultCount` with the options below:

```python
service.random(resultCount=100, count=360)          # the 24 newest builds
service.random(resultCount=5, channelStr="Stable")  # the current Stable build
```

A release channel has one build, so it gives at most 15 values. When the feed is
unavailable, the list comes from the cached newest builds and can be shorter.

The first value differs from the last one returned before it, and the next call
avoids the final value, when alternatives exist. Zero or a negative `resultCount`
returns an empty list without a lookup.

You can narrow the random candidate pool:

```python
userAgentStr = service.random(
    releaseChannelList=["Stable", "Beta"],
    count=10,
    platformFamilyList=["macOS", "Linux"],
)
```

Random options:

| Parameter | Description |
| --- | --- |
| `channelStr` | Backward-compatible single release channel, such as `"Canary"`. |
| `releaseChannelList` | One channel or a list of channels: `"Stable"`, `"Beta"`, `"Dev"`, `"Canary"`. |
| `count` | Limits the candidates to the newest `count` user agents before choosing randomly. It does not change how many values are returned. |
| `platformFamilyList` | One family or a list of families: `"Windows"`, `"macOS"`, `"Linux"`. |
| `resultCount` | Keyword only. Returns a list of up to this many different user agents instead of one string. |

Use either `channelStr` or `releaseChannelList`, not both.

## Chrome Version Source

The main source of truth is the official Chrome for Testing endpoint:

```text
https://googlechromelabs.github.io/chrome-for-testing/latest-patch-versions-per-build.json
```

The package also uses the official release-channel endpoint:

```text
https://googlechromelabs.github.io/chrome-for-testing/last-known-good-versions.json
```

Chrome for Testing calls are implemented only in
`n_user_agent/core/proxy/chrome_for_testing_version_proxy.py`. Services call
that proxy instead of calling external URLs directly.

Keep one service instance for repeated calls. It reuses a downloaded feed for as
long as the server's `Cache-Control` and `Age` headers allow, at most 10 minutes,
and parses it once. While the versions stay the same it also keeps the sorted
versions and the pool built from them, so a repeated `random()` or `latest()`
takes a fraction of a millisecond. A new instance always downloads.

Requests race the host's IPv6 and IPv4 addresses (RFC 8305 "Happy Eyeballs"):
the next address starts after 0.1 seconds, or at once when the earlier ones
failed. Later requests to that host start with the address family that won. A
network with broken IPv6 therefore no longer stalls each request for the full
10-second timeout per address.

If a feed is unavailable or its download is interrupted, the service uses the
cached user-agent pool for build lookups and the cached version map for channel
lookups. If the required cache has no usable data, the service raises
`ChromeUserAgentPoolUnavailableError`.

## Local Cache File

By default the user-agent pool and the channel version map are also saved to a
JSON file, so a new process can fall back to the last values any process
fetched. The file is only a fallback: a new service instance always asks Chrome
for Testing first.

| Variable | Meaning | Default |
| --- | --- | --- |
| `USER_AGENT_POOL_CACHE_BACKEND` | `file` keeps the cache file; `memory` keeps the pool for the current service instance only | `file` |
| `USER_AGENT_POOL_CACHE_FILE` | Path of the cache file | `~/Library/Caches/n-user-agent/chrome_user_agent_pool_cache.json` on macOS, `$XDG_CACHE_HOME` or `~/.cache` on Linux, `%LOCALAPPDATA%` on Windows |

An unreadable or malformed file is ignored, and a file that cannot be written
leaves the values in memory. A service reads the file again only after its
modification time, size, or file ID changed. The last `random()` result is not
written to the file. Pass `chromeUserAgentPoolRepo=ChromeUserAgentPoolRepo()` to
keep a service in memory regardless of the environment.

## Keyval Persistence

Keyval persistence is opt-in. When `KEY_VAL_BASE_URL` is unset, reads return
cache misses, writes are skipped, and `random()` still remembers the last value
inside the in-memory repo for the current service instance.

For a custom Keyval-compatible provider:

```bash
export KEY_VAL_BASE_URL="https://your-keyval-provider.example/store"
export KEY_VAL_AUTH_TOKEN="optional-bearer-token"
```

For public KeyVal, explicitly set both the public base URL and a namespace:

```bash
export KEY_VAL_BASE_URL="https://api.keyval.org"
export USER_AGENT_POOL_NAMESPACE="your-app-or-user-namespace"
```

The namespace is included in the hashed key so separate users do not share the
same public KeyVal keys. Public KeyVal is not a trusted cache; use a private
provider for stronger control. Keyval diagnostic URLs omit usernames, passwords,
query strings, and fragments. The package never prints `KEY_VAL_AUTH_TOKEN`,
credentials, cookies, private keys, or authorization headers.

Stored values can include:

- latest generated Chrome user-agent list
- last random user-agent returned
- latest Chrome release-channel version map

Large public KeyVal values are stored in chunks, including JSON payloads. A
service instance saves the user-agent list and the version map only when they
change. Stored user agents that do not have exactly the format this package
generates are ignored, and a store that fails or sends an unreadable response
does not prevent `random()` from returning a value.

## Firebase History

Firebase history persistence is optional. By default, `random()` records
returned user-agent history only in memory for the current service instance,
which keeps the newest 10,000 history records and as many timing records.
No Firebase configuration is required for normal package use. A Firebase backend
saves each value of a `resultCount` list in its own request, so keep lists short
there.

To append history records to Firebase Realtime Database:

```bash
export USER_AGENT_HISTORY_BACKEND="firebase_realtime_database"
export FIREBASE_REALTIME_DATABASE_URL="https://your-project-default-rtdb.firebaseio.com"
export FIREBASE_REALTIME_DATABASE_CREDENTIAL_BASE64="<base64-json-credential>"
```

To append history records to Firestore:

```bash
export USER_AGENT_HISTORY_BACKEND="firebase_firestore"
export FIREBASE_FIRESTORE_PROJECT_ID="your-project-id"
export FIREBASE_FIRESTORE_CREDENTIAL_BASE64="<base64-json-credential>"
```

The base64 value should decode to a JSON object with an in-memory bearer token
field such as `accessToken`, `authToken`, `idToken`, or `token`. Decoded
credentials are used only in memory and are never written to disk, raw examples,
logs, or test fixtures.

History records contain only safe metadata:

```json
{
  "userAgent": "Mozilla/5.0 (...) Chrome/150.0.7871.46 Safari/537.36",
  "chromeVersion": "150.0.7871.46",
  "platformFamily": "Windows",
  "sourceMethod": "random",
  "createdAtUnixSecond": 1760000000
}
```

Firebase failures do not prevent `random()` from returning a valid user-agent
string.

## Sentry Logs

Set these variables in the process environment (or in the application's loaded
`.env` file). The same names work in all three repositories:

| Variable | Purpose | Default |
| --- | --- | --- |
| `SENTRY_DATA_SOURCE_NAME` | Sentry project DSN; enables remote logs when nonblank | Disabled |
| `SENTRY_ENVIRONMENT` | Deployment label, such as development or production | `production` |
| `SENTRY_RELEASE` | Optional deployed version or commit label | Unset |
| `SENTRY_LEVEL` | Minimum remote level: DEBUG, INFO, WARNING, ERROR, CRITICAL | `ERROR` |

Constructing `ChromeUserAgentPoolService` configures its `n-user-agent` logger
hierarchy. Service and provider records flow through `n-log-forge`; the injected
verbose report remains deterministic user-facing output.
Set `LOGGER=INFO` (or `DEBUGGING=false`) for operational INFO logs. Library users
must export the settings or load their `.env` before constructing the service.

No Sentry auth token is required. `SENTRY_LEVEL` applies after the local package
threshold. `n-log-forge` preserves a host Sentry client, captures only records
accepted by its owned pipeline, and retains package/source identity, timing,
structured metadata, and requested exception tracebacks. A blank data source
name keeps remote delivery inactive.

See the [Sentry Python Logs documentation](https://docs.sentry.io/platforms/python/logs/).

## Diagnostics

A verbose local runner is available when you want to inspect a ranked
user-agent pool and safe operational logs:

```bash
DEBUGGING=false python3 -m n_user_agent.app.user_agent_pool_app
DEBUGGING=true python3 -m n_user_agent.app.user_agent_pool_app
LOGGER=INFO python3 -m n_user_agent.app.user_agent_pool_app
LOGGER=DEBUG python3 -m n_user_agent.app.user_agent_pool_app
LOGGER=WARNING python3 -m n_user_agent.app.user_agent_pool_app
LOGGER=CRITICAL python3 -m n_user_agent.app.user_agent_pool_app
```

`DEBUGGING=true` is equivalent to `LOGGER=DEBUG`, and `DEBUGGING=false` is
equivalent to `LOGGER=INFO`. When both variables are nonblank, `DEBUGGING`
takes precedence over `LOGGER`. If both are unset or blank, package logging
remains off. Variable names are case-sensitive; values are case-insensitive.
At INFO, the service logs the selected user-agent string (or the selected list
for `latest(count)` and `random(resultCount=count)`) and operation timing. At DEBUG it also logs pool generation,
cache activity and selection details. These messages are emitted by the
`n-user-agent` logger hierarchy inside this library, including when another package
calls `ChromeUserAgentPoolService.random()` or `latest()`. WARNING and higher
suppress selection summaries when `DEBUGGING` is unset or blank.

`LOGGER` supports Python's standard named and numeric levels:

| Name | Number | Intended use |
| --- | ---: | --- |
| `NOTSET` | `0` | Defer to the ancestor logger's effective level. |
| `DEBUG` | `10` | Detailed diagnostic information. |
| `INFO` | `20` | Confirmation that normal operations completed. |
| `WARNING` | `30` | An unexpected condition or possible future problem. |
| `ERROR` | `40` | A failure prevented an operation from completing. |
| `CRITICAL` | `50` | A severe failure may prevent continued operation. |

For example, `LOGGER=30` is equivalent to `LOGGER=WARNING`. `WARN` and the
commonly mistyped `WARM` remain supported as aliases for `WARNING`. Invalid
nonblank values fall back to `INFO`.

The verbose service can also be used directly:

```python
from n_user_agent.core.service.verbose_chrome_user_agent_pool_service import (
    VerboseChromeUserAgentPoolService,
)

verboseService = VerboseChromeUserAgentPoolService()
verboseService.run(
    releaseChannelList=["Stable", "Canary"],
    count=6,
    platformFamilyList=["Windows", "Linux"],
    rankedCount=3,
)
```

## Architecture

The repository follows N-layer architecture:

```text
Controller or Entry Point
        |
        v
     Service
     /     \
    v       v
  Repo    Proxy
    |       |
    v       v
 Storage  External API
```

Layer responsibilities:

| Layer | Responsibility |
| --- | --- |
| `service` | Business rules and orchestration |
| `repo` | Local or in-memory data access |
| `proxy` | External API request and response abstraction |
| `helper` | Generic reusable utility functions |
| `constant` | Application constants only |

Current package structure:

```text
n_user_agent/
  app/
  core/
    constant/
    helper/
    proxy/
    service/
    repo/

test/
  constant/
  helper/
  proxy/
  service/
  repo/

raw/
  proxy/
```

Every proxy implementation has matching safe raw examples:

```text
raw/proxy/<proxy_name>/request.txt
raw/proxy/<proxy_name>/json/input.json
raw/proxy/<proxy_name>/json/output.json
```

## Testing

Run the test suite from the repository root:

```bash
python3 -m unittest discover -s test -p "test_*.py"
```

Tests use fakes and local fixtures. They do not require internet access, real
Keyval credentials, paid external services, or live Chrome for Testing calls.

Build a wheel locally:

```bash
python3 -m pip wheel . -w /tmp/n-user-agent-pool-wheel --no-deps
```

## Development Notes

- Use singular folder and file naming.
- Keep service, repo, proxy, helper, and constant responsibilities separated.
- Keep the stable public API centered on `ChromeUserAgentPoolService.latest()`
  and `ChromeUserAgentPoolService.random()`.
- Put external API behavior in proxy classes only.
- Update matching `raw/proxy/` examples whenever a proxy contract changes.
- Validate generated user-agent strings before returning them.
- Do not commit `.env` files, credentials, tokens, cookies, or private keys.

## License

MIT

## Log format (1.0.2)

Operational logs use the centralized `n-log-forge` UTC format with package,
duration, and module source columns. Public operations such as `random` and
`latest` end with a two-decimal runtime message; the verbose runner uses
`operation=run`. Timing records retain success status and error type for
diagnostics.

```text
2026-08-30 18:55:54.969Z | INFO     | N User Agent    | 22.56s | n-user-agent.core.service.chrome_user_agent_pool_service | Total run time: 22.56 seconds operation=random
```

Existing `DEBUGGING`/`LOGGER` precedence, quiet-by-default library use, and credential
redaction remain unchanged. The separately injected verbose report remains plain
text so callers and tests can format or capture it independently.
