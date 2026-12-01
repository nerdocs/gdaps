import logging

import importlib.metadata
from packaging.requirements import Requirement
from packaging.version import Version

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

from gdaps import __version__
from gdaps import api
from gdaps.exceptions import PluginError
from gdaps.pluginmanager import PluginManager
from gdaps.conf import gdaps_settings
from gdaps.signing import (
    verify_plugin_signature,
    SignatureVerificationError,
)
from django.core.checks import Error, Warning, register

logger = logging.getLogger(__name__)


class GdapsConfig(api.PluginConfig):
    name = "gdaps"
    # Pin to BigAutoField so makemigrations stays deterministic regardless
    # of the host project's DEFAULT_AUTO_FIELD — otherwise GdapsPlugin.id
    # toggles between AutoField/BigAutoField on every run, producing the
    # 0002–0012 boomerang migration chain.
    default_auto_field = "django.db.models.BigAutoField"

    class PluginMeta:
        """This is the PluginMeta class of GDAPS itself."""

        version = __version__
        verbose_name = "Generic Django Application Plugin System"
        author = "Christian Gonzalez"
        author_email = "christian.gonzalez@nerdocs.at"
        category = "GDAPS"
        obligatory = True
        # hidden = True

    def ready(self):
        # walk through all installed plugins and check requires constraints
        for app in PluginManager.plugins():
            if hasattr(app.PluginMeta, "requires"):
                requirement = Requirement(app.PluginMeta.requires)
                try:
                    installed = Version(importlib.metadata.version(requirement.name))
                except importlib.metadata.PackageNotFoundError:
                    raise ImproperlyConfigured(
                        f"Plugin {app.name} requires '{requirement}', "
                        f"but package '{requirement.name}' is not installed."
                    )
                if requirement.specifier and installed not in requirement.specifier:
                    raise ImproperlyConfigured(
                        f"Plugin {app.name} requires '{requirement}', "
                        f"but installed version is {installed}."
                    )

        # load all generic gdaps.plugins - they must be implementations of GDAPS Interfaces
        logger.info("Loading gdaps plugins...")

        from gdaps.pluginmanager import plugin_entry_points

        for entry_point in plugin_entry_points("gdaps.plugins"):
            module_name = (
                entry_point.value.split(":")[0]
                if ":" in entry_point.value
                else entry_point.value
            )

            try:
                from gdaps.pluginmanager import _get_module_path_from_entry_point

                module_path = _get_module_path_from_entry_point(entry_point)
                if module_path:
                    verify_plugin_signature(module_name, module_path)
            except SignatureVerificationError as e:
                logger.error(f"GDAPS plugin '{entry_point.name}' rejected: {e}")
                if getattr(gdaps_settings, "REQUIRE_SIGNED_PLUGINS", False):
                    raise PluginError(f"Cannot load plugin '{entry_point.name}': {e}")
                continue
            except Exception as e:
                logger.error(
                    f"GDAPS plugin '{entry_point.name}' signature check failed unexpectedly: {e}"
                )
                if getattr(gdaps_settings, "REQUIRE_SIGNED_PLUGINS", False):
                    raise PluginError(
                        f"Cannot load plugin '{entry_point.name}': signature verification error: {e}"
                    )
                continue

            # it is enough to have them instantiated, as they are remembered internally in their interface.
            entry_point.load()

        PluginManager.find_hooks()

        # Keep the plugin state snapshot honest in the worker that performs a
        # write. Other workers converge within GDAPS["PLUGIN_STATE_TTL"].
        from django.db.models.signals import post_delete, post_save

        from gdaps import state
        from gdaps.models import GdapsPlugin

        post_save.connect(
            state.invalidate, sender=GdapsPlugin, dispatch_uid="gdaps.state.invalidate"
        )
        post_delete.connect(
            state.invalidate, sender=GdapsPlugin, dispatch_uid="gdaps.state.invalidate"
        )

        from django.apps import apps as django_apps

        if django_apps.is_installed("django.contrib.admin"):
            from gdaps.admin import register_admin

            register_admin()


@register()
def check_for_project_vars(app_configs, **kwargs):
    errors = []
    # ... your check logic here
    try:
        settings.PROJECT_NAME
    except AttributeError:
        errors.append(
            Error(
                "No PROJECT_NAME in your settings defined.",
                hint="GDAPS needs a PROJECT_NAME variable. Please set it to your "
                "(machine readable) project name.",
                obj=settings,
                id="gdaps.E001",
            )
        )
    try:
        settings.PROJECT_TITLE
    except AttributeError:
        errors.append(
            Error(
                "No PROJECT_TITLE in your settings defined.",
                hint="GDAPS needs a PROJECT_TITLE variable. Please set it to your "
                "(human readable) project name.",
                obj=settings,
                id="gdaps.E001",
            )
        )
    return errors


