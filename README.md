# langchain-capsulate

Run [Deep Agents](https://github.com/langchain-ai/deepagents) and Deep Agents Code (`dcode`) on
[Capsulate](https://capsulate.dev). Each sandbox is a Capsulate capsule: a KVM virtual machine with its own kernel,
not a container, started in about two seconds from a warm pool and reached only through the Capsulate API with your
team's API key.

```sh
pip install langchain-capsulate
```

Python 3.11 or later, Deep Agents 0.7.53 or later in the 0.7 line, and the
[`capsulate`](https://pypi.org/project/capsulate/) SDK (installed with it).

This package is made by Capsulate, the company that runs the service it connects to.

## Get a Capsulate API key

Sign up at [capsulate.dev](https://capsulate.dev): Linux capsules need no invite and no card. Create a key with the
scopes `capsule:create`, `capsule:read`, `capsule:exec` and `capsule:destroy` (dashboard, Settings, API & Keys) and
put it in the environment:

```sh
export CAPSULATE_API_KEY=...
```

## Use it in a Deep Agent

```python
from capsulate import Capsulate
from deepagents import create_deep_agent

from langchain_capsulate import CapsulateSandbox

cap = Capsulate()  # reads CAPSULATE_API_KEY
capsule = cap.capsules.launch("ubuntu-22.04-headless", size="1c2g")
try:
    agent = create_deep_agent(
        model="anthropic:claude-sonnet-5-5",
        backend=CapsulateSandbox(capsule=capsule),
        system_prompt="You are a coding assistant with your own Linux computer.",
    )
    result = agent.invoke({"messages": [{"role": "user", "content": "Clone psf/requests and run its tests."}]})
    print(result["messages"][-1].content)
finally:
    capsule.destroy()
```

`CapsulateSandbox` wraps a running capsule and never launches or destroys one itself: your code owns the capsule.

| Argument | Default | Meaning |
|---|---|---|
| `capsule` | required | A capsule from `cap.capsules.launch(...)` or `cap.capsules.get(id)` |
| `working_dir` | `/workspace` | Where commands start; made on first use. `None` starts them where the capsule's exec does |
| `timeout` | `1800` | Seconds a command may run when the agent gives none. `0` means no limit |
| `max_output_bytes` | `1048576` | The most output one command returns; past it the last bytes are kept and `truncated` is set |

## Use it in Deep Agents Code

```sh
dcode install langchain-capsulate --package
export CAPSULATE_API_KEY=...
dcode --sandbox capsulate
```

dcode launches a capsule for the session and removes it when the session ends. To work in a capsule you already
have, pass its id: `dcode --sandbox capsulate --sandbox-id <capsule id>`; a sleeping capsule is woken first.

| Variable | Default | Meaning |
|---|---|---|
| `CAPSULATE_API_KEY` | required | Your team's API key |
| `CAPSULATE_TEMPLATE` | `ubuntu-22.04-headless` | Template id or alias of a new capsule |
| `CAPSULATE_SIZE` | `1c2g` (every plan runs it) | Size of a new capsule, such as `1c2g`, `2c4g` or `4c8g` |
| `CAPSULATE_REGION` | any | Region of a new capsule |
| `CAPSULATE_BASE_URL` | `https://api.capsulate.dev` | Only to point at another Capsulate deployment |

Each variable can also be given with dcode's `DEEPAGENTS_CODE_` prefix, which wins when both are set.

## How commands run

- Every command runs with `bash -l` (or `sh` where bash is missing) in the working directory. On a headless template
  that is as `root`; on a Linux desktop template it is as the `capsulate` user, which has passwordless `sudo`.
- A command runs as a job inside the capsule, so it may run longer than one API call: the backend checks on it about
  once a minute until it ends or reaches its timeout. At the timeout its whole process group is stopped and the agent
  gets exit code 124 with the output so far.
- stdout and stderr come back merged, in order.
- File uploads and downloads go through the capsule's files API in parts of 2 MiB up and 1 MiB down; a download is limited to
  100 MiB. Each file gets its own result, with `file_not_found`, `permission_denied`, `is_directory` or
  `invalid_path` where Deep Agents expects them.
- Deep Agents' file tools (read, edit, grep, glob) run small `python3` scripts in the capsule; the stock Linux
  templates have `python3`.
- When the capsule is gone, a call raises `CapsulateSandboxError` naming it, so the agent stops instead of retrying.

## On the Free plan

A new Capsulate team starts on Free: one capsule at a time, each ending by minute 60, size `1c2g` only. Buy any credit
pack or plan in the dashboard to lift these limits, or write to hello@capsulate.dev if you need more before you buy.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Issues and pull requests are welcome.

## License

MIT
