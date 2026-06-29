# Plugin AppConfig

Plugins' AppConfigs must provide an inner class named `PluginMeta`, or a so named attribute pointing to an external class.

## PluginMeta

Each plugin must define an inner class called `PluginMeta` inside its AppConfig:

```python
from gdaps.api import PluginConfig, PluginMeta

class MyPluginConfig(PluginConfig):
    name = "myproject.plugins.myplugin"
    
    class PluginMeta:
        verbose_name = _("My Plugin")
        author = "Your Name"
        author_email = "you@example.com"
        description = _("A description of what this plugin does")
        version = "1.0.0"
        category = "Utilities"
        hidden = False
        obligatory = False
        icon = "ti ti-plug"
        requires = "myproject>=1.0.0"  # Semantic version requires string
        
        def install(self):
            """Called once when plugin is first synced to DB"""
            pass

        def uninstall(self):
            """Called by `uninstallplugins` to clean up vendor-owned data"""
            pass

        def initialize(self):
            """Called at Django startup"""
            pass
```

### PluginMeta Attributes

`verbose_name`
:   Human-readable name for the plugin.

`author`
:   Name of the plugin author.

`author_email`
:   Email address of the plugin author.

`description`
:   Brief description of what the plugin does.

`version`
:   Semantic version string (e.g., "1.0.0").

`category`
:   Category for organizing plugins (e.g., "Utilities", "Authentication").

`hidden`
:   If `True`, the plugin is hidden from admin interfaces (default: `False`).

`obligatory`
:   If `True`, the plugin is declared obligatory and cannot be disabled
    (default: `False`). Obligatory plugins are always returned by
    `PluginManager.plugins(skip_disabled=True)` regardless of
    `PluginMeta.enabled`, their `GdapsPlugin.enabled` database field is
    forced to `True` by `syncplugins`, and the Django admin renders the
    `enabled` field as read-only. Use this for core plugins that the
    application cannot run without.

`icon`
:   Free-form icon identifier for the plugin (default: `""`). GDAPS does
    not interpret this value — it is passed through to the consumer,
    which decides how to render it. Typical uses are a named icon from
    any toolkit (e.g. `"ti ti-plug"` for Tabler Icons, `"fa-solid fa-plug"`
    for Font Awesome) or a URL pointing to an avatar/image. Available on
    the `GdapsPlugin` model as the `icon` property.

`requires`
:   PEP 508 dependency string specifying which package version this plugin requires, e.g. `"myproject.core>=1.0.0,<2.0.0"`.

### PluginMeta Methods

`install()`
:   Called once when the plugin is first synchronized to the database via `syncplugins` command.
    It can also be (re-)run explicitly with the `installplugins` command, which always calls
    `install()` — so keep it idempotent.

`uninstall()`
:   Counterpart of `install()`. Called by the `uninstallplugins` command to remove the
    vendor-owned data the plugin created (seeded master data, vendor-scoped rows, leftover
    settings). Run it *before* removing the plugin's package, while the code is still importable.
    Make it idempotent and restrict it to vendor-owned rows.

`initialize()`
:   Called at Django startup, after all plugins are loaded. Use this for runtime initialization.

## Rendering plugin icons

`PluginMeta.icon` is an opaque string — GDAPS never inspects or validates
it. Whatever you put there is what the consumer gets back via the
`GdapsPlugin.icon` property. This keeps the field agnostic to any
particular icon toolkit.

A typical Tabler template rendering a plugin list might look like this:

```django
{% for plugin in plugins %}
  {% if plugin.icon %}
    {% if "://" in plugin.icon %}
      <img src="{{ plugin.icon }}" alt="" class="avatar avatar-xs">
    {% else %}
      <i class="{{ plugin.icon }}"></i>
    {% endif %}
  {% endif %}
  {{ plugin.verbose_name }}
{% endfor %}
```

Because the value is not a database field, changing `PluginMeta.icon` in
code takes effect immediately — no migration or `syncplugins` run is
required.