@register()
def check_plugin_submodule_imports(app_configs, **kwargs):
    """E002: a plugin submodule that failed to import must not pass unnoticed.

    :meth:`PluginManager.load_plugin_submodules` skips a submodule whose import
    raises, so that one broken plugin cannot take the whole site down. What it
    contributes is then simply absent - a menu entry, a widget, an API router -
    and the symptom surfaces far from the cause: a route answering 404 as if it
    had never been declared, with nothing in the log tying that back to the
    ImportError. Report the failures here so ``manage.py check`` and
    ``runserver`` refuse to start on a half-loaded installation.
    """
    return [
        Error(
            f"The plugin submodule '{name}' exists but could not be imported: {exc}",
            hint=(
                "Fix the import inside that module - usually a dependency that "
                "is not installed in this environment. Until then everything "
                "the module contributes is silently missing."
            ),
            id="gdaps.E002",
        )
        for name, exc in PluginManager.submodule_import_errors.items()
    ]


@register()
def check_slot_families(app_configs, **kwargs):
    """Surface slot-family drift at startup.

    A family exists so a host can enumerate its members without scanning slot
    names for a prefix. Both failure modes are silent at runtime — a member
    naming an undeclared family is simply not listed, a slot named like a
    member but not declaring the family is simply not found — so they are
    reported here instead of on the first page view.
    """
    from gdaps.api.interfaces import ISlot, ISlotFamily

    declared: dict[str, list] = {}
    for family in ISlotFamily:
        if family.name:
            declared.setdefault(family.name, []).append(family)
    if not declared and not any(slot.family for slot in ISlot):
        return []

    messages = []

    for name, providers in declared.items():
        if len(providers) > 1:
            names = ", ".join(sorted(p.__name__ for p in providers))
            messages.append(
                Error(
                    f"The slot family '{name}' is declared more than once: {names}.",
                    hint="A family is declared by the host that enumerates it, "
                    "exactly once. Members declare it by name on ISlot.family.",
                    id="gdaps.E104",
                )
            )

    for slot in ISlot:
        if not slot.name:
            continue
        if slot.family:
            if slot.family not in declared:
                messages.append(
                    Error(
                        f"The slot '{slot.name}' names the family '{slot.family}', "
                        f"which no ISlotFamily declares.",
                        hint="Declare the family where the host enumerates it, or "
                        "fix the name. Until then the slot is not listed under "
                        "registry.families and the host will not find it.",
                        obj=slot,
                        id="gdaps.E102",
                    )
                )
            continue
        for name in declared:
            if slot.name.startswith(f"{name}."):
                messages.append(
                    Warning(
                        f"The slot '{slot.name}' is named like a member of the "
                        f"family '{name}' but does not declare family = '{name}'.",
                        hint="Set ISlot.family so the host lists it under "
                        "registry.families. A prefix alone is not membership.",
                        obj=slot,
                        id="gdaps.W103",
                    )
                )
                break

    return messages


@register()
def check_frontend_libraries(app_configs, **kwargs):
    """Surface broken shared-library declarations at startup.

    An import map is a single global namespace per document, so the failure
    modes here are not per-request and not recoverable: they are reported by
    ``manage.py check`` and ``runserver`` instead of on the first page view.

    Does nothing at all unless some app declares an ``IFrontendLibrary`` — a
    project without one must not pay for the build-directory lookups below.
    """
    from gdaps.frontend import (
        _merged_imports,
        is_disableable,
        shared_libraries,
        library_build_dir,
        provider_of,
    )
    from gdaps.frontend.libraries import MANIFEST_FILE, IFrontendLibrary
    from gdaps.frontend.registry import shipped_libraries, unmet_libraries

    declared = IFrontendLibrary.all_plugins()
    if not declared:
        return []

    messages = []

    for library in declared:
        app = provider_of(library)
        if app is not None and is_disableable(app):
            messages.append(
                Error(
                    f"The frontend library '{library.name}' is provided by "
                    f"'{app.name}', which is a disableable plugin.",
                    hint="Every bundle built against a library resolves its bare "
                    "imports through the import map. If the entry disappears "
                    "because the providing plugin was switched off, *other* "
                    "plugins stop loading. Move the library to an app that "
                    "cannot be disabled, or set PluginMeta.obligatory = True.",
                    obj=library,
                    id="gdaps.E101",
                )
            )

    for message in _merged_imports()[1]:
        messages.append(
            Error(
                message,
                hint="A specifier may be claimed by exactly one provider.",
                id="gdaps.E100",
            )
        )

    shipped = shipped_libraries()
    for library in shared_libraries():
        floors = library.frontend_libraries or {}
        for specifier, declared, available in unmet_libraries(floors, shipped):
            messages.append(
                Error(
                    f"The frontend library '{library.name}' was built against "
                    f"'{specifier}' {declared}, but this host "
                    f"{f'ships {available}' if available else 'does not provide it'}.",
                    hint="Upgrade the app that provides it, or rebuild the "
                    "library against what this host ships. Until then no plugin "
                    "declaring this library is mounted.",
                    obj=library,
                    id="gdaps.E105",
                )
            )

        path = library_build_dir(library.name) / MANIFEST_FILE
        if not path.is_file():
            messages.append(
                Warning(
                    f"The frontend library '{library.name}' was never built — "
                    f"no manifest at {path}.",
                    hint="Run 'manage.py buildfrontend'. Until then the library "
                    "contributes nothing to the import map, and every plugin "
                    "bundle importing it fails to resolve in the browser.",
                    obj=library,
                    id="gdaps.W102",
                )
            )

    return messages
