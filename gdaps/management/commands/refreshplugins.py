from django.core.management.base import BaseCommand

from gdaps import state
from gdaps.pluginmanager import PluginManager
from gdaps.tools import hydrate_plugin_enabled_from_db


class Command(BaseCommand):
    """Force a re-read of the plugin enabled/hidden state and print it.

    Recovery and diagnostic tool for :mod:`gdaps.state`. It discards this
    process' cached snapshot, reads the ``GdapsPlugin`` rows again and mirrors
    them onto the plugins' ``PluginMeta``.

    .. note::
        This affects **only the process it runs in**. A management command is
        its own process, so it cannot push a refresh into running web workers.
        Those pick up a changed state on their own within
        ``GDAPS["PLUGIN_STATE_TTL"]`` seconds — the command is there to inspect
        what the database actually says, and to be callable from in-process
        code (a deployment hook, ``manage.py shell``) where the refresh does
        take effect.
    """

    help = "Re-reads the plugin enabled/hidden state from the database and prints it."

    def handle(self, *args, **options) -> None:
        state.invalidate()
        if not hydrate_plugin_enabled_from_db():
            self.stderr.write(
                self.style.ERROR(
                    "Could not read plugin state — is the database migrated?"
                )
            )
            return

        for app in sorted(PluginManager.plugins(), key=lambda a: a.name):
            enabled = state.plugin_installation_enabled(app.name)
            hidden = state.plugin_hidden(app.name)
            flags = "enabled" if enabled else "disabled"
            if hidden:
                flags += ", hidden"
            self.stdout.write(f"{app.name}: {flags}")
