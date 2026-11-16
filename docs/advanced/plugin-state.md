# Plugin state

Whether a plugin is on is asked in one place: `gdaps.state.plugin_enabled(name)`. Interface iteration, the URL gate
(`PluginGateResolver`), the frontend registry and the bundle view all go through it, so a plugin switched off
disappears everywhere at once. The answer comes from the `GdapsPlugin` rows, cached per process for
`GDAPS["PLUGIN_STATE_TTL"]` seconds (the convergence window between workers); `PluginMeta.enabled` is the fallback
for a plugin never synced. Obligatory plugins are always on.

## Narrowing checks

A host may know of a context in which a plugin is off although the installation has it on — a tenant that switched
it off for itself. GDAPS knows nothing of such contexts. The host registers a callable, usually in its
`AppConfig.ready()`:

```python
from gdaps import state

def tenant_check(plugin_name: str) -> bool:
    ...  # cheap: read a cached snapshot, never the database per call

state.register_check(tenant_check)
```

`plugin_enabled()` asks the checks only once the installation level says "on", and never for an obligatory plugin or
one whose `PluginMeta.installation_only` is true. A check therefore can only narrow: off for the installation is off
everywhere. A check that raises counts as "off" and is logged — "could not tell" fails closed.

`plugin_installation_enabled(name)` answers the installation level alone. Use it wherever the installation is being
administered (listing or toggling plugins for the whole installation), and wherever the answer must not depend on
the request being served. `PluginManager.plugins(skip_disabled=True)`, the mirror onto `PluginMeta.enabled` and the
`refreshplugins` command read the installation level.

## Dependencies

`gdaps.tools.plugin_requirements(name)` returns the plugin apps a plugin requires, transitively;
`plugin_dependents(name)` the plugin apps that require it. Both are read from the distributions' `Requires-Dist`
metadata, mapped to apps through the entry points of the plugin group — a dependency is declared once, in
`pyproject.toml`. Requirements behind an `extra` marker are optional and not counted; apps shipped by the same
distribution do not depend on each other. GDAPS does not enforce them; a host that switches plugins uses them to
refuse or follow up a switch.

Code: [`gdaps/state.py`](https://gitlab.com/nerdocs/gdaps/-/blob/main/gdaps/state.py),
[`gdaps/tools.py`](https://gitlab.com/nerdocs/gdaps/-/blob/main/gdaps/tools.py).
