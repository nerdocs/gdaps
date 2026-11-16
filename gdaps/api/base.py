import typing
import warnings

from django.apps import AppConfig


class InterfaceNotFound(Exception):
    """Interface with this name was not found"""

    pass


class PluginMeta:
    """Inner class of GDAPS plugins.

    All GDAPS plugin AppConfig classes need to have an inner class named ``PluginMeta``. This
    PluginMeta provides some basic attributes and  methods that are needed when interacting with a
    plugin during its life cycle.

    .. code-block:: python

        from django.utils.translation import gettext_lazy as _
        from gdaps import api

        class FooPluginConfig(api.PluginConfig):

            class PluginMeta:
                # the plugin machine "name" is taken from the Appconfig, so no name here
                verbose_name = _('Foo Plugin')
                author = 'Me Personally'
                description = _('A foo plugin')
                hidden = False
                version = '1.0.0'
                requires = "myproject.core>=2.3.0"

    .. note::
        If ``PluginMeta`` is missing, the plugin is not recognized by GDAPS.
    """

    #: The version of the plugin, following `Semantic Versioning <https://semver.org/>`_. This is
    #: used for dependency checking as well, see ``requires``.
    version = "1.0.0"

    #: The verbose name, as shown to the user
    verbose_name = "My special plugin"

    #: The author of the plugin. Not translatable.
    author = "Me, myself and Irene"

    #: The email address of the author
    author_email = "me@example.com"

    #: A longer text to describe the plugin.
    description = ""

    #: A free-text category where your plugin belongs to.
    #: This can be used in your application to group plugins.
    category = "GDAPS"

    #:A boolean value whether the plugin should be hidden. False by default.
    hidden = False

    #: Whether the plugin is switched for the whole installation only. A host that lets a
    #: narrower context switch plugins (a tenant, through a narrowing check of
    #: :mod:`gdaps.state`) must not offer this plugin there, and GDAPS never asks the
    #: narrowing checks about it: it follows the installation level alone. Meant for the
    #: installation administrator's own tools and shared infrastructure. False by default.
    installation_only = False

    #: A PEP 508 dependency string declaring which package version this plugin requires, e.g.
    #: "myproject.core>=1.0.0,<2.0.0" - meaning: This plugin requires ``myproject.core`` from version
    #: 1.0.0 up to (but not including) 2.0.0.
    requires = "gdaps>=1.0.0"

    #: The GDAPS frontend API version this plugin's JavaScript components were
    #: built against, e.g. ``"1.0"``. Only relevant for plugins that ship a
    #: frontend; leave it empty otherwise. Components of a plugin whose version
    #: is outside the range GDAPS supports are excluded from the frontend
    #: registry and never mounted — see :mod:`gdaps.frontend`.
    frontend_api_version = ""

    def install(self):
        """
        Callback to setup the plugin for the first time.

        This method is optional. If your plugin needs to install some data into the database at the first run,
        you can provide this method to ``PluginMeta``. It will be called when ``manage.py syncplugins`` is called and
        the plugin is run, but only for the first time.

        An example would be installing some fixtures, or providing a message to the user.
        """

    def uninstall(self):
        """
        Callback to clean up after the plugin before it is removed.

        This method is optional and is the counterpart of :meth:`install`. If your plugin
        created vendor-owned data in the database (e.g. seeded master data, vendor-scoped rows,
        leftover settings), provide this method to ``PluginMeta`` to remove it. It is called by
        the ``uninstallplugins`` management command, *before* the plugin's package is removed —
        so the plugin's code must still be importable for it to run.

        Make it idempotent: it may be called more than once, and only on vendor-owned rows.
        """

    def initialize(self):
        """
        Callback to initialize the plugin.

        This method is optional. It is called and run at Django start once.
        If your plugin needs to make some initial checks, do them here, but make them quick, as they slow down
        Django's start.
        """


