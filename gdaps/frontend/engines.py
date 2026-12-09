"""The frontend engine abstraction.

An *engine* supplies everything that is specific to one JavaScript framework:
the shared runtime it needs, the import map that points every bundle at that
one runtime instance, the shell that does the mounting, and the externals a
plugin's build must declare so it does not inline a second copy of the
runtime.

Exactly one engine may be active at a time — see
:func:`gdaps.frontend.active_engine`.
"""

from pathlib import Path

from gdaps.api import Interface


class IFrontendEngine(Interface):
    """Declares a JavaScript framework GDAPS can mount plugin components with.

    Implemented once per engine app (e.g. ``gdaps.frontend.svelte``), never by
    ordinary plugins. Implementations are pure declarations and are not
    instantiated.
    """

    __instantiate_plugins__ = False

    #: Short machine name of the engine, e.g. ``"svelte"``.
    name: str = ""

    #: Bare module specifiers that a plugin's build must mark ``external`` so
    #: the runtime is not inlined into the bundle. Entries ending in ``/`` are
    #: prefixes (Svelte 5 components import from ``svelte/internal/client``,
    #: which a single ``"svelte"`` entry would not cover).
    externals: list[str] = []

    #: A string that appears in the engine's runtime source but never in a
    #: correctly externalised plugin bundle. ``buildfrontend`` greps built
    #: bundles for it and fails loudly on a match.
    runtime_marker: str = ""

    #: npm packages a build needs to compile components for the runtime — the
    #: compiler and its bundler plugin. They are installed once, exactly pinned,
    #: next to the runtime, and ``buildfrontend`` links them into every plugin's
    #: and library's ``node_modules``: compiled output and runtime must come from
    #: the *same* version, because the internals they share change between minor
    #: versions and a mismatch fails only in the browser. A plugin or library
    #: must therefore not declare them itself.
    compiler_packages: list[str] = []

    @classmethod
    def runtime_source_dir(cls) -> Path:
        """Directory holding the ``package.json`` that builds the shared runtime."""
        raise NotImplementedError

    @classmethod
    def importmap(cls) -> dict:
        """Return the ``{"imports": {...}}`` mapping for this engine.

        Every specifier in :attr:`externals` must resolve here, otherwise a
        plugin bundle fails to load in the browser with a bare-specifier error.
        """
        raise NotImplementedError

    @classmethod
    def shell_url(cls) -> str:
        """Static URL of the shell module that mounts and unmounts components."""
        raise NotImplementedError
