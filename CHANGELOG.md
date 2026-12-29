# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.29.0] - 2026-12-29
### Added
- `IFrontendRoute.area`: the navigation area a route is filed under, an opaque key the host interprets; the registry
  entry carries `"area"`, `""` when the route names none.

## [0.28.2] - 2026-12-22
### Security
- The shared Svelte runtime requires Vite `^6.4.6`, so a reinstall replaces an older Vite 6 kept by an existing
  lockfile. Rebuild with `manage.py buildfrontend`.

## [0.28.1] - 2026-12-20
### Added
- The shell fires `gdaps:update-available` when the registry names a newer import map, library stylesheet or shell
  than the page loaded, so the host can reload a tab that stayed open across an update. The registry document and the
  shell config carry an `assets` hash for that; it counts towards the registry `version`.

### Changed
- The `?v=` stamp of bundles and shared assets is a digest of the file's content instead of its mtime and size, so
  replicas hand out the same URLs and an unchanged file keeps its URL across a deploy.
- Entries of the shared Svelte runtime import each other by specifier, not by relative path, so each runs once under
  the URL the import map names. Rebuild with `manage.py buildfrontend`.

### Fixed
- The URLs of the shared runtime, the shell and the shared libraries carry the same `?v=` build stamp as the plugin
  bundles, unless the static files storage hashes filenames. Before, a browser could pair a new bundle with a cached
  old library after an update, which left slots blank. `gdaps.frontend.asset_url()` builds these URLs.
- `{% frontend_head %}` computes the import map once, so the map, the preloads and their `integrity` hashes cannot
  name different URLs.

## [0.28.0] - 2026-12-09
### Added
- `python -m gdaps.frontend.svelte <frontend-dir>` links the pinned Svelte toolchain into a frontend without a host
  project (plugin CI, editors). It installs into the user cache once per pin. `gdaps.frontend.toolchain` holds the
  logic `buildfrontend` shares.

## [0.27.0] - 2026-12-09
### Changed
- The shared Svelte runtime pins `svelte` 5.60.2 and `@sveltejs/vite-plugin-svelte` 6.2.4.
- GDAPS is the only source of the Svelte version: `buildfrontend` links the runtime's `svelte` and
  `@sveltejs/vite-plugin-svelte` into every plugin's and library's `node_modules` after installing, so compiler and
  runtime are always the same installation (a mismatch imported internals the runtime lacked, e.g.
  `svelte/internal/init-operations`, and left a blank screen). The links also give `svelte-check` and editors a
  resolvable `svelte`. `IFrontendEngine.compiler_packages` names the linked packages.
- `buildfrontend --dev` installs and links like the other modes.

### Migration
- **Remove `svelte` and `@sveltejs/vite-plugin-svelte` from every plugin's and library's `package.json`** and reinstall
  to update the lockfile; `buildfrontend` fails while either is declared. `vite.config.js` stays unchanged. With npm,
  rerun `buildfrontend` after an `npm install`, which prunes the links.

## [0.26.0] - 2026-12-02
### Added
- `PluginManager.alter_installed_apps(..., allowed_dists=[...])`: limits plugin discovery to the named
  distributions, in that call and every later lookup (`None`, the default, puts no limit on it). Names are compared
  PEP 503-normalised.

### Changed
- The namespace check (`ENFORCE_PLUGIN_NAMESPACE`) compares PEP 503-normalised names, too.

### Fixed
- The shared Svelte runtime pins `svelte` to 5.57.0 instead of `^5.0.0`. It had no lockfile, so a fresh build took
  the newest 5.x while the plugin bundles were compiled against their locked version — Svelte's internals differ
  between minor versions, and the screen stayed blank (`Cannot read properties of undefined (reading 'call')`). Raise
  the pin together with the plugins' lockfiles.

## [0.25.0] - 2026-11-22
### Added
- `IFrontendLibrary.prepare(work_dir)`: called by `buildfrontend` after the library's sources were copied and before
  its build, for inputs that depend on the host — a list every installed app contributes to.

### Fixed
- `startplugin` no longer runs `git init` in the project on import; it reads the git user config on call.

## [0.24.0] - 2026-11-17
### Changed
- `refreshplugins` prints the installation level.

