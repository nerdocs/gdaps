"""Resolves which frontend components and client routes a request may see.

The result is deliberately computed per request: two users with different
permissions get different registries, and a plugin that was disabled a moment
ago disappears from the next poll. See :func:`resolve` and
:func:`resolve_routes`.
"""

import hashlib
import json
import logging

from django.core.exceptions import ImproperlyConfigured
from django.urls import reverse
from semantic_version import SimpleSpec, Version

from gdaps import state
from gdaps.frontend import (
    SUPPORTED_FRONTEND_API,
    active_engine,
    assets_version,
    bundle_dir,
    bundle_stamp,
    importmap,
    shared_libraries,
    stylesheets,
)
from gdaps.frontend.routes import PathError, normalize_path, segment_kinds

logger = logging.getLogger(__name__)

#: (plugin, version) pairs already reported as incompatible, so a mismatch is
#: logged once instead of on every registry poll.
_reported_mismatches: set[tuple[str, str]] = set()

#: Route declarations already reported as broken, keyed by declaration and
#: reason, so a bad pattern is logged once instead of on every registry poll.
_reported_routes: set[tuple[str, str]] = set()

#: Normalized paths already reported as declared more than once.
_reported_duplicates: set[str] = set()

#: (plugin, "specifier@version") pairs already reported as built against a
#: library version this host does not ship.
_reported_library_mismatches: set[tuple[str, str]] = set()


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


def library_satisfies(declared: str, shipped: str) -> bool:
    """Return whether a ``shipped`` library version satisfies a ``declared`` one.

    Caret semantics, the npm ``^`` rule spelled out: ``"1.2"`` is satisfied by
    ``X.Y.Z`` iff ``X == 1`` and ``(Y, Z) >= (2, 0)``. Missing components of the
    declaration count as zero, so ``"1"`` accepts every ``1.x.y``.

    There is deliberately no second range field on the library: one version per
    document is the rule, so the only question is whether *this* build is new
    enough for what the plugin was compiled against.
    """

    def parts(version: str) -> tuple[int, int, int] | None:
        try:
            numbers = [int(part) for part in version.split(".")[:3]]
        except (AttributeError, ValueError):
            return None
        while len(numbers) < 3:
            numbers.append(0)
        return tuple(numbers)

    wanted, have = parts(declared), parts(shipped)
    if wanted is None or have is None:
        return False
    return have[0] == wanted[0] and have[1:] >= wanted[1:]


def shipped_libraries() -> dict:
    """Return ``{specifier: library}`` for every specifier this host's libraries claim."""
    return {
        specifier: library
        for library in shared_libraries()
        for specifier in library.specifiers
    }


def unmet_libraries(
    declarations: dict[str, str], shipped: dict
) -> list[tuple[str, str, str | None]]:
    """Return the ``declarations`` that ``shipped`` does not satisfy.

    Each entry is ``(specifier, declared, available)``, where ``available`` is
    the version this host ships, or None if it ships no such library. Only the
    declarations themselves are checked, not what those libraries build on.
    """
    unmet = []
    for specifier, declared in declarations.items():
        library = shipped.get(specifier)
        if library is None:
            unmet.append((specifier, declared, None))
        elif not library_satisfies(declared, library.version):
            unmet.append((specifier, declared, library.version))
    return unmet


