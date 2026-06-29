from unittest.mock import MagicMock, patch

import pytest
from django.core.exceptions import ImproperlyConfigured
from django.core.management import call_command

from gdaps.exceptions import PluginError
from gdaps.models import GdapsPlugin


class _FakeMeta:
    pass


class _FakeApp:
    def __init__(self, name, verbose_name, meta):
        self.name = name
        self.verbose_name = verbose_name
        self.PluginMeta = meta


def _make_mock_plugin(
    name="tests.plugins.mockplugin",
    version="1.0.0",
    verbose_name="Mock Plugin",
    **meta_attrs,
):
    """Create a fake AppConfig-like object with a PluginMeta."""
    meta = _FakeMeta()
    meta.version = version
    meta.verbose_name = verbose_name
    for key, value in meta_attrs.items():
        setattr(meta, key, value)
    return _FakeApp(name=name, verbose_name=verbose_name, meta=meta)


@pytest.mark.django_db
def test_installplugins_creates_record_and_calls_install():
    """install() runs and a GdapsPlugin row is created for a new plugin."""
    install_mock = MagicMock()
    mock_app = _make_mock_plugin(install=install_mock)

    with patch("gdaps.tools.PluginManager.plugins", return_value=[mock_app]):
        call_command("installplugins")

    assert install_mock.call_count == 1
    assert GdapsPlugin.objects.filter(name="tests.plugins.mockplugin").exists()


@pytest.mark.django_db
def test_installplugins_force_reruns_on_existing():
    """install() is called again on every invocation, even when already synced."""
    install_mock = MagicMock()
    mock_app = _make_mock_plugin(install=install_mock)

    with patch("gdaps.tools.PluginManager.plugins", return_value=[mock_app]):
        call_command("installplugins")
        call_command("installplugins")

    assert install_mock.call_count == 2
    assert GdapsPlugin.objects.filter(name="tests.plugins.mockplugin").count() == 1


@pytest.mark.django_db
def test_installplugins_named_plugin_only():
    """A name argument installs only the matching plugin."""
    install_a = MagicMock()
    install_b = MagicMock()
    app_a = _make_mock_plugin(name="tests.plugins.a", install=install_a)
    app_b = _make_mock_plugin(name="tests.plugins.b", install=install_b)

    with patch("gdaps.tools.PluginManager.plugins", return_value=[app_a, app_b]):
        call_command("installplugins", "tests.plugins.a")

    assert install_a.call_count == 1
    assert install_b.call_count == 0
    assert GdapsPlugin.objects.filter(name="tests.plugins.a").exists()
    assert not GdapsPlugin.objects.filter(name="tests.plugins.b").exists()


@pytest.mark.django_db
def test_installplugins_without_hook_creates_record():
    """A plugin without an install() hook just gets its record ensured."""
    mock_app = _make_mock_plugin()  # PluginMeta has no install attr

    with patch("gdaps.tools.PluginManager.plugins", return_value=[mock_app]):
        call_command("installplugins")

    assert GdapsPlugin.objects.filter(name="tests.plugins.mockplugin").exists()


@pytest.mark.django_db
def test_installplugins_hook_failure_raises_plugin_error():
    """Exceptions raised by install() are wrapped in PluginError."""
    mock_app = _make_mock_plugin(install=MagicMock(side_effect=RuntimeError("boom")))

    with patch("gdaps.tools.PluginManager.plugins", return_value=[mock_app]):
        with pytest.raises(PluginError, match="Error calling install"):
            call_command("installplugins")


@pytest.mark.django_db
def test_installplugins_unknown_plugin_raises():
    """A name that matches no loaded plugin raises."""
    with patch("gdaps.tools.PluginManager.plugins", return_value=[]):
        with pytest.raises(PluginError, match="No plugin named"):
            call_command("installplugins", "tests.plugins.nonexistent")


@pytest.mark.django_db
def test_installplugins_invalid_version_raises():
    """A non-semver version for a new plugin raises ImproperlyConfigured."""
    mock_app = _make_mock_plugin(version="not-a-version")

    with patch("gdaps.tools.PluginManager.plugins", return_value=[mock_app]):
        with pytest.raises(ImproperlyConfigured, match="version number is incorrect"):
            call_command("installplugins")
