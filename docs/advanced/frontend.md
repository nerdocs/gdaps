# JavaScript frontends

GDAPS plugins can contribute Svelte 5 components to named slots of a host page. Components are discovered at runtime,
and they appear and disappear when a plugin is enabled or disabled — without a server restart and without a page reload.

This is an addition, not a replacement: [template plugins](template-plugins.md) with `ITemplatePlugin` and
`{% render_plugins %}` keep working exactly as before, and neither model is deprecated. Use the frontend layer where you
need interactive components; use template plugins for server-rendered markup.

## Enabling it

Frontend support is off until you add an engine app to `INSTALLED_APPS`:

```python
INSTALLED_APPS = [
    # ...
    "gdaps",
    "gdaps.frontend.svelte",
]
```

and include its URLs:

```python
urlpatterns = [
    path("gdaps/frontend/", include("gdaps.frontend.urls")),
]
```

There is no pip extra to install — the Python side needs nothing beyond Django. The engine app is the switch, and it
names the framework, so a future `gdaps.frontend.vue` would sit next to it. Exactly one engine may be active: a document
can carry only one import map and must hold only one framework runtime.

Node is needed to *build* plugin frontends, not to run GDAPS. A plugin without a `frontend/` directory builds and ships
exactly as it always did.

## Declaring a slot

A slot is an extension point. It belongs to whoever owns the surrounding page — usually the core application:

```python
# myproject/core/frontend/__init__.py
from gdaps.api.interfaces import ISlot


class PatientSidebarSlot(ISlot):
    name = "patient.sidebar"
    description = "Cards shown in the right sidebar of a patient's chart."
    props_schema = {
        "type": "object",
        "properties": {"patientId": {"type": "string"}},
        "required": ["patientId"],
    }
```

`props_schema` documents the props the shell passes into every component mounted here. It is not enforced at runtime —
validating props on every mount would cost more than it catches.

Render the slot wherever it belongs:

```html
{% load gdaps %}
<head>
  {% frontend_head %}
</head>
<body>
  <div data-gdaps-slot="patient.sidebar"
       data-gdaps-props='{"patientId": "{{ patient.pk }}"}'></div>
</body>
```

`{% frontend_head %}` emits the import map, the shell's configuration and the shell module. It has to come before any
other module script on the page. Without an active engine it renders nothing, so it is safe in a base template shared
with projects that have no frontend.

## Contributing a component

A plugin declares what it contributes in `<plugin>/frontend/__init__.py`, right next to the JavaScript it describes:

```python
from gdaps.api.interfaces import IFrontendComponent


class FooSidebarCard(IFrontendComponent):
    slot = "patient.sidebar"
    component = "FooSidebar"     # the named export in the plugin's bundle
    weight = 10                  # lower is mounted first
    label = "Foo"                # for slots that render tabs or headings

    @classmethod
    def is_available(cls, request) -> bool:
        return request.user.has_perm("fooplugin.view_foo")
```

!!! warning "Do not import models here"

    GDAPS interfaces are declared before Django's app registry is ready, so this module must not import models at
    import time. Do every model and permission lookup **inside** `is_available()`, which only ever runs during a
    request.

`is_available()` returning False removes the component from the registry. That hides it; it does not protect the data
behind it. Authorize in the views the component talks to as well.

The plugin's `PluginMeta` must declare which frontend API it was built against:

```python
class PluginMeta:
    verbose_name = "Foo"
    version = "1.0.0"
    frontend_api_version = "1.1"
```

## Client routes

Slots fill holes in pages the server already renders. A pure SPA host has no such pages: there, plugins contribute whole
*screens*, and the host's router needs to know which client paths exist before it can render anything. `IFrontendRoute`
is how a plugin says so:

```python
from gdaps.api.interfaces import IFrontendComponent, IFrontendRoute, ISlot


class PatientDetailSlot(ISlot):
    name = "patients.detail.screen"
    description = "The patient detail screen. Plugins may add panels."


class PatientDetailScreen(IFrontendComponent):
    slot = "patients.detail.screen"
    component = "PatientScreen"


class PatientDetailRoute(IFrontendRoute):
    name = "patients.detail"          # how the host navigates without a hard-coded path
    path = "/patients/:patientId"
    slot = "patients.detail.screen"   # what to render while this route is active
    label = "Patient"
    icon = "user"                     # passed through untouched; it means whatever your design system says
    nav = False                       # opt in to appear in a navigation menu
    weight = 20
    frontend_api_version = "1.1"

    @classmethod
    def is_available(cls, request) -> bool:
        return request.user.has_perm("patients.view_patient")
```

**A route names a slot, not a component.** That is the whole design: the host renders `<div data-gdaps-slot="…">` on
navigation and the existing sync fills it, so there is no second mounting mechanism and no second veto path. It also
keeps routed screens extensible — a second plugin adds a panel to that screen by implementing `IFrontendComponent` for
the same slot, exactly like anywhere else. A route bound to one bundle export would be a dead end.

### Path syntax

| Segment | Matches | Example |
| --- | --- | --- |
| literal | itself, case-sensitively | `/patients` |
| `:name` | exactly one segment | `/patients/:patientId` |
| `*name` | the rest of the path; only legal as the **last** segment | `/files/*rest` |

`name` must be an identifier (`[A-Za-z_][A-Za-z0-9_]*`). A path must start with `/`; a trailing slash is stripped, so
`/patients/` and `/patients` are the same route, while `/` stays `/`.

This is the lowest common denominator that svelte-routing, page.js, vue-router, react-router and Express accept verbatim
or convert in one line. GDAPS prescribes no router and translates nothing — the pattern is published as written.
Django's typed converters (`<int:pk>`) are deliberately not supported: a client router cannot honour the type, so GDAPS
would be advertising validation it does not perform.

A route that breaks any of these rules is dropped **on its own**, with one WARNING. A malformed pattern from one plugin
must not break the registry for every other plugin.

### Precedence and duplicates

The registry emits routes as an *ordered list*, so the host takes the first match and never has to re-derive precedence.
The order is: path specificity first — at the first differing segment, static beats dynamic beats catch-all, so
`/patients/new` comes before `/patients/:id` before `/patients/*rest` — then `weight`, then plugin, then path, then
route name. That last part makes the order total, so two workers resolving the same content produce the same list and
the same `version` hash.

Two plugins declaring the same path are **both** kept, in that order, and logged once at WARNING. GDAPS does not raise:
routes are resolved per request, so `is_available()` can make a collision appear for one user only — raising would let
one plugin turn that into a 500 for everybody.

### When a route is dropped

Beyond the usual gating (plugin not installed, disabled, hidden, unsupported frontend API version, `is_available()`
False or raising), a route is dropped when:

- its `path` does not parse;
- it names no `slot`, or a slot no `ISlot` declares — a typo there is the most likely mistake, so it is logged once;
- its slot currently resolves to **no** component visible to this request. A screen whose only component is hidden from
  this user must not leave a route pointing at a blank page — and it means the permission check is written once, on the
  component.

!!! warning "`is_available()` is visibility, not authorization"

    Dropping a route removes the client's entry point, nothing more. Every endpoint the routed screen talks to must
    authorize independently. A hand-typed URL simply fails to match on the client — that is a UI outcome, not a
    security boundary.

    A route entry also *leaks that a plugin exists*: it carries `plugin`, `label`, `icon` and a path that usually names
    a domain concept. This is the same exposure `slots` already has, with the same mitigations — `is_available()` to
    drop it per user, `hidden` to drop it for everyone, `enabled = False` to make the plugin vanish entirely and
    indistinguishably from "never installed". `nav = False` is **not** a hiding mechanism: it only keeps the route out
    of a menu.

    Path parameters come from the location bar and reach components as props. GDAPS neither validates nor escapes them.

## Building

```
manage.py buildfrontend [--plugin NAME] [--watch] [--dev] [--skip-runtime]
```

