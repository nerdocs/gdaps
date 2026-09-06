# Loading plugin submodules

`PluginManager.load_plugin_submodules("<name>")` walks every installed plugin, imports its `<name>` submodule if it
has one, and returns the modules it managed to import. It is how a host collects contributions that are declared by
being written down rather than by being registered: a `menus` module per plugin, a `widgets` module, an `endpoints`
module carrying an API router.

```python
from gdaps.pluginmanager import PluginManager

for module in PluginManager.load_plugin_submodules("widgets"):
    ...  # every plugin's widgets are now imported and have registered themselves
```

Pass `mandatory=True` if a plugin without that submodule is a configuration error — a `PluginError` is raised for the
first plugin that does not have one.

## When a submodule fails to import

A plugin whose submodule exists but blows up on import is a different case: the file is there, so the plugin *meant*
to contribute something, and the import failed for a reason inside it — a dependency missing from this environment, a
bad import, a typo. By default that plugin is skipped so one broken plugin cannot take the whole site down.

The catch is that the consequence shows up nowhere near the cause. Nothing errors at startup; the site simply runs
with one menu entry, one widget or one set of API routes missing. A route that was never mounted answers **404**,
which is exactly what a route that never existed answers, so the report that comes back reads like a frontend bug, and
restarting does not help while the cause persists.

GDAPS therefore makes the failure findable in three ways:

- **The traceback is logged.** `logger.exception` on the `gdaps.pluginmanager` logger, so the actual `ImportError`
  and its origin are in the log, not just a one-line summary.
- **The failure is remembered** in `PluginManager.submodule_import_errors`, a `{"<app>.<submodule>": ImportError}`
  mapping. A later successful import of the same submodule removes its entry.
- **`gdaps.E002` reports it.** The system check turns every remembered failure into an error, so `manage.py check` and
  `runserver` refuse to start on a half-loaded installation instead of serving one.

## `strict=True`

System checks only run for management commands — a WSGI/ASGI deployment never sees them. Where a missing submodule
does not just degrade a feature but silently corrupts the contract a client depends on, ask for the exception
directly:

```python
modules = PluginManager.load_plugin_submodules("endpoints", strict=True)
```

The `ImportError` from inside the submodule is re-raised instead of skipped, at the point where the failure happens.
Use it sparingly: it makes one broken plugin fatal for everyone. It earns its keep when the alternative is worse than
downtime — an API whose routes answer 404 while the server reports itself healthy is harder to diagnose than a server
that refuses to start and says why.
