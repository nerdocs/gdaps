from unittest.mock import MagicMock, patch

import pytest
from django.core.management import call_command

from gdaps.exceptions import PluginError
from gdaps.models import GdapsPlugin


class _FakeMeta:
    pass


class _FakeApp:
    def __init__(self, name, meta):
        self.name = name
        self.PluginMeta = meta


def _make_mock_plugin(name="tests.plugins.mockplugin", **meta_attrs):
    """Create a fake AppConfig-like object with a PluginMeta."""
    meta = _FakeMeta()
    for key, value in meta_attrs.items():
        setattr(meta, key, value)
    return _FakeApp(name=name, meta=meta)


@pytest.mark.django_db
def test_uninstall_calls_hook_and_removes_record():
    """uninstall() is called and the GdapsPlugin row is removed."""
    GdapsPlugin.objects.create(name="tests.plugins.mockplugin", version="1.0.0")
    uninstall_mock = MagicMock()
    mock_app = _make_mock_plugin(uninstall=uninstall_mock)

    with patch("gdaps.tools.PluginManager.plugins", return_value=[mock_app]):
        call_command("uninstallplugins", "tests.plugins.mockplugin")

    assert uninstall_mock.call_count == 1
    assert not GdapsPlugin.objects.filter(name="tests.plugins.mockplugin").exists()


@pytest.mark.django_db
def test_uninstall_without_hook_still_removes_record():
    """A plugin without an uninstall() hook just gets its record removed."""
    GdapsPlugin.objects.create(name="tests.plugins.mockplugin", version="1.0.0")
    mock_app = _make_mock_plugin()  # PluginMeta has no uninstall attr

    with patch("gdaps.tools.PluginManager.plugins", return_value=[mock_app]):
        call_command("uninstallplugins", "tests.plugins.mockplugin")

    assert not GdapsPlugin.objects.filter(name="tests.plugins.mockplugin").exists()


@pytest.mark.django_db
def test_uninstall_hook_failure_raises_plugin_error():
    """Exceptions raised by uninstall() are wrapped in PluginError."""
    GdapsPlugin.objects.create(name="tests.plugins.mockplugin", version="1.0.0")
    mock_app = _make_mock_plugin(uninstall=MagicMock(side_effect=RuntimeError("boom")))

    with patch("gdaps.tools.PluginManager.plugins", return_value=[mock_app]):
        with pytest.raises(PluginError, match="Error calling uninstall"):
            call_command("uninstallplugins", "tests.plugins.mockplugin")

    # The record is kept when the hook fails (the delete is never reached).
    assert GdapsPlugin.objects.filter(name="tests.plugins.mockplugin").exists()


@pytest.mark.django_db
def test_uninstall_orphaned_record_removes_row_without_hook():
    """An orphaned row (code gone) is removed even though the hook can't run."""
    GdapsPlugin.objects.create(name="tests.plugins.gone", version="1.0.0")

    with patch("gdaps.tools.PluginManager.plugins", return_value=[]):
        call_command("uninstallplugins", "tests.plugins.gone")

    assert not GdapsPlugin.objects.filter(name="tests.plugins.gone").exists()


@pytest.mark.django_db
def test_uninstall_unknown_plugin_raises():
    """Uninstalling a name that is neither loaded nor in the DB raises."""
    with patch("gdaps.tools.PluginManager.plugins", return_value=[]):
        with pytest.raises(PluginError, match="No plugin named"):
            call_command("uninstallplugins", "tests.plugins.nonexistent")