It builds the shared framework runtime once, then every plugin that has a `frontend/package.json`. Which package
manager it uses is decided per plugin by the lockfile in that directory; without one, `GDAPS["FRONTEND_PKG_MANAGER"]`
and then whatever is installed decides. pnpm, bun, yarn and npm are supported.

`manage.py startplugin <name> --frontend` scaffolds the `frontend/` directory, a `vite.config.js` with the externals
already set, and one example component wired to a slot.

### Where the output goes

| What | Where | Why |
| --- | --- | --- |
| shared runtime + import map | `STATICFILES_DIRS[0]/gdaps/frontend/<engine>/` | Not secret; goes through the normal static pipeline. Override with `GDAPS["FRONTEND_BUILD_DIR"]`. |
| plugin bundles | `<plugin>/frontend/dist/` | Deliberately **not** under `static/`. |

A plugin bundle is not a static file. If it were collected by `collectstatic`, the web server would serve it directly
and a disabled plugin's code would stay publicly fetchable. Bundles are therefore served only through
`/gdaps/frontend/bundle/<plugin>/…`, which applies the same gate as the plugin's own URLs.

### Shipping a plugin that has a frontend

The frontend lives in the plugin's own repository, next to its Python code — one repository per plugin, as before:

```
fooplugin/
├── apps.py
├── urls.py
├── frontend/
│   ├── __init__.py        # the IFrontendComponent declarations
│   ├── package.json       # its own npm project, its own lockfile
│   ├── vite.config.js
│   ├── src/
│   │   ├── index.js       # named exports, one per component
│   │   └── FooSidebar.svelte
│   └── dist/              # build output — not in git, but in the wheel
└── pyproject.toml
```

`dist/` is a build artefact and belongs in `.gitignore`. It does **not** belong out of the wheel, though: without it the
installed plugin has no bundle and the bundle view answers 404 for every component it declares. So the plugin has to
declare it as package data:

```toml
# fooplugin/pyproject.toml
[tool.setuptools.package-data]
fooplugin = ["frontend/dist/*.js"]
```

and `manage.py buildfrontend` (or plain `npm run build` in `frontend/`) has to run **before** the wheel is built — in
CI, that is one step in front of `python -m build`.

!!! warning "sdist and gitignored build output"

    If your plugin uses `setuptools_scm`, its file finder builds the sdist from what git tracks — and drops the
    gitignored `dist/`. A wheel built *from that sdist* is then missing the bundle, while a wheel built directly from
    the working tree is fine, which makes the failure look random.

    Either build the wheel directly, or commit `dist/` after all. Do not rely on the sdist path without checking
    `python -m zipfile -l` on the resulting wheel.

Each plugin being its own npm project is what lets the package manager be detected per plugin — and it is also why the
shared runtime matters: without the externals below, every plugin would ship its own copy of Svelte.

For production, hand the bytes to the web server instead of streaming them through Python:

```python
GDAPS = {
    "FRONTEND_SENDFILE": "nginx",          # or "apache"
    "FRONTEND_SENDFILE_ROOT": "/protected/",
}
```

with a matching `internal` location in nginx pointing at the bundle directories. The gate still runs in Django; only
the delivery is offloaded.

### The single runtime rule

Shell and every plugin bundle must share **one** framework runtime instance. Two copies break Svelte context, stores and
cross-plugin reactivity — silently, and painfully to debug.

That is what the import map is for. Each plugin builds in library mode with `svelte` and `svelte/*` marked external:

```js
export default defineConfig({
  plugins: [svelte({ emitCss: false })],
  build: {
    outDir: "dist",
    lib: { entry: "src/index.js", formats: ["es"], fileName: () => "index.js" },
    rollupOptions: { external: [/^svelte($|\/)/] },
  },
});
```

Marking only the bare `svelte` specifier is not enough: Svelte 5 compiles components down to imports from
`svelte/internal/client`, so the pattern has to cover the subpaths too.

`buildfrontend` verifies this and **fails the build** if a bundle carries its own runtime, detected by a runtime-only
marker string and by a size threshold (`GDAPS["FRONTEND_MAX_BUNDLE_SIZE"]`, 300 KiB). A correctly externalised Svelte
card bundle is a couple of kilobytes.

