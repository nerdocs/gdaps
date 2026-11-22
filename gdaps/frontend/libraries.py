"""Shared JavaScript libraries a host project offers to its plugin frontends.

An engine gives every bundle one framework runtime. A library does the same one
level up: one design system, one set of stores, one API client — shared by every
plugin bundle instead of copied into each of them.
"""

import json
import logging
from pathlib import Path

from gdaps.api import Interface

logger = logging.getLogger(__name__)

#: Filename of the manifest a library's build writes into its output directory.
MANIFEST_FILE = "gdaps-library.json"


class IFrontendLibrary(Interface):
    """Declares a JavaScript library shared by all plugin frontends.

    Implemented by an app that cannot be switched off — the host's core app, or
    the app that ships the library. Never by a disableable plugin: a bundle built
    against a library carries a bare import that only the import map can resolve,
    so a vanishing entry breaks *other* plugins, not the one that was disabled.

    Implementations are pure declarations and are not instantiated.

    Example::

        # myproject/core/frontend/__init__.py
        from pathlib import Path

        from gdaps.frontend.libraries import IFrontendLibrary


        class AcmeUI(IFrontendLibrary):
            name = "acme-ui"
            specifiers = ["@acme/ui", "@acme/ui/"]
            version = "1.2.0"
            marker = "__ACME_UI_BUILD__"

            @classmethod
            def source_dir(cls) -> Path:
                return Path(__file__).parent / "library"

    .. warning::
        Declared before the app registry is ready — no model imports here.
    """

    __instantiate_plugins__ = False

    #: Short machine name. Doubles as the build output directory and appears in
    #: every error message, so it is an identifier, not a display name.
    name: str = ""

    #: Bare specifiers this library claims in the import map. An entry ending in
    #: ``/`` is a prefix mapping — the same convention
    #: :attr:`IFrontendEngine.externals` uses to cover subpath imports.
    specifiers: list[str] = []

    #: Version this build ships, as ``major.minor.patch``. Plugins declare what
    #: they built against in ``PluginMeta.frontend_libraries``.
    version: str = ""

    #: A string present in the library's own build but never in a correctly
    #: externalised plugin bundle. ``buildfrontend`` greps bundles for it and
    #: fails on a match. Empty disables that check; the weaker import-presence
    #: check still applies.
    marker: str = ""

    #: Other shared libraries this one builds on, with the version each was
    #: built against — the same format and caret semantics as
    #: ``PluginMeta.frontend_libraries``, e.g. ``{"@acme/base": "1.4"}``. A
    #: plugin importing only this library inherits the floors: it states what
    #: *it* uses, this library states what *it* needs. ``buildfrontend`` checks
    #: the declaration against the library's build, ``manage.py check``
    #: reports an unmet floor as ``gdaps.E105``, and the registry does not
    #: mount a plugin whose libraries are, transitively, unsatisfied.
    frontend_libraries: dict[str, str] = {}

    @classmethod
    def source_dir(cls) -> Path:
        """Directory holding the ``package.json`` that builds this library.

        Its ``build`` script writes into ``$GDAPS_OUT_DIR`` and emits a
        ``gdaps-library.json`` manifest there — the same contract the engine's
        runtime build follows.
        """
        raise NotImplementedError

    @classmethod
    def prepare(cls, work_dir: Path) -> None:
        """Write inputs the build reads but the source cannot hold.

        Called by ``buildfrontend`` after ``source_dir()`` was copied into
        ``work_dir`` and before the build runs. A library whose build depends on
        what the host installed — a list every app contributes to — writes it
        here, since the copied sources are the same in every host. Does nothing
        by default.
        """

    @classmethod
    def manifest(cls) -> dict:
        """Return the manifest the last build wrote, or an empty one.

        Paths inside are *relative* to the output directory; they become URLs at
        request time via ``static()``, which is what makes a hashing static files
        storage work. Degrades to an empty manifest with a warning when the
        library was never built, so a missing build step is a log line rather
        than an unexplained blank page.
        """
        from gdaps.frontend import library_build_dir

        path = library_build_dir(cls.name) / MANIFEST_FILE
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            logger.warning(
                f"No manifest at {path}. The '{cls.name}' library was never "
                f"built — run 'manage.py buildfrontend'. Until then no plugin "
                f"bundle can resolve {', '.join(cls.specifiers) or 'it'}."
            )
        except (OSError, json.JSONDecodeError) as e:
            logger.error(f"Could not read the library manifest at {path}: {e}")
        return {"imports": {}, "styles": [], "version": ""}
