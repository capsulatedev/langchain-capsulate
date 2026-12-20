"""The `capsulate` sandbox provider for Deep Agents Code (`dcode --sandbox capsulate`).

Registered under the `deepagents_code.sandbox_providers` entry-point group, so
installing this package is enough: `dcode install langchain-capsulate --package`.
"""

from __future__ import annotations

import os
from typing import Any

from capsulate import Capsulate, CapsulateError
from deepagents_code.integrations.sandbox_provider import (
    SandboxInstallHint,
    SandboxNotFoundError,
    SandboxProvider,
    SandboxProviderMetadata,
)

from langchain_capsulate.sandbox import DEFAULT_WORKING_DIR, CapsulateSandbox

DEFAULT_TEMPLATE = "ubuntu-22.04-headless"
"""The template a new capsule starts from when none is configured."""
DEFAULT_SIZE = "1c2g"
"""The size of a new capsule when none is configured: the API requires one, and every plan runs this one."""

_GONE = {"DESTROYING", "DESTROYED", "ERROR"}


def _env(name: str) -> str | None:
    """`DEEPAGENTS_CODE_<name>` first, then `<name>`, as dcode reads its own keys."""
    try:
        from deepagents_code.model_config import resolve_env_var  # noqa: PLC0415  # dcode's own lookup when present
    except ImportError:  # pragma: no cover  # older dcode
        value = os.environ.get(f"DEEPAGENTS_CODE_{name}", os.environ.get(name))
        return value or None
    value = resolve_env_var(name)
    return str(value) if value else None


class CapsulateProvider(SandboxProvider):
    """Creates, reattaches and deletes Capsulate capsules for Deep Agents Code."""

    def __init__(self, *, client: Capsulate | None = None, working_dir: str = DEFAULT_WORKING_DIR) -> None:
        """Create the provider. The API key is read when a sandbox is needed.

        Args:
            client: A `capsulate.Capsulate` client to use instead of one built
                from `CAPSULATE_API_KEY` (and `CAPSULATE_BASE_URL`).
            working_dir: Where commands start (made when missing).
        """
        self._client = client
        self._working_dir = working_dir

    @property
    def metadata(self) -> SandboxProviderMetadata:
        """What dcode shows and checks before it builds the provider."""
        return SandboxProviderMetadata(
            name="capsulate",
            working_dir=self._working_dir,
            install=SandboxInstallHint(kind="package", name="langchain-capsulate"),
            supports_sandbox_id=True,
            supports_snapshot_name=False,
            backend_module="langchain_capsulate",
        )

    def _cap(self) -> Capsulate:
        if self._client is None:
            key = _env("CAPSULATE_API_KEY")
            if not key:
                msg = (
                    "No Capsulate API key found. Set CAPSULATE_API_KEY (or "
                    "DEEPAGENTS_CODE_CAPSULATE_API_KEY); create a key at "
                    "https://capsulate.dev (Settings, API & Keys)."
                )
                raise ValueError(msg)
            self._client = Capsulate(key, base_url=_env("CAPSULATE_BASE_URL"))
        return self._client

    def get_or_create(
        self,
        *,
        sandbox_id: str | None = None,
        template: str | None = None,
        size: str | None = None,
        region: str | None = None,
        timeout: int = 180,
        **kwargs: Any,
    ) -> CapsulateSandbox:
        """Reattach to a capsule, or launch a new one.

        Args:
            sandbox_id: A capsule id to reattach to. A sleeping capsule is woken;
                one that is gone raises `SandboxNotFoundError`.
            template: Template id or alias for a new capsule. Defaults to
                `CAPSULATE_TEMPLATE`, else `ubuntu-22.04-headless`.
            size: Size of a new capsule, such as `"1c2g"` or `"2c4g"`
                (defaults to `CAPSULATE_SIZE`, else `"1c2g"`, which every plan runs).
            region: Region of a new capsule, such as `"hel1"` (defaults to
                `CAPSULATE_REGION`, else any).
            timeout: Seconds to wait for the capsule to be ready.
            **kwargs: Rejected; any other keyword argument raises `TypeError`.

        Returns:
            A `CapsulateSandbox` whose commands start in the working directory
            (`/workspace` by default).

        Raises:
            SandboxNotFoundError: `sandbox_id` names no running capsule.
            TypeError: An unsupported keyword argument was passed.
        """
        if kwargs:
            msg = f"Received unsupported arguments: {list(kwargs.keys())}"
            raise TypeError(msg)
        cap = self._cap()
        if sandbox_id:
            try:
                capsule = cap.capsules.get(sandbox_id)
                if capsule.status in _GONE:
                    raise SandboxNotFoundError(sandbox_id)
                if capsule.status == "SUSPENDED":
                    capsule.resume()
                    capsule.refresh()
                capsule.wait_until_active(timeout=timeout)
            except CapsulateError as e:
                if e.is_not_found or e.status == 0:
                    raise SandboxNotFoundError(sandbox_id) from e
                raise
            return CapsulateSandbox(capsule=capsule, working_dir=self._working_dir)
        capsule = cap.capsules.launch(
            template or _env("CAPSULATE_TEMPLATE") or DEFAULT_TEMPLATE,
            size=size or _env("CAPSULATE_SIZE") or DEFAULT_SIZE,
            region=region or _env("CAPSULATE_REGION"),
            wait_timeout=timeout,
        )
        backend = CapsulateSandbox(capsule=capsule, working_dir=self._working_dir)
        try:
            ready = backend.execute("true", timeout=60)
        except Exception:
            self._destroy(capsule.id)
            raise
        if ready.exit_code != 0:
            self._destroy(capsule.id)
            msg = f"Capsule {capsule.id} could not run a command in {self._working_dir}: {ready.output.strip()[:300]}"
            raise RuntimeError(msg)
        return backend

    def delete(self, *, sandbox_id: str, **kwargs: Any) -> None:  # noqa: ARG002  # Required by the provider interface
        """Destroy a capsule. One that is already gone counts as deleted."""
        self._destroy(sandbox_id, quiet=False)

    def _destroy(self, sandbox_id: str, *, quiet: bool = True) -> None:
        try:
            self._cap().capsules.destroy(sandbox_id)
        except CapsulateError as e:
            if e.is_not_found or quiet:
                return
            raise