class PluginConfig(AppConfig):
    """Convenience class for GDAPS plugins to inherit from.

    While it is not strictly necessary to inherit from this class - duck typing is ok -
    it simplifies the type suggestions and autocompletion of IDEs like PyCharm, as PluginMeta is already declared here.
    """

    PluginMeta: PluginMeta = None


def _get_sort_attr(mcs):
    return getattr(mcs, "__sort_attribute__", "weight")


# module -> AppConfig (or None) cache. The mapping is stable for the process
# lifetime, so it is safe to cache; the plugin's `enabled` flag itself is read
# fresh on every call because it can be toggled at runtime.
_module_app_cache: dict = {}


def _owning_plugin_enabled(impl) -> bool:
    """Return False if ``impl`` belongs to a GDAPS plugin that is disabled.

    An implementation is bound to the Django app it is defined in. If that app is a
    GDAPS plugin and it is currently disabled, the implementation must be filtered
    out — even when its own ``enabled()`` returns True. Apps without a ``PluginMeta``
    (core / third-party) and obligatory plugins always count as enabled.

    The current state is resolved by :func:`gdaps.state.plugin_enabled`: the
    persisted ``GdapsPlugin`` row wins, and ``PluginMeta.enabled`` is the fallback
    for plugins that were never synced to the database.
    """
    from django.apps import apps as django_apps
    from gdaps import state

    module = impl.__module__ if isinstance(impl, type) else type(impl).__module__
    if module not in _module_app_cache:
        try:
            _module_app_cache[module] = django_apps.get_containing_app_config(module)
        except Exception:
            _module_app_cache[module] = None
    app = _module_app_cache[module]
    if app is None:
        return True
    return state.plugin_enabled(app.name)


def is_enabled(plugin_cls_or_instance):
    """Helper class to determine if a plugin is enabled or not.

    Returns True if plugin is enabled, False otherwise.
    It tries to get the `enabled` attribute, which must be a callable, but it can be
    defined in the implementation as instance method or in the interface as class
    method. In addition, the owning plugin app must not be disabled via its PluginMeta.
    """
    if not hasattr(plugin_cls_or_instance, "enabled"):
        return _owning_plugin_enabled(plugin_cls_or_instance)
    enabled_method = getattr(plugin_cls_or_instance, "enabled")
    if not callable(enabled_method):
        # this is an error, as enabled must be a callable.
        raise TypeError(
            f"Expected '{enabled_method}.enabled()' to be a callable, got"
            f" {type(enabled_method).__name__}."
        )
    return plugin_cls_or_instance.enabled() and _owning_plugin_enabled(
        plugin_cls_or_instance
    )


def _same_interface_definition(a, b) -> bool:
    """True if ``a`` and ``b`` are the same interface re-imported.

    Distinguishes a harmless double-import (same source definition reached
    under two module names) from a genuine name clash (two different classes
    sharing a name). Matches on qualified name *and* source file.
    """
    if a.__qualname__ != b.__qualname__:
        return False
    import inspect

    try:
        return inspect.getfile(a) == inspect.getfile(b)
    except (TypeError, OSError):
        return False


