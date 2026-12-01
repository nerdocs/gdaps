"""Tests for ``gdaps.template`` helpers and ``PluginManager.alter_context_processors``."""

import importlib.metadata
from unittest.mock import MagicMock, patch

import pytest
from django.core.exceptions import ImproperlyConfigured

from gdaps.pluginmanager import PluginManager
from gdaps.template import insert_after, insert_before

# --------------------------------------------------------------------------- #
# insert_after / insert_before                                                #
# --------------------------------------------------------------------------- #

ANCHOR = "django.template.context_processors.request"
NEW = "myplugin.context_processors.my_cp"
NEW2 = "myplugin.context_processors.my_other_cp"


def test_insert_after_happy_path():
    cps = ["django.contrib.auth.context_processors.auth", ANCHOR, "tail.cp"]
    insert_after(cps, ANCHOR, NEW)
    assert cps == [
        "django.contrib.auth.context_processors.auth",
        ANCHOR,
        NEW,
        "tail.cp",
    ]


def test_insert_after_multiple_preserves_order():
    cps = [ANCHOR, "tail.cp"]
    insert_after(cps, ANCHOR, NEW, NEW2)
    assert cps == [ANCHOR, NEW, NEW2, "tail.cp"]


def test_insert_after_missing_anchor_raises():
    cps = ["a.cp", "b.cp"]
    with pytest.raises(
        ImproperlyConfigured, match="anchor context processor 'missing.cp'"
    ):
        insert_after(cps, "missing.cp", NEW)


def test_insert_after_no_op_when_to_insert_empty():
    cps = ["a.cp", "b.cp"]
    insert_after(cps, "a.cp")
    assert cps == ["a.cp", "b.cp"]


def test_insert_before_happy_path():
    cps = ["a.cp", ANCHOR, "tail.cp"]
    insert_before(cps, ANCHOR, NEW)
    assert cps == ["a.cp", NEW, ANCHOR, "tail.cp"]


def test_insert_before_multiple_preserves_order():
    cps = [ANCHOR]
    insert_before(cps, ANCHOR, NEW, NEW2)
    assert cps == [NEW, NEW2, ANCHOR]


def test_insert_before_missing_anchor_raises():
    cps = ["a.cp", "b.cp"]
    with pytest.raises(
        ImproperlyConfigured, match="anchor context processor 'missing.cp'"
    ):
        insert_before(cps, "missing.cp", NEW)


def test_insert_before_no_op_when_to_insert_empty():
    cps = ["a.cp", "b.cp"]
    insert_before(cps, "a.cp")
    assert cps == ["a.cp", "b.cp"]


# --------------------------------------------------------------------------- #
# PluginManager.alter_context_processors                                      #
# --------------------------------------------------------------------------- #


def test_alter_context_processors_raises_without_alter_installed_apps_first():
    """``cls.group`` must be set first by ``alter_installed_apps``."""
    PluginManager.group = ""
    with pytest.raises(
        ImproperlyConfigured,
        match=(
            r"Call PluginManager\.alter_installed_apps\(\) before "
            r"alter_context_processors\(\)"
        ),
    ):
        PluginManager.alter_context_processors([])


def test_alter_context_processors_calls_plugin_hook_with_default_backend():
    """Plugin hook is invoked and receives ``backend='django'`` by default."""
    mock_entry_point = MagicMock(spec=importlib.metadata.EntryPoint)
    mock_entry_point.dist.name = "mygroup-plugin"
    mock_entry_point.name = "test_plugin"
    mock_entry_point.value = "test_module:test_config"

    seen_backends: list[str] = []
    mock_module = MagicMock()

    def plugin_alter(context_processors, backend):
        seen_backends.append(backend)
        insert_after(context_processors, ANCHOR, NEW)

    mock_module.alter_context_processors = plugin_alter

    with (
        patch("importlib.metadata.entry_points") as mock_entry_points,
        patch("importlib.import_module") as mock_import_module,
    ):
        mock_entry_points.return_value = [mock_entry_point]
        mock_import_module.return_value = mock_module

        PluginManager.alter_installed_apps([], "mygroup")

        cps = ["django.contrib.auth.context_processors.auth", ANCHOR]
        result = PluginManager.alter_context_processors(cps)

    assert result is cps
    assert cps == [
        "django.contrib.auth.context_processors.auth",
        ANCHOR,
        NEW,
    ]
    assert seen_backends == ["django"]