### Fixed
- Settings read before the host's `GDAPS` dict exists no longer pin the defaults for the rest of the process.

### Added
- `IFrontendLibrary.frontend_libraries`: a shared library declares the libraries it builds on, with their floors, in
  the format of `PluginMeta.frontend_libraries`. `buildfrontend` checks each library's build against it (inlined,
  missing, too old or unused libraries fail; undeclared use warns), `manage.py check` reports an unmet floor as
  `gdaps.E105`, and the registry does not mount a plugin whose libraries are, transitively, unsatisfied.
- Narrowing checks on the plugin state: `gdaps.state.register_check()` lets a host switch a plugin off in a context
  it knows of (a tenant). `plugin_enabled()` asks them once the installation has the plugin on; they never widen and
  are skipped for obligatory plugins and for the new `PluginMeta.installation_only`. A raising check counts as off.
- `gdaps.state.plugin_installation_enabled()`: the installation level alone, for whoever administers it.
- `gdaps.tools.plugin_requirements()` / `plugin_dependents()`: transitive plugin dependencies from the
  distributions' `Requires-Dist` metadata.
- A library manifest may record `integrity` (SRI) hashes; `{% frontend_head %}` puts them into the import map and onto
  the `modulepreload` links.
- `{% frontend_head embed_registry=True %}` renders the resolved registry into the shell config, so the shell mounts
  without its first round trip. Off by default: it costs every page the whole registry.
- `{% frontend_head %}` preloads the engine runtime and each shared library entry point
  (`<link rel="modulepreload">`), so the browser no longer discovers them a level at a time. Plugin bundles are
  deliberately not preloaded.

## [0.23.0] - 2026-09-23
### Added
- `gdaps.frontend.signals.registry_changed`: sent (on commit) when a plugin is enabled, disabled, hidden or shown, or
  a user's permissions change, with `user=None` for everyone. A host with a push channel forwards it to its tabs.
- `window.gdaps.refresh()` coalesces: calls during a request in flight share one follow-up read.
- `IFrontendRoute.public`: a route the host renders without a session; the registry entry carries `"public"`.

### Changed
- Bundle URLs in the registry carry a `?v=` build stamp, and the bundle view answers a stamped URL as immutable — a
  reload no longer revalidates every plugin bundle.
- `FRONTEND_POLL_INTERVAL` defaults to 120 seconds instead of 10 — the poll is the fallback, the push the mechanism.
- The shell mounts every component of a sync in parallel, each waiting only for its own bundle; the DOM order stays
  the registry order through weight-ranked insertion instead of the mount order.

## [0.22.0] - 2026-09-15
### Added
- Slot families: `ISlotFamily` plus `ISlot.family`. The registry lists a family's member slots under `families`, in
  weight order with `slug`/`label`, so a host enumerates tabs or sections without scanning slot names for a prefix.
  Checks `gdaps.E102` (undeclared family), `gdaps.W103` (prefix without declaration), `gdaps.E104` (declared twice).
- The shell emits `gdaps:registry-changed` whenever a new registry document arrives.

### Changed
- `IFrontendComponent.label` and `IFrontendRoute.label` may be `gettext_lazy` strings: the registry resolves
  them per request, in the requesting user's language.
- The frontend shell fetches the bundles of all slots on the page in parallel instead of one after another as each
  component is mounted. Mount order is unchanged.

### Fixed
- `{% frontend_head %}` finds the CSP nonce under Django's own CSP too, not only django-csp — without it an enforcing
  `script-src` dropped the import map and no component could resolve its framework.

## [0.21.0] - 2026-09-07
### Added
- `gdaps.E002`: a plugin submodule that exists but fails to import is reported by `manage.py check`/`runserver`.
- `load_plugin_submodules(..., strict=True)` re-raises the `ImportError` instead of silently skipping the submodule.
- `PluginManager.submodule_import_errors` remembers those failures; documented in `advanced/plugin-submodules.md`.

### Changed
- A failed plugin submodule import logs the full traceback (`logger.exception`) instead of a one-line summary.

### Fixed
- `packaging` is declared as a dependency. `gdaps.apps` imports it, but it only arrived transitively — a
  production install without pytest/setuptools failed at startup with `ModuleNotFoundError: packaging`.

