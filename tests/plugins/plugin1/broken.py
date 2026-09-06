"""A submodule that cannot be imported.

Fixture for the ``load_plugin_submodules`` error handling tests: the file
exists (so ``module_has_submodule`` finds it), but importing it raises an
ImportError from within — the exact shape of the real-world failure where a
dependency is missing from the environment.
"""

import gdaps_no_such_dependency  # noqa: F401
