---
title: Quick Start
---

# Quick Start

This guide will help you get started with GDAPS quickly. For detailed information, see the other sections in this documentation.

## 1. Install GDAPS

```bash
pip install gdaps
```

## 2. Configure Your Django Project

Add GDAPS to your `settings.py`:

```python
from gdaps.pluginmanager import PluginManager

PROJECT_NAME = "myproject"
PROJECT_TITLE = "My Project"

INSTALLED_APPS = [
    # ... other apps
    "gdaps",
]

# Must come AFTER INSTALLED_APPS
INSTALLED_APPS = PluginManager.alter_installed_apps(
    INSTALLED_APPS, 
    group=f"{PROJECT_NAME}.plugins"
)
```

## 3. Configure URLs

In your `urls.py`:

```python
from django.urls import path, include
from gdaps.pluginmanager import PluginManager

urlpatterns = PluginManager.urlpatterns() + [
    # ... your other URLs
]
```

## 4. Run Migrations

```bash
python manage.py migrate
```

## 5. Create a Plugin

```bash
python manage.py startplugin myplugin
```

## 6. Sync Plugins

```bash
python manage.py syncplugins
```

`syncplugins` runs a plugin's `install()` hook only the first time it is discovered. To
(re-)run the `install()` hook explicitly — for one plugin or all of them — use:

```bash
python manage.py installplugins                          # all plugins
python manage.py installplugins myproject.plugins.myplugin  # one plugin
```

To remove a plugin, run its `uninstall()` cleanup hook and drop its database record
*before* removing the package (while the code is still importable):

```bash
python manage.py uninstallplugins myproject.plugins.myplugin
```

---

## Next Steps

- **[Plugin Development](plugins/creating.md)** - Learn how to create plugins
- **[Core Concepts](core/interfaces.md)** - Understand interfaces, implementations, and hooks
- **[Advanced Features](advanced/plugin-forms.md)** - Explore plugin forms, templates, and more
