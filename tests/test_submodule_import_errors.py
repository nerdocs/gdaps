"""A plugin submodule that fails to import must not disappear quietly.

``load_plugin_submodules()`` skips such a module so one broken plugin cannot
take the site down — but everything the module contributed is then missing,
and the symptom shows up far from the cause. These tests pin the three things
that make it findable: the traceback in the log, the recorded failure, and the
``gdaps.E002`` system check built on it.
"""

import logging

import pytest

from gdaps.apps import check_plugin_submodule_imports
from gdaps.pluginmanager import PluginManager


@pytest.fixture(autouse=True)
def clear_import_errors():
    PluginManager.submodule_import_errors.clear()
    yield
    PluginManager.submodule_import_errors.clear()


def test_failed_submodule_import_is_recorded():
    modules = PluginManager.load_plugin_submodules("broken")

    assert modules == []
    assert "tests.plugins.plugin1.broken" in PluginManager.submodule_import_errors


def test_failed_submodule_import_logs_the_traceback(caplog):
    with caplog.at_level(logging.ERROR, logger="gdaps.pluginmanager"):
        PluginManager.load_plugin_submodules("broken")

    record = next(r for r in caplog.records if "broken" in r.getMessage())
    assert record.exc_info is not None, "the traceback must be in the log"


def test_strict_reraises_the_import_error():
    with pytest.raises(ImportError):
        PluginManager.load_plugin_submodules("broken", strict=True)


def test_successful_import_clears_a_previous_failure():
    PluginManager.submodule_import_errors["tests.plugins.plugin1.urls"] = ImportError(
        "stale"
    )
    PluginManager.load_plugin_submodules("urls")

    assert "tests.plugins.plugin1.urls" not in PluginManager.submodule_import_errors


def test_check_reports_recorded_failures():
    assert check_plugin_submodule_imports(None) == []

    PluginManager.load_plugin_submodules("broken")
    errors = check_plugin_submodule_imports(None)

    assert [e.id for e in errors] == ["gdaps.E002"]
    assert "tests.plugins.plugin1.broken" in errors[0].msg