`emitCss: false` keeps component styles inside the bundle. The shell loads a bundle by importing one module URL; a
separately emitted `.css` file would never be applied.

## How the shell reacts to changes

The shell polls `registry.json` every `GDAPS["FRONTEND_POLL_INTERVAL"]` seconds (10 by default) and compares the
`version` hash. On a change it unmounts the components that vanished and mounts the ones that appeared, using Svelte 5's
`mount()` and `unmount()`. Everything else stays as it is.

`window.gdaps` exposes:

| | |
| --- | --- |
| `events` | an `EventTarget` emitting `gdaps:mounted`, `gdaps:unmounted`, `gdaps:slot-stale` and `gdaps:routes-changed` |
| `registry` | the registry document the mounted set was built from |
| `routes` | the client routes of that document, in precedence order |
| `refresh()` | re-read the registry now — call this when something may have changed server-side, e.g. after an htmx swap |
| `sync()` | re-fill the slots from the registry already in hand, without a network request — call this after a client-side route change inserted new slot elements |
| `release(slot, plugin, component)` | withdraw an unmount veto, see below |
| `stop()` | stop polling |

### Unsaved input: the unmount veto

Tearing down a component that holds unsaved user input loses that input. Before unmounting, the shell dispatches a
cancellable `gdaps:slot-will-unmount` on the component's host element. A component that would lose data calls
`preventDefault()` and stays mounted, marked *stale* — it keeps running against a plugin that is no longer enabled.

```svelte
<script>
  let { gdaps } = $props();
  let dirty = $state(false);

  $effect(() => {
    const veto = (event) => { if (dirty) event.preventDefault(); };
    gdaps.host.addEventListener("gdaps:slot-will-unmount", veto);
    return () => gdaps.host.removeEventListener("gdaps:slot-will-unmount", veto);
  });

  function save() {
    // … persist …
    window.gdaps.release(gdaps.slot, gdaps.plugin, gdaps.component);
  }
</script>
```

**The policy:** a veto is honoured indefinitely. GDAPS will not tear a component down against its will and will not
prompt the user. It marks the host with `data-gdaps-stale="true"`, fires `gdaps:slot-stale`, and asks again on every
sync. Telling the user what is going on — a banner, a disabled button — is the application's decision, not the plugin
framework's. A component that vetoes therefore takes on the obligation to call `release()` once its state is safe;
one that never does keeps itself alive until the page is left.

This also covers **a route disappearing under the user** — the plugin was disabled while its screen was open. No new
mechanism is needed: the screen's components vanish from `slots` in the same poll, so the normal sync tears them down
through the same veto. A component holding unsaved input vetoes, stays mounted and stale, and the host shows its own
banner until `release()` is called. GDAPS does **not** navigate the user away; yanking someone off a half-filled form is
exactly what the veto exists to prevent. The host's side of that bargain: on `gdaps:routes-changed`, if the current
route is gone, *offer* to leave — and never force-navigate while a slot is stale.

## Routing in an SPA host

**GDAPS ships no router.** It publishes which routes exist for this request and announces changes; history, matching,
navigation guards, transitions and the 404 screen belong to the host.

That boundary is deliberate. GDAPS is a plugin framework, not a UI framework: a bundled router would have to reach into
the engine's reactivity to be useful — breaking the engine-agnostic contract — it would compete with the router the host
already has, and two things writing `history.pushState` is a far worse failure mode than the ~30 lines of pattern
matching a host writes once.

```js
// host/router.js — GDAPS supplies the list; matching and history are ours.
let routes = $state(window.gdaps?.routes ?? []);
window.gdaps.events.addEventListener("gdaps:routes-changed", (e) => { routes = e.detail.routes; });

function match(pathname) {
  // `routes` arrives in precedence order, so first match wins — no sorting here.
  for (const route of routes) {
    const params = matchPattern(route.path, pathname);   // :param / *rest
    if (params) return { route, params };
  }
  return null;
}
```

