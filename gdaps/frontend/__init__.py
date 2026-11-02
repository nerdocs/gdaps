"""Runtime support for JavaScript frontends contributed by GDAPS plugins.

This package is engine-agnostic: it resolves which components and client routes
are currently available (:mod:`gdaps.frontend.registry`), serves that resolution
and the plugin bundles (:mod:`gdaps.frontend.views`), and defines the build-tool
abstraction (:mod:`gdaps.frontend.pkgmgr`). What a *component* actually is —
Svelte today, possibly Vue tomorrow — is supplied by an engine app such as
``gdaps.frontend.svelte``.

A plugin contributes two kinds of thing: components (``IFrontendComponent``)
that fill a slot of a page the host already renders, and client routes
(``IFrontendRoute``) that tell an SPA host which paths exist and which slot to
render for each. GDAPS ships no router — it publishes the resolved list.

Nothing here is activated implicitly. A project opts in by adding the engine
app to ``INSTALLED_APPS`` and including the URLs::

    INSTALLED_APPS = [
        # ...
        "gdaps",
        "gdaps.frontend.svelte",
    ]

    # urls.py
    urlpatterns = [
        path("gdaps/frontend/", include("gdaps.frontend.urls")),
    ]

Without an engine app, importing this package is harmless: the template tags
render nothing, ``buildfrontend`` refuses to run, and the rest of GDAPS is
unaffected.
"""

#: The frontend API version this GDAPS release implements. Plugins declare the
#: version they were built against in ``PluginMeta.frontend_api_version`` (or
#: per component in ``IFrontendComponent.frontend_api_version``).
FRONTEND_API_VERSION = "1.1"

#: The range of plugin frontend API versions this release can mount. Anything
#: outside is excluded from the registry and logged at WARNING.
SUPPORTED_FRONTEND_API = ">=1.0,<2.0"

#: Directory below :func:`build_dir` that every library's build output lands in,
#: one subdirectory per :attr:`~gdaps.frontend.libraries.IFrontendLibrary.name`.
LIBRARY_SUBDIR = "lib"

__all__ = [
    "FRONTEND_API_VERSION",
    "LIBRARY_SUBDIR",
    "SUPPORTED_FRONTEND_API",
    "active_engine",
    "autodiscover",
    "build_dir",
    "bundle_dir",
    "bundle_stamp",
    "importmap",
    "library_build_dir",
    "preloads",
    "shared_libraries",
    "stylesheets",
]


def autodiscover() -> None:
    """Import every app's ``frontend`` submodule.

    Slot and component declarations only exist once their module has been
    imported — that is how GDAPS interfaces register. By convention they live
    in ``<app>/frontend/__init__.py``, right next to the JavaScript sources
    they describe.

    Called from the engine app's ``ready()``, so it does not run at all when
    frontend support is off.
    """
    from django.utils.module_loading import autodiscover_modules

    autodiscover_modules("frontend")


def build_dir():
    """Return the directory ``buildfrontend`` writes shared assets into.

    Unlike the plugin bundles — which are gated and deliberately kept out of
    ``collectstatic`` — the shared runtime is not secret and belongs in the
    normal static pipeline. It therefore has to land in a directory Django
    already collects from.

    Defaults to ``STATICFILES_DIRS[0]/gdaps/frontend``; override with
    ``GDAPS["FRONTEND_BUILD_DIR"]``.

    Raises:
        ImproperlyConfigured: If neither is available.
    """
    from pathlib import Path

    from django.conf import settings
    from django.core.exceptions import ImproperlyConfigured

    from gdaps.conf import gdaps_settings

    configured = gdaps_settings.FRONTEND_BUILD_DIR
    if configured:
        return Path(configured)

    dirs = getattr(settings, "STATICFILES_DIRS", None)
    if not dirs:
        raise ImproperlyConfigured(
            "GDAPS cannot tell where to put the built frontend runtime. Set "
            "STATICFILES_DIRS to at least one directory, or point "
            "GDAPS['FRONTEND_BUILD_DIR'] at a directory that is part of your "
            "static files."
        )
    return Path(dirs[0]) / "gdaps" / "frontend"


def bundle_dir(app):
    """Return the directory a plugin's built frontend bundle lives in.

    Deliberately *not* under the app's ``static/`` directory: anything below
    ``static/`` is copied out by ``collectstatic`` and then served by the web
    server directly, which would leave a disabled plugin's code publicly
    fetchable. Keeping the build output here means the only way to it is
    :func:`~gdaps.frontend.views.bundle`, which applies the gate.
    """
    from pathlib import Path

    return Path(app.path) / "frontend" / "dist"


