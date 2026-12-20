# Changelog

## 0.1.0

First release, for Deep Agents 0.7.53 and later in the 0.7 line and Deep Agents Code 0.2.27 and later.

- `CapsulateSandbox`: a Deep Agents sandbox backend on a Capsulate capsule. Commands run as jobs inside the capsule,
  so they may outlast one API call; a timeout stops the command's process group and returns exit code 124 with the
  output so far.
- File uploads in parts of 2 MiB and downloads in parts of 1 MiB (what one call of the files API carries in
  production), empty files included, with Deep Agents' per-file error codes.
- `capsulate` sandbox provider for Deep Agents Code: `dcode install langchain-capsulate --package`, then
  `dcode --sandbox capsulate`, with `--sandbox-id` to reattach to a capsule (a sleeping one is woken).
- Licensed under MIT.
