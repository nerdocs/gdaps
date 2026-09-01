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

__all__ = [
    "FRONTEND_API_VERSION",
    "SUPPORTED_FRONTEND_API",
    "active_engine",
    "autodiscover",
    "build_dir",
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
