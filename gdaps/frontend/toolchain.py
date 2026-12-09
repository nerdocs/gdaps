"""The one compiler toolchain every plugin and library builds with.

A component compiled by one Svelte imports internals the shared runtime of
another may not have (``svelte/internal/init-operations`` arrived in 5.59), and
nothing says so before the screen stays blank in the browser. So no frontend
brings its own compiler: the engine's
:attr:`~gdaps.frontend.engines.IFrontendEngine.compiler_packages`, pinned in its
runtime ``package.json``, are installed once and *linked* into each frontend's
``node_modules`` — which also gives editors and ``svelte-check`` a resolvable
``svelte``.

Nothing here runs unless a frontend is built or linked: a backend-only project
never installs a Node package. Needs no Django settings, so a plugin repository
can link without a host project (``python -m gdaps.frontend.svelte``).
"""

import hashlib
import json
import os
import shutil
from pathlib import Path

from django.core.management.base import CommandError

from gdaps.frontend.pkgmgr import MANAGERS

#: ``package.json`` sections that make a package manager install a package.
DEPENDENCY_FIELDS = (
    "dependencies",
    "devDependencies",
    "peerDependencies",
    "optionalDependencies",
)


def refuse_own_compiler(engine, who: str, frontend: Path, source: Path) -> None:
    """Fail if ``frontend``'s ``package.json`` declares a compiler package.

    A hard error rather than a warning: the declaration is a second version
    source. Linking over it would leave a version number nothing uses, and the
    package manager would keep reinstalling the copy the link has to replace.
    ``source`` is where the ``package.json`` to fix lives (``frontend`` may be
    a working copy of it).
    """
    manifest = frontend / "package.json"
    try:
        package = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        raise CommandError(f"{who}: cannot read {manifest}: {e}")
    for field in DEPENDENCY_FIELDS:
        declared = (package.get(field) or {}).keys() & set(engine.compiler_packages)
        if declared:
            raise CommandError(
                f"{who} declares '{min(declared)}' in the {field} of "
                f"{source / 'package.json'}. GDAPS compiles every plugin and "
                f"library with its own pinned copy — remove it from "
                f"package.json (and the lockfile, by reinstalling)."
            )


def link_compiler(engine, who: str, frontend: Path, installed: Path) -> None:
    """Link the compiler packages from ``installed`` into ``frontend``.

    ``installed`` is a directory whose ``node_modules`` holds the engine's
    runtime dependencies. Run it after every install in ``frontend``: npm
    prunes links it did not create.
    """
    for package in engine.compiler_packages:
        target = installed / "node_modules" / package
        if not target.is_dir():
            raise CommandError(
                f"{who} needs '{package}' from {installed}, but it is not "
                f"installed there. Run 'manage.py buildfrontend' without "
                f"--skip-runtime once."
            )
        link = frontend / "node_modules" / package
        if link.is_symlink() or link.is_file():
            link.unlink()
        elif link.is_dir():
            # Installed transitively, e.g. as an auto-installed peer of
            # svelte-check — the very copy that must not compile anything.
            shutil.rmtree(link)
        link.parent.mkdir(parents=True, exist_ok=True)
        os.symlink(target, link, target_is_directory=True)


def cached_install(engine) -> Path:
    """Install the engine's pinned toolchain into the user cache; return it.

    For linking without a host project. The directory is keyed by the
    runtime ``package.json``'s content, so a new pin gets a new directory and
    an unchanged one is installed only once.
    """
    source = engine.runtime_source_dir() / "package.json"
    content = source.read_bytes()
    cache = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    target = cache / "gdaps" / f"{engine.name}-{hashlib.sha256(content).hexdigest()[:12]}"
    if all(
        (target / "node_modules" / package).is_dir()
        for package in engine.compiler_packages
    ):
        return target

    manager = next((m for m in MANAGERS if m.available()), None)
    if manager is None:
        known = ", ".join(m.name for m in MANAGERS)
        raise CommandError(
            f"No Node package manager found on PATH. Install one of: {known}."
        )
    target.mkdir(parents=True, exist_ok=True)
    (target / "package.json").write_bytes(content)
    manager.install(target)
    return target
