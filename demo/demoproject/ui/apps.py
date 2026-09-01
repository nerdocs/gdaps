from django.apps import AppConfig


class UiConfig(AppConfig):
    """The app that ships the design system both plugins share.

    Note the absence of a ``PluginMeta``, exactly as in ``demoproject.core``:
    this is part of the application and cannot be switched off. That is not a
    detail — a shared library must never be able to disappear, because every
    plugin bundle built against it resolves its imports through the import map.
    """

    name = "demoproject.ui"
    label = "ui"
