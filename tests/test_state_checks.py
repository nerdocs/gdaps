"""Tests for narrowing checks on the plugin state.

A host may register checks that switch a plugin off in a context it knows of
(a tenant, a site) — :func:`gdaps.state.plugin_enabled` then asks them. They can
only narrow: a plugin off for the installation stays off, an obligatory plugin
stays on, and :func:`gdaps.state.plugin_installation_enabled` ignores them.
"""

import pytest

from gdaps import state
from gdaps.api.base import _owning_plugin_enabled
from tests.plugins.plugin1.apps import Plugin1Meta

PLUGIN1 = "tests.plugins.plugin1"


@pytest.fixture
def check():
    """Register a check whose answer the test sets; unregister afterwards."""
    answers = {}

    def _check(name: str) -> bool:
        return answers.get(name, True)

    state.register_check(_check)
    yield answers
    state.unregister_check(_check)


def test_check_narrows(check, monkeypatch):
    monkeypatch.setattr(Plugin1Meta, "enabled", True, raising=False)
    assert state.plugin_enabled(PLUGIN1) is True
    check[PLUGIN1] = False
    assert state.plugin_enabled(PLUGIN1) is False


def test_check_cannot_widen(check, monkeypatch):
    monkeypatch.setattr(Plugin1Meta, "enabled", False, raising=False)
    check[PLUGIN1] = True
    assert state.plugin_enabled(PLUGIN1) is False


def test_obligatory_ignores_checks(check, monkeypatch):
    monkeypatch.setattr(Plugin1Meta, "obligatory", True, raising=False)
    check[PLUGIN1] = False
    assert state.plugin_enabled(PLUGIN1) is True


def test_installation_reader_ignores_checks(check, monkeypatch):
    monkeypatch.setattr(Plugin1Meta, "enabled", True, raising=False)
    check[PLUGIN1] = False
    assert state.plugin_installation_enabled(PLUGIN1) is True


def test_non_plugin_app_never_asks_checks(check):
    check["tests"] = False
    assert state.plugin_enabled("tests") is True


def test_raising_check_counts_as_off(monkeypatch, caplog):
    monkeypatch.setattr(Plugin1Meta, "enabled", True, raising=False)

    def broken(name: str) -> bool:
        raise RuntimeError("boom")

    state.register_check(broken)
    try:
        assert state.plugin_enabled(PLUGIN1) is False
    finally:
        state.unregister_check(broken)
    assert "boom" in caplog.text


def test_register_is_idempotent(monkeypatch):
    monkeypatch.setattr(Plugin1Meta, "enabled", True, raising=False)
    calls = []

    def counting(name: str) -> bool:
        calls.append(name)
        return True

    state.register_check(counting)
    state.register_check(counting)
    try:
        state.plugin_enabled(PLUGIN1)
    finally:
        state.unregister_check(counting)
    assert calls == [PLUGIN1]
    state.unregister_check(counting)  # unknown check: no error


def test_interface_iteration_follows_check(check, monkeypatch):
    impl = type("X", (), {})
    impl.__module__ = PLUGIN1
    monkeypatch.setattr(Plugin1Meta, "enabled", True, raising=False)
    check[PLUGIN1] = False
    assert _owning_plugin_enabled(impl()) is False


def test_installation_only_ignores_checks(check, monkeypatch):
    monkeypatch.setattr(Plugin1Meta, "enabled", True, raising=False)
    monkeypatch.setattr(Plugin1Meta, "installation_only", True, raising=False)
    check[PLUGIN1] = False
    assert state.plugin_enabled(PLUGIN1) is True
