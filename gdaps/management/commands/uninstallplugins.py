import logging

from django.core.management.base import BaseCommand

from gdaps.tools import uninstall_plugin

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    """Management command wrapper around :func:`gdaps.tools.uninstall_plugin`.

    It runs a plugin's ``PluginMeta.uninstall()`` hook so it can clean up the
    vendor-owned data it created, then removes the plugin's ``GdapsPlugin``
    database record. Run this *before* removing the plugin's package, while its
    code is still importable.
    """

    help = "Runs a plugin's uninstall() hook and removes its database record."

    def add_arguments(self, parser):
        parser.add_argument(
            "name",
            type=str,
            help="dotted app name of the plugin to uninstall (e.g. 'myproject.plugins.foo')",
        )
        parser.add_argument(
            "--database",
            nargs="?",
            type=str,
            help="uninstalls the plugin record from a specific database",
        )

    def handle(self, *args, **options) -> None:
        uninstall_plugin(
            name=options["name"],
            database=options.get("database") or "default",
        )
