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
        requires = "myproject>=1.0.0"  # Semantic version requires string
        
        def install(self):
            """Called once when plugin is first synced to DB"""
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

`requires`
:   PEP 508 dependency string specifying which package version this plugin requires, e.g. `"myproject.core>=1.0.0,<2.0.0"`.

### PluginMeta Methods

`install()`
:   Called once when the plugin is first synchronized to the database via `syncplugins` command.

`initialize()`
:   Called at Django startup, after all plugins are loaded. Use this for runtime initialization.
