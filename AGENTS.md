# GDAPS - Generic Django Apps Plugin System

GDAPS (Generic Django Apps Plugin System) is a plugin framework for Django that enables true "pluggable" applications. While standard Django apps are reusable, they are not easily pluggable into a main application without modification. GDAPS fills this gap by providing automatic plugin discovery, interface/implementation patterns, hooks, and URL routing.

## What GDAPS Is

GDAPS allows you to create extensible Django applications where:
- Plugins are automatically discovered using setuptools entry points
- Plugins can provide their own URLs (auto-merged into urlpatterns)
- Plugins can define **Interfaces** that other plugins can implement
- Plugins can provide template hooks for rendering plugin content
- A simple **Hooks** system for lightweight extension points

## Installation

```bash
pip install gdaps
```

GDAPS requires:
- Django >= 5.2
- Python >= 3.12
- semantic-version >= 2.9

## Quick Setup

### 1. Add GDAPS to INSTALLED_APPS

```python
# settings.py
INSTALLED_APPS = [
    # ... other apps
    "gdaps",
]

# Required: Define your project name
PROJECT_NAME = "myproject"
PROJECT_TITLE = "My Project"
```

### 2. Configure Plugin Discovery

In `settings.py`, after `INSTALLED_APPS`, call `PluginManager.alter_installed_apps()`:

```python
# settings.py
INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    # ... other apps
    "gdaps",
]

# This MUST come AFTER INSTALLED_APPS
from gdaps.pluginmanager import PluginManager
INSTALLED_APPS = PluginManager.alter_installed_apps(
    INSTALLED_APPS, 
    group="myproject.plugins"  # Your entry point group
)
```

### 3. Add GDAPS URLs

```python
# urls.py
from django.urls import path, include
from gdaps.pluginmanager import PluginManager

urlpatterns = [
    # ... your other urls
]

# Include plugin URLs - this merges all plugin urlpatterns
urlpatterns += PluginManager.urlpatterns()
```

### 4. Run Migrations and Sync Plugins

```bash
python manage.py migrate
python manage.py syncplugins
```

---

## Core Concepts

### PluginConfig

Every GDAPS plugin must have an `AppConfig` that inherits from `gdaps.api.PluginConfig`:

```python
from gdaps.api import PluginConfig

class MyPluginConfig(PluginConfig):
    name = "myproject.plugins.myplugin"
    verbose_name = "My Plugin"
```

### PluginMeta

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

---

## Interfaces and Implementations

GDAPS provides an **observer pattern** for plugin communication through Interfaces.

### Defining an Interface

```python
from gdaps.api import Interface

class IMyInterface(Interface):
    """Documentation of the interface"""
    
    # Optional: set to False to get classes instead of instances when iterating
    # __instantiate_plugins__ = False
    
    # Optional: define a weight for ordering
    # weight = 0
    
    def do_something(self, arg: str) -> bool:
        """Method that implementations must implement"""
        pass
```

**Important**: Interface names should start with "I" (e.g., `IMyInterface`).

### Implementing an Interface

```python
from myproject.core.api.interfaces import IMyInterface

class MyImplementation(IMyInterface):
    weight = 10  # Lower weight = runs first
    
    def do_something(self, arg: str) -> bool:
        print(f"Processing: {arg}")
        return True
```

### Using Implementations

```python
from myproject.core.api.interfaces import IMyInterface

# Iterate over all enabled implementations
for plugin in IMyInterface:
    result = plugin.do_something("hello")

# Get first/last plugin
first_plugin = IMyInterface.first()
last_plugin = IMyInterface.last()

# Get all plugins (including disabled)
all_plugins = IMyInterface.all_plugins()

# Check if interface is implemented by a class
if SomeClass in IMyInterface:
    pass
```

### Abstract Interfaces

Create base interfaces that don't get registered:

```python
class IBaseInterface(Interface):
    __abstract__ = True
    
    def common_method(self):
        pass

class IRealInterface(IBaseInterface):
    # This gets registered as a real interface
    pass
```

---

## Hooks System

For simpler extension points, use GDAPS hooks instead of full interfaces.

### Defining a Hook

Define hooks in your app's `api.py` or any module loaded at startup:

```python
from gdaps import hooks

# Define hook: name, (arg_types), return_type
hooks.define("myapp.greet", (str, int), bool)
```

### Implementing a Hook

```python
from gdaps import hooks

@hooks.implements("myapp.greet")
def greet(name: str, age: int) -> bool:
    print(f"Hello {name}, age {age}")
    return True

# With custom weight (lower = runs first)
@hooks.implements("myapp.greet", weight=10)
def another_hook(name: str, age: int) -> bool:
    pass
```

### Calling Hooks

```python
from gdaps.hooks import get_hooks

for hook in get_hooks("myapp.greet"):
    result = hook("John", 30)
```

### Temporary Hooks (for testing)

```python
from gdaps.hooks import register_temporarily

@register_temporarily("myapp.greet")
def test_hook():
    # Hook is active during this function
    pass

# Or as context manager
with register_temporarily("myapp.greet", my_function):
    # Hook is active here
    pass
```

---

## Template Plugin Rendering

For frontend extensibility, use `ITemplatePlugin`.

### Define a Template Interface

```python
from gdaps.api import Interface
from gdaps.api.interfaces import ITemplatePlugin

class IMenuItem(ITemplatePlugin):
    """A menu item plugin"""
    pass
```