class InterfaceMeta(type):
    """Metaclass of Interfaces and Implementations

    This class follows Marty Alchin's principle of MountPoints.
    Thanks for his GREAT software pattern.
    """

    _interfaces = {}

    def __iter__(mcs) -> typing.Iterable:
        """Returns an object with all enabled plugins, where you can iterate over."""

        def _get_sort_attr_value(element):
            sort_attr = _get_sort_attr(mcs)
            return getattr(element, sort_attr, 0)

        if mcs is Interface:
            raise TypeError("The <Interface> class cannot be iterated over directly.")

        if mcs.__dict__.get("__abstract__", False):
            raise TypeError("Abstract interfaces cannot be iterated over.")

        # lazily restore persisted enable/disable state into PluginMeta (once)
        from gdaps.tools import ensure_hydrated

        ensure_hydrated()

        # return only enabled plugins (own enabled() AND owning plugin app enabled)
        plugin_list = [
            impl
            for impl in mcs._implementations
            if impl.enabled() and _owning_plugin_enabled(impl)
        ]
        # if __sort_attribute__ attribute is available, sort list by given attribute
        # else use "weight" as default

        plugin_list.sort(key=_get_sort_attr_value)
        return iter(plugin_list)
        # return iter(sorted(plugin_list, key=get_sort_attr))

    def __lt__(mcs, other):
        """Allows plugins to be sorted by their weight attribute."""
        return getattr(mcs, _get_sort_attr(mcs), 0) < getattr(
            other, _get_sort_attr(other), 0
        )

    def __getitem__(mcs, item) -> "Interface":
        """Allow the Interface class to be accessed like a dictionary, where the keys represent the names of the interfaces, and the values are the corresponding interfaces."""
        # FIXME: only respond if called from an interface, not from an implementation.
        if item not in mcs._interfaces:
            raise KeyError(f"Interface '{item}' not registered.")
        return mcs._interfaces[item]

    def __len__(mcs) -> int:
        """Return the number of plugins that implement this interface."""
        if mcs.__dict__.get("__abstract__", False):
            raise TypeError("Abstract interfaces cannot be iterated over.")
        return len(mcs.enabled_plugins())  # type: ignore[attr-defined]

    def __bool__(mcs) -> bool:
        """Interfaces and implementations are always truthy.

        Without this, Python would fall back to :meth:`__len__` and derive falsiness
        from the number of plugins — making an *existing* implementation evaluate to
        ``False`` (its own ``_implementations`` is always empty), and an interface
        without plugins as well. Both broke the natural ``if impl:`` check. Use
        ``len(IFoo)`` if you want to know whether an interface has enabled plugins.
        """
        return True

    def __contains__(mcs, cls: type) -> bool:
        """Returns True if there is a plugin implementing this interface."""
        if mcs.__dict__.get("__abstract__", False):
            raise TypeError("Abstract interfaces cannot be iterated over.")

        # TODO: test
        if getattr(mcs, "__instantiate_plugins__", True):
            return cls in [type(impl) for impl in mcs._implementations]
        else:
            return cls in mcs._implementations

    def __repr__(mcs) -> str:
        """Returns a textual representation of the interface/implementation."""
        if Interface in mcs.__bases__:
            # if this class is a direct child of `Interface`, then it is an interface.
            return f"<Interface '{mcs.__name__}'>"
        else:
            interfaces = []
            # all descendants further down are implementations
            # traverse the MRO until an interface (or more) is/are found
            for base in mcs.__mro__:
                if Interface in base.__bases__:
                    interfaces.append(base)
            if len(interfaces) == 0:
                raise ValueError(f"No interface found for {mcs.__name__}")
            elif len(interfaces) == 1:
                return (
                    f"<Implementation '{mcs.__name__}' of Interface '"
                    f"{interfaces[0].__name__}'>"
                )
            else:
                return (
                    f"<Implementation '{mcs.__name__}' of Interfaces "
                    + ", ".join(f"'{i.__name__}'" for i in interfaces)
                    + ">"
                )