def bundle_stamp(path) -> str:
    """Return the version stamp of a built bundle file, or ``""`` if it is not there.

    Modification time and size — what a rebuild changes. The registry puts this
    into the bundle URL (``?v=…``) and the bundle view derives its ``ETag`` from
    the same call, so the two cannot drift apart: a stamped URL may be cached
    for good *because* the next build hands out a different URL. Without that,
    the browser revalidates every plugin bundle on every reload — a round trip
    each, and the bundles of one screen fill the connection pool.

    An unbuilt plugin has no file and gets no stamp; its URL stays unstamped and
    the view answers the 404 it would answer anyway.
    """
    try:
        stat = path.stat()
    except OSError:
        return ""
    return f"{stat.st_mtime_ns:x}-{stat.st_size:x}"


def active_engine():
    """Return the currently active :class:`~gdaps.frontend.engines.IFrontendEngine`.

    Returns None when no engine app is in ``INSTALLED_APPS`` — the signal that
    frontend support is simply not in use.

    Raises:
        ImproperlyConfigured: If more than one engine is active. The shared
            runtime and the single import map per document make two engines
            mutually exclusive.
    """
    from django.core.exceptions import ImproperlyConfigured

    from gdaps.frontend.engines import IFrontendEngine

    engines = list(IFrontendEngine)
    if not engines:
        return None
    if len(engines) > 1:
        names = ", ".join(sorted(e.name for e in engines))
        raise ImproperlyConfigured(
            f"More than one GDAPS frontend engine is active ({names}). A document "
            f"can only carry one import map and one shared runtime — keep exactly "
            f"one engine app in INSTALLED_APPS."
        )
    return engines[0]


def library_build_dir(name: str):
    """Return the directory a library's build writes its output into."""
    return build_dir() / LIBRARY_SUBDIR / name


def provider_of(library):
    """Return the app config declaring ``library``, or None if it is not installed."""
    from django.apps import apps as django_apps

    return django_apps.get_containing_app_config(library.__module__)


def is_disableable(app) -> bool:
    """Return whether ``app`` can be switched off at runtime.

    An app without a ``PluginMeta`` is not a GDAPS plugin at all, and an
    obligatory plugin cannot be disabled either — both may provide a library.
    """
    meta = getattr(app, "PluginMeta", None)
    if meta is None:
        return False
    return not getattr(meta, "obligatory", False)


def shared_libraries() -> list:
    """Return the shared libraries that may contribute to the import map.

    Sorted by :attr:`~gdaps.frontend.libraries.IFrontendLibrary.name`, so the
    import map and the stylesheet links are deterministic.

    Providers that are ordinary, disableable plugins are excluded here and
    reported as ``gdaps.E101`` — see
    :class:`~gdaps.frontend.libraries.IFrontendLibrary` for why that case is
    designed out rather than handled.
    """
    from gdaps.frontend.libraries import IFrontendLibrary

    # Deliberately `all_plugins()` and not `for library in IFrontendLibrary`:
    # iteration would apply the enabled-filter, and the import map must be
    # provably invariant under plugin enable/disable. Every bundle built against
    # a library resolves its bare imports through this map, so an entry that
    # comes and goes would break *other* plugins with no usable error. This is
    # the one place in the frontend layer where live plugin state must not be
    # consulted — the non-disableable rule above is what makes that safe.
    found = []
    for library in IFrontendLibrary.all_plugins():
        app = provider_of(library)
        if app is None or is_disableable(app):
            continue
        found.append(library)
    return sorted(found, key=lambda library: library.name)


def _asset_path(name: str, relative: str) -> str:
    """Turn a manifest-relative path into a path below the static root.

    Prefixing happens here, centrally, rather than in each library's build: a
    provider that overrides ``manifest()`` cannot get the location wrong.
    """
    import posixpath

    prefix = f"gdaps/frontend/{LIBRARY_SUBDIR}/{name}/"
    joined = posixpath.normpath(posixpath.join(prefix, relative))
    # normpath() drops a trailing slash, which is exactly what distinguishes a
    # prefix mapping from a file entry.
    return f"{joined}/" if relative.endswith("/") else joined


def _static_url(path: str) -> str:
    """Return the URL a built asset is served from."""
    from urllib.parse import urljoin

    from django.conf import settings
    from django.templatetags.static import static

    if path.endswith("/"):
        # A prefix mapping points at a directory, and a hashing static files
        # storage has no manifest entry for one. Subpath imports covered by such
        # an entry are therefore served unhashed; declare explicit file
        # specifiers for the ones that need cache busting.
        return urljoin(settings.STATIC_URL or "/", path)
    return static(path)


def _merged_imports() -> tuple[dict[str, str], list[str]]:
    """Return the merged ``imports`` mapping and every collision found.

    Thin wrapper over :func:`_merged_map` for the callers that need no hashes.
    """
    imports, _, problems = _merged_map()
    return imports, problems


