"""Node package manager detection and invocation for ``buildfrontend``.

Which package manager a plugin uses is decided by the plugin, not by the host
project: the lockfile in its ``frontend/`` directory is the authority. Only
when there is no lockfile yet does the ``GDAPS["FRONTEND_PKG_MANAGER"]``
setting, and then availability on ``PATH``, decide.
"""

import logging
import os
import shutil
import subprocess
from pathlib import Path

from django.core.management.base import CommandError

logger = logging.getLogger(__name__)

__all__ = ["PackageManager", "MANAGERS", "detect"]


class PackageManager:
    """Invokes one Node package manager in a plugin's frontend directory.

    Commands are passed to :func:`subprocess.run` as argument lists, never as
    shell strings — plugin names and paths must not be able to reach a shell.
    """

    #: Machine name, as accepted by ``GDAPS["FRONTEND_PKG_MANAGER"]``.
    name: str = ""

    #: Lockfile that identifies this manager as the one a project already uses.
    lockfile: str = ""

    #: Argv prefix that installs all declared dependencies.
    install_args: list[str] = []

    #: Argv prefix that runs a script from ``package.json``.
    run_args: list[str] = []

    @classmethod
    def available(cls) -> bool:
        """Whether this package manager is on ``PATH``."""
        return shutil.which(cls.name) is not None

    @classmethod
    def install(cls, cwd: Path) -> None:
        """Install the dependencies declared in ``cwd/package.json``."""
        cls._run(cls.install_args, cwd)

    @classmethod
    def run(cls, script: str, cwd: Path, env: dict | None = None) -> None:
        """Run a ``package.json`` script and wait for it."""
        cls._run([*cls.run_args, script], cwd, env)

    @classmethod
    def spawn(cls, script: str, cwd: Path, env: dict | None = None) -> subprocess.Popen:
        """Start a ``package.json`` script without waiting for it to finish.

        Used for watch and dev-server modes, where the process is meant to keep
        running. The caller owns the returned process.
        """
        argv = [*cls.run_args, script]
        logger.info(f"$ {' '.join(argv)}  (in {cwd})")
        return subprocess.Popen(
            argv, cwd=str(cwd), env={**os.environ, **env} if env else None
        )

    @classmethod
    def _run(cls, argv: list[str], cwd: Path, env: dict | None = None) -> None:
        logger.info(f"$ {' '.join(argv)}  (in {cwd})")
        try:
            subprocess.run(
                argv,
                cwd=str(cwd),
                check=True,
                env={**os.environ, **env} if env else None,
            )
        except FileNotFoundError:
            raise CommandError(
                f"'{cls.name}' was not found. Install it, or select another "
                f"package manager via GDAPS['FRONTEND_PKG_MANAGER']."
            )
        except subprocess.CalledProcessError as e:
            raise CommandError(
                f"'{' '.join(argv)}' failed with exit code {e.returncode} in {cwd}."
            )


class Npm(PackageManager):
    name = "npm"
    lockfile = "package-lock.json"
    install_args = ["npm", "install"]
    run_args = ["npm", "run"]


class Pnpm(PackageManager):
    name = "pnpm"
    lockfile = "pnpm-lock.yaml"
    install_args = ["pnpm", "install"]
    run_args = ["pnpm", "run"]


class Yarn(PackageManager):
    name = "yarn"
    lockfile = "yarn.lock"
    install_args = ["yarn", "install"]
    run_args = ["yarn", "run"]


class Bun(PackageManager):
    name = "bun"
    lockfile = "bun.lockb"
    install_args = ["bun", "install"]
    run_args = ["bun", "run"]


#: Checked in this order when nothing else decides.
MANAGERS: list[type[PackageManager]] = [Pnpm, Bun, Yarn, Npm]


def detect(directory: Path) -> type[PackageManager]:
    """Return the package manager to use for ``directory``.

    Resolution order:

    1. A lockfile in ``directory`` — the project has already committed to one,
       and using a different manager would rewrite it.
    2. ``GDAPS["FRONTEND_PKG_MANAGER"]``, if set.
    3. The first entry of :data:`MANAGERS` that is installed.

    Raises:
        CommandError: If no package manager is available at all, or the
            configured one is unknown or not installed.
    """
    from gdaps.conf import gdaps_settings

    for manager in MANAGERS:
        if (directory / manager.lockfile).is_file():
            if not manager.available():
                raise CommandError(
                    f"{directory} contains a {manager.lockfile}, but '{manager.name}' "
                    f"is not installed. Install it, or remove the lockfile to let "
                    f"another package manager take over."
                )
            return manager

    configured = gdaps_settings.FRONTEND_PKG_MANAGER
    if configured:
        for manager in MANAGERS:
            if manager.name == configured:
                if not manager.available():
                    raise CommandError(
                        f"GDAPS['FRONTEND_PKG_MANAGER'] is '{configured}', but it is "
                        f"not installed."
                    )
                return manager
        known = ", ".join(m.name for m in MANAGERS)
        raise CommandError(
            f"Unknown GDAPS['FRONTEND_PKG_MANAGER'] '{configured}'. Known: {known}."
        )

    for manager in MANAGERS:
        if manager.available():
            return manager

    known = ", ".join(m.name for m in MANAGERS)
    raise CommandError(
        f"No Node package manager found on PATH. Install one of: {known}."
    )
