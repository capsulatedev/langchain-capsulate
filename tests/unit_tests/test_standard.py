"""Deep Agents' own standard sandbox tests, against a local stand-in for Capsulate (no key, no network).

The stand-in runs every command on this machine, so these check the backend's own code: the job runner, the
output and exit code, timeouts, the files calls and their error codes. The same tests run live against Capsulate
in tests/integration_tests.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fake_api import FakeApi
from standard import StandardSandboxTests

from langchain_capsulate import CapsulateSandbox


class TestCapsulateSandboxOnFakeApi(StandardSandboxTests):
    @pytest.fixture(scope="class")
    def sandbox(self, tmp_path_factory: pytest.TempPathFactory) -> Iterator[CapsulateSandbox]:
        api = FakeApi()
        cap = api.client()
        capsule = cap.capsules.launch("ubuntu-22.04-headless", size="1c2g")
        workdir = tmp_path_factory.mktemp("workspace")
        try:
            yield CapsulateSandbox(capsule=capsule, working_dir=str(workdir))
        finally:
            capsule.destroy()
            cap.close()
