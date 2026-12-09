"""Link GDAPS' pinned Svelte compiler into a frontend, without a host project.

    python -m gdaps.frontend.svelte path/to/frontend

For a plugin repository on its own — CI before ``uv build``, or an editor that
needs a resolvable ``svelte``. Run it after the frontend's own install (npm
prunes the links), then build. Inside a host project, ``manage.py
buildfrontend`` does this itself.
"""

import argparse
import sys
from pathlib import Path

from django.core.management.base import CommandError

from gdaps.frontend.svelte.engine import SvelteEngine
from gdaps.frontend.toolchain import cached_install, link_compiler, refuse_own_compiler


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m gdaps.frontend.svelte",
        description="Link GDAPS' pinned svelte and @sveltejs/vite-plugin-svelte "
        "into each frontend's node_modules.",
    )
    parser.add_argument("frontends", nargs="+", type=Path, metavar="FRONTEND_DIR")
    args = parser.parse_args(argv)
    try:
        for frontend in args.frontends:
            refuse_own_compiler(SvelteEngine, str(frontend), frontend, frontend)
        installed = cached_install(SvelteEngine)
        for frontend in args.frontends:
            link_compiler(SvelteEngine, str(frontend), frontend, installed)
    except CommandError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
