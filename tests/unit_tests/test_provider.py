"""The `capsulate` provider for Deep Agents Code, through dcode's own registry and factory (Python 3.14, as dcode)."""

from __future__ import annotations

import importlib.metadata
from pathlib import Path

import pytest
from fake_api import FakeApi

pytest.importorskip("deepagents_code", reason="Deep Agents Code runs on Python 3.14 only")

from deepagents_code.integrations import sandbox_factory  # noqa: E402
from deepagents_code.integrations.sandbox_config import SandboxConfig  # noqa: E402
from deepagents_code.integrations.sandbox_provider import SandboxNotFoundError  # noqa: E402
from deepagents_code.integrations.sandbox_registry import SandboxRegistry  # noqa: E402

import langchain_capsulate.provider as provider_mod  # noqa: E402
from langchain_capsulate import CapsulateSandbox  # noqa: E402
from langchain_capsulate.provider import CapsulateProvider  # noqa: E402


@pytest.fixture
def api() -> FakeApi:
    return FakeApi()


@pytest.fixture
def provider(api: FakeApi, tmp_path: Path) -> CapsulateProvider:
    return CapsulateProvider(client=api.client(), working_dir=str(tmp_path / "workspace"))


def test_the_entry_point_names_the_provider() -> None:
    eps = {e.name: e for e in importlib.metadata.entry_points(group="deepagents_code.sandbox_providers")}
    assert eps["capsulate"].load() is CapsulateProvider


def test_dcode_finds_it_and_reads_its_metadata() -> None:
    registry = SandboxRegistry(config=SandboxConfig())
    assert "capsulate" in registry.available_providers()
    meta = registry.provider_metadata("capsulate")
    assert meta.working_dir == "/workspace"
    assert meta.supports_sandbox_id is True
    assert meta.supports_snapshot_name is False
    assert meta.install is not None
    assert meta.install.command(in_app=False) == "dcode install langchain-capsulate --package"


def test_a_new_sandbox_launches_the_default_template(provider: CapsulateProvider, api: FakeApi, tmp_path: Path) -> None:
    backend = provider.get_or_create()
    assert isinstance(backend, CapsulateSandbox)
    launch = api.capsules[backend.id]["launch"]
    assert launch["templateId"] == "ubuntu-22.04-headless"
    assert backend.execute("pwd").output.strip() == str(tmp_path / "workspace")


def test_template_size_and_region_come_from_params_or_the_environment(
    provider: CapsulateProvider, api: FakeApi, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CAPSULATE_SIZE", "2c4g")
    backend = provider.get_or_create(template="ubuntu", region="hel1")
    launch = api.capsules[backend.id]["launch"]
    assert (launch["templateId"], launch["size"], launch["region"]) == ("ubuntu", "2c4g", "hel1")


def test_an_existing_capsule_is_reattached_and_woken(provider: CapsulateProvider, api: FakeApi) -> None:
    first = provider.get_or_create()
    api.capsules[first.id]["status"] = "SUSPENDED"
    again = provider.get_or_create(sandbox_id=first.id)
    assert again.id == first.id
    assert api.capsules[first.id]["status"] == "ACTIVE"
    assert len(api.capsules) == 1


def test_a_gone_capsule_is_not_found(provider: CapsulateProvider, api: FakeApi) -> None:
    with pytest.raises(SandboxNotFoundError):
        provider.get_or_create(sandbox_id="sess-nope")
    first = provider.get_or_create()
    provider.delete(sandbox_id=first.id)
    with pytest.raises(SandboxNotFoundError):
        provider.get_or_create(sandbox_id=first.id)


def test_delete_destroys_and_a_second_delete_is_fine(provider: CapsulateProvider, api: FakeApi) -> None:
    backend = provider.get_or_create()
    provider.delete(sandbox_id=backend.id)
    assert api.capsules[backend.id]["status"] == "DESTROYED"
    provider.delete(sandbox_id=backend.id)


def test_unknown_arguments_are_refused(provider: CapsulateProvider) -> None:
    with pytest.raises(TypeError, match="unsupported"):
        provider.get_or_create(image="python:3.12")


def test_a_missing_key_is_said_when_a_sandbox_is_needed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CAPSULATE_API_KEY", raising=False)
    monkeypatch.delenv("DEEPAGENTS_CODE_CAPSULATE_API_KEY", raising=False)
    provider = CapsulateProvider()
    assert provider.metadata.name == "capsulate"
    with pytest.raises(ValueError, match="CAPSULATE_API_KEY"):
        provider.get_or_create()


def test_dcode_creates_uses_and_cleans_up_a_capsule(api: FakeApi, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """The path `dcode --sandbox capsulate` takes: registry, entry point, get_or_create, then delete at the end."""
    monkeypatch.setenv("CAPSULATE_API_KEY", "cap_live_fake")
    monkeypatch.setattr(provider_mod, "Capsulate", lambda *_a, **_k: api.client())
    monkeypatch.setattr(sandbox_factory, "_get_registry", lambda: SandboxRegistry(config=SandboxConfig()))
    original_init = CapsulateProvider.__init__

    def init(self: CapsulateProvider, *, client: object = None, working_dir: str = str(tmp_path / "ws")) -> None:
        original_init(self, client=client, working_dir=working_dir)  # type: ignore[arg-type]

    monkeypatch.setattr(CapsulateProvider, "__init__", init)
    with sandbox_factory.create_sandbox("capsulate") as backend:
        assert backend.execute("echo hello from capsulate").output == "hello from capsulate\n"
        sid = backend.id
    assert api.capsules[sid]["status"] == "DESTROYED"
