"""The dcode provider against Capsulate itself: create, reattach, delete, and the error for a deleted capsule."""

from __future__ import annotations

import os

import pytest

from tests.integration_tests.live import BASE_URL, TEMPLATE, skip_unless_live

pytestmark = [pytest.mark.live, skip_unless_live]

pytest.importorskip("deepagents_code", reason="Deep Agents Code needs Python 3.14")

from capsulate import Capsulate  # noqa: E402
from deepagents_code.integrations.sandbox_provider import SandboxNotFoundError  # noqa: E402

from langchain_capsulate.provider import CapsulateProvider  # noqa: E402


def test_live_provider_round_trip() -> None:
    cap = Capsulate(os.environ["CAPSULATE_API_KEY"], base_url=BASE_URL)
    provider = CapsulateProvider(client=cap)
    backend = provider.get_or_create(template=TEMPLATE)
    print(f"\nlaunched capsule {backend.id}")
    try:
        assert backend.execute("echo hi > note.txt").exit_code == 0
        again = provider.get_or_create(sandbox_id=backend.id)
        assert again.execute("cat note.txt").output == "hi\n"
    finally:
        provider.delete(sandbox_id=backend.id)
        print(f"deleted capsule {backend.id}")
    provider.delete(sandbox_id=backend.id)  # a second delete is fine
    with pytest.raises(SandboxNotFoundError):
        provider.get_or_create(sandbox_id=backend.id)
    cap.close()
