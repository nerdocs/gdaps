"""Live plugin state with a bounded staleness window.

Whether a plugin is enabled or hidden can be toggled at runtime (Django admin,
:func:`gdaps.tools.set_plugin_enabled`, a deployment hook). Everything that
filters on that state — interface iteration, the URL gate, the frontend
registry — must see the change without a server restart, but must not hit the
database on every single request either.

This module is the single source of truth for that decision. It keeps a
process-local snapshot of the :class:`~gdaps.models.GdapsPlugin` rows and
refreshes it when it is older than ``GDAPS["PLUGIN_STATE_TTL"]`` seconds.
A ``post_save``/``post_delete`` signal on ``GdapsPlugin`` invalidates the
snapshot immediately — but only *in the worker that performed the write*.

.. important:: **Convergence window.**

    In a multi-process or multi-host deployment, a toggle made in one worker
    becomes visible to the other workers after at most ``PLUGIN_STATE_TTL``
    seconds (default: 5). This is not instant cross-worker consistency, and
    it deliberately is not: a shared generation counter would either require
    a cross-process cache backend (Django's default ``LocMemCache`` is
    per-process and would silently provide no convergence at all) or cost a
    network round trip per request — which is exactly the cost the snapshot
    exists to avoid. Lower the TTL if you need a tighter window; the price is
    one small query per worker per TTL.

If the database is not reachable (before the first ``migrate``, in tests
without DB access, during an outage), the snapshot stays empty and every
lookup falls back to the plugin's declared ``PluginMeta`` flags. That makes
the fallback identical to a fresh installation whose plugins were never
synced to the database.

**Narrowing checks.** A host may know of a context in which a plugin is off
although the installation has it on — a tenant that switched it off for
itself, say. GDAPS knows nothing of such contexts; the host registers a
callable with :func:`register_check`, and :func:`plugin_enabled` asks every
registered check once the installation level says "on". A check can only
narrow: it is never consulted for an obligatory plugin, an
``installation_only`` one, or one that is off for the installation. :func:`plugin_installation_enabled` answers the installation
level alone, for whoever administers it. A check that raises counts as "off"
(and is logged): failing closed is the only safe reading of "could not tell".
"""

import logging
import threading
import time
from collections.abc import Callable

logger = logging.getLogger(__name__)

__all__ = [
    "invalidate",
    "plugin_enabled",
    "plugin_hidden",
    "plugin_installation_enabled",
    "refresh",
    "register_check",
    "snapshot",
    "unregister_check",
]

_lock = threading.Lock()

#: name -> {"enabled": bool, "hidden": bool}, mirroring the GdapsPlugin rows.
_snapshot: dict[str, dict[str, bool]] = {}

#: monotonic timestamp of the last fetch attempt, None = never fetched.
_fetched_at: float | None = None

#: Narrowing checks, in registration order — see the module docstring.
_checks: list[Callable[[str], bool]] = []


def register_check(check: Callable[[str], bool]) -> None:
    """Register ``check(plugin_name) -> bool`` as a narrowing check.

    Registering the same callable twice has no effect. Call it from an
    ``AppConfig.ready()``; the check runs on every :func:`plugin_enabled` call
    for a non-obligatory plugin the installation has on, so it must be cheap and
    must not hit the database per call.
    """
    if check not in _checks:
        _checks.append(check)


def unregister_check(check: Callable[[str], bool]) -> None:
    """Remove a check registered with :func:`register_check`, if present."""
    if check in _checks:
        _checks.remove(check)


def _ttl() -> float:
    from gdaps.conf import gdaps_settings

    return float(gdaps_settings.PLUGIN_STATE_TTL)


def _fetch() -> dict[str, dict[str, bool]] | None:
    """Read all plugin rows. Returns None if the database is not usable."""
    try:
        from gdaps.models import GdapsPlugin

        return {
            name: {"enabled": enabled, "hidden": hidden}
            for name, enabled, hidden in GdapsPlugin.objects.values_list(
                "name", "enabled", "hidden"
            )
        }
    except Exception as e:
        # DB/table not ready (pre-migrate), unavailable, or blocked (e.g. in
        # tests without DB access). Fall back to PluginMeta; retry after TTL.
        logger.debug(f"Plugin state could not be read from the database: {e}")
        return None


