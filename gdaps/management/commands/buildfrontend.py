"""Builds the shared frontend runtime and every plugin's component bundle."""

import logging
import re
import shutil
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from gdaps.frontend import active_engine, build_dir
from gdaps.frontend.pkgmgr import detect
from gdaps.frontend.views import bundle_dir
from gdaps.pluginmanager import PluginManager

logger = logging.getLogger(__name__)

#: A correctly externalised bundle imports the framework instead of containing
#: it, so it must carry at least one bare import of it.
_BARE_IMPORT = re.compile(r"""from\s*["'](svelte|vue)(/|["'])""")


class Command(BaseCommand):
    """Build the JavaScript assets of GDAPS plugins.

    Runs the shared framework runtime build once, then each plugin that has a
    ``frontend/`` directory with a ``package.json``. A plugin without one is
    skipped silently — Node is only needed for plugins that actually ship a
    frontend.

    Each plugin's build output is verified against the single-runtime rule: a
    bundle that inlined its own copy of the framework would silently break
    context, stores and cross-plugin reactivity, so it is rejected here rather
    than debugged in a browser later.
    """

    help = "Builds the shared frontend runtime and all plugin frontend bundles."

    def add_arguments(self, parser):
        parser.add_argument(
            "--plugin",
            metavar="NAME",
            help="Build only this plugin (dotted app name or app label).",
        )
        parser.add_argument(
            "--watch",
            action="store_true",
            help="Keep rebuilding plugin bundles as their sources change.",
        )
        parser.add_argument(
            "--dev",
            action="store_true",
            help=(
                "Start a Vite dev server per plugin for hot module replacement. "
                "Requires DEBUG=True."
            ),
        )
        parser.add_argument(
            "--skip-runtime",
            action="store_true",
            help="Do not rebuild the shared runtime (it changes rarely).",
        )

    def handle(self, *args, **options):
        engine = active_engine()
        if engine is None:
            raise CommandError(
                "No GDAPS frontend engine is active. Add an engine app such as "
                "'gdaps.frontend.svelte' to INSTALLED_APPS."
            )

        if options["watch"] and options["dev"]:
            raise CommandError("--watch and --dev are mutually exclusive.")

        if options["dev"] and not settings.DEBUG:
            raise CommandError(
                "--dev serves unbuilt sources from an unauthenticated local "
                "server and is refused unless DEBUG is True."
            )

        plugins = self._plugins(options["plugin"])
        if not plugins:
            self.stdout.write("No plugin has a frontend/ directory — nothing to do.")
            return

        if not options["skip_runtime"]:
            self._build_runtime(engine)

        if options["dev"]:
            self._dev(plugins)
        elif options["watch"]:
            self._watch(plugins)
        else:
            for app, frontend in plugins:
                self._build_plugin(engine, app, frontend)

    # -- plugin discovery ---------------------------------------------------

    def _plugins(self, only: str | None) -> list[tuple[object, Path]]:
        """Return ``(app, frontend_dir)`` for every plugin that has a frontend."""
        found = []
        for app in PluginManager.plugins():
            if only and only not in (app.name, app.label):
                continue
            frontend = Path(app.path) / "frontend"
            if (frontend / "package.json").is_file():
                found.append((app, frontend))

        if only and not found:
            raise CommandError(
                f"'{only}' is not an installed GDAPS plugin, or it has no "
                f"frontend/package.json."
            )
        return found

    # -- the shared runtime -------------------------------------------------

    def _build_runtime(self, engine) -> None:
        """Build the one runtime that shell and all plugin bundles share.

        The build runs in a working directory inside the project rather than in
        the installed ``gdaps`` package, so ``node_modules`` never lands in
        site-packages. Add it to your ``.gitignore``.
        """
        source = engine.runtime_source_dir()
        work = Path(settings.BASE_DIR) / ".gdaps-frontend" / engine.name
        work.mkdir(parents=True, exist_ok=True)
        for name in ("package.json", "build.mjs"):
            shutil.copy2(source / name, work / name)

        output = build_dir() / engine.name
        output.mkdir(parents=True, exist_ok=True)

        self.stdout.write(f"Building the shared {engine.name} runtime → {output}")
        manager = detect(work)
        manager.install(work)
        manager.run("build", work, env={"GDAPS_OUT_DIR": str(output)})

    # -- plugin bundles -----------------------------------------------------

    def _build_plugin(self, engine, app, frontend: Path) -> None:
        self.stdout.write(f"Building {app.label} → {bundle_dir(app)}")
        manager = detect(frontend)
        manager.install(frontend)
        manager.run("build", frontend)
        self._check_bundle(engine, app)

    def _check_bundle(self, engine, app) -> None:
        """Fail if a bundle carries its own copy of the framework runtime.

        Two runtime instances break Svelte context, stores and cross-plugin
        reactivity — and they do it silently, which is why this is a hard error
        at build time rather than a warning.
        """
        from gdaps.conf import gdaps_settings

        dist = bundle_dir(app)
        files = sorted(dist.glob("**/*.js"))
        if not files:
            raise CommandError(
                f"{app.label}: the build produced no JavaScript in {dist}. Check "
                f"that vite.config.js writes its output to 'dist'."
            )

        limit = gdaps_settings.FRONTEND_MAX_BUNDLE_SIZE
        externalised = False

        for file in files:
            size = file.stat().st_size
            source = file.read_text(encoding="utf-8", errors="replace")

            if engine.runtime_marker and engine.runtime_marker in source:
                raise CommandError(
                    f"{app.label}: {file.name} contains the {engine.name} runtime "
                    f"(found '{engine.runtime_marker}'). Mark "
                    f"{', '.join(engine.externals)} as external in its "
                    f"vite.config.js — every bundle must share the one runtime "
                    f"the import map points at."
                )
            if size > limit:
                raise CommandError(
                    f"{app.label}: {file.name} is {size // 1024} KiB, above the "
                    f"{limit // 1024} KiB limit — it most likely inlined the "
                    f"runtime. Check the 'external' setting in its "
                    f"vite.config.js, or raise "
                    f"GDAPS['FRONTEND_MAX_BUNDLE_SIZE'] if the bundle is "
                    f"legitimately that large."
                )
            if _BARE_IMPORT.search(source):
                externalised = True

        if not externalised:
            self.stderr.write(
                self.style.WARNING(
                    f"{app.label}: no bundle imports '{engine.name}' as a bare "
                    f"specifier. That is expected only if the plugin ships no "
                    f"components at all."
                )
            )

    # -- watch / dev --------------------------------------------------------

    def _watch(self, plugins) -> None:
        """Run every plugin's ``watch`` script until interrupted."""
        processes = []
        for app, frontend in plugins:
            manager = detect(frontend)
            manager.install(frontend)
            self.stdout.write(f"Watching {app.label} …")
            processes.append(manager.spawn("watch", frontend))
        self._wait(processes)

    def _dev(self, plugins) -> None:
        """Run a Vite dev server per plugin and print the mapping to configure.

        Each plugin is its own npm project, so each gets its own server and its
        own port; Vite picks the next free one. The registry has to be told
        where they ended up — there is no reliable way to guess the ports, so
        the mapping is explicit.
        """
        processes = []
        for app, frontend in plugins:
            manager = detect(frontend)
            manager.install(frontend)
            self.stdout.write(f"Starting dev server for {app.label} …")
            processes.append(manager.spawn("dev", frontend))

        self.stdout.write(
            self.style.WARNING(
                "\nWatch the output above for the port each dev server picked, "
                "then put them into your settings:\n\n"
                "    GDAPS = {\n"
                '        "FRONTEND_DEV": True,\n'
                '        "FRONTEND_DEV_SERVERS": {\n'
                + "".join(
                    f'            "{app.label}": "http://localhost:<port>",\n'
                    for app, _ in plugins
                )
                + "        },\n    }\n"
            )
        )
        self._wait(processes)

    def _wait(self, processes) -> None:
        try:
            for process in processes:
                process.wait()
        except KeyboardInterrupt:
            for process in processes:
                process.terminate()
            self.stdout.write("\nStopped.")
