from django.apps import AppConfig


class SvelteFrontendConfig(AppConfig):
    """Activates Svelte as the GDAPS frontend engine.

    This is an ordinary Django app, not a GDAPS plugin — it deliberately has no
    ``PluginMeta``, so it never shows up in the plugin admin and cannot be
    disabled at runtime. Frontend support is on exactly as long as this app is
    in ``INSTALLED_APPS``.
    """

    name = "gdaps.frontend.svelte"
    label = "gdaps_frontend_svelte"
    verbose_name = "GDAPS Svelte frontend"

    def ready(self):
        from gdaps.frontend import autodiscover

        # Importing the module registers SvelteEngine as the implementation of
        # IFrontendEngine.
        from gdaps.frontend.svelte import engine  # noqa: F401

        # Slots and components register on import, so they have to be pulled in
        # once — here rather than in GdapsConfig.ready(), so nothing is imported
        # in projects that do not use a frontend at all.
        autodiscover()

        # The registry_changed signal has sources only while a frontend is on.
        from gdaps.frontend.signals import connect

        connect()