def libraries_compatible(app) -> bool:
    """Return whether ``app`` matches the shared libraries this host ships.

    A plugin declares what it built against in
    ``PluginMeta.frontend_libraries = {"@acme/ui": "1.2"}``. Not redundant with
    the same check in ``buildfrontend``: a plugin shipped as a prebuilt wheel is
    never rebuilt on the host, so the build-time check never runs for it — and
    mounting a component against an incompatible library produces a broken UI
    rather than a missing card.

    The libraries a plugin declares must be satisfied in turn: one built on
    another declares that floor in
    :attr:`~gdaps.frontend.libraries.IFrontendLibrary.frontend_libraries`, and
    a plugin importing it would mount against a broken library if the floor is
    unmet. ``gdaps.E105`` reports the same at startup, but a production server
    does not run the system checks.
    """
    meta = getattr(app, "PluginMeta", None)
    declarations = getattr(meta, "frontend_libraries", None) or {}
    if not declarations:
        return True

    shipped = shipped_libraries()

    for specifier, declared, available in unmet_libraries(declarations, shipped):
        if available is None:
            message = (
                f"Plugin '{app.name}' was built against the frontend library "
                f"'{specifier}' {declared}, which this host does not provide. "
                f"Its frontend components are not mounted."
            )
        else:
            message = (
                f"Plugin '{app.name}' was built against the frontend library "
                f"'{specifier}' {declared}, but this host ships {available}. "
                f"Its frontend components are not mounted."
            )
        _report_library_mismatch(app.name, specifier, declared, message)
        return False

    pending = [shipped[specifier] for specifier in declarations]
    seen = set()
    while pending:
        library = pending.pop()
        if library.name in seen:
            continue
        seen.add(library.name)
        floors = library.frontend_libraries or {}
        for specifier, declared, available in unmet_libraries(floors, shipped):
            _report_library_mismatch(
                app.name,
                specifier,
                declared,
                f"Plugin '{app.name}' uses the frontend library "
                f"'{library.name}', which was built against '{specifier}' "
                f"{declared}, but this host "
                f"{f'ships {available}' if available else 'does not provide it'}. "
                f"Its frontend components are not mounted.",
            )
            return False
        pending += [shipped[specifier] for specifier in floors]
    return True


def _report_library_mismatch(
    plugin_name: str, specifier: str, declared: str, message: str
) -> None:
    key = (plugin_name, f"{specifier}@{declared}")
    if key in _reported_library_mismatches:
        return
    _reported_library_mismatches.add(key)
    logger.warning(message)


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


def _caption(label) -> str | None:
    """A component's or route's ``label``, resolved for this request.

    Plugins may declare it with ``gettext_lazy`` — the registry is built per
    request, so the string comes out in the requesting user's language. Left
    as the lazy object it would fail to serialize and would also defeat
    :func:`version_of`, which hashes the JSON.
    """
    return None if label is None else str(label)


def _bundle_url(app) -> str:
    """URL the shell imports a plugin's bundle from.

    In dev mode this points at that plugin's running Vite server so HMR works;
    otherwise at the gated bundle view, with the build it means in a ``?v=``
    stamp. The stamp is what lets the view answer immutably: the shell imports
    whatever URL the registry hands it, so a rebuild simply arrives as a
    different URL instead of costing every reload a revalidation per bundle.
    """
    from django.conf import settings

    from gdaps.conf import gdaps_settings

    app_label = app.label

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

    url = reverse("gdaps-frontend:bundle", args=[app_label, "index.js"])
    stamp = bundle_stamp(bundle_dir(app) / "index.js")
    return f"{url}?v={stamp}" if stamp else url


def _eligible(interface, request):
    """Yield ``(declaration, app)`` for every implementation ``request`` may see.

    The single place the gating chain lives, so components and routes cannot
    drift apart:

    1. Declarations of plugins that are not installed or whose module was never
       imported are absent by construction — they never registered.
    2. Declarations of disabled plugins are dropped. Interface iteration already
       applies this via :func:`gdaps.state.plugin_enabled`, so the state is
       read live, not from a startup snapshot.
    3. Declarations of plugins marked *hidden* are dropped. ``hidden`` keeps a
       plugin out of user-facing surfaces without switching it off; the bundle
       URL itself stays reachable, since hidden is presentation, not access
       control.
    4. Declarations whose frontend API version is unsupported are dropped and
       reported once.
    5. Declarations whose ``is_available(request)`` returns False are dropped —
       and so are those whose check raises, because one broken plugin must not
       take down the registry for all the others.
    """
    from django.apps import apps as django_apps

    for declaration in interface:
        app = django_apps.get_containing_app_config(declaration.__module__)
        if app is None:
            logger.warning(
                f"'{declaration.__name__}' is not part of an installed app and "
                f"cannot be served."
            )
            continue

        if state.plugin_hidden(app.name):
            continue

        declared = api_version_of(declaration, app)
        if not is_compatible(declared):
            _report_incompatible(app.name, declared)
            continue

        try:
            if not declaration.is_available(request):
                continue
        except Exception:
            logger.exception(
                f"is_available() of '{declaration.__name__}' raised; it is "
                f"treated as unavailable."
            )
            continue

        yield declaration, app


