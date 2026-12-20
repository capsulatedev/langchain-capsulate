# Contributing to langchain-capsulate

This repository is published from Capsulate's main repository, where the package is developed and tested with the
Capsulate API it calls. Issues and pull requests here are welcome: a maintainer applies an accepted change there and
it comes back here with the next sync, credited to you.

## Set up a checkout

Use Python 3.14 to run every test (Deep Agents Code needs it); the package itself supports 3.11 and later.

```sh
python3.14 -m venv .venv
. .venv/bin/activate
pip install -e '.[test]'
```

## Change the package

- `langchain_capsulate/sandbox.py` is `CapsulateSandbox`, the Deep Agents backend: `execute()`, `upload_files()`,
  `download_files()` and the error for a capsule that is gone. The file tools come unchanged from Deep Agents'
  `BaseSandbox` and run through `execute()`.
- `langchain_capsulate/provider.py` is the `capsulate` provider for Deep Agents Code, registered under the
  `deepagents_code.sandbox_providers` entry point: launch, reattach (waking a sleeping capsule) and delete.
- `langchain_capsulate/_shell.py` runs commands as jobs inside a capsule: one exec call starts a job and waits up to
  60 seconds for it, longer jobs are checked on in further calls, a timeout stops the whole process group, and a call
  the network dropped is checked before anything runs again, so a command never runs twice. Large commands, stdin,
  output and files go through the files API in parts. Capsulate keeps one copy of this module for all its Python integrations;
  change it there.
- `tests/fake_api.py` is a stand-in for the Capsulate API that runs each exec on this machine.

## Run checks

```sh
ruff check . && ruff format --check .
mypy
pytest tests/unit_tests
```

| Test | What it proves |
|---|---|
| `tests/unit_tests/test_standard.py` | Deep Agents' own standard sandbox tests (`langchain-tests`), on the stand-in API |
| `tests/unit_tests/test_sandbox.py` | timeouts, commands longer than one call, retries after a dropped call, large commands and stdin, cancellation, files in parts, per-file errors |
| `tests/unit_tests/test_provider.py` | the provider as dcode loads it: the entry point, the registry, launch options, reattach, delete, missing key |
| `tests/integration_tests/` (live) | the same standard tests and the provider against Capsulate itself |

Seven standard tests are marked as expected failures because `langchain-tests` 1.2.0 expects behaviour that Deep
Agents 0.7.53's own `BaseSandbox` does not have (relative paths from `glob()`, `write()` refusing an existing file);
the marks are strict, so a fix upstream shows up as a failure to remove them.

## Live check

Launches two small Linux capsules for a few minutes (a few credits) and removes them. Use a development team's key:

```sh
CAPSULATE_LIVE=1 CAPSULATE_API_KEY=... pytest tests/integration_tests -m live -v -s
```

Optional: `CAPSULATE_LIVE_TEMPLATE` (default `ubuntu-22.04-headless`) and `CAPSULATE_BASE_URL`. It prints each capsule
it launches and removes, and never prints the key.

## Release

Set the new version in `langchain_capsulate/_version.py`, add its section to `CHANGELOG.md`, and tag the commit on
`main` as `v<version>`. The release workflow runs the tests, builds the package and publishes it to PyPI through
trusted publishing.
