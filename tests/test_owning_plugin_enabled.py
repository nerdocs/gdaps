"""Tests for plugin-app-aware enabled filtering.

An interface implementation must disappear from iteration when its *owning*
GDAPS plugin app is disabled via ``PluginMeta.enabled`` — even if the
implementation's own ``enabled()`` returns True. The persistence helpers in
``gdaps.tools`` round-trip that flag through the ``GdapsPlugin`` DB row.
"""

import pytest

from gdaps.api import Interface
from gdaps.api.base import _owning_plugin_enabled
from gdaps.models import GdapsPlugin
from gdaps.tools import set_plugin_enabled, hydrate_plugin_enabled_from_db
from tests.plugins.plugin1.apps import Plugin1Meta

PLUGIN1 = "tests.plugins.plugin1"


def _impl_in(module: str):
    """Return an instance whose owning module is *module*."""
    cls = type("X", (), {})
    cls.__module__ = module
    return cls()


def test_non_app_module_is_enabled():
    # this test module is not an installed app -> always treated as enabled
    assert _owning_plugin_enabled(_impl_in("tests.test_owning_plugin_enabled")) is True


def test_owning_plugin_enabled_follows_plugin_meta(monkeypatch):
    obj = _impl_in(PLUGIN1)
    monkeypatch.setattr(Plugin1Meta, "enabled", True, raising=False)
    assert _owning_plugin_enabled(obj) is True
    monkeypatch.setattr(Plugin1Meta, "enabled", False, raising=False)
    assert _owning_plugin_enabled(obj) is False


def test_obligatory_plugin_ignores_disabled_flag(monkeypatch):
    obj = _impl_in(PLUGIN1)
    monkeypatch.setattr(Plugin1Meta, "obligatory", True, raising=False)
    monkeypatch.setattr(Plugin1Meta, "enabled", False, raising=False)
    assert _owning_plugin_enabled(obj) is True


# --- integration through Interface iteration -------------------------------


class IThing(Interface):
    pass


class ThingImpl(IThing):
    weight = 0


# pretend this implementation ships with plugin1
ThingImpl.__module__ = PLUGIN1


def test_iteration_filters_disabled_plugin(monkeypatch):
    monkeypatch.setattr(Plugin1Meta, "enabled", True, raising=False)
    assert len(IThing) == 1
    assert ThingImpl not in [type(i) for i in IThing.disabled_plugins()]

    monkeypatch.setattr(Plugin1Meta, "enabled", False, raising=False)
    assert len(IThing) == 0
    assert list(IThing) == []
    assert ThingImpl in [type(i) for i in IThing.disabled_plugins()]


# --- persistence round-trip ------------------------------------------------


@pytest.mark.django_db
def test_set_and_hydrate_round_trip(monkeypatch):
    monkeypatch.setattr(Plugin1Meta, "enabled", True, raising=False)
    GdapsPlugin.objects.create(name=PLUGIN1, verbose_name="Plugin 1", enabled=True)

    set_plugin_enabled(PLUGIN1, False)
    assert Plugin1Meta.enabled is False
    assert GdapsPlugin.objects.get(name=PLUGIN1).enabled is False

    # simulate a fresh process: meta flag reset, then hydrated from DB
    monkeypatch.setattr(Plugin1Meta, "enabled", True, raising=False)
    hydrate_plugin_enabled_from_db()
    assert Plugin1Meta.enabled is False
