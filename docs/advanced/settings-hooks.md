# Modifying Django settings

Plugins routinely need to inject themselves into Django's `settings.py`
without the host project hard-coding their dotted paths. GDAPS exposes
two complementary hooks for this: `alter_installed_apps` and
`alter_middleware`.

Both are called once during settings evaluation and dispatch to a
top-level callable in each plugin's main module:

| Setting | `PluginManager` method | Plugin hook |
|---|---|---|
| `INSTALLED_APPS` | `PluginManager.alter_installed_apps(INSTALLED_APPS, group=...)` | `alter_installed_apps(installed_apps)` |
| `MIDDLEWARE` | `PluginManager.alter_middleware(MIDDLEWARE)` | `alter_middleware(middleware)` |

Call order matters: `alter_installed_apps` registers the plugin
entry-point group on `PluginManager`, so `alter_middleware` raises
[`ImproperlyConfigured`][django.core.exceptions.ImproperlyConfigured]
if invoked first.

## Settings layout

```python
# myproject/settings.py
from gdaps.pluginmanager import PluginManager

PROJECT_NAME = "myproject"

INSTALLED_APPS = [
    # ... standard Django + GDAPS
    "gdaps",
]
INSTALLED_APPS = PluginManager.alter_installed_apps(
    INSTALLED_APPS, group=f"{PROJECT_NAME}.plugins"
)

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
]
MIDDLEWARE = PluginManager.alter_middleware(MIDDLEWARE)
```

## Plugin side

Both hooks live as module-level functions in the plugin's main package
(typically `myproject/plugins/myplugin/__init__.py`):

```python
# myproject/plugins/myplugin/__init__.py
from gdaps.middleware import insert_after, insert_before


def alter_installed_apps(installed_apps: list[str]) -> None:
    # Pull in a runtime dependency this plugin needs.
    if "django.contrib.sites" not in installed_apps:
        installed_apps.append("django.contrib.sites")


def alter_middleware(middleware: list[str]) -> None:
    insert_after(
        middleware,
        "django.contrib.auth.middleware.AuthenticationMiddleware",
        "myproject.plugins.myplugin.middleware.MyPluginMiddleware",
    )
```

Both functions mutate the list in place and return nothing. GDAPS calls
them in entry-point iteration order, so a later plugin can rely on what
an earlier plugin already inserted.

## Anchor helpers

`gdaps.middleware` ships two thin helpers that take the guesswork out of
positioning. They mutate the list in place and **fail loudly** with
`ImproperlyConfigured` when the anchor is absent — a missing anchor is
almost always a misconfiguration, not something to paper over.

::: gdaps.middleware.insert_after

::: gdaps.middleware.insert_before

## Reference

::: gdaps.pluginmanager.PluginManager.alter_installed_apps

::: gdaps.pluginmanager.PluginManager.alter_middleware