def resolve(request) -> dict[str, list[dict]]:
    """Return the slot → component mapping visible to ``request``.

    Gated by :func:`_eligible`; on top of that, a component declaring no slot
    is dropped, since there is nowhere to put it, and so is one whose plugin was
    built against a shared library version this host does not ship — see
    :func:`libraries_compatible`. That check is deliberately *not* in
    :func:`_eligible`: a library version constrains the plugin's own bundle,
    while a route only names a slot that other plugins may well fill correctly.

    Entries are sorted by ``weight``, then by plugin name, so the order is
    stable across requests and across workers.
    """
    from gdaps.api.interfaces import IFrontendComponent

    slots: dict[str, list[dict]] = {}

    for component, app in _eligible(IFrontendComponent, request):
        if not libraries_compatible(app):
            continue

        if not component.slot:
            logger.warning(
                f"Frontend component '{component.__name__}' declares no slot."
            )
            continue

        slots.setdefault(component.slot, []).append(
            {
                "plugin": app.label,
                "component": component.component,
                "url": _bundle_url(app),
                "weight": component.weight,
                "label": _caption(component.label),
            }
        )

    for entries in slots.values():
        entries.sort(key=lambda e: (e["weight"], e["plugin"]))

    return slots


def _report_route(route, reason: str, message: str) -> None:
    key = (f"{route.__module__}.{route.__name__}", reason)
    if key in _reported_routes:
        return
    _reported_routes.add(key)
    logger.warning(message)


def _report_duplicate(path: str, plugins: list[str]) -> None:
    if path in _reported_duplicates:
        return
    _reported_duplicates.add(path)
    logger.warning(
        f"The client route '{path}' is declared more than once (by "
        f"{', '.join(plugins)}). All declarations are kept, in a deterministic "
        f"order; the host's router will use the first one that matches."
    )


def resolve_routes(request, slots: dict[str, list[dict]] | None = None) -> list[dict]:
    """Return the client routes visible to ``request``, in precedence order.

    Gated by exactly the same chain as :func:`resolve` — see :func:`_eligible` —
    plus the checks only a route can fail:

    * its ``path`` must parse, see :func:`~gdaps.frontend.routes.normalize_path`;
    * it must name a ``slot``, and that slot must be declared by an
      :class:`~gdaps.api.interfaces.ISlot` — a typo there is the single most
      likely mistake, so it is dropped and warned about;
    * that slot must currently resolve to at least one component visible to this
      request, so a route never points at a blank screen. This is why the
      permission check is written once, on the component.

    A route failing any of these is dropped alone, with one WARNING: a
    malformed pattern from one plugin must not break the registry for the rest.
    Two plugins declaring the same path are *both* kept — routes resolve per
    request, so a collision may exist for one user only, and raising would let
    one plugin turn it into a 500 for everybody.

    Args:
        request: the current request.
        slots: the already resolved slot mapping, to avoid resolving twice.
            Resolved on demand when omitted.

    Returns:
        The routes, sorted by path specificity, then ``weight``, then plugin,
        then path, then name — a total order, so two workers resolving the same
        content emit the same list and the same hash.
    """
    from gdaps.api.interfaces import IFrontendRoute, ISlot

    if slots is None:
        slots = resolve(request)
    declared_slots = {slot.name for slot in ISlot if slot.name}

    ordered: list[tuple[tuple, dict]] = []

    for route, app in _eligible(IFrontendRoute, request):
        try:
            path = normalize_path(route.path)
        except PathError as error:
            _report_route(
                route,
                "path",
                f"Client route '{route.__name__}' is dropped: {error}.",
            )
            continue

        if not route.slot:
            _report_route(
                route,
                "slot",
                f"Client route '{route.__name__}' declares no slot.",
            )
            continue

        if route.slot not in declared_slots:
            _report_route(
                route,
                "unknown-slot",
                f"Client route '{route.__name__}' renders the slot "
                f"'{route.slot}', which no ISlot declares. The route is dropped.",
            )
            continue

        # An empty slot would route the user to a blank screen — usually because
        # every component in it is hidden from them, which is not an error.
        if not slots.get(route.slot):
            continue

        entry = {
            "name": route.name,
            "path": path,
            "slot": route.slot,
            "plugin": app.label,
            "label": _caption(route.label),
            "icon": route.icon,
            "weight": route.weight,
            "nav": route.nav,
            "area": route.area,
            "public": route.public,
        }
        ordered.append(
            ((segment_kinds(path), route.weight, app.label, path, route.name), entry)
        )

    ordered.sort(key=lambda item: item[0])
    entries = [entry for _, entry in ordered]

    by_path: dict[str, list[str]] = {}
    for entry in entries:
        by_path.setdefault(entry["path"], []).append(entry["plugin"])
    for path, plugins in by_path.items():
        if len(plugins) > 1:
            _report_duplicate(path, plugins)

    return entries