```svelte
<!-- host/Screen.svelte -->
{#if current}
  {#key current.route.slot}
    <div data-gdaps-slot={current.route.slot}
         data-gdaps-props={JSON.stringify(current.params)}></div>
  {/key}
{:else}
  <NotFound />
{/if}
```

```js
// After the new slot element is in the DOM — the shell only fills slots it can find.
$effect(() => { current; tick().then(() => window.gdaps.sync()); });
```

`sync()` rather than `refresh()`: navigation replaces slot elements without changing what the server would answer, so
re-fetching the registry on every route change would be a round trip for a document already in hand. Both serialise
against each other and against the poll, so a navigation during a poll cannot double-mount a slot.

Navigation menus are built from `routes.filter(r => r.nav)`; the list is already ordered by `weight`.

## Enable and disable at runtime

This is the part with the sharp edges, so it is worth knowing how it works.

Django builds `urlpatterns` once, at import time. Routes cannot be removed from a live URLconf cheaply, so GDAPS does
not try: `PluginManager.urlpatterns()` wraps every plugin's patterns in a resolver that checks the plugin's state per
request and raises `Http404` when it is disabled. The response is indistinguishable from a route that never existed — a
disabled plugin does not leak its own existence.

Checking that state must not mean a database query per request. `gdaps.state` keeps a process-local snapshot of the
`GdapsPlugin` rows and re-reads it when it is older than `GDAPS["PLUGIN_STATE_TTL"]` seconds (5 by default). A
`post_save` signal invalidates it immediately — but only in the worker that performed the write.

!!! important "Convergence window"

    In a multi-process or multi-host deployment, a toggle made in one worker becomes visible to the others after **at
    most `PLUGIN_STATE_TTL` seconds**. This is not instant cross-worker consistency.

    A shared generation counter would not fix it: Django's default `LocMemCache` is per-process and would provide no
    convergence at all while looking like it did, and a shared backend costs a network round trip per request — the
    exact cost the snapshot exists to avoid. Lower the TTL if you need a tighter window; the price is one small query
    per worker per TTL.

`manage.py refreshplugins` forces a re-read and prints the current state. Note that it runs in its own process and
therefore cannot push a refresh into running web workers — those converge on their own. It is a diagnostic, and it is
useful from in-process code such as a deployment hook or `manage.py shell`.

## What the registry contains

`GET /gdaps/frontend/registry.json`:

```json
{
  "version": "458fa8a925c246c8",
  "importmap": { "imports": { "svelte": "/static/gdaps/frontend/svelte/svelte.js" } },
  "slots": {
    "patient.sidebar": [
      { "plugin": "fooplugin", "component": "FooSidebar",
        "url": "/gdaps/frontend/bundle/fooplugin/index.js",
        "weight": 10, "label": "Foo" }
    ]
  },
  "routes": [
    { "name": "patients.list", "path": "/patients", "slot": "patients.list.screen",
      "plugin": "patients", "label": "Patients", "icon": "users", "weight": 10, "nav": true },
    { "name": "patients.detail", "path": "/patients/:patientId", "slot": "patients.detail.screen",
      "plugin": "patients", "label": "Patient", "icon": null, "weight": 20, "nav": false }
  ]
}
```

Components are dropped when their plugin is not installed, is disabled, is marked hidden, declares an unsupported
frontend API version, or when `is_available(request)` returns False. What remains is sorted by `weight`, then by plugin
name, so the order is stable across requests and workers. Routes go through exactly the same chain, plus the route-only
checks above, and arrive in precedence order. A route entry carries no bundle URL and no component name — it names a
slot, and that slot's entries say what to mount.

`version` is a hash of the resolved slots **and** routes *for that request*. Two users with different permissions see
different registries and different hashes, which is what the shell's change detection needs — and a route appearing or
disappearing on its own is a change the shell notices too.

The response is `Cache-Control: private, no-cache` with an `ETag` and `Vary: Cookie`. `no-cache` — not `no-store` —
is deliberate: the client stores the response but must revalidate every time, so an unchanged registry answers 304 with
an empty body and the poll costs almost nothing. `no-store` would forbid storing it and thereby make the ETag useless.

