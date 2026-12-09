"""Builds the shared frontend runtime, the shared libraries and every plugin bundle."""

import json
import logging
import os
import re
import shutil
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from gdaps.frontend import (
    active_engine,
    build_dir,
    bundle_dir,
    library_build_dir,
    shared_libraries,
)
from gdaps.frontend.pkgmgr import detect
from gdaps.frontend.registry import library_satisfies
from gdaps.pluginmanager import PluginManager

logger = logging.getLogger(__name__)

#: A correctly externalised bundle imports the framework instead of containing
#: it, so it must carry at least one bare import of it.
_BARE_IMPORT = re.compile(r"""from\s*["'](svelte|vue)(/|["'])""")

#: Regex metacharacters, plus the ``/`` that would end a JavaScript regex
#: literal early.
_JS_REGEX_SPECIALS = set(r"\^$.|?*+()[]{}/")


def _js_regex(specifier: str) -> str:
    """Return a JS regex literal matching ``specifier`` and all its subpaths."""
    escaped = "".join(
        f"\\{char}" if char in _JS_REGEX_SPECIALS else char for char in specifier
    )
    return f"/^{escaped}($|\\/)/"


def _bases(specifiers) -> list[str]:
    """Return the distinct base specifiers, with prefix entries folded in.

    ``["@acme/ui", "@acme/ui/"]`` describes one package: one regex covers both,
    so the trailing-slash form is not a separate entry.
    """
    bases = []
    for specifier in specifiers:
        base = specifier.rstrip("/")
        if base and base not in bases:
            bases.append(base)
    return bases


def _import_patterns(specifiers) -> list[re.Pattern]:
    """Return patterns matching a bare import of any of these specifiers."""
    return [
        re.compile(rf"""from\s*["']{re.escape(base)}(/|["'])""")
        for base in _bases(specifiers)
    ]


#: ``package.json`` sections that make the package manager install a package.
_DEPENDENCY_FIELDS = (
    "dependencies",
    "devDependencies",
    "peerDependencies",
    "optionalDependencies",
)


def _runtime_work_dir(engine) -> Path:
    """Return the directory the shared runtime is installed and built in."""
    return Path(settings.BASE_DIR) / ".gdaps-frontend" / engine.name


def _library_work_dir(library) -> Path:
    """Return the directory a library is copied into to be built."""
    return Path(settings.BASE_DIR) / ".gdaps-frontend" / "lib" / library.name


def _declared_libraries(app) -> dict:
    """Return the ``PluginMeta.frontend_libraries`` of ``app``."""
    meta = getattr(app, "PluginMeta", None)
    return getattr(meta, "frontend_libraries", None) or {}


