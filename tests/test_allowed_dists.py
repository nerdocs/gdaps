"""``alter_installed_apps(allowed_dists=…)`` limits plugin discovery to the named distributions."""

import importlib.metadata
from unittest.mock import MagicMock, patch

import pytest

from gdaps.pluginmanager import PluginManager, canonical_dist_name, plugin_entry_points


def entry_point(dist_name: str, value: str) -> MagicMock:
    ep = MagicMock(spec=importlib.metadata.EntryPoint)
    ep.name = value
    ep.value = value
    ep.dist = MagicMock()
    ep.dist.name = dist_name
    return ep


INSTALLED = [
    entry_point("myapp-wiki", "myapp.plugins.wiki"),
    entry_point("myapp_timetracker", "myapp.plugins.timetracker"),
    entry_point("myapp-billing", "myapp.plugins.billing"),
]


@pytest.fixture
def installed(monkeypatch):
    # The allow-list lives on the class; leave it as the next test expects it.
    monkeypatch.setattr(PluginManager, "allowed_dists", None)
    monkeypatch.setattr(PluginManager, "group", PluginManager.group)
    module = MagicMock(spec=[])  # no alter_installed_apps hook: auto-registered
    with (
        patch("importlib.metadata.entry_points", return_value=INSTALLED),
        patch("importlib.import_module", return_value=module),
    ):
        yield


def discover(allowed_dists=None) -> list[str]:
    return PluginManager.alter_installed_apps(
        ["gdaps"], "myapp.plugins", allowed_dists=allowed_dists
    )


@pytest.mark.parametrize(
    "name, canonical",
    [
        ("myapp-wiki", "myapp-wiki"),
        ("myapp_timetracker", "myapp-timetracker"),
        ("My.App__Plugin", "my-app-plugin"),
    ],
)
def test_names_are_compared_as_pep_503_says(name, canonical):
    assert canonical_dist_name(name) == canonical


def test_without_an_allow_list_every_distribution_is_found(installed):
    assert discover() == [
        "gdaps",
        "myapp.plugins.wiki",
        "myapp.plugins.timetracker",
        "myapp.plugins.billing",
    ]


def test_an_allow_list_keeps_only_the_named_distributions(installed):
    # "myapp-timetracker" names the distribution published as "myapp_timetracker".
    assert discover(["myapp-wiki", "myapp-timetracker"]) == [
        "gdaps",
        "myapp.plugins.wiki",
        "myapp.plugins.timetracker",
    ]


def test_the_allow_list_is_normalised_too(installed):
    assert discover(["MyApp_Wiki"]) == ["gdaps", "myapp.plugins.wiki"]


def test_an_empty_allow_list_finds_nothing(installed):
    assert discover([]) == ["gdaps"]


def test_later_lookups_keep_the_allow_list(installed):
    discover(["myapp-billing"])
    assert [ep.value for ep in plugin_entry_points("gdaps.plugins")] == [
        "myapp.plugins.billing"
    ]