def family_slug(family: str, slot: str) -> str:
    """Return the part of ``slot`` after ``"<family>."``, or the whole name.

    The slug is what a host puts into a URL or a DOM id for a member — a tab
    named ``patients.file.tab.history`` is reached as ``…/history``. A member
    that ignores the naming convention is still a member; it just has nothing
    shorter to be addressed by.
    """
    prefix = f"{family}."
    if slot.startswith(prefix) and len(slot) > len(prefix):
        return slot[len(prefix) :]
    return slot


def resolve_families(slots: dict[str, list[dict]]) -> dict[str, list[dict]]:
    """Return the family → member slots mapping for an already resolved registry.

    A member is listed only while at least one of its components is visible to
    the request — a tab nobody may open must not appear in the bar — and only
    when its family is declared; a slot naming an unknown family is reported
    by ``gdaps.E102`` at startup, and dropped here rather than surfacing as a
    family the host never asked for.

    Weight and label of a member are those of its first (lowest-weight)
    component: the plugin owning the slot captions it, a second plugin adding
    to the same slot contributes content. Ties are broken by label, then by
    slot name, so two members choosing the same weight keep a stable order.
    """
    from gdaps.api.interfaces import ISlot, ISlotFamily

    declared = {family.name for family in ISlotFamily if family.name}
    families: dict[str, list[dict]] = {name: [] for name in declared}

    for slot in ISlot:
        if not slot.family or slot.family not in declared:
            continue
        entries = slots.get(slot.name)
        if not entries:
            continue
        first = entries[0]
        families[slot.family].append(
            {
                "slot": slot.name,
                "slug": family_slug(slot.family, slot.name),
                "label": first["label"],
                "weight": first["weight"],
            }
        )

    for members in families.values():
        members.sort(key=lambda m: (m["weight"], m["label"] or "", m["slot"]))

    return families


def version_of(resolved: dict) -> str:
    """Return a short, stable hash of a resolved registry.

    The client compares this to decide whether anything changed. It must
    therefore depend only on the resolved content — the serialisation is
    key-sorted so two workers producing the same registry produce the same
    hash. :func:`build` hands in the slots, the routes and the assets version,
    so a route appearing or disappearing, or a rebuilt shared library, is a
    change the shell notices.
    """
    payload = json.dumps(resolved, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def build(request) -> dict:
    """Return the complete registry document for ``request``."""
    slots = resolve(request)
    routes = resolve_routes(request, slots)
    families = resolve_families(slots)
    map_ = importmap()
    engine = active_engine()
    assets = assets_version(map_, stylesheets(), engine.shell_url() if engine else "")
    return {
        # The assets count too: a library rebuilt on its own changes no slot,
        # and a version blind to it would answer 304 to the shell forever.
        "version": version_of(
            {"slots": slots, "routes": routes, "families": families, "assets": assets}
        ),
        "assets": assets,
        "importmap": map_,
        "slots": slots,
        "routes": routes,
        "families": families,
    }
