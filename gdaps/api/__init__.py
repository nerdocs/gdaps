# this is the API of GDAPS itself.
import typing
import warnings

from django.apps import AppConfig

from gdaps.api.interfaces import InterfaceNotFound


class PluginMeta:
    """Inner class of GDAPS plugins.

    All GDAPS plugin AppConfig classes need to have an inner class named ``PluginMeta``. This
    PluginMeta provides some basic attributes and  methods that are needed when interacting with a
    plugin during its life cycle.

    .. code-block:: python

        from django.utils.translation import gettext_lazy as _
        from gdaps.api import PluginConfig

        class FooPluginConfig(PluginConfig):

            class PluginMeta:
                # the plugin machine "name" is taken from the Appconfig, so no name here
                verbose_name = _('Foo Plugin')
                author = 'Me Personally'
                description = _('A foo plugin')
                hidden = False
                version = '1.0.0'
                compatibility = "myproject.core>=2.3.0"

    .. note::
        If ``PluginMeta`` is missing, the plugin is not recognized by GDAPS.
    """

    #: The version of the plugin, following `Semantic Versioning <https://semver.org/>`_. This is
    #: used for dependency checking as well, see ``compatibility``.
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

    #: A string containing one or more other plugins that this plugin is known being compatible with, e.g.
    #: "myproject.core>=1.0.0<2.0.0" - meaning: This plugin is compatible with ``myplugin.core`` from version
    #: 1.0.0 to 1.x - v2.0 and above is incompatible.
    #:
    #:         .. note:: Work In Progress.
    compatibility = "gdaps>=1.0.0"

    def install(self):
        """
        Callback to setup the plugin for the first time.

        This method is optional. If your plugin needs to install some data into the database at the first run,
        you can provide this method to ``PluginMeta``. It will be called when ``manage.py syncplugins`` is called and
        the plugin is run, but only for the first time.

        An example would be installing some fixtures, or providing a message to the user.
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


def is_enabled(plugin_cls_or_instance):
    """Helper class to determine if a plugin is enabled or not.

    Returns True if plugin is enabled, False otherwise.
    It tries to get the `enabled` attribute, which can be either a boolean or a callable.
    """
    if not hasattr(plugin_cls_or_instance, "enabled"):
        return True
    enabled_method = getattr(plugin_cls_or_instance, "enabled")
    if not callable(enabled_method):
        # this is usually an error, as enabled must be a callable.
        raise TypeError(
            f"Expected '{enabled_method}.enabled()' to be a callable, got"
            f" {type(enabled_method).__name__}."
        )
    return plugin_cls_or_instance.enabled()


class InterfaceMeta(type):
    """Metaclass of Interfaces and Implementations

    This class follows Marty Alchin's principle of MountPoints.
    Thanks for his GREAT piece of software:
    http://martyalchin.com/2008/jan/10/simple-plugin-framework/
    """

    def __init__(mcs, name, bases, dct) -> None:  # noqa
        if not hasattr(mcs, "_implementations"):
            # This branch only executes when processing the interface itself.
            # So, since this is a new plugin type, not an implementation, this
            # class shouldn't be registered as a plugin. Instead, it sets up a
            # list where plugins can be registered later.
            mcs._implementations = []
            mcs.__interface__ = True
            InterfaceRegistry.append(mcs)
            if not mcs.__name__.startswith("I"):
                warnings.warn(
                    f"WARNING: <{mcs.__name__}>: Interface names should start with a capital 'I'."
                )
        else:
            mcs.__interface__ = False
            # This must be a plugin implementation, which should be registered.
            # Simply appending it to the list is all that's needed to keep
            # track of it later.
            instanciate = getattr(mcs, "__instantiate_plugins__", True)
            if instanciate:
                plugin = mcs()
            else:
                plugin = mcs

            for base in bases:
                if hasattr(base, "_implementations"):
                    base._implementations.append(plugin)

    def __iter__(mcs) -> typing.Iterable:
        """Returns an object with all enabled plugins, where you can iterate over."""

        def _get_sort_attr_value(element):
            sort_attr = _get_sort_attr(mcs)
            return getattr(element, sort_attr, 0)

        # return only enabled plugins
        plugin_list = [impl for impl in mcs._implementations if is_enabled(impl)]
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

    def all_plugins(mcs) -> typing.Iterable:
        """Returns all plugins, even if they are not enabled."""
        warnings.warn(
            f"<Interface>.all_plugins() is deprecated. Please iterate directly over"
            f" {mcs.__name}.",
            DeprecationWarning,
        )
        return mcs._implementations

    def plugins(mcs) -> typing.Iterable:
        """Returns all plugins, even if they are not enabled."""
        warnings.warn(
            f"<Interface>.plugins() is deprecated and will be removed. Please iterate directly over the "
            f"{mcs.__name__} class.",
            DeprecationWarning,
        )
        return mcs.__iter__()

    def __len__(mcs) -> int:
        """Return the number of plugins that implement this interface."""
        return len([impl for impl in mcs._implementations if is_enabled(impl)])

    def __contains__(mcs, cls: type) -> bool:
        """Returns True if there is a plugin implementing this interface."""
        # TODO: test
        if getattr(mcs, "__instantiate_plugins__", True):
            return cls in [type(impl) for impl in mcs._implementations]
        else:
            return cls in mcs._implementations

    def __repr__(mcs) -> str:
        """Returns a textual representation of the interface/implementation."""
        interface = True
        for base in mcs.__bases__:
            if type(base) is InterfaceMeta:
                return (
                    f"<Implementation '{mcs.__name__}' of Interface '{base.__name__}'>"
                )

        return f"<Interface '{mcs.__name__}'>"


# noinspection PyPep8Naming
def Interface(cls) -> typing.Iterable:
    """Decorator for classes that are interfaces.

    Declare an interface using the ``@Interface`` decorator, optionally add attributes/methods to that class:

        .. code-block:: python

            @Interface
            class IFooInterface:
                def do_something(self):
                    pass

        You can choose whatever name you want for your interfaces, but we recommend you start the name with a capital "I".
        Read more about interfaces in the :ref:`Interfaces` section.
    """
    if type(cls) is not type:
        raise TypeError(
            f"{cls}: @Interface must decorate a class without a parent, "
            f"not '{type(cls)}'"
        )
    if "__service__" in dir(cls):
        warnings.warn(
            f"The __service__ attribute in `{cls}` is deprecated and will be removed "
            f"int the next versions. Use `__instantiate_plugins__` instead. ",
            DeprecationWarning,
            stacklevel=2,
        )
        setattr(cls, "__instantiate_plugins__", cls.__service__)
    interface_meta = InterfaceMeta(
        cls.__name__,
        cls.__bases__,
        dict(cls.__dict__),
    )
    return interface_meta


def require_app(app_config: AppConfig, required_app_name: str) -> None:
    """Helper function for AppConfig.ready() - checks if an app is installed.

    An ``ImproperlyConfigured`` Exception is raised if the required app is not present.

    :param app_config: the AppConfig which requires another app. usually use ``self`` here
            when called from AppConfig.ready()
    :param required_app_name: the required app name.
    """
    from django.apps import apps
    from django.core.exceptions import ImproperlyConfigured

    if app_config.name not in [app.name for app in apps.get_app_configs()]:
        raise ImproperlyConfigured(
            "The '{}' module relies on {}. Please add '{}' to your INSTALLED_APPS.".format(
                app_config.name, app_config.verbose_name, required_app_name
            )
        )


class InterfaceRegistry:
    """A registry where all interfaces are kept.

    You can get an interface by requesting its name as attribute of this
    registry, e.g.

        .. code-block:: python

            InterfaceRegistry.get("IMyInterface")

    This is commonly not used directly, but as a convenient way for
    accessing plugins within Django templates, see
    :class:`gdaps.templatetags.gdaps`.
    """

    _interfaces: list[Interface] = []

    @classmethod
    def append(cls, interface) -> None:
        cls._interfaces.append(interface)

    @classmethod
    def get(cls, item: str) -> typing.Iterable:
        for interface in cls._interfaces:
            if interface.__name__ == item:
                return interface
        raise InterfaceNotFound(
            f"'{item}' was not found. Did you register it with the '@Interface' "
            f"decorator?"
        )
