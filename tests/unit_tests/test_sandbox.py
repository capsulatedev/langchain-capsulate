"""The backend's own behaviour, on a local stand-in for Capsulate: timeouts, long commands, retries, staging, files."""

from __future__ import annotations

import base64
import os
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import fake_api
import pytest
from fake_api import FakeApi

import langchain_capsulate._shell as shell_mod
from langchain_capsulate import CapsulateSandbox, CapsulateSandboxError
from langchain_capsulate._shell import Shell


@pytest.fixture
def api() -> FakeApi:
    return FakeApi()


@pytest.fixture
def sandbox(api: FakeApi, tmp_path: Path) -> Iterator[CapsulateSandbox]:
    cap = api.client()
    capsule = cap.capsules.launch("ubuntu-22.04-headless", size="1c2g")
    sb = CapsulateSandbox(capsule=capsule, working_dir=str(tmp_path / "workspace"))
    sb._shell._sleep = lambda _s: None
    yield sb
    cap.close()


def test_execute_merges_output_and_keeps_the_exit_code(sandbox: CapsulateSandbox) -> None:
    res = sandbox.execute("echo out; echo err >&2; exit 3")
    assert res.output == "out\nerr\n"
    assert res.exit_code == 3
    assert res.truncated is False


def test_commands_start_in_the_working_dir_which_is_made(sandbox: CapsulateSandbox, tmp_path: Path) -> None:
    res = sandbox.execute("pwd; touch made-here")
    assert res.output.strip() == str(tmp_path / "workspace")
    assert (tmp_path / "workspace" / "made-here").exists()


def test_one_call_answers_a_quick_command(sandbox: CapsulateSandbox, api: FakeApi) -> None:
    before = len(api.execs())
    sandbox.execute("echo hi")
    assert len(api.execs()) - before == 1


def test_a_timeout_kills_the_command_and_answers_124(sandbox: CapsulateSandbox, tmp_path: Path) -> None:
    marker = tmp_path / "survived"
    t0 = time.monotonic()
    res = sandbox.execute(f"echo started; sleep 4; touch {marker}", timeout=1)
    assert time.monotonic() - t0 < 4
    assert res.exit_code == 124
    assert res.output.startswith("Command timed out after 1 seconds\n")
    assert "started" in res.output
    time.sleep(4.5)
    assert not marker.exists(), "the command went on running after its timeout"