class Command(BaseCommand):
    """Build the JavaScript assets of GDAPS plugins.

    Runs the shared framework runtime build once, then every shared library the
    host declares, then each plugin that has a ``frontend/`` directory with a
    ``package.json``. A plugin without one is skipped silently — Node is only
    needed for plugins that actually ship a frontend.

    Libraries come before the plugins because each plugin build reads the
    generated ``frontend/.gdaps/externals.js``, which is written from what the
    libraries actually declared.

    Each plugin's build output is verified against the single instance rule: a
    bundle that inlined its own copy of the framework or of a shared library
    would silently break context, stores and cross-plugin reactivity, so it is
    rejected here rather than debugged in a browser later.
    """

    help = "Builds the shared frontend runtime, the shared libraries and all plugin bundles."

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
        parser.add_argument(
            "--skip-libraries",
            action="store_true",
            help="Do not rebuild the shared libraries (they change rarely).",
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
        libs = shared_libraries()

        if not options["skip_runtime"]:
            self._build_runtime(engine)
        if not options["skip_libraries"]:
            self._build_libraries(libs)

        if not plugins:
            self.stdout.write(
                "No plugin has a frontend/ directory — nothing else to do."
            )
            return

        for app, frontend in plugins:
            self._write_externals(engine, libs, frontend)

        if options["dev"]:
            self._dev(plugins)
        elif options["watch"]:
            self._watch(plugins, libs)
        else:
            for app, frontend in plugins:
                self._build_plugin(engine, libs, app, frontend)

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
        work = _runtime_work_dir(engine)
        work.mkdir(parents=True, exist_ok=True)
        for name in ("package.json", "build.mjs"):
            shutil.copy2(source / name, work / name)

        output = build_dir() / engine.name
        output.mkdir(parents=True, exist_ok=True)

        self.stdout.write(f"Building the shared {engine.name} runtime → {output}")
        manager = detect(work)
        manager.install(work)
        manager.run("build", work, env={"GDAPS_OUT_DIR": str(output)})

    # -- the shared libraries -----------------------------------------------

    def _build_libraries(self, libs) -> None:
        """Build every shared library the host declares.

        Like the runtime, each library is copied into a working directory inside
        the project first: a library shipped inside an installed package must
        not grow a ``node_modules/`` in site-packages.
        """
        for library in libs:
            work = _library_work_dir(library)
            shutil.copytree(
                library.source_dir(),
                work,
                ignore=shutil.ignore_patterns("node_modules", "dist"),
                dirs_exist_ok=True,
            )
            library.prepare(work)
            self._verify_library_version(library, work)

            output = library_build_dir(library.name)
            output.mkdir(parents=True, exist_ok=True)

            self.stdout.write(f"Building the '{library.name}' library → {output}")
            self._install(
                active_engine(), f"The '{library.name}' library", work,
                library.source_dir(),
            )
            manager = detect(work)
            manager.run("build", work, env={"GDAPS_OUT_DIR": str(output)})
            self._check_library(libs, library)

    def _verify_library_version(self, library, work: Path) -> None:
        """Fail if the built package disagrees with the declared version.

        Plugins are gated on the version the ``IFrontendLibrary`` declares, so
        the two must not be able to drift apart.
        """
        try:
            package = json.loads((work / "package.json").read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as e:
            raise CommandError(
                f"Could not read {work / 'package.json'} of the "
                f"'{library.name}' library: {e}"
            )
        built = package.get("version", "")
        if built != library.version:
            raise CommandError(
                f"The '{library.name}' library declares version "
                f"'{library.version}', but its package.json says '{built}'. "
                f"Plugins are gated on the declared version, so the two must "
                f"agree."
            )

    def _check_library(self, libs, library) -> None:
        """Hold a library's build to the contract a plugin bundle is held to.

        A library built on another one must import it as an external and
        declare the version in ``frontend_libraries`` — that floor is what
        ``gdaps.E105`` and the registry gate check on the host. Using another
        library without declaring it is only a warning here: libraries predate
        the declaration, and without one nothing is checked at runtime either.
        """
        others = [other for other in libs if other is not library]
        label = f"The '{library.name}' library"
        imported: set[str] = set()
        for file in sorted(library_build_dir(library.name).glob("**/*.js")):
            source = file.read_text(encoding="utf-8", errors="replace")
            self._scan_libraries(
                others,
                label,
                file,
                source,
                imported,
                hint="List it in the 'external' option of this library's build.",
            )

        where = f"{library.__name__}.frontend_libraries"
        declared = library.frontend_libraries or {}
        for other in others:
            if other.name in imported and not declared.keys() & set(other.specifiers):
                self.stderr.write(
                    self.style.WARNING(
                        f"{label} imports the '{other.name}' library, but "
                        f"{where} does not name it. Add the version it was "
                        f"built against, e.g. frontend_libraries = "
                        f"{{'{other.specifiers[0]}': '{other.version}'}}, so a "
                        f"host shipping an older one is caught."
                    )
                )
        self._check_declared(
            others,
            label,
            where,
            declared,
            imported,
            hint="check the 'external' option of this library's build",
        )

    def _write_externals(self, engine, libs, frontend: Path) -> None:
        """Write ``<plugin>/frontend/.gdaps/externals.js`` for one plugin.

        A per-plugin file, not a central one: each plugin is its own npm project
        in its own repository, possibly installed into site-packages, so only a
        path relative to its own ``vite.config.js`` is stable. Written by the
        build that is about to consume it, so it cannot go stale.
        """
        patterns = [_js_regex(base) for base in _bases(engine.externals)]
        versions = {}
        for library in libs:
            patterns += [_js_regex(base) for base in _bases(library.specifiers)]
            for specifier in library.specifiers:
                if not specifier.endswith("/"):
                    versions[specifier] = library.version

        target = frontend / ".gdaps"
        target.mkdir(exist_ok=True)
        (target / "externals.js").write_text(
            "// Generated by `manage.py buildfrontend`. Do not edit, do not commit.\n"
            f"export const external = [{', '.join(patterns)}];\n"
            "\n"
            "// What the host currently ships. Compared against "
            "PluginMeta.frontend_libraries.\n"
            f"export const libraries = {json.dumps(versions)};\n",
            encoding="utf-8",
        )

    # -- plugin bundles -----------------------------------------------------

    def _build_plugin(self, engine, libs, app, frontend: Path) -> None:
        self.stdout.write(f"Building {app.label} → {bundle_dir(app)}")
        self._install(engine, app.label, frontend, frontend)
        detect(frontend).run("build", frontend)
        self._check_bundle(engine, libs, app)

    def _install(self, engine, who: str, work: Path, source: Path) -> None:
        """Install ``work``'s dependencies and link in the runtime's compiler.

        A component compiled by one Svelte imports internals the shared runtime
        of another may not have (``svelte/internal/init-operations`` arrived in
        5.59), and nothing says so before the screen stays blank in the
        browser. So no plugin or library brings its own compiler: the engine's
        :attr:`~gdaps.frontend.engines.IFrontendEngine.compiler_packages` are
        installed once next to the runtime, and linked into ``work``'s
        ``node_modules`` after every install — which also gives editors and
        ``svelte-check`` a resolvable ``svelte``. ``source`` is where the
        ``package.json`` to fix lives.
        """
        self._refuse_own_compiler(engine, who, work, source)
        detect(work).install(work)
        runtime_modules = _runtime_work_dir(engine) / "node_modules"
        for package in engine.compiler_packages:
            target = runtime_modules / package
            if not target.is_dir():
                raise CommandError(
                    f"{who} needs the shared runtime's '{package}', but {target} "
                    f"does not exist. Run 'manage.py buildfrontend' without "
                    f"--skip-runtime once."
                )
            link = work / "node_modules" / package
            if link.is_symlink() or link.is_file():
                link.unlink()
            elif link.is_dir():
                # Installed transitively, e.g. as an auto-installed peer of
                # svelte-check — the very copy that must not compile anything.
                shutil.rmtree(link)
            link.parent.mkdir(parents=True, exist_ok=True)
            os.symlink(target, link, target_is_directory=True)

    def _refuse_own_compiler(self, engine, who: str, work: Path, source: Path) -> None:
        """Fail if ``work``'s ``package.json`` declares a compiler package.

        A hard error rather than a warning: the declaration is the second
        version source this design removes. Linking over it would leave a
        version number in the plugin that nothing uses, and the package
        manager would keep reinstalling the copy the link has to replace.
        """
        manifest = work / "package.json"
        try:
            package = json.loads(manifest.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as e:
            raise CommandError(f"{who}: cannot read {manifest}: {e}")
        for field in _DEPENDENCY_FIELDS:
            declared = (package.get(field) or {}).keys() & set(engine.compiler_packages)
            if declared:
                raise CommandError(
                    f"{who} declares '{min(declared)}' in the {field} of "
                    f"{source / 'package.json'}. GDAPS compiles every plugin and "
                    f"library with the runtime's own pinned copy — remove it "
                    f"from package.json (and the lockfile, by reinstalling)."
                )

    def _check_bundle(self, engine, libs, app) -> None:
        """Fail if a bundle carries its own copy of a shared instance.

        Two runtime instances break Svelte context, stores and cross-plugin
        reactivity; two copies of a library mean two sets of stores and two
        stylesheets. Both do it silently, which is why this is a hard error at
        build time rather than a warning.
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
        imported: set[str] = set()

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

            self._scan_libraries(
                libs,
                f"{app.label}:",
                file,
                source,
                imported,
                hint=(
                    "Run 'manage.py buildfrontend', which writes "
                    "frontend/.gdaps/externals.js, and make sure vite.config.js "
                    "uses the 'external' list exported from it."
                ),
            )

            if size > limit:
                raise CommandError(
                    f"{app.label}: {file.name} is {size // 1024} KiB, above the "
                    f"{limit // 1024} KiB limit — it most likely inlined the "
                    f"framework runtime or a shared library. Check the 'external' "
                    f"setting in its vite.config.js, or raise "
                    f"GDAPS['FRONTEND_MAX_BUNDLE_SIZE'] if the bundle is "
                    f"legitimately that large."
                )
            if _BARE_IMPORT.search(source):
                externalised = True

        self._check_library_contract(libs, app, imported)

        if not externalised:
            self.stderr.write(
                self.style.WARNING(
                    f"{app.label}: no bundle imports '{engine.name}' as a bare "
                    f"specifier. That is expected only if the plugin ships no "
                    f"components at all."
                )
            )

    def _scan_libraries(
        self, libs, label: str, file: Path, source: str, imported: set[str], hint: str
    ) -> None:
        """Fail on an inlined library in ``source``; record those it imports.

        ``imported`` collects the names of the libraries ``source`` imports as
        a bare specifier, for the contract checks that follow the scan.
        """
        for library in libs:
            if library.marker and library.marker in source:
                raise CommandError(
                    f"{label} {file.name} contains the "
                    f"'{library.specifiers[0] if library.specifiers else library.name}' "
                    f"library (found '{library.marker}'). Its code must come "
                    f"from the import map, not from this bundle — two copies "
                    f"mean two sets of stores and two stylesheets, and nothing "
                    f"will report it at runtime. {hint}"
                )
            if any(
                pattern.search(source)
                for pattern in _import_patterns(library.specifiers)
            ):
                imported.add(library.name)

    def _check_library_contract(self, libs, app, imported: set[str]) -> None:
        """Cross-check what the bundles import against what the plugin declared.

        The declaration in ``PluginMeta.frontend_libraries`` is what the registry
        gate relies on at runtime, so it is enforced at the only moment the
        author is present to fix it.
        """
        declared = _declared_libraries(app)

        for library in libs:
            if library.name in imported and not declared.keys() & set(
                library.specifiers
            ):
                raise CommandError(
                    f"{app.label}: a bundle imports the '{library.name}' library, "
                    f"but PluginMeta.frontend_libraries does not name it. Add "
                    f"the version it was built against, e.g. "
                    f"frontend_libraries = {{'{library.specifiers[0]}': "
                    f"'{library.version}'}} — the registry uses that declaration "
                    f"to keep the plugin from mounting against an incompatible "
                    f"library."
                )

        self._check_declared(
            libs,
            f"{app.label}:",
            "PluginMeta.frontend_libraries",
            declared,
            imported,
            hint=(
                "check the 'external' list in vite.config.js against "
                "frontend/.gdaps/externals.js"
            ),
        )

    def _check_declared(
        self,
        libs,
        label: str,
        where: str,
        declared: dict,
        imported: set[str],
        hint: str,
    ) -> None:
        """Fail on a declaration the host cannot satisfy or no bundle uses.

        Shared by plugin bundles and libraries: a declared library must exist,
        the version this host ships must satisfy the declared floor, and the
        build must actually import it — otherwise it was inlined, or the
        declaration is stale.
        """
        by_specifier = {
            specifier: library for library in libs for specifier in library.specifiers
        }
        for specifier, version in declared.items():
            library = by_specifier.get(specifier)
            if library is None:
                raise CommandError(
                    f"{label} {where} names '{specifier}', which no shared "
                    f"library of this host provides."
                )
            if not library_satisfies(version, library.version):
                raise CommandError(
                    f"{label} {where} declares '{specifier}' {version}, but "
                    f"this host ships the '{library.name}' library "
                    f"{library.version}. Rebuild against it, or raise the "
                    f"host's library version."
                )
            if library.name not in imported:
                raise CommandError(
                    f"{label} {where} declares '{specifier}', but no bundle "
                    f"imports it as a bare specifier. Either the library was "
                    f"inlined — {hint} — or the declaration is stale and should "
                    f"be removed."
                )

    # -- watch / dev --------------------------------------------------------

    def _watch(self, plugins, libs) -> None:
        """Run every plugin's ``watch`` script until interrupted.

        Libraries were already built once above; those whose ``package.json``
        defines a ``watch`` script are watched alongside the plugins, because
        editing the design system and a plugin in one session is the normal
        case. Libraries without one are skipped silently.
        """
        processes = []
        for library in libs:
            work = _library_work_dir(library)
            if not self._has_watch_script(work):
                continue
            manager = detect(work)
            self.stdout.write(f"Watching the '{library.name}' library …")
            processes.append(
                manager.spawn(
                    "watch",
                    work,
                    env={"GDAPS_OUT_DIR": str(library_build_dir(library.name))},
                )
            )

        for app, frontend in plugins:
            self._install(active_engine(), app.label, frontend, frontend)
            self.stdout.write(f"Watching {app.label} …")
            processes.append(detect(frontend).spawn("watch", frontend))
        self._wait(processes)

    def _has_watch_script(self, work: Path) -> bool:
        try:
            package = json.loads((work / "package.json").read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return False
        return "watch" in (package.get("scripts") or {})

    def _dev(self, plugins) -> None:
        """Run a Vite dev server per plugin and print the mapping to configure.

        Each plugin is its own npm project, so each gets its own server and its
        own port; Vite picks the next free one. The registry has to be told
        where they ended up — there is no reliable way to guess the ports, so
        the mapping is explicit.

        Shared libraries are never served from a dev server: the import map
        points at static URLs, and a Vite dev server applies its own resolution
        — two competing mechanisms for one specifier.
        """
        processes = []
        for app, frontend in plugins:
            self._install(active_engine(), app.label, frontend, frontend)
            self.stdout.write(f"Starting dev server for {app.label} …")
            processes.append(detect(frontend).spawn("dev", frontend))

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