### Implement the Interface

```python
# In a plugin
from myproject.core.api.interfaces import IMenuItem

class MyMenuItem(IMenuItem):
    template = "<li>My Link</li>"
    # OR use template_name = "myplugin/menu_item.html"
    # context = {"key": "value"}  # Optional context
    # weight = 0  # Ordering
```

### Render in Template

```django
{% load gdaps %}
<ul>
    {% render_plugins "IMenuItem" %}
</ul>
```

---

## URL Routing

### Plugin URLs

Plugins can define their own URLs:

```python
# myplugin/urls.py
app_name = "myplugin"

urlpatterns = [
    path("", views.index, name="index"),
    path("detail/<int:pk>/", views.detail, name="detail"),
]
```

### Global URLs

For top-level URLs (not namespaced):

```python
# myplugin/urls.py
app_name = "myplugin"

root_urlpatterns = [
    path("about/", views.about, name="about"),
]

urlpatterns = [
    # ... namespaced URLs
]
```

### URL Hooks

For pluggable sub-URLs (e.g., dashboards):

```python
# In main app's interface
class IDashboardURL(Interface):
    urlpatterns = []

# In main app's urls.py
from myproject.core.api.interfaces import IDashboardURL

urlpatterns = [
    path("dashboard/", include("myproject.core.urls")),
]

for plugin in IDashboardURL:
    urlpatterns += plugin.urlpatterns
```

---

## Management Commands

### syncplugins

Synchronizes all plugins to the database:

```bash
python manage.py syncplugins
```

Creates/updates `GdapsPlugin` model entries for each plugin.

### initializeplugins

Calls the `initialize()` method on all plugins:

```bash
python manage.py initializeplugins
```

### startplugin

Creates a new plugin from a template:

```bash
python manage.py startplugin mynewplugin
```

---

## Plugin Settings

Each plugin can have its own settings:

```python
# myplugin/conf.py
from gdaps.conf import PluginSettings

NAMESPACE = "MYPLUGIN"

DEFAULTS = {
    "SETTING_NAME": "default_value",
}

IMPORT_STRINGS = ["CLASS_PATH"]

REMOVED_SETTINGS = []

plugin_settings = PluginSettings(NAMESPACE, None, DEFAULTS, IMPORT_STRINGS)
```

Usage:

```python
from myplugin.conf import plugin_settings

value = plugin_settings.SETTING_NAME
```

---

## GDAPS Settings

Configure GDAPS in `settings.py`:

```python
GDAPS = {
    "ADMIN": True,  # Enable/disable built-in admin for GdapsPlugin model
}
```

---

## Django Admin

GDAPS automatically registers the `GdapsPlugin` model in Django admin (if `GDAPS["ADMIN"] = True`). Plugins are shown as read-only entries. You can enable/disable or hide/show plugins via the admin.

---

## File Structure

A typical GDAPS plugin structure:

```
myproject/
├── plugins/
│   └── myplugin/
│       ├── __init__.py
│       ├── apps.py          # PluginConfig with PluginMeta
│       ├── conf.py          # Plugin-specific settings
│       ├── models.py       # Django models
│       ├── api/
│       │   ├── __init__.py
│       │   └── interfaces.py  # Interface definitions
│       ├── urls.py          # Plugin URLs
│       ├── views.py         # Views
│       ├── gdaps_hooks.py   # Hook implementations
│       ├── signals.py       # Django signals
│       ├── templates/
│       │   └── myplugin/
│       └── tests/
├── gdaps/                  # GDAPS core
├── settings.py
└── urls.py
```

---

## Entry Points

For dynamic plugin discovery, add to your `setup.py` or `pyproject.toml`:

```toml
[project.entry-points."myproject.plugins"]
myplugin = "myproject.plugins.myplugin"
```

---

## Common Patterns

### Checking if Plugin is Enabled

```python
from gdaps.api import is_enabled

if is_enabled(my_plugin_instance):
    pass
```

### Accessing Plugin Metadata

```python
from gdaps.pluginmanager import PluginManager

for plugin in PluginManager.plugins():
    print(plugin.name)
    print(plugin.PluginMeta.version)
    print(plugin.PluginMeta.author)
```

### Loading Plugin Submodules

```python
from gdaps.pluginmanager import PluginManager

# Load a specific submodule from all plugins
modules = PluginManager.load_plugin_submodules("schema")
```

---

## Important Limitations

- GDAPS interfaces cannot inherit classes that import models (like `PermissionRequiredMixin`), as the declaration happens too early in Django's setup process.
- Plugin ordering is not deterministic - avoid relying on specific load order.
- Interface names should start with "I" (a convention, not a requirement).

---

## Key Modules Reference

| Module | Description |
|--------|-------------|
| `gdaps.api` | Core API: `PluginConfig`, `PluginMeta`, `Interface`, `is_enabled` |
| `gdaps.pluginmanager` | `PluginManager` class for plugin discovery and management |
| `gdaps.hooks` | Hooks system: `define`, `implements`, `get_hooks`, `register_temporarily` |
| `gdaps.conf` | Settings: `PluginSettings`, `gdaps_settings` |
| `gdaps.models` | `GdapsPlugin` model |
| `gdaps.api.interfaces` | Predefined interfaces: `ITemplatePlugin`, `IFormFieldProvider`, `IViewExtension` |
| `gdaps.forms` | Form extensions: `PluginForm`, `PluginFormMixin` |
