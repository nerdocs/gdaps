"""Reusable helpers for GDAPS.

This module exposes functions that are also wrapped by management
commands, so callers can run the same routines directly from Django
code (e.g. from an ``AppConfig.ready()``, a deployment hook, or a
test) without going through ``call_command``.
"""

import logging

from django.apps import AppConfig
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured, ObjectDoesNotExist
from django.db import connections
from django.db.migrations.executor import MigrationExecutor
from django.utils.translation import gettext_lazy as _
from semantic_version import Version

from gdaps.exceptions import PluginError
from gdaps.models import GdapsPlugin
from gdaps.pluginmanager import PluginManager

logger = logging.getLogger(__name__)


def set_plugin_enabled(name: str, enabled: bool) -> None:
    """Enable or disable a plugin, persistently and at runtime.

    Updates both the in-memory ``PluginMeta.enabled`` flag (which the interface
    iteration filters on) and the persistent :class:`GdapsPlugin` row, so the change
    survives a server restart. Obligatory plugins cannot be disabled — ``enabled`` is
    forced to True for them.
    """
    for app in PluginManager.plugins():
        if app.name != name:
            continue
        meta = getattr(app, "PluginMeta", None)
        if meta is None:
            return
        if getattr(meta, "obligatory", False):
            enabled = True
        meta.enabled = bool(enabled)
        GdapsPlugin.objects.filter(name=name).update(enabled=bool(enabled))
        return


def hydrate_plugin_enabled_from_db() -> bool:
    """Load persisted ``enabled`` flags from the DB into each plugin's PluginMeta.

    Mirrors the persistent ``GdapsPlugin.enabled`` rows onto the in-memory
    ``PluginMeta.enabled`` (the runtime source the interface iteration reads), so a
    disable survives a restart. Returns True on success, False when the database/table
    is not ready yet (e.g. before the first ``migrate``).
    """
    try:
        rows = dict(GdapsPlugin.objects.values_list("name", "enabled"))
    except Exception:
        # DB/table not ready (pre-migrate), unavailable, or blocked (e.g. in
        # tests without DB access) — skip; ``ensure_hydrated`` retries later.
        return False
    for app in PluginManager.plugins():
        if app.name not in rows:
            continue
        meta = getattr(app, "PluginMeta", None)
        if meta is None or getattr(meta, "obligatory", False):
            continue
        meta.enabled = rows[app.name]
    return True


_hydrated = False


def ensure_hydrated() -> None:
    """Hydrate persisted enabled flags once, lazily, on first interface iteration.

    Done lazily (rather than in ``AppConfig.ready()``) so the DB is queried only at
    request time, when the connection is guaranteed ready — avoiding Django's
    "database access during app initialization" warning and the not-yet-migrated case.
    """
    global _hydrated
    if _hydrated:
        return
    if hydrate_plugin_enabled_from_db():
        _hydrated = True


def _is_database_synchronized(database: str) -> bool:
    """Return True if all migrations have been applied on ``database``."""
    connection = connections[database]
    connection.prepare_database()
    executor = MigrationExecutor(connection)
    targets = executor.loader.graph.leaf_nodes()
    return not executor.migration_plan(targets)


def _copy_plugin_to_db(app: AppConfig, db_plugin: GdapsPlugin) -> None:
    meta = app.PluginMeta
    db_plugin.name = app.name
    db_plugin.verbose_name = getattr(
        meta, "verbose_name", app.name.replace("_", " ").capitalize()
    )
    db_plugin.author = getattr(meta, "author", _("unknown"))
    db_plugin.author_email = getattr(meta, "author_email", "")
    db_plugin.vendor = getattr(meta, "vendor", "")
    db_plugin.category = getattr(meta, "category", _("Miscellaneous"))
    db_plugin.description = getattr(meta, "description", "")
    db_plugin.hidden = getattr(meta, "hidden", False)
    if getattr(meta, "obligatory", False):
        # obligatory plugins cannot be disabled
        db_plugin.enabled = True
    db_plugin.version = app.PluginMeta.version
    db_plugin.requires = getattr(meta, "requires", "")

    db_plugin.save()