## [0.20.0] - 2026-09-01
### Added
- `IFrontendRoute`: plugins declare client paths for SPA hosts. A route names an `ISlot`, so screens stay extensible.
- `registry.json` gained `routes`; the shell gained `window.gdaps.routes`, `gdaps:routes-changed` and `sync()`.
- `IFrontendLibrary`: a host shares one design system, store layer or API client with every plugin bundle instead of
  each inlining its own copy. Adds `PluginMeta.frontend_libraries`, `--skip-libraries`, a generated
  `frontend/.gdaps/externals.js`, library stylesheet links, and checks `gdaps.E100`/`E101`/`W102`.

### Changed
- The registry `version` hash now covers routes too, so a route appearing or disappearing invalidates it.
- The import map is now merged from the engine *and* every shared library by `gdaps.frontend.importmap()`.

## [0.19.0] - 2026-09-01
### Added
- Svelte 5 frontend layer: plugins ship components that are mounted into named `ISlot`s and appear/disappear live when a plugin is toggled. Enable with `"gdaps.frontend.svelte"` in `INSTALLED_APPS`.
- `ISlot` / `IFrontendComponent` interfaces, `GET /gdaps/frontend/registry.json`, and a gated bundle view with `X-Accel-Redirect` / `X-Sendfile` support.
- `buildfrontend` management command plus npm/pnpm/yarn/bun detection; fails the build if a plugin bundle inlines the framework runtime.
- `gdaps.state`: process-local plugin enable/hidden snapshot with a documented convergence window (`GDAPS["PLUGIN_STATE_TTL"]`, default 5s), plus `refreshplugins` for diagnosis.
- `PluginMeta.frontend_api_version` — plugins outside the supported range are excluded from the registry and flagged in the admin.
- `startplugin --frontend` passes `use_frontend` to the cookiecutter template.
- `demo/` project: two plugins in one slot, proving shared runtime, weight ordering and live enable/disable.

### Changed
- Plugin URLs are now wrapped in a per-request gate: a disabled plugin's routes return a plain 404 instead of staying reachable until the next restart.
- Plugin enable state is re-read from the DB once per TTL instead of being hydrated once per process, so admin toggles reach every worker. `PluginMeta.enabled` remains the fallback for plugins with no DB row.


## [0.18.0] - 2026-07-25
### Added
- `PluginMeta.uninstall()` lifecycle hook plus `uninstallplugins` management command — counterpart of `install()` for cleaning up vendor-owned data before a plugin's package is removed.
- `installplugins` management command — (re-)runs `PluginMeta.install()` for one or all plugins, independent of `syncplugins`' first-discovery-only behaviour. `install()` should be idempotent.

### Fixed
- Interfaces and implementations are now always truthy — `bool()` no longer falls back to `__len__`, which made an existing implementation (and a plugin-less interface) evaluate to `False`. Use `len(IFoo)` to count enabled plugins.

### Removed
- `PluginManager.load_app_submodules()` — redundant with Django's `autodiscover_modules`, which `find_hooks()` now calls directly.

## [0.17.0] - 2026-06-05
### Added
- Plugins without an `alter_installed_apps` hook are now auto-registered by their own package path — defining the hook stays optional and is only needed to pull in dependencies or control ordering.

## [0.16.0] - 2026-06-02
### Added
- Interface iteration now respects the owning plugin's `enabled` flag — implementations whose GDAPS plugin app is disabled via `PluginMeta.enabled` are filtered out of iteration. The flag is persisted through the `GdapsPlugin` DB row with lazy hydration on first iteration.

## [0.15.1] - 2026-05-07
### Fixed
- drop `mypy` from runtime dependencies — it is a dev-only type-checker that was duplicated in `[project].dependencies` and `[dependency-groups].dev`. Keeping only the dev entry. Fixes `uv` resolution failure on Python 3.15+ where `mypy` 1.20 has no support yet

## [0.15.0] - 2026-05-06
### Added
- `PluginManager.alter_context_processors()` plus `gdaps.template.insert_after` / `insert_before` helpers — let plugins inject template context processors deterministically from `settings.py`. Plugin hook signature is `alter_context_processors(context_processors, backend)`; the `backend` argument (default `"django"`) is forwarded so plugins can branch per template backend (e.g. `"django"` vs. `"jinja2"`).

