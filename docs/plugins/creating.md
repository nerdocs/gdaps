# Creating Plugins

## Prerequisites

If you use git in your project, install the `gitpython` module
(`uv add gitpython`). `startplugin` will determine your git user/email
automatically and use it.

You also need `cookiecutter` installed (`uv add cookiecutter`).

## Creating a plugin

Create a plugin using a Django management command:

```bash
manage.py startplugin fooplugin
```

This command generates a complete plugin project from a cookiecutter
template, pre-filled with your project name, author info, and a
standard GDAPS plugin structure.

You now have two choices for this plugin:

* add it statically to `INSTALLED_APPS`: see [Static plugins](static-dynamic.md#static-plugins).
* make use of the dynamic loading feature: see [Dynamic plugins](static-dynamic.md#dynamic-plugins).

## Project-specific overlay templates

Projects that use GDAPS (e.g. a medical records system) often need
plugin templates that differ from the generic GDAPS default — for
example a custom `AppConfig` base class, different dependencies, or
additional boilerplate files.

Instead of forking the GDAPS cookiecutter template, you can place a
**`.plugin_template/`** directory in your project root. After
`startplugin` generates the plugin from the standard GDAPS template, it
checks for this overlay directory and renders its contents with the same
cookiecutter context on top of the generated files.

### How it works

1. `startplugin` runs the standard GDAPS cookiecutter template
2. If `<project_root>/.plugin_template/` exists, it is rendered as a
   second cookiecutter template with the same variables
3. Files from the overlay **overwrite** the corresponding files in the
   generated plugin

### Overlay structure

The overlay directory must follow the same cookiecutter structure — a
top-level directory named `{{cookiecutter.package_name}}/` containing
only the files you want to override:

```
myproject/
├── .plugin_template/
│   └── {{cookiecutter.package_name}}/
│       ├── pyproject.toml       # custom dependencies
│       └── src/
│           └── {{cookiecutter.__plugin_namespace_directory}}/
│               └── {{cookiecutter.app_name}}/
│                   └── apps.py  # custom AppConfig base class
├── src/
│   └── ...
```

You only need to include files that differ from the GDAPS default.
All other files are kept as generated.

### Available template variables

The overlay has access to the same cookiecutter variables as the main
template:

| Variable | Example value |
|----------|--------------|
| `cookiecutter.project_slug` | `myproject` |
| `cookiecutter.project_title` | `My Project` |
| `cookiecutter.plugin_title` | `Scheduling` |
| `cookiecutter.app_name` | `scheduling` |
| `cookiecutter.package_name` | `myproject-scheduling` |
| `cookiecutter.__camel_cased_app_name` | `Scheduling` |
| `cookiecutter.plugin_namespace` | `myproject.plugins` |
| `cookiecutter.author` | `Your Name` |
| `cookiecutter.author_email` | `you@example.com` |

!!! note

    The overlay directory needs a `cookiecutter.json` file, but it can
    be empty (`{}`). The variables are passed via `extra_context` from
    the `startplugin` command.

## Project layout

GDAPS assumes a **src-based project layout** where `settings.BASE_DIR`
points to the `src/` directory and the project root is one level up.
The `.plugin_template/` directory must be placed in the project root
(i.e. `BASE_DIR.parent`).

```
myproject/              ← project root (BASE_DIR.parent)
├── .plugin_template/   ← overlay templates (optional)
├── src/                ← BASE_DIR
│   └── myproject/
│       └── settings.py
├── pyproject.toml
└── ...
```