def test_a_command_longer_than_one_wait_is_polled(sandbox: CapsulateSandbox, api: FakeApi, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(shell_mod, "WAIT_MAX_SEC", 1)
    res = sandbox.execute("sleep 2.5; echo done", timeout=0)
    assert res.output == "done\n"
    assert res.exit_code == 0
    assert any(a[4] == "poll" for a in api.execs() if len(a) > 4)


def test_a_wait_is_asked_again_after_a_gateway_error(sandbox: CapsulateSandbox, api: FakeApi, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(shell_mod, "WAIT_MAX_SEC", 1)
    original = sandbox._shell._exec
    calls = {"n": 0}

    def flaky(argv, timeout_sec, stdin=None):  # type: ignore[no-untyped-def]
        calls["n"] += 1
        if calls["n"] == 2:
            api.fail_next("POST", "/exec", 524, "<html>timeout</html>")
        return original(argv, timeout_sec, stdin)

    sandbox._shell._exec = flaky  # type: ignore[method-assign]
    res = sandbox.execute("sleep 2; echo ok", timeout=0)
    assert res.output == "ok\n"


def test_a_start_lost_at_the_gateway_runs_the_command_once(sandbox: CapsulateSandbox, api: FakeApi, tmp_path: Path) -> None:
    count = tmp_path / "count"
    api.fail_next("POST", "/exec", 502, "Exec failed: the node did not answer")
    res = sandbox.execute(f"echo x >> {count}; echo ran")
    assert res.output == "ran\n"
    assert count.read_text() == "x\n"


def test_a_gone_capsule_raises_a_clear_error(sandbox: CapsulateSandbox) -> None:
    sandbox.capsule.destroy()
    with pytest.raises(CapsulateSandboxError, match="gone"):
        sandbox.execute("true")


def test_a_capsule_past_its_time_limit_raises_the_same_error(api: FakeApi, sandbox: CapsulateSandbox) -> None:
    api.expire(sandbox.id)
    with pytest.raises(CapsulateSandboxError, match="gone"):
        sandbox.execute("true")


def test_output_past_the_cap_keeps_its_end(api: FakeApi, tmp_path: Path) -> None:
    capsule = api.client().capsules.launch("ubuntu-22.04-headless", size="1c2g")
    sb = CapsulateSandbox(capsule=capsule, working_dir=str(tmp_path), max_output_bytes=100)
    res = sb.execute("seq 1 1000")
    assert res.truncated is True
    assert res.output.endswith("999\n1000\n")
    assert len(res.output) <= 100


def test_a_large_command_line_is_staged_through_files(sandbox: CapsulateSandbox, api: FakeApi) -> None:
    payload = "a" * (150 << 10)
    res = sandbox.execute(f"printf %s {payload} | wc -c")
    assert res.output.strip() == str(150 << 10)
    assert any(p.endswith("/files") and m == "POST" for m, p in api.routes())


def test_cancel_stops_a_running_command(api: FakeApi, tmp_path: Path) -> None:
    capsule = api.client().capsules.launch("ubuntu-22.04-headless", size="1c2g")
    shell = Shell(capsule, sleep=lambda _s: None)
    marker = tmp_path / "survived"
    cancel = threading.Event()
    threading.Timer(1.0, cancel.set).start()
    res = shell.run(["/bin/sh", "-c", f"sleep 5; touch {marker}"], timeout=0, cancel=cancel)
    assert res.cancelled is True
    assert res.exit_code is None
    time.sleep(5.5)
    assert not marker.exists()


def test_stdin_reaches_the_command_inline_and_staged(api: FakeApi) -> None:
    capsule = api.client().capsules.launch("ubuntu-22.04-headless", size="1c2g")
    shell = Shell(capsule, sleep=lambda _s: None)
    assert shell.run(["cat"], stdin="small\n").stdout == "small\n"
    big = bytes(range(256)) * 1024
    res = shell.run(["/bin/sh", "-c", "wc -c"], stdin=big)
    assert res.stdout.strip() == str(len(big))


def test_separate_streams_and_another_cwd(api: FakeApi, tmp_path: Path) -> None:
    capsule = api.client().capsules.launch("ubuntu-22.04-headless", size="1c2g")
    res = Shell(capsule).run(["/bin/sh", "-c", "pwd; echo e >&2"], cwd=str(tmp_path))
    assert res.stdout == f"{tmp_path}\n"
    assert res.stderr == "e\n"


def test_upload_and_download_in_parts_past_one_call(
    sandbox: CapsulateSandbox, api: FakeApi, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(shell_mod, "FILE_WRITE_PART_BYTES", 1000)
    monkeypatch.setattr(shell_mod, "FILE_READ_PART_BYTES", 700)
    monkeypatch.setattr(fake_api, "WRITE_CALL_MAX", 1000)
    monkeypatch.setattr(fake_api, "READ_CALL_MAX", 700)
    data = bytes(range(256)) * 10
    path = str(tmp_path / "big.bin")
    up = sandbox.upload_files([(path, data)])
    assert up[0].error is None
    assert Path(path).read_bytes() == data
    assert not list(tmp_path.glob("big.bin.capsulate-part-*"))
    down = sandbox.download_files([path])
    assert down[0].error is None
    assert down[0].content == data


def test_files_past_production_limits_go_in_parts(sandbox: CapsulateSandbox, api: FakeApi, tmp_path: Path) -> None:
    # The stand-in answers 502 above production's real limits (about 5 MiB written, 2 MiB read in one call).
    data = os.urandom(fake_api.WRITE_CALL_MAX + fake_api.READ_CALL_MAX + 12345)
    path = str(tmp_path / "big.bin")
    assert sandbox.upload_files([(path, data)])[0].error is None
    assert Path(path).read_bytes() == data
    writes = [b for m, p, b in api.calls if m == "POST" and p.endswith("/files")]
    assert writes and all(len(base64.b64decode(b["contentB64"])) <= shell_mod.FILE_WRITE_PART_BYTES for b in writes)
    down = sandbox.download_files([path])
    assert down[0].error is None and down[0].content == data
    folders = [w for a in api.execs() for w in a if w.endswith(".parts")]
    assert folders and not any(Path(f).exists() for f in folders)


def test_a_read_over_the_limit_cuts_nothing(sandbox: CapsulateSandbox, api: FakeApi, tmp_path: Path) -> None:
    path = tmp_path / "big.bin"
    path.write_bytes(b"x" * (shell_mod.FILE_READ_PART_BYTES + 10))
    with pytest.raises(shell_mod.FileTooLarge):
        sandbox._shell.read(str(path), limit=shell_mod.FILE_READ_PART_BYTES + 9)
    folders = [w for a in api.execs() for w in a if w.endswith(".parts")]
    assert folders and not any(Path(f).exists() for f in folders)  # the size was asked, no part was cut
    assert not [a for a in api.execs() if "-rf" in a]  # so there was nothing to remove


def test_empty_files_are_written_and_read(sandbox: CapsulateSandbox, api: FakeApi, tmp_path: Path) -> None:
    # The files API refuses empty content, so an empty file is made by a command (its parents too).
    path = tmp_path / "new" / "empty.txt"
    assert sandbox.upload_files([(str(path), b"")])[0].error is None
    assert path.read_bytes() == b""
    assert oct(path.stat().st_mode & 0o777) == "0o644"
    assert not [b for m, p, b in api.calls if m == "POST" and p.endswith("/files")]
    assert sandbox.download_files([str(path)])[0].content == b""


def test_download_errors_are_named(sandbox: CapsulateSandbox, tmp_path: Path) -> None:
    (tmp_path / "dir").mkdir()
    res = sandbox.download_files([str(tmp_path / "missing.txt"), str(tmp_path / "dir"), "relative.txt"])
    assert [r.error for r in res] == ["file_not_found", "is_directory", "invalid_path"]


def test_an_upload_under_a_file_fails_alone(sandbox: CapsulateSandbox, tmp_path: Path) -> None:
    (tmp_path / "plain").write_text("x")
    res = sandbox.upload_files([(str(tmp_path / "plain" / "child.txt"), b"y"), (str(tmp_path / "ok.txt"), b"z")])
    assert res[0].error is not None
    assert res[1].error is None
    assert (tmp_path / "ok.txt").read_bytes() == b"z"


def test_uploads_are_handed_to_a_non_root_exec_user(sandbox: CapsulateSandbox, api: FakeApi, tmp_path: Path) -> None:
    sandbox.execute("true")
    sandbox._shell.uid = 1000
    sandbox._hand_over([str(tmp_path / "a.txt"), "/home/capsulate/b.txt"])
    chowns = [a for a in api.execs() if any("chown" in w for w in a)]
    assert chowns, "no hand-over ran"
    assert str(tmp_path / "a.txt") in chowns[-1]
    assert "/home/capsulate/b.txt" not in chowns[-1]


def test_negative_timeouts_are_refused(sandbox: CapsulateSandbox) -> None:
    with pytest.raises(ValueError, match="negative"):
        sandbox.execute("true", timeout=-1)


def test_output_past_the_inline_limit_comes_through_the_files_api(
    api: FakeApi, sandbox: CapsulateSandbox, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(shell_mod, "INLINE_OUTPUT_BYTES", 1000)
    argv = ["/bin/sh", "-c", "head -c 5000 /dev/zero | tr '\\0' x; echo; echo tail-marker"]
    full = sandbox._shell.run(argv, max_output=100_000)
    assert full.exit_code == 0 and full.truncated is False
    assert full.stdout == "x" * 5000 + "\ntail-marker\n"
    assert any(m == "GET" and p.endswith("/files") for m, p in api.routes())
    cut = sandbox._shell.run(argv, max_output=3000)
    assert cut.truncated is True
    assert len(cut.stdout) == 3000 and cut.stdout.endswith("tail-marker\n")
    assert not [p for p in Path("/tmp").glob("capsulate-job-*") if p.is_dir() and p.stat().st_mtime > time.time() - 60]
