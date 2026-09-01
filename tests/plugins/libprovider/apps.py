from django.apps import AppConfig


class LibProviderConfig(AppConfig):
    """An app that provides a shared frontend library.

    Note the absence of a ``PluginMeta``: this is not a plugin and cannot be
    switched off, which is exactly what an ``IFrontendLibrary`` provider has to
    be.
    """

    name = "tests.plugins.libprovider"
    label = "libprovider"