## Version contract

`gdaps.frontend.FRONTEND_API_VERSION` is the version this GDAPS release implements;
`gdaps.frontend.SUPPORTED_FRONTEND_API` is the range it can mount. A plugin declares what it was built against in
`PluginMeta.frontend_api_version`, or per component in `IFrontendComponent.frontend_api_version`.

A plugin outside the range is excluded from the registry, logged once at WARNING, and shown as incompatible in the
plugin admin. It is never mounted. A plugin that declares *no* version is excluded too: not having stated a version is
not the same as being compatible with whatever comes next.

**1.1** added `IFrontendRoute`. Nothing was removed or changed, so `SUPPORTED_FRONTEND_API` stays `>=1.0,<2.0` and no
plugin became incompatible. A plugin declaring `"1.0"` keeps working unchanged — and if it declares routes anyway, they
are still served: the range is a host-capability check, not a per-feature gate. Gating routes on `"1.1"` would buy
nothing, because a GDAPS release predating routes never reads the key, which is already the correct degradation (the
plugin's components keep mounting, its routes are simply invisible).

Declare `"1.1"` in a plugin that contributes routes anyway — as documentation of intent. Be aware that this is not
enforceable until the lower bound of `SUPPORTED_FRONTEND_API` moves.

## Development mode

```
manage.py buildfrontend --dev
```

starts a Vite dev server per plugin so HMR works, and the registry hands out dev-server URLs instead of built bundles.
Each plugin is its own npm project, so each gets its own server and port; the command prints the mapping to configure:

```python
GDAPS = {
    "FRONTEND_DEV": True,
    "FRONTEND_DEV_SERVERS": {"fooplugin": "http://localhost:5173"},
}
```

Refused unless `DEBUG` is True — it serves unbuilt sources from an unauthenticated local server.

Externalising the framework against a dev server is the fiddly part of this setup: Vite serves its own optimised
dependencies in dev, which can conflict with the import map. Treat `--dev` as a convenience, and verify against a real
build before releasing.

## Content Security Policy

Import maps must be inline — browsers do not support external ones — and there may be only one per document, which is
why GDAPS owns it. Under a CSP your `script-src` therefore has to allow that inline `<script type="importmap">`, either
by nonce or by hash.

`{% frontend_head %}` picks up `request.csp_nonce` (the django-csp convention) and puts it on both the import map and
the shell script. With django-csp installed, nothing further is needed. Without it, add the map's hash to your policy.

If your project already emits its own import map, the two will conflict — merge yours into the engine's or drop it.

## Settings

| Setting | Default | |
| --- | --- | --- |
| `PLUGIN_STATE_TTL` | `5` | Seconds before a worker re-reads the plugin state. Also the cross-worker convergence window. |
| `FRONTEND_POLL_INTERVAL` | `10` | Seconds between the shell's registry polls. |
| `FRONTEND_PKG_MANAGER` | `None` | Force a package manager instead of detecting one. |
| `FRONTEND_BUILD_DIR` | `None` | Where the shared runtime is built. Defaults to `STATICFILES_DIRS[0]/gdaps/frontend`. |
| `FRONTEND_MAX_BUNDLE_SIZE` | `307200` | Bundle size above which `buildfrontend` assumes the runtime was inlined. |
| `FRONTEND_SENDFILE` | `None` | `"nginx"` or `"apache"` to offload bundle delivery. |
| `FRONTEND_SENDFILE_ROOT` | `""` | Internal location prefix nginx maps to the bundle root. |
| `FRONTEND_DEV` | `False` | Serve from Vite dev servers. Requires `DEBUG`. |
| `FRONTEND_DEV_SERVERS` | `{}` | Dev server base URL per plugin app label. |

## A working example

`demo/` in the GDAPS repository is a runnable project with two plugins contributing to one slot. Its README walks
through the three things worth seeing: the shared runtime, weight ordering, and disabling one plugin while the other
keeps running with its state intact.