class Interface(metaclass=InterfaceMeta):
    """The base class for plugin interfaces."""

    def __init_subclass__(cls):
        # check if any of the bases has _implementations and is an interface.
        # we skip Interface itself.
        has_interface_base = any(
            getattr(base, "__interface__", False) for base in cls.__mro__[1:]
        )

        if has_interface_base:
            # this is already a subclass of your interface, meaning it is an implementation
            cls.__interface__ = False
            # set `_implementations` instance attr to empty set, as it should not be
            # possible to iterate over plugins: the user must use the interface!
            cls._implementations = set()
            # Abstract intermediate classes (e.g. ``ITenantSection`` as a
            # reusable mid-layer between an interface and concrete plugins)
            # must not themselves be registered as implementations.
            if cls.__dict__.get("__abstract__", False):
                return
            instanciate = getattr(cls, "__instantiate_plugins__", True)
            if instanciate:
                plugin = cls()
            else:
                plugin = cls

            for base in cls.__mro__[1:]:
                if hasattr(base, "_implementations") and getattr(
                    base, "__interface__", False
                ):
                    base._implementations.add(plugin)
        else:
            # this is a new interface OR an abstract base for interfaces
            cls._implementations = set()

            if cls.__dict__.get("__abstract__", False):
                cls.__interface__ = False
                # We still need to allow it to have _implementations so its subclasses
                # can find it if they want, but more importantly, we DON'T register it.
                return

            cls.__interface__ = True

            if cls.__name__ in cls._interfaces:
                existing = cls._interfaces[cls.__name__]
                if not _same_interface_definition(existing, cls):
                    raise ValueError(
                        f"Duplicate interface '{cls.__name__}'. Interfaces must have unique names."
                    )
                # Identical interface re-imported under a different module name
                # (e.g. unittest test-discovery walking a package imports its
                # submodules a second time as top-level names). Keep the original
                # registration and share its implementations so the re-imported
                # copy behaves like the canonical one instead of crashing.
                cls._implementations = existing._implementations
                return
            cls._interfaces[cls.__name__] = cls
            if not cls.__name__.startswith("I"):
                warnings.warn(
                    f"WARNING: <{cls.__name__}>: Interface names should start with a "
                    f"capital 'I'."
                )
            if getattr(cls, "__service__", None) is not None:
                warnings.warn(
                    "WARNING: <{cls.__name__}>: __service__ attribute is "
                    "deprecated. ",
                    DeprecationWarning,
                    1,
                )
                if getattr(cls, "__instantiate_plugins__", None) is not None:
                    raise AttributeError(
                        "Both '__instantiate_plugins__' and '__service__' are mutually exclusive."
                    )
                cls.__instanciate_plugins__ = getattr(cls, "__service__", True)

    @classmethod
    def all_plugins(cls) -> list["InterfaceMeta|Interface"]:
        """Returns all plugins, even if they are not enabled."""
        if cls.__dict__.get("__abstract__", False):
            raise TypeError("Abstract interfaces cannot be iterated over.")

        # return a list from _implementations, sorted by the plugin's weight.'
        return list(cls._implementations) if hasattr(cls, "_implementations") else []

    @classmethod
    def enabled_plugins(cls) -> list["InterfaceMeta|Interface"]:
        """Returns a list of enabled plugins.

        Beware that this method is at the class level. Implementations' `enabled()`
        method must return a bool instead.
        """
        return [impl for impl in cls]

    @classmethod
    def disabled_plugins(cls) -> list["InterfaceMeta|Interface"]:
        """Returns a list of disabled plugins.

        Beware that this method is at the class level. Implementations' `disabled()`
        method must return a bool instead.
        """
        return [
            impl
            for impl in cls.all_plugins()
            if not (impl.enabled() and _owning_plugin_enabled(impl))
        ]

    @classmethod
    def enabled(cls) -> bool:
        """Returns True if this plugin is enabled, else False.

        Beware that this is a class method, so if your plugins are classes
        (`__instantiate_plugins__= False`), you have to override the `@classmethod`.
        If your plugins are instances (=default), you have to implement the `enabled()`
        as a normal instance method.
        """
        return True

    @classmethod
    def first(cls) -> typing.Self | None:
        """Returns the first enabled plugin of this interface."""
        return cls.enabled_plugins()[0] if len(cls) > 0 else None

    @classmethod
    def last(cls) -> typing.Self | None:
        """Returns the last enabled plugin of this interface."""
        return cls.enabled_plugins()[-1] if len(cls) > 0 else None

    @classmethod
    def get(cls, name, default=None) -> typing.Self:
        """Returns the"""
        # TODO !!
        if name in cls._interfaces:
            return cls[name]
        return default