## [0.14.2] - 2026-05-01
### Fixed
- `startplugin`: merge non-identity defaults (`workspace_siblings`, `main_dependency`, `project_title`, …) from the project overlay's `cookiecutter.json` into the main cookiecutter run — host-project defaults now win over bare gdaps defaults; identity keys (plugin/app/author) stay under CLI/git-config control

## [0.14.1] - 2026-05-01
### Fixed
- pin `GdapsConfig.default_auto_field` to `BigAutoField` — stops the recurring `alter_gdapsplugin_id` boomerang migration that flipped between `AutoField` and `BigAutoField` depending on the host project's `DEFAULT_AUTO_FIELD`

## [0.14.0] - 2026-05-01
### Added
- `PluginManager.alter_middleware()` plus `gdaps.middleware.insert_after` / `insert_before` helpers — let plugins inject middleware deterministically from `settings.py`

## [0.13.1] - 2026-04-29
### Added
- `startplugin`: support for project-specific overlay templates via `.plugin_template/` directory in the project root
- `startplugin`: updated output messages (pyproject.toml instead of setup.cfg, uv instead of pip/flit)

### Changed
- document that GDAPS assumes a src-based project layout

### Fixed
- `IViewExtension` is now properly abstract (`__abstract__ = True`); allows subclassing for new interfaces (was: child classes were registered as implementations of `IViewExtension` itself)

## [0.13.0] - 2026-04-13
### Added
- add `PluginMeta.icon`: free-form icon identifier (e.g. Tabler/Font Awesome class, or image URL) exposed as `GdapsPlugin.icon` for consumers to render
- add `PluginMeta.obligatory`: mark plugins as obligatory so they cannot be disabled (enforced by `syncplugins` and the Django admin)
- add plugin namespace enforcement: only packages whose dist name matches the entry point group prefix are loaded (`ENFORCE_PLUGIN_NAMESPACE`, default `True`)
- add support for abstract interfaces
- load_plugin_submodules now returns modules instead of configs, as name suggests
- add a hooks subsystem for lightweight extension points
- load_app_submodules() helper to get submodules from all apps
- introduce simple dependency resolution in plugins. Renamed "compatibility" field to "required"

### Changed
- **BREAKING**: remove `ITemplatePlugin.template` (inline string templates); use `template_name` pointing to a template file instead
- missing plugin dependency now raises `ImproperlyConfigured` instead of calling `sys.exit(1)`
- `PluginManager.urlpatterns()`: URL order is now explicitly defined by `INSTALLED_APPS` order; duplicate `app_name` namespaces log a warning instead of silently masking
- replace ITemplatePluginMixin with ITemplatePlugin
- refactor: simplify enabled_plugins and fix disabled_plugins logic
- rename hooks.register to hooks.implements
- use checks framework for PROJECT_NAME/TITLE instead of running in AppConfig.ready()
- use importlib instead of deprecated pkg_resources
- switch to uv as build system, update dependencies
- deprecate find_plugins, use alter_installed_apps
- remove deprecated Interface.plugins() method

### Fixed
- fix importing of submodule on demand
- fix test assertions
- migrations: update id field in GdapsPlugin to use AutoField
- some smaller fixes (including security fixes)
- security hardening: use fnmatch for exclude patterns, add .env/.pem/.key to signing excludes, fix --key-env passphrase handling, defer admin registration to AppConfig.ready(), case-insensitive JS extension check
- differentiate plugin signature verification logs: INFO for unsigned, WARNING for unverifiable signatures, ERROR for tampered plugins

## [0.11.0] - 2026-10-10
- Plugins can now modify the INSTALLED_APPS by using `alter_installed_apps()`

## [0.10] - 2025-07-16
### Changed
- rename `PluginManager.load_plugin_submodule()` to `.load_plugin_submodules()`

### Added
- `PluginManager.load_app_submodule()` for all apps, not just plugins

## [0.9.1] - 2025-04-19
### Fixed
- correct enabled() usage of plugins and in tests
- use importlib instead of pkg_resources
- depend on Python >=3.11

