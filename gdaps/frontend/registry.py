"""Resolves which frontend components a given request may see.

The result is deliberately computed per request: two users with different
permissions get different registries, and a plugin that was disabled a moment
ago disappears from the next poll. See :func:`resolve`.
"""

import hashlib
import json
import logging

from django.core.exceptions import ImproperlyConfigured
from django.urls import reverse
from semantic_version import SimpleSpec, Version

from gdaps import state
from gdaps.frontend import SUPPORTED_FRONTEND_API, active_engine

logger = logging.getLogger(__name__)

#: (plugin, version) pairs already reported as incompatible, so a mismatch is
#: logged once instead of on every registry poll.
_reported_mismatches: set[tuple[str, str]] = set()


def _spec() -> SimpleSpec:
    return SimpleSpec(SUPPORTED_FRONTEND_API)


def api_version_of(component, app) -> str:
    """Return the frontend API version ``component`` declares.

    The component's own ``frontend_api_version`` wins; otherwise the owning
    plugin's ``PluginMeta.frontend_api_version`` is used. Returns ``""`` if
    neither declares one — which means "excluded", not "compatible": a plugin
    that never stated a version cannot be assumed to match a future one.
    """
    declared = getattr(component, "frontend_api_version", "") or ""
    if declared:
        return declared
    meta = getattr(app, "PluginMeta", None)
    return getattr(meta, "frontend_api_version", "") or ""


def is_compatible(declared: str) -> bool:
    """Return whether a declared frontend API version is supported."""
    if not declared:
        return False
    try:
        return Version.coerce(declared) in _spec()
    except ValueError:
        return False


def _report_incompatible(plugin_name: str, declared: str) -> None:
    key = (plugin_name, declared)
    if key in _reported_mismatches:
        return
    _reported_mismatches.add(key)
    logger.warning(
        f"Plugin '{plugin_name}' declares frontend API version "
        f"'{declared or '(none)'}', which is outside the supported range "
        f"'{SUPPORTED_FRONTEND_API}'. Its frontend components are not mounted."
    )


def incompatible_plugins() -> dict[str, str]:
    """Return ``{plugin_name: declared_version}`` for all incompatible plugins.

    Used by the admin to mark plugins whose frontend cannot be mounted. Ignores
    whether a plugin is currently enabled — an admin wants to see the problem
    either way.
    """
    from django.apps import apps as django_apps

    from gdaps.api.interfaces import IFrontendComponent

    result = {}
    for component in IFrontendComponent.all_plugins():
        app = django_apps.get_containing_app_config(component.__module__)
        if app is None:
            continue
        declared = api_version_of(component, app)
        if not is_compatible(declared):
            result[app.name] = declared
    return result


def _bundle_url(app_label: str) -> str:
    """URL the shell imports a plugin's bundle from.

    In dev mode this points at that plugin's running Vite server so HMR works;
    otherwise at the gated bundle view.
    """
    from django.conf import settings

    from gdaps.conf import gdaps_settings

    if gdaps_settings.FRONTEND_DEV:
        if not settings.DEBUG:
            raise ImproperlyConfigured(
                "GDAPS['FRONTEND_DEV'] is enabled but DEBUG is False. Dev mode "
                "serves unbuilt sources from an unauthenticated local server and "
                "is refused in production."
            )
        servers = gdaps_settings.FRONTEND_DEV_SERVERS or {}
        if app_label in servers:
            return f"{servers[app_label].rstrip('/')}/src/index.js"
        logger.warning(
            f"Dev mode is on but no dev server is configured for '{app_label}' — "
            f"falling back to its built bundle. Add it to "
            f"GDAPS['FRONTEND_DEV_SERVERS']."
        )
    return reverse("gdaps-frontend:bundle", args=[app_label, "index.js"])


def resolve(request) -> dict[str, list[dict]]:
    """Return the slot → component mapping visible to ``request``.

    Filtering, in order:

    1. Components of plugins that are not installed or whose module was never
       imported are absent by construction — they never registered.
    2. Components of disabled plugins are dropped. Interface iteration already
       applies this via :func:`gdaps.state.plugin_enabled`, so the state is
       read live, not from a startup snapshot.
    3. Components of plugins marked *hidden* are dropped. ``hidden`` keeps a
       plugin out of user-facing surfaces without switching it off; the bundle
       URL itself stays reachable, since hidden is presentation, not access
       control.
    4. Components whose declared frontend API version is unsupported are
       dropped and reported once.
    5. Components whose ``is_available(request)`` returns False are dropped.

    Entries are sorted by ``weight``, then by plugin name, so the order is
    stable across requests and across workers.
    """
    from django.apps import apps as django_apps

    from gdaps.api.interfaces import IFrontendComponent

    slots: dict[str, list[dict]] = {}

    for component in IFrontendComponent:
        app = django_apps.get_containing_app_config(component.__module__)
        if app is None:
            logger.warning(
                f"Frontend component '{component.__name__}' is not part of an "
                f"installed app and cannot be served."
            )
            continue

        if state.plugin_hidden(app.name):
            continue

        declared = api_version_of(component, app)
        if not is_compatible(declared):
            _report_incompatible(app.name, declared)
            continue

        if not component.slot:
            logger.warning(
                f"Frontend component '{component.__name__}' declares no slot."
            )
            continue

        try:
            if not component.is_available(request):
                continue
        except Exception:
            # A broken availability check must not take down the whole
            # registry — treat it as "not available" and keep going.
            logger.exception(
                f"is_available() of '{component.__name__}' raised; the component "
                f"is treated as unavailable."
            )
            continue

        slots.setdefault(component.slot, []).append(
            {
                "plugin": app.label,
                "component": component.component,
                "url": _bundle_url(app.label),
                "weight": component.weight,
                "label": component.label,
            }
        )

    for entries in slots.values():
        entries.sort(key=lambda e: (e["weight"], e["plugin"]))

    return slots


def version_of(slots: dict) -> str:
    """Return a short, stable hash of a resolved registry.

    The client compares this to decide whether anything changed. It must
    therefore depend only on the resolved content — the serialisation is
    key-sorted so two workers producing the same registry produce the same
    hash.
    """
    payload = json.dumps(slots, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def build(request) -> dict:
    """Return the complete registry document for ``request``."""
    engine = active_engine()
    slots = resolve(request)
    return {
        "version": version_of(slots),
        "importmap": engine.importmap() if engine else {"imports": {}},
        "slots": slots,
    }
