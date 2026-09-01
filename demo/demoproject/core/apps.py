from django.apps import AppConfig


class CoreConfig(AppConfig):
    """The host application.

    It declares the slot, but contributes nothing to it — filling it is the
    plugins' job. Note the absence of a ``PluginMeta``: this is the application,
    not a plugin, so it cannot be disabled.
    """

    name = "demoproject.core"
    label = "core"
