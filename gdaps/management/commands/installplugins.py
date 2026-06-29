import logging

from django.core.management.base import BaseCommand

from gdaps.tools import install_plugin

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    """Management command wrapper around :func:`gdaps.tools.install_plugin`.

    It ensures each plugin's ``GdapsPlugin`` database record exists and runs its
    ``PluginMeta.install()`` hook so the plugin can set up the data it needs. With a
    plugin name it installs only that plugin, otherwise all installed plugins.

    Unlike ``syncplugins`` — which calls ``install()`` only on first discovery — this
    runs ``install()`` on every invocation, so plugins should keep ``install()``
    idempotent.
    """

    help = "Runs the install() hook of one or all plugins."

    def add_arguments(self, parser):
        parser.add_argument(
            "name",
            nargs="?",
            type=str,
            help="dotted app name of a single plugin to install (default: all plugins)",
        )
        parser.add_argument(
            "--database",
            nargs="?",
            type=str,
            help="reads the plugin record from a specific database",
        )

    def handle(self, *args, **options) -> None:
        install_plugin(
            name=options.get("name"),
            database=options.get("database") or "default",
        )
