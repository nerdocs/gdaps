"""Tests for the plugin dependency helpers in ``gdaps.tools``.

Dependencies come from the distributions' ``Requires-Dist`` metadata, mapped to
plugin apps through the entry points of the plugin group.
"""

import importlib.metadata
from types import SimpleNamespace

import pytest

from gdaps import tools
from gdaps.pluginmanager import PluginManager

GROUP = "foo_bar.plugins"


def _ep(module: str, dist: str, requires: list[str]):
    return SimpleNamespace(
        value=f"{module}:apps.Config",
        dist=SimpleNamespace(name=dist, requires=requires),
    )


@pytest.fixture
def graph(monkeypatch):
    """core <- patients <- (billing, lab); billing also <- reports; extras ignored."""
    eps = [
        _ep("foo.core", "foo-core", ["django>=5"]),
        _ep("foo.employees", "foo-core", ["django>=5"]),
        _ep("foo.plugins.patients", "foo_patients", ["Foo.Core>=1"]),
        _ep(
            "foo.plugins.billing",
            "foo-billing",
            ["foo-patients", 'foo-lab; extra == "lab"'],
        ),
        _ep("foo.plugins.lab", "foo-lab", ["foo-patients ; python_version>'3'"]),
        _ep("foo.plugins.reports", "foo-reports", ["foo-billing[pdf]"]),
    ]
    monkeypatch.setattr(PluginManager, "group", GROUP)
    monkeypatch.setattr(
        importlib.metadata,
        "entry_points",
        lambda group: eps if group == GROUP else [],
    )
    tools._dependency_graph.cache_clear()
    yield
    tools._dependency_graph.cache_clear()


def test_requirements_are_transitive(graph):
    assert tools.plugin_requirements("foo.plugins.reports") == {
        "foo.plugins.billing",
        "foo.plugins.patients",
        "foo.core",
        "foo.employees",
    }


def test_optional_extras_are_not_requirements(graph):
    assert "foo.plugins.lab" not in tools.plugin_requirements("foo.plugins.billing")


def test_dependents_are_transitive(graph):
    assert tools.plugin_dependents("foo.plugins.patients") == {
        "foo.plugins.billing",
        "foo.plugins.lab",
        "foo.plugins.reports",
    }


def test_apps_of_one_distribution_do_not_depend_on_each_other(graph):
    assert tools.plugin_requirements("foo.employees") == set()
    assert "foo.employees" not in tools.plugin_dependents("foo.core")
    assert "foo.core" not in tools.plugin_dependents("foo.employees")


def test_unknown_plugin_has_no_dependencies(graph):
    assert tools.plugin_requirements("nope") == set()
    assert tools.plugin_dependents("nope") == set()


def test_no_group_means_no_graph(monkeypatch):
    monkeypatch.setattr(PluginManager, "group", "")
    tools._dependency_graph.cache_clear()
    try:
        assert tools.plugin_requirements("foo.core") == set()
    finally:
        tools._dependency_graph.cache_clear()
