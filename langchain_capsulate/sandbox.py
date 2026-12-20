"""Capsulate sandbox backend for Deep Agents."""

from __future__ import annotations

import logging

from capsulate import CapsulateError, Capsule
from deepagents.backends.protocol import (
    ExecuteResponse,
    FileDownloadResponse,
    FileUploadResponse,
)
from deepagents.backends.sandbox import BaseSandbox

from langchain_capsulate._shell import (
    TIMEOUT_EXIT_CODE,
    CommandError,
    FileTooLarge,
    Shell,
    capsule_ended,
)

logger = logging.getLogger(__name__)

DEFAULT_WORKING_DIR = "/workspace"
"""Where commands start; made by the first command when it is missing."""

DEFAULT_TIMEOUT = 30 * 60
"""Seconds a command may run when `execute()` gets no `timeout`."""

MAX_OUTPUT_BYTES = 1 << 20
"""The most output one `execute()` returns inline (its last bytes); more sets `truncated`."""

MAX_DOWNLOAD_BYTES = 100 << 20
"""The largest file `download_files()` reads."""


class CapsulateSandboxError(RuntimeError):
    """The capsule could not run a command: it is gone, the key was refused, or the API could not be reached."""


class CapsulateSandbox(BaseSandbox):
    """A Deep Agents sandbox on a Capsulate capsule (a KVM virtual machine).

    Wraps a running capsule from the `capsulate` SDK. Commands run with bash in
    `working_dir`; the file tools inherited from `BaseSandbox` run through
    `execute()`, and `upload_files()` / `download_files()` use the capsule's
    files API. The caller owns the capsule: destroy it when the agent is done.

    ```python
    from capsulate import Capsulate
    from langchain_capsulate import CapsulateSandbox

    cap = Capsulate()  # CAPSULATE_API_KEY from the environment
    capsule = cap.capsules.launch("ubuntu-22.04-headless", size="1c2g")
    backend = CapsulateSandbox(capsule=capsule)
    ...
    capsule.destroy()
    ```
    """

    enable_capture_offload = True

    def __init__(
        self,
        *,
        capsule: Capsule,
        working_dir: str | None = DEFAULT_WORKING_DIR,
        timeout: int = DEFAULT_TIMEOUT,
        max_output_bytes: int = MAX_OUTPUT_BYTES,
    ) -> None:
        """Create a backend on a running capsule.

        Args:
            capsule: A capsule from `Capsulate().capsules.launch(...)` or
                `.get(id)`.
            working_dir: Directory commands start in, made when missing. `None`
                starts them where the capsule's exec does (`/` on a headless
                capsule).
            timeout: Default command timeout in seconds, used when `execute()` is
                called without one. `0` means no timeout.
            max_output_bytes: The most output `execute()` returns; a command that
                prints more returns its last bytes with `truncated` set.
        """
        if timeout < 0:
            msg = f"timeout must not be negative, got {timeout}"
            raise ValueError(msg)
        self._capsule = capsule
        self._shell = Shell(capsule)
        self._working_dir = working_dir
        self._default_timeout = timeout
        self._max_output = max_output_bytes

    @property
    def id(self) -> str:
        """The capsule's id."""
        return self._capsule.id

    @property
    def capsule(self) -> Capsule:
        """The capsule, for what the protocol has no verb for (a screenshot, a console link a person can watch, a snapshot)."""
        return self._capsule

    @property
    def working_dir(self) -> str | None:
        """Where commands start."""
        return self._working_dir

    def execute(
        self,
        command: str,
        *,
        timeout: int | None = None,
    ) -> ExecuteResponse:
        """Run a shell command in the capsule and wait for it.

        Args:
            command: Shell command line, run with `bash -lc` (`sh` when the
                image has no bash) in `working_dir`.
            timeout: Seconds before the command and everything it started are
                killed. `None` uses the backend's default; `0` means no timeout
                (the capsule's lifetime still applies).

        Returns:
            `ExecuteResponse` with stdout and stderr merged in order, the exit
            code (124 on a timeout), and whether the output was cut.

        Raises:
            CapsulateSandboxError: The capsule is gone or the API refused the call.
        """
        effective = self._default_timeout if timeout is None else timeout
        if effective < 0:
            msg = f"timeout must not be negative, got {effective}"
            raise ValueError(msg)
        try:
            res = self._shell.run(
                script=command,
                timeout=effective,
                cwd=self._working_dir,
                make_cwd=self._working_dir is not None,
                merge_stderr=True,
                max_output=self._max_output,
            )
        except (CapsulateError, CommandError) as e:
            raise self._error(e) from e
        output = res.stdout + res.stderr
        if res.timed_out:
            note = f"Command timed out after {effective} seconds"
            return ExecuteResponse(output=f"{note}\n{output}" if output else note, exit_code=TIMEOUT_EXIT_CODE, truncated=res.truncated)
        if res.exit_code is None:
            output += ("\n" if output and not output.endswith("\n") else "") + "[the command ended without an exit code: it was killed]"
        return ExecuteResponse(output=output, exit_code=res.exit_code, truncated=res.truncated)

    def _error(self, e: Exception) -> CapsulateSandboxError:
        if capsule_ended(e):
            return CapsulateSandboxError(
                f"Capsule {self.id} is gone (destroyed, or past its plan's lifetime: 60 minutes on Free). Start a new one."
            )
        return CapsulateSandboxError(f"Capsule {self.id}: {e}")

    def upload_files(self, files: list[tuple[str, bytes]]) -> list[FileUploadResponse]:
        """Write files into the capsule, making parent directories.

        A file written by the API belongs to root; when commands run as another
        user (a Linux desktop capsule), it is handed to that user so the agent
        can change it.
        """
        responses: list[FileUploadResponse] = []
        written: list[str] = []
        failed: list[int] = []
        for path, content in files:
            if not path.startswith("/"):
                responses.append(FileUploadResponse(path=path, error="invalid_path"))
                continue
            try:
                self._shell.write(path, bytes(content))
            except (CapsulateError, CommandError) as e:
                if isinstance(e, CapsulateError) and e.status in (401, 402, 403):
                    raise self._error(e) from e
                failed.append(len(responses))
                responses.append(FileUploadResponse(path=path, error=str(e)))
                continue
            written.append(path)
            responses.append(FileUploadResponse(path=path, error=None))
        if failed:
            self._name_errors(responses, failed, writing=True)
        if written:
            self._hand_over(written)
        return responses

    def download_files(self, paths: list[str]) -> list[FileDownloadResponse]:
        """Read files out of the capsule (at most 100 MiB each)."""
        responses: list[FileDownloadResponse] = []
        failed: list[int] = []
        for path in paths:
            if not path.startswith("/"):
                responses.append(FileDownloadResponse(path=path, content=None, error="invalid_path"))
                continue
            try:
                responses.append(FileDownloadResponse(path=path, content=self._shell.read(path, limit=MAX_DOWNLOAD_BYTES), error=None))
            except FileTooLarge as e:
                responses.append(FileDownloadResponse(path=path, content=None, error=str(e)))
            except (CapsulateError, CommandError) as e:
                if isinstance(e, CapsulateError) and e.status in (401, 402, 403):
                    raise self._error(e) from e
                failed.append(len(responses))
                responses.append(FileDownloadResponse(path=path, content=None, error=str(e)))
        if failed:
            self._name_errors(responses, failed, writing=False)
        return responses

    def _name_errors(self, responses: list[FileUploadResponse] | list[FileDownloadResponse], indexes: list[int], *, writing: bool) -> None:
        """Replace raw API errors with the protocol's codes where the capsule can tell what went wrong."""
        try:
            kinds = self._shell.classify([responses[i].path for i in indexes])
        except (CapsulateError, CommandError):
            return
        for i, kind in zip(indexes, kinds, strict=True):
            code = {
                "dir": "is_directory",
                "unreadable": None if writing else "permission_denied",
                "unwritable_parent": "permission_denied" if writing else "file_not_found",
                "missing": None if writing else "file_not_found",
            }.get(kind)
            if code is not None:
                responses[i].error = code

    def _hand_over(self, paths: list[str]) -> None:
        if self._shell.uid is None:
            try:
                self._shell.run(["true"], timeout=30)
            except (CapsulateError, CommandError):
                return
        if self._shell.uid in (0, None):
            return
        mine = [p for p in paths if not p.startswith("/home/")]
        if not mine:
            return
        try:
            self._shell.run(["/bin/sh", "-c", 'sudo -n chown "$(id -u):$(id -g)" -- "$@" 2>/dev/null || true', "sh", *mine], timeout=60)
        except (CapsulateError, CommandError):
            logger.warning("Capsulate: could not hand %d uploaded file(s) to the exec user", len(mine))
