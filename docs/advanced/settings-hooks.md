# Modifying Django settings

Plugins routinely need to inject themselves into Django's `settings.py`
without the host project hard-coding their dotted paths. GDAPS exposes
three complementary hooks for this: `alter_installed_apps`,
`alter_middleware` and `alter_context_processors`.

All three are called during settings evaluation and dispatch to a
top-level callable in each plugin's main module:

| Setting | `PluginManager` method | Plugin hook |
|---|---|---|
| `INSTALLED_APPS` | `PluginManager.alter_installed_apps(INSTALLED_APPS, group=...)` | `alter_installed_apps(installed_apps)` |
| `MIDDLEWARE` | `PluginManager.alter_middleware(MIDDLEWARE)` | `alter_middleware(middleware)` |
| `TEMPLATES[i]["OPTIONS"]["context_processors"]` | `PluginManager.alter_context_processors(context_processors, backend="django")` | `alter_context_processors(context_processors, backend)` |

Call order matters: `alter_installed_apps` registers the plugin
entry-point group on `PluginManager`, so both `alter_middleware` and
`alter_context_processors` raise
[`ImproperlyConfigured`][django.core.exceptions.ImproperlyConfigured]
if invoked first.

!!! note "`alter_installed_apps` is optional"
    A plugin that only needs to register *itself* does **not** have to define
    `alter_installed_apps`. When the hook is absent, GDAPS auto-registers the
    plugin's own package (the part before the `:` of its entry-point value, e.g.
    `myproject.plugins.myplugin`); Django then discovers its `AppConfig` from
    `apps.py` as usual. Only define the hook to pull in *dependencies* or control
    ordering — and in that case **you become responsible for adding the plugin
    itself too**, since defining the hook disables auto-registration.

    This assumes the entry-point value points at the package (`pkg` or
    `pkg:Config`). If it points at the `apps` submodule (`pkg.apps:Config`),
    auto-registration cannot derive a valid `INSTALLED_APPS` entry — define the
    hook explicitly in that case.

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

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": PluginManager.alter_context_processors(
                [
                    "django.template.context_processors.request",
                    "django.contrib.auth.context_processors.auth",
                    "django.contrib.messages.context_processors.messages",
                ],
                backend="django",
            ),
        },
    },
]
```

The `backend` argument identifies the template backend currently being
configured. Pass a different value (e.g. `"jinja2"`) for additional
backends so plugins can branch on it.

## Plugin side

The hooks live as module-level functions in the plugin's main package
(typically `myproject/plugins/myplugin/__init__.py`):

```python
# myproject/plugins/myplugin/__init__.py
from gdaps.middleware import insert_after, insert_before


def alter_installed_apps(installed_apps: list[str]) -> None:
    # Defining this hook disables auto-registration, so add the plugin itself.
    installed_apps.append("myproject.plugins.myplugin")
    # Pull in a runtime dependency this plugin needs.
    if "django.contrib.sites" not in installed_apps:
        installed_apps.append("django.contrib.sites")


def alter_middleware(middleware: list[str]) -> None:
    insert_after(
        middleware,
        "django.contrib.auth.middleware.AuthenticationMiddleware",
        "myproject.plugins.myplugin.middleware.MyPluginMiddleware",
    )


def alter_context_processors(
    context_processors: list[str], backend: str
) -> None:
    # Only contribute to Django's template backend.
    if backend != "django":
        return
    from gdaps.template import insert_after as cp_insert_after

    cp_insert_after(
        context_processors,
        "django.template.context_processors.request",
        "myproject.plugins.myplugin.context_processors.my_cp",
    )
```

All three functions mutate the list in place and return nothing. GDAPS
calls them in entry-point iteration order, so a later plugin can rely on
what an earlier plugin already inserted.

## Anchor helpers

`gdaps.middleware` and `gdaps.template` each ship two thin helpers that
take the guesswork out of positioning. They mutate the list in place and
**fail loudly** with `ImproperlyConfigured` when the anchor is absent —
a missing anchor is almost always a misconfiguration, not something to
paper over.

::: gdaps.middleware.insert_after

::: gdaps.middleware.insert_before

::: gdaps.template.insert_after

::: gdaps.template.insert_before

## Reference

::: gdaps.pluginmanager.PluginManager.alter_installed_apps

::: gdaps.pluginmanager.PluginManager.alter_middleware

::: gdaps.pluginmanager.PluginManager.alter_context_processors