def refresh(force: bool = False) -> bool:
    """Re-read the plugin state from the database if the snapshot is stale.

    Args:
        force: Refresh regardless of the TTL. Use after a write that must be
            visible immediately in this process.

    Returns:
        True if the database was actually queried and the snapshot replaced,
        False if the cached snapshot was still fresh or the database was
        unreachable.
    """
    global _snapshot, _fetched_at

    with _lock:
        now = time.monotonic()
        if not force and _fetched_at is not None and (now - _fetched_at) < _ttl():
            return False
        rows = _fetch()
        # Stamp the time even on failure, so an unreachable database is
        # retried once per TTL instead of on every single lookup.
        _fetched_at = now
        if rows is None:
            return False
        _snapshot = rows
        return True


def invalidate(**kwargs) -> None:
    """Drop the snapshot so the next lookup re-reads the database.

    Connected to ``post_save``/``post_delete`` of :class:`GdapsPlugin`, hence
    the ignored ``**kwargs``. Only affects the calling process — other workers
    converge within ``PLUGIN_STATE_TTL``.
    """
    global _fetched_at

    with _lock:
        _fetched_at = None


def reset() -> None:
    """Forget the snapshot entirely, including the last known values.

    :func:`invalidate` only marks the snapshot stale; if the database is then
    unreachable, the previous values keep being served — which is what you want
    during a short outage, but not between two tests whose database state was
    rolled back. Test suites should call this in a fixture.
    """
    global _snapshot, _fetched_at

    with _lock:
        _snapshot = {}
        _fetched_at = None


def snapshot() -> dict[str, dict[str, bool]]:
    """Return the current plugin state, refreshing it if stale.

    Returns:
        A ``{plugin_name: {"enabled": bool, "hidden": bool}}`` mapping. Empty
        if the database has never been reachable.
    """
    refresh()
    return _snapshot


#: app name -> PluginMeta (or None). The app registry is stable for the process
#: lifetime, so the mapping is safe to cache — the flags on the meta are not
#: cached, they are read fresh on every lookup.
_meta_cache: dict[str, object] = {}


def _meta_of(name: str):
    """Return the ``PluginMeta`` of the installed app ``name``, or None."""
    if name not in _meta_cache:
        from django.apps import apps as django_apps

        found = None
        for app in django_apps.get_app_configs():
            if app.name == name:
                found = getattr(app, "PluginMeta", None)
                break
        _meta_cache[name] = found
    return _meta_cache[name]


def _coerce(value) -> bool:
    """Interpret a possibly string-valued flag as a boolean."""
    if isinstance(value, str):
        return value.lower() not in ("false", "0", "no", "off")
    return bool(value)


def plugin_installation_enabled(name: str) -> bool:
    """Return whether the plugin app ``name`` is enabled for the installation.

    The persisted :class:`GdapsPlugin` row wins; if the plugin has no row yet
    (never synced), the declared ``PluginMeta.enabled`` is used. Obligatory
    plugins are always enabled. Apps that are not GDAPS plugins count as
    enabled, so non-plugin code is never filtered out. Narrowing checks are
    not asked — this is the answer for whoever administers the installation.
    """
    meta = _meta_of(name)
    if meta is None:
        return True
    if getattr(meta, "obligatory", False):
        return True
    row = snapshot().get(name)
    if row is not None:
        return row["enabled"]
    return _coerce(getattr(meta, "enabled", True))


def plugin_enabled(name: str) -> bool:
    """Return whether the plugin app ``name`` is enabled in the current context.

    The installation level (:func:`plugin_installation_enabled`) first; when it
    says "on" for a plugin that is neither obligatory nor ``installation_only``,
    every registered narrowing check must agree. This is the question every consumer asks — interface iteration, the
    URL gate, the frontend registry and bundles.
    """
    if not plugin_installation_enabled(name):
        return False
    meta = _meta_of(name)
    if meta is None or getattr(meta, "obligatory", False):
        return True
    if _coerce(getattr(meta, "installation_only", False)):
        return True
    for check in list(_checks):
        try:
            if not check(name):
                return False
        except Exception as e:
            logger.error(f"Plugin state check {check!r} failed for '{name}': {e}")
            return False
    return True


def plugin_hidden(name: str) -> bool:
    """Return whether the plugin app ``name`` is currently marked hidden.

    ``hidden`` is a *presentation* flag: it keeps a plugin out of user-facing
    listings (and out of the frontend registry), but it does not revoke
    access. Use ``enabled`` to actually switch a plugin off.
    """
    row = snapshot().get(name)
    if row is not None:
        return row["hidden"]
    meta = _meta_of(name)
    if meta is None:
        return False
    return _coerce(getattr(meta, "hidden", False))