### Changed
- renamed Interface.all_plugins() method to all()
- BREAKING CHANGE: change usage of Interface: inheritance instead of @Interface decorator
- switch from sphinx.ext.autodoc to autodoc2

## [0.8.5]
### Changed
- small docs update
- django compatibility migration

## [0.8.4]
### Changed
- make settings.PROJECT_TITLE obligatory in projects
- support markdown in documentation
- cleanup

## [0.8.3] 2023-04-18
- improve docs regarding URLs
- typos

## [0.8.2] - 2023-03-26
- let clean() form hooks add form errors

## [0.8.1] - 2023-03-07
- maintainance release

## [0.8.0] - 2023-03-07
- let plugins alter INSTALLED_APPS, instead of just appending to them
-
## [0.7.3] - 2023-01-30
- add experimental form and view extension hooks

## [0.7.2] - 2023-01-07
- add explicit `weight` to ITemplatePluginMixin

## [0.7.1] - 2022-10-31
- change license from GPL3 to BSD-3-Clause
- remove traces of old js frontend support
- fix iterating over interfaces
- improve documentation
- change deprecated "visible" attr to "hidden"

## [0.6.5] 2022-10-31
- improve context handling

## [0.6.4] 2022-10-31
- template plugins now get global/plugin context
- add/fix tests

## [0.6.0] 2022-10-29
- add template tag plugin support (awesome!)
- deprecate vue/js frontend support

## [0.5.2] 2022-04-21
- add some type annotations (for IDE helpers)

## [0.5.1] 2021-07-30
- create cookiecutter created plugins in CWD now
- remove unneeded default_app_config
- better guessing/extracting of project metadata

## [0.5.0]
### Changed
- move template engine to cookiecutter
- fix PROJECT_TITLE usage

## [0.4.22]
- deprecate Interface.plugins() method. Iterate directly over interfaces.

## [0.4.21]
- fix URL namespaces
- log submodule import errors as errors
- add urls.py example

## [0.4.20]
- fix check if class is an Interface or Implementation
- add plugins method to Interface, to allow using Interfaces in Django templates

## [0.4.19]
- improve Router support a bit

## [0.4.18] - 2021-01-09
- make auto-included URLs namespaced
- fix install prereqs of IFrontendEngines

## [0.4.17] - 2020-05-13
- require PROJECT_NAME as global settings variable
- let GDAPS user override index.html

## [0.4.16] - 2020-05-09
- fix copy path for frontend plugin templates
- more debug logging

## [0.4.15] - 2020-04-25
- fix version number source

## [0.4.14] - 2020-04-25
- change API: add check_runtime_prereq / check_install_prereq hooks
- define PROJECT_NAME in plugin settings
- obligatory namespaced settings in plugins

## [0.4.13] - 2020-03-29
- revert everything to monolithic gdaps package including frontend base

## [0.4.12] - 2020-03-28
- fix some nasty errors

## [0.4.11] - 2020-03-28
- rename gdaps app to gdaps.core to enable namespace packages
- split frontend-vue and frontend-pyside into own package
- small docs improvements

## [0.4.7] - 2019-12-22

- bugfix release
- drastically reduce package size by deleting "_build" directory.

## [0.4.6] - 2019-12-22

- deeply integrate vue-extensions package into gdaps frontend

## [0.4.5] - 2019-12-02

- make frontend engines more generic
- add stub implementation of pyside frontend
- let frontend set default package manager

## [0.4.4] - 2019-11-13

- automatically link frontend plugins for dynamic import
- various bugfixes and improvements

## [0.4.3] - 2019-11-01

- use Porterstemmer to get correct singular fontend plugin name
- ease package creation
- make license configureable at startplugin time

## [0.4.2] - 2019-10-16

- allow using variables in template file/dir names
- provide pluggable Javascript (and other) package manager support
- simple working syncplugin support
- improve frontend plugin creation
- generate frontend plugin names from entry point group by stemming

## [0.4.0] - 2019-10-12

- Change API to an easier one, following Marty Alchin's Simple Plugin Framework
- add some tests

## [0.3.5] - 2019-06-xx

### Added

- GDAPS plugins need to be Django AppConfig classes now.
