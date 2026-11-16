"""Reusable helpers for GDAPS.

This module exposes functions that are also wrapped by management
commands, so callers can run the same routines directly from Django
code (e.g. from an ``AppConfig.ready()``, a deployment hook, or a
test) without going through ``call_command``.
"""

import functools
import importlib.metadata
import logging

from django.apps import AppConfig
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured, ObjectDoesNotExist
from django.db import connections
from django.db.migrations.executor import MigrationExecutor
from django.utils.translation import gettext_lazy as _
from packaging.requirements import InvalidRequirement, Requirement
from packaging.utils import canonicalize_name
from semantic_version import Version

from gdaps import state
from gdaps.exceptions import PluginError
from gdaps.frontend.signals import send_registry_changed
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
        # .update() bypasses post_save, so do by hand what the signal would:
        # invalidate the state snapshot and announce the change to the frontend.
        state.invalidate()
        send_registry_changed(GdapsPlugin)
        return


def hydrate_plugin_enabled_from_db() -> bool:
    """Mirror the persisted ``enabled`` flags onto each plugin's ``PluginMeta``.

    The authoritative runtime source is :mod:`gdaps.state`; this function keeps
    ``PluginMeta.enabled`` in sync with it so plugin code that reads the flag
    directly sees the same value. Returns True on success, False when the
    database/table is not ready yet (e.g. before the first ``migrate``).
    """
    if not state.refresh(force=True):
        return False
    _mirror_to_plugin_meta(state.snapshot())
    return True


def _mirror_to_plugin_meta(rows: dict) -> None:
    """Copy ``enabled`` from a state snapshot onto the plugins' ``PluginMeta``."""
    for app in PluginManager.plugins():
        if app.name not in rows:
            continue
        meta = getattr(app, "PluginMeta", None)
        if meta is None or getattr(meta, "obligatory", False):
            continue
        meta.enabled = rows[app.name]["enabled"]


def ensure_hydrated() -> None:
    """Refresh the plugin state if stale, and mirror it onto ``PluginMeta``.

    Called on every interface iteration. The underlying snapshot is only re-read
    from the database once per ``GDAPS["PLUGIN_STATE_TTL"]``, so this is cheap
    enough for the request path — see :mod:`gdaps.state` for the convergence
    window this implies.
    """
    if state.refresh():
        _mirror_to_plugin_meta(state.snapshot())


@functools.cache
def _dependency_graph() -> dict[str, frozenset[str]]:
    """Map every plugin app of the plugin group to the plugin apps it requires directly.

    Built from the ``Requires-Dist`` metadata of the distributions that provide the
    entry points of :attr:`PluginManager.group`. A requirement guarded by an
    ``extra`` marker is optional and not counted. Apps of the same distribution do
    not depend on each other. The installed distributions do not change while the
    process runs, so the graph is built once.
    """
    if not PluginManager.group:
        return {}
    apps_of: dict[str, set[str]] = {}
    requires_of: dict[str, set[str]] = {}
    for entry_point in importlib.metadata.entry_points(group=PluginManager.group):
        dist = canonicalize_name(entry_point.dist.name)
        apps_of.setdefault(dist, set()).add(entry_point.value.split(":", 1)[0])
        required = requires_of.setdefault(dist, set())
        for spec in entry_point.dist.requires or []:
            try:
                req = Requirement(spec)
            except InvalidRequirement:
                continue
            if req.marker is not None and "extra" in str(req.marker):
                continue
            required.add(canonicalize_name(req.name))
    return {
        app: frozenset(
            other
            for dep in requires_of[dist]
            if dep != dist
            for other in apps_of.get(dep, ())
        )
        for dist, apps in apps_of.items()
        for app in apps
    }


def _closure(start: str, edges: dict[str, frozenset[str]]) -> set[str]:
    seen: set[str] = set()
    todo = list(edges.get(start, ()))
    while todo:
        name = todo.pop()
        if name in seen or name == start:
            continue
        seen.add(name)
        todo.extend(edges.get(name, ()))
    return seen


def plugin_requirements(name: str) -> set[str]:
    """Return the plugin apps the plugin app ``name`` requires, transitively.

    Taken from the distribution metadata, so a dependency is declared once — in
    ``pyproject.toml`` — and never a second time on the plugin. Use it to refuse
    (or follow up) switching a plugin on while a requirement is off.
    """
    return _closure(name, _dependency_graph())


def plugin_dependents(name: str) -> set[str]:
    """Return the plugin apps that require the plugin app ``name``, transitively.

    The reverse of :func:`plugin_requirements`: the plugins that stop working when
    ``name`` is switched off.
    """
    reverse: dict[str, set[str]] = {}
    for app, required in _dependency_graph().items():
        for dep in required:
            reverse.setdefault(dep, set()).add(app)
    return _closure(name, {k: frozenset(v) for k, v in reverse.items()})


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
