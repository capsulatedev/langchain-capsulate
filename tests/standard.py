"""Deep Agents' standard sandbox tests, with the marks this backend needs; run on the stand-in and live."""

from __future__ import annotations

import pytest
from langchain_tests.integration_tests import SandboxIntegrationTests

_GLOB_ABSOLUTE = "Deep Agents 0.7.53's BaseSandbox.glob() returns absolute paths; langchain-tests 1.2.0 expects relative ones"


class StandardSandboxTests(SandboxIntegrationTests):
    """`SandboxIntegrationTests` with the known gaps marked. Subclasses provide the `sandbox` fixture."""

    # Root reads a chmod 000 file, and headless capsules run commands as root. Whether root may here depends on the
    # machine running the tests (a container without CAP_DAC_OVERRIDE refuses it), so the mark is not strict.
    @pytest.mark.xfail(reason="commands run as root, as on a headless capsule; root reads a chmod 000 file", strict=False)
    def test_download_error_permission_denied(self, sandbox_backend, sandbox_test_root) -> None:  # type: ignore[no-untyped-def]
        super().test_download_error_permission_denied(sandbox_backend, sandbox_test_root)

    # langchain-tests 1.2.0 predates two behaviours of Deep Agents 0.7.53's own BaseSandbox, which this backend
    # inherits unchanged: glob() returns absolute paths, and write() replaces an existing file.
    @pytest.mark.xfail(reason=_GLOB_ABSOLUTE, strict=True)
    def test_glob(self, sandbox_backend, sandbox_test_root) -> None:  # type: ignore[no-untyped-def]
        super().test_glob(sandbox_backend, sandbox_test_root)

    @pytest.mark.xfail(reason=_GLOB_ABSOLUTE, strict=True)
    def test_glob_basic_pattern(self, sandbox_backend, sandbox_test_root) -> None:  # type: ignore[no-untyped-def]
        super().test_glob_basic_pattern(sandbox_backend, sandbox_test_root)

    @pytest.mark.xfail(reason=_GLOB_ABSOLUTE, strict=True)
    def test_glob_with_directories(self, sandbox_backend, sandbox_test_root) -> None:  # type: ignore[no-untyped-def]
        super().test_glob_with_directories(sandbox_backend, sandbox_test_root)

    @pytest.mark.xfail(reason=_GLOB_ABSOLUTE, strict=True)
    def test_glob_hidden_files_explicitly(self, sandbox_backend, sandbox_test_root) -> None:  # type: ignore[no-untyped-def]
        super().test_glob_hidden_files_explicitly(sandbox_backend, sandbox_test_root)

    @pytest.mark.xfail(reason=_GLOB_ABSOLUTE, strict=True)
    def test_glob_with_character_class(self, sandbox_backend, sandbox_test_root) -> None:  # type: ignore[no-untyped-def]
        super().test_glob_with_character_class(sandbox_backend, sandbox_test_root)

    @pytest.mark.xfail(reason=_GLOB_ABSOLUTE, strict=True)
    def test_glob_with_question_mark(self, sandbox_backend, sandbox_test_root) -> None:  # type: ignore[no-untyped-def]
        super().test_glob_with_question_mark(sandbox_backend, sandbox_test_root)

    @pytest.mark.xfail(reason="Deep Agents 0.7.53's BaseSandbox.write() replaces an existing file", strict=True)
    def test_write_existing_file_fails(self, sandbox_backend, sandbox_test_root) -> None:  # type: ignore[no-untyped-def]
        super().test_write_existing_file_fails(sandbox_backend, sandbox_test_root)
