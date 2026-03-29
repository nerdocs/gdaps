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
        compatibility = "myproject>=1.0.0"  # Semantic version compatibility string
        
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

`compatibility`
:   Semantic version compatibility string to specify which versions of the main project this plugin is compatible with.

### PluginMeta Methods

`install()`
:   Called once when the plugin is first synchronized to the database via `syncplugins` command.

`initialize()`
:   Called at Django startup, after all plugins are loaded. Use this for runtime initialization.
