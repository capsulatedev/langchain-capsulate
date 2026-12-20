"""The backend against Capsulate itself: Deep Agents' standard tests, then the paths only a real capsule shows.

One capsule for the whole class, destroyed at the end. Run with:

    CAPSULATE_LIVE=1 CAPSULATE_API_KEY=... pytest tests/integration_tests -m live -v
"""

from __future__ import annotations

import os
import time
from collections.abc import Iterator

import pytest
from capsulate import Capsulate
from standard import StandardSandboxTests

from langchain_capsulate import CapsulateSandbox
from tests.integration_tests.live import BASE_URL, SIZE, TEMPLATE, skip_unless_live

pytestmark = [pytest.mark.live, skip_unless_live]


class TestCapsulateSandboxLive(StandardSandboxTests):
    @pytest.fixture(scope="class")
    def sandbox(self) -> Iterator[CapsulateSandbox]:
        cap = Capsulate(os.environ["CAPSULATE_API_KEY"], base_url=BASE_URL)
        capsule = cap.capsules.launch(TEMPLATE, size=SIZE)
        print(f"\nlaunched capsule {capsule.id} from {TEMPLATE}")
        try:
            backend = CapsulateSandbox(capsule=capsule)
            # One standard test runs `python`, which a stock Ubuntu has only as `python3`.
            backend.execute('command -v python >/dev/null || ln -s "$(command -v python3)" /usr/local/bin/python')
            yield backend
        finally:
            capsule.destroy()
            cap.close()
            print(f"destroyed capsule {capsule.id}")

    def test_live_command_longer_than_one_api_call(self, sandbox_backend: CapsulateSandbox) -> None:
        # One exec call waits at most 60 seconds inside the capsule; this one needs a second call.
        res = sandbox_backend.execute("sleep 75; echo finished", timeout=150)
        assert res.exit_code == 0, res.output
        assert res.output.strip().endswith("finished")

    def test_live_timeout_stops_the_command(self, sandbox_backend: CapsulateSandbox) -> None:
        started = time.monotonic()
        res = sandbox_backend.execute("echo begun; sleep 120", timeout=5)
        assert res.exit_code == 124
        assert "begun" in res.output
        assert time.monotonic() - started < 40
        # The bracket keeps pgrep from matching the shells that run this check (their command lines hold the pattern).
        again = sandbox_backend.execute("pgrep -f 'slee[p] 120' || echo none")
        assert again.output.strip() == "none"

    def test_live_file_larger_than_one_files_call(self, sandbox_backend: CapsulateSandbox) -> None:
        data = os.urandom(12 << 20)  # production takes about 5 MiB written and 2 MiB read in one files call
        [up] = sandbox_backend.upload_files([("/workspace/big.bin", data)])
        assert up.error is None
        [down] = sandbox_backend.download_files(["/workspace/big.bin"])
        assert down.error is None
        assert down.content == data

    def test_live_working_dir_and_user(self, sandbox_backend: CapsulateSandbox) -> None:
        res = sandbox_backend.execute("pwd; id -un; command -v python3")
        assert res.exit_code == 0, res.output
        lines = res.output.split()
        assert lines[0] == "/workspace"
        assert lines[2].endswith("python3")