def test_alter_context_processors_passes_custom_backend():
    """Custom ``backend`` argument is forwarded to plugin hooks unchanged."""
    mock_entry_point = MagicMock(spec=importlib.metadata.EntryPoint)
    mock_entry_point.dist.name = "mygroup-plugin"
    mock_entry_point.name = "test_plugin"
    mock_entry_point.value = "test_module:test_config"

    seen_backends: list[str] = []
    mock_module = MagicMock()

    def plugin_alter(context_processors, backend):
        seen_backends.append(backend)

    mock_module.alter_context_processors = plugin_alter

    with (
        patch("importlib.metadata.entry_points") as mock_entry_points,
        patch("importlib.import_module") as mock_import_module,
    ):
        mock_entry_points.return_value = [mock_entry_point]
        mock_import_module.return_value = mock_module

        PluginManager.alter_installed_apps([], "mygroup")

        PluginManager.alter_context_processors([], backend="jinja2")

    assert seen_backends == ["jinja2"]


def test_alter_context_processors_skips_plugins_without_hook():
    """Plugins that do not define ``alter_context_processors`` are skipped."""
    mock_entry_point = MagicMock(spec=importlib.metadata.EntryPoint)
    mock_entry_point.dist.name = "mygroup-plugin"
    mock_entry_point.name = "test_plugin"
    mock_entry_point.value = "test_module:test_config"

    # spec=[] ensures hasattr(module, "alter_context_processors") is False.
    mock_module = MagicMock(spec=[])

    with (
        patch("importlib.metadata.entry_points") as mock_entry_points,
        patch("importlib.import_module") as mock_import_module,
    ):
        mock_entry_points.return_value = [mock_entry_point]
        mock_import_module.return_value = mock_module

        PluginManager.alter_installed_apps([], "mygroup")

        cps = [ANCHOR]
        result = PluginManager.alter_context_processors(cps)

    assert result == [ANCHOR]


def test_alter_context_processors_runs_multiple_plugins_in_entry_point_order():
    """Two plugins each contribute; later plugin sees earlier plugin's insert."""
    ep_a = MagicMock(spec=importlib.metadata.EntryPoint)
    ep_a.dist.name = "mygroup-plugin"
    ep_a.name = "plugin_a"
    ep_a.value = "plugin_a:apps"

    ep_b = MagicMock(spec=importlib.metadata.EntryPoint)

    ep_b.dist.name = "mygroup-plugin"
    ep_b.name = "plugin_b"
    ep_b.value = "plugin_b:apps"

    module_a = MagicMock()
    module_a.alter_context_processors = lambda cps, backend: insert_after(
        cps, ANCHOR, NEW
    )

    module_b = MagicMock()
    module_b.alter_context_processors = lambda cps, backend: insert_after(
        cps, NEW, NEW2
    )

    def import_side_effect(name):
        return {"plugin_a": module_a, "plugin_b": module_b}[name]

    with (
        patch("importlib.metadata.entry_points") as mock_entry_points,
        patch("importlib.import_module", side_effect=import_side_effect),
    ):
        mock_entry_points.return_value = [ep_a, ep_b]

        PluginManager.alter_installed_apps([], "mygroup")
        cps = [ANCHOR]
        PluginManager.alter_context_processors(cps)

    assert cps == [ANCHOR, NEW, NEW2]