def _merged_map() -> tuple[dict[str, str], dict[str, str], list[str]]:
    """Return the merged ``imports``, their ``integrity`` hashes and every collision.

    Split out of :func:`importmap` so the system check can report *all*
    collisions at startup while the runtime path raises on the first one.

    Ownership of a specifier comes from what an engine or a library *declares*
    (``externals`` / ``specifiers``), not from what was built — otherwise a
    collision would go unnoticed until someone ran the build.
    """
    engine = active_engine()
    imports: dict[str, str] = {}
    integrity: dict[str, str] = {}
    owners: dict[str, str] = {}
    problems: list[str] = []

    if engine is not None:
        engine_map = engine.importmap().get("imports", {})
        for specifier in list(engine.externals) + list(engine_map):
            owners.setdefault(specifier, f"the '{engine.name}' engine")
        imports.update(engine_map)

    for library in shared_libraries():
        app = provider_of(library)
        owner = f"'{app.name}' (library '{library.name}')"
        claimed = []
        for specifier in library.specifiers:
            if specifier in owners:
                problems.append(
                    f"The import map specifier '{specifier}' is claimed by "
                    f"{owners[specifier]} and by {owner}. A document has one "
                    f"import map, so one of them would silently resolve to the "
                    f"other's code — rename one of the two."
                )
                continue
            owners[specifier] = owner
            claimed.append(specifier)

        manifest = library.manifest()
        for specifier in claimed:
            relative = manifest.get("imports", {}).get(specifier)
            if relative is not None:
                url = _static_url(_asset_path(library.name, relative))
                imports[specifier] = url
                digest = manifest.get("integrity", {}).get(relative)
                if digest:
                    integrity[url] = digest

    return imports, integrity, problems


def importmap() -> dict:
    """Return the ``{"imports": {...}}`` mapping the whole document shares.

    The engine's framework runtime plus every shared library, in one map —
    there is only one per document, which is why GDAPS merges rather than lets
    each provider emit its own.

    A library whose manifest records an ``integrity`` hash for an entry adds an
    ``"integrity": {url: "sha384-…"}`` section: the browser then refuses that
    module when its bytes differ, however it is reached — a static import, a
    dynamic ``import()`` or a preload.

    Raises:
        ImproperlyConfigured: If two providers claim the same specifier, or a
            library shadows one of the engine's. Picking a winner would let some
            consumer resolve to foreign code, which is worse than not booting;
            dropping both would break every dependent bundle with an
            unresolvable bare specifier and no hint why. The same condition is
            reported as ``gdaps.E100`` at startup.
    """
    imports, integrity, problems = _merged_map()
    if problems:
        from django.core.exceptions import ImproperlyConfigured

        raise ImproperlyConfigured(problems[0])
    if integrity:
        return {"imports": imports, "integrity": integrity}
    return {"imports": imports}


def _is_package_entry(specifier: str) -> bool:
    """Return whether an import map specifier names a package, not a subpath.

    ``svelte`` and ``@acme/ui`` do; ``svelte/transition``, ``@acme/ui/card`` and
    the prefix mapping ``@acme/ui/`` do not.
    """
    name = specifier
    if name.startswith("@"):
        _, _, name = name.partition("/")
    return bool(name) and "/" not in name


def preloads() -> list[str]:
    """Return the module URLs worth fetching before any script runs.

    The engine's runtime and each shared library's entry point — what every page
    needs before a single component can mount. Without them the browser walks
    the graph one level at a time: it learns of the runtime only after parsing
    the shell, and of a library only after parsing the bundle that imports it.
    Two round trips that nothing else fills.

    Measured on a 28-bundle host, against the same document render: the registry
    request starts ~40 ms earlier and the core bundle is there ~50 ms earlier.
    Not more, because the chunks a build splits the runtime into are *not*
    covered — the browser fetches the module named here, not its descendants, so
    those still arrive one level later. Naming them would mean the engine's build
    recording them; see docs/advanced/frontend.md.

    Package entry points only, never a subpath: a page importing
    ``svelte/transition`` is the exception, and preloading two dozen subpath
    modules for the one page that needs one of them is how a preload turns into
    a regression.

    Plugin bundles are deliberately absent for the same reason. Which of them a
    document needs depends on the slots it renders, and the head does not know
    them — the shell fetches those once the registry says which.
    """
    imports, _ = _merged_imports()
    return [url for specifier, url in imports.items() if _is_package_entry(specifier)]


def preload_links() -> list[dict[str, str]]:
    """Return :func:`preloads` as ``{"href", "integrity"}`` pairs for the head.

    ``integrity`` is the hash a library's manifest records for that entry, or
    ``""`` — the ``<link rel="modulepreload">`` then carries none.
    """
    _, integrity, _ = _merged_map()
    return [{"href": url, "integrity": integrity.get(url, "")} for url in preloads()]


def stylesheets() -> list[str]:
    """Return the stylesheet URLs the built libraries declared, ordered by name.

    A library's build knows what CSS it emitted and records it in its manifest;
    the host cannot hardcode those paths because a hashing static files storage
    renames them. GDAPS therefore emits the ``<link>`` elements — it does not
    bundle, order or scope CSS beyond that.
    """
    urls = []
    for library in shared_libraries():
        for relative in library.manifest().get("styles", []):
            urls.append(_static_url(_asset_path(library.name, relative)))
    return urls