def sync_plugins(database: str = "default") -> None:
    """Synchronize all installed plugins into the database.

    Parses all plugins found by :class:`PluginManager`, mirrors their
    ``PluginMeta`` into :class:`GdapsPlugin` rows, runs ``install()`` on
    newly discovered plugins, and removes orphaned rows whose code is no
    longer on disk.

    This is the same routine invoked by the ``syncplugins`` management
    command. Call it from Django code when you need to re-sync plugin
    metadata without shelling out to ``call_command``.
    """
    logger.info(" ⌛ Searching for plugins...")
    for app in PluginManager.plugins():
        logger.info(f"   ➤ {app.name} ({app.PluginMeta.version})")

        try:
            db_plugin = GdapsPlugin.objects.get(name=app.name)

            file_version = app.PluginMeta.version
            if Version(file_version) > Version(db_plugin.version):
                # there is a newer version available on disk

                # TODO: check PluginMeta.requires here

                logger.warning(
                    f"     There is a newer version of the '{app.verbose_name}' plugin available."
                )

                for db in settings.DATABASES.keys():
                    if not _is_database_synchronized(db):
                        raise PluginError(
                            "Plugin version upgrade detected. Please run the 'migrate' management "
                            "command first to update plugins."
                        )

            # Copy metadata to DB in any case, as other things as version could have changed too.
            _copy_plugin_to_db(app, db_plugin)

            # TODO: run upgrade procedure of plugin

        except ObjectDoesNotExist:
            logger.info(f"     Plugin '{app.verbose_name}' is new, syncing to DB.")
            # A new plugin needs its record created and its install() hook run
            # exactly once — which is precisely what install_plugin() does for a
            # single, not-yet-synced plugin. Delegate so the install path lives
            # in one place.
            # TODO: add requires check
            install_plugin(name=app.name, database=database)

    logger.info(" ⌛ Searching for orphaned plugins in database...")
    for plugin in PluginManager.orphaned_plugins():
        if _is_database_synchronized(database):
            plugin.delete()
            logger.info(f"   ➤ {plugin.name} removed from database.")
        else:
            logger.info(f"   ➤ {plugin.name}")


def install_plugin(name: str | None = None, database: str = "default") -> None:
    """Run plugins' ``install()`` hook and ensure their database record exists.

    Counterpart of :func:`uninstall_plugin`. For each targeted plugin, makes sure a
    :class:`GdapsPlugin` row exists (mirroring its ``PluginMeta``), then calls
    ``PluginMeta.install()`` so it can set up the vendor-owned data it needs.

    Unlike :func:`sync_plugins` — which only calls ``install()`` the first time a plugin
    is discovered — this runs ``install()`` on *every* invocation. Plugins should
    therefore make ``install()`` idempotent.

    This is the routine invoked by the ``installplugins`` management command.

    Args:
        name: Dotted app name of a single plugin to install. If ``None`` (the default),
            every installed plugin is processed.
        database: Database alias the ``GdapsPlugin`` record is read from.

    Raises:
        PluginError: If ``name`` is given but no such plugin is loaded, or if a plugin's
            ``install()`` method raises.
        ImproperlyConfigured: If a new plugin's version string is not a valid SemVer.
    """
    if name is not None:
        targets = [app for app in PluginManager.plugins() if app.name == name]
        if not targets:
            raise PluginError(f"No plugin named '{name}' is installed.")
    else:
        targets = PluginManager.plugins()

    for app in targets:
        try:
            db_plugin = GdapsPlugin.objects.using(database).get(name=app.name)
        except ObjectDoesNotExist:
            db_plugin = GdapsPlugin()
            version = app.PluginMeta.version
            try:
                Version(version)
            except ValueError:
                raise ImproperlyConfigured(
                    f"Plugin '{app.name}' version number is incorrect: '{version}'"
                )
        _copy_plugin_to_db(app, db_plugin)

        if hasattr(app.PluginMeta, "install"):
            logger.info(f" ⌛ Installing plugin '{app.name}'...")
            try:
                app.PluginMeta.install()
            except Exception as e:
                raise PluginError(
                    f"Error calling install() method of '{app.name}' plugin"
                ) from e


def uninstall_plugin(name: str, database: str = "default") -> None:
    """Run a plugin's ``uninstall()`` hook and remove its database record.

    Counterpart of the ``install()`` call in :func:`sync_plugins`. Calls
    ``PluginMeta.uninstall()`` on the named plugin (if it defines one) so it can
    clean up vendor-owned data it created, then deletes the persistent
    :class:`GdapsPlugin` row.

    The plugin's code must still be importable (i.e. its app is still in
    ``INSTALLED_APPS``) for the ``uninstall()`` hook to run — uninstall the
    plugin's data *before* removing its package. If the code is already gone (an
    orphaned row), the row is removed but the hook cannot run, and a warning is
    logged.

    This is the routine invoked by the ``uninstallplugins`` management command.

    Raises:
        PluginError: If no plugin and no database row with that name exist, or
            if the plugin's ``uninstall()`` method raises.
    """
    app = None
    for plugin in PluginManager.plugins():
        if plugin.name == name:
            app = plugin
            break

    if app is not None:
        meta = getattr(app, "PluginMeta", None)
        if meta is not None and hasattr(meta, "uninstall"):
            logger.info(f" ⌛ Uninstalling plugin '{name}'...")
            try:
                meta.uninstall()
            except Exception as e:
                raise PluginError(
                    f"Error calling uninstall() method of '{name}' plugin"
                ) from e
    else:
        if not GdapsPlugin.objects.using(database).filter(name=name).exists():
            raise PluginError(f"No plugin named '{name}' is installed.")
        logger.warning(
            f"Plugin '{name}' is not loaded (code removed?); its uninstall() hook "
            f"cannot run. Removing its database record only."
        )

    deleted, _ = GdapsPlugin.objects.using(database).filter(name=name).delete()
    if deleted:
        logger.info(f"   ➤ {name} removed from database.")
