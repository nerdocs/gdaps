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
    weight = 10                  # lower is drawn first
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

## Slot families

A slot is a hole the host knows by name. Sometimes the host does *not* know the names in advance: a patient's file has
a tab bar, and which tabs exist depends on which plugins are installed. Each tab has to be its own slot — so a second
plugin can add a panel *to* the medication tab — but the file has to draw the bar without learning the medication
plugin's name. That is a **slot family**: the host declares it, members are slots that name it.

```python
# patients/frontend/__init__.py — the host of the tab bar
from gdaps.api.interfaces import ISlot, ISlotFamily


class PatientFileTabs(ISlotFamily):
    name = "patients.file.tab"
    description = "Tabs of the patient file. One slot per tab; a second plugin may add to a tab."
    props_schema = {"type": "object", "properties": {"publicId": {"type": "string"}}}


# medication/frontend/__init__.py — a member
class MedicationTabSlot(ISlot):
    name = "patients.file.tab.medication"
    family = "patients.file.tab"
```

The registry lists the members under `families`:

```json
"families": {
  "patients.file.tab": [
    { "slot": "patients.file.tab.history",    "slug": "history",    "label": "History",    "weight": 10 },
    { "slot": "patients.file.tab.medication", "slug": "medication", "label": "Medication", "weight": 20 }
  ]
}
```

and the host reads that list instead of scanning slot names for a prefix:

```js
let tabs = $state(window.gdaps.registry?.families["patients.file.tab"] ?? []);
window.gdaps.events.addEventListener("gdaps:registry-changed", (e) => {
  tabs = e.detail.registry.families["patients.file.tab"] ?? [];
});
```

- A member is listed only while at least one of its components is visible to the request. A tab this user may not
  open is not in the bar, and the permission check is written once, on the component.
- `weight` and `label` are those of the member's first (lowest-weight) component: the plugin owning a tab captions it;
  a second plugin adding to the same tab contributes content, not a second caption. Members sort by weight, then
  label, then slot name.
- `slug` is the part after `<family>.` — what a host puts into a URL (`/patients/42/medication`) or a DOM id. A member
  named outside the convention is still a member; its slug is its full name.
- `props_schema` on the family documents what the host passes into every member's components. Like
  `ISlot.props_schema` it is not enforced at runtime.

`manage.py check` reports the two ways this drifts silently: a slot naming a family nobody declares is `gdaps.E102`
(the member would never be listed), a slot named `<family>.…` that does not declare the family is `gdaps.W103` (the
prefix convention without the declaration is exactly what the family exists to replace). A family declared twice is
`gdaps.E104`.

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
    area = "records"                  # navigation area; an opaque key the host interprets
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

**Public routes.** `public = True` marks a screen the host renders without a session — a kiosk, a device that never
logs in. The registry passes the flag through as `"public"` in the route entry and changes nothing else: `is_available`
must return True for an anonymous request (the default does), and the endpoints the screen talks to authorize on their
own. How a public screen looks — typically a bare shell without navigation — is the host's decision.

**Navigation areas.** `area` files a route under a heading of the host's navigation, e.g. `"records"`; it arrives as
`"area"` in the route entry, `""` when the route names none. GDAPS passes the key through untouched and neither
validates nor translates it — the host owns the list of areas, their labels, icons and order. It is meant for routes
with `nav = True`; a route with `nav = False` may name its area as well, so the host can keep that area marked while
the screen is open.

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
manage.py buildfrontend [--plugin NAME] [--watch] [--dev] [--skip-runtime] [--skip-libraries]
```

It builds the shared framework runtime, then every [shared library](#sharing-a-library-between-plugins), then every
plugin that has a `frontend/package.json`. That order matters: each plugin build reads
`<plugin>/frontend/.gdaps/externals.js`, which is written from what the libraries declared.

Which package manager it uses is decided per plugin by the lockfile in that directory; without one,
`GDAPS["FRONTEND_PKG_MANAGER"]` and then whatever is installed decides. pnpm, bun, yarn and npm are supported.

`manage.py startplugin <name> --frontend` scaffolds the `frontend/` directory, a `vite.config.js` with the externals
already set, and one example component wired to a slot.

### Where the output goes

| What | Where | Why |
| --- | --- | --- |
| shared runtime + import map | `STATICFILES_DIRS[0]/gdaps/frontend/<engine>/` | Not secret; goes through the normal static pipeline. Override with `GDAPS["FRONTEND_BUILD_DIR"]`. |
| shared libraries + manifest | `STATICFILES_DIRS[0]/gdaps/frontend/lib/<name>/` | Not secret; must resolve even with every plugin off. |
| plugin bundles | `<plugin>/frontend/dist/` | Deliberately **not** under `static/`. |
| generated externals | `<plugin>/frontend/.gdaps/externals.js` | Regenerated on every build; `.gitignore` it. |
| compiler links | `<plugin>/frontend/node_modules/svelte`, `…/@sveltejs/vite-plugin-svelte` | Point into `.gdaps-frontend/<engine>/`; see [one Svelte version](#the-single-instance-rule). |

A plugin bundle is not a static file. If it were collected by `collectstatic`, the web server would serve it directly
and a disabled plugin's code would stay publicly fetchable. Bundles are therefore served only through
`/gdaps/frontend/bundle/<plugin>/…`, which applies the same gate as the plugin's own URLs.

#### Preloading the shared runtime

`{% frontend_head %}` emits a `<link rel="modulepreload">` for the engine's runtime and for each shared library's entry
point, right after the import map — with `integrity="…"` where the library's manifest records a hash. Without them the browser walks the graph a level at a time — it learns of the runtime
only after parsing the shell, and of a library only after parsing the bundle that imports it. On a 28-bundle host that
is worth ~40 ms to the registry request and ~50 ms to the core bundle.

Only **package entry points** are named (`svelte`, `@acme/ui`), never a subpath (`svelte/transition`) and never the
prefix mapping (`@acme/ui/`): one page needs a given subpath and the rest would pay for it, and preloading a whole
import map is how a preload becomes a regression.

**Plugin bundles are never preloaded.** Which of them a document needs follows from the slots it renders, and the head
does not know them; the shell fetches them once the registry says which. Preloading all of them measurably *hurts* —
two dozen equal-priority fetches put the one needed first at the back of the connection pool.

What is *not* covered: the chunks a build splits its entry point into. The browser fetches the module named in the link,
not its descendants, so those still arrive one level later. Naming them would mean the engine's build recording its
chunk list in the manifest — not done today.

#### Caching a bundle

Being served by a view instead of the static pipeline, a bundle gets no hashed filename — so the registry stamps the
URL itself: `/gdaps/frontend/bundle/fooplugin/index.js?v=<digest>`. The stamp is a digest of the file's content, so it
names one build and is the same on every replica. That is what lets
the view answer a stamped URL with `Cache-Control: private, max-age=31536000, immutable`: that answer can never become
the wrong one, because the next build is reachable under a different URL. A reload then fetches no bundle at all.

The shell imports whatever URL the registry hands it, so this needs nothing on the client. Two consequences worth
knowing:

- A URL **without** a matching `v` — hand-written, or from a registry document a tab has been holding since before a
  rebuild — keeps `max-age=0, must-revalidate`. An unstamped URL says nothing about which build it means, so it gets no
  such promise.
- `private` always, stamped or not. The gate decides who may fetch a bundle at all, and that answer belongs to one
  user's browser rather than to a shared cache. Switching a plugin off still stops the next fetch; it does not reach
  into the copy a user already has — and the plugin leaves the registry at once, so the shell stops importing it.

#### Caching the shared runtime and libraries

The runtime, the shell and the shared libraries (scripts and stylesheets) do go through the static pipeline. With a
hashing static files storage their filename names the build. With any other storage GDAPS appends the same
`?v=<digest>` stamp a bundle gets (`gdaps.frontend.asset_url()`), taken from the file being served: the collected one,
or with `DEBUG` the one the finders find. Without it, an update would change the bundles' URLs but not the library's,
and a browser could pair a new bundle with a cached old library: a missing export then leaves the slot blank.

The import map, the preloads and their `integrity` hashes are computed once per page, so they always name the same
stamped URL. A runtime entry that uses another one (`svelte/internal/client` uses `svelte/attachments`) imports it by
its specifier, not by a relative path: under two URLs, the browser would run the same module twice.

Not stamped: prefix mappings (`@acme/ui/`), so a module reached through one and also through its own specifier runs
twice — import a library by one name; the chunks a module imports by relative path; and files on a remote storage,
which GDAPS cannot stat. A stamp only helps if the static server does not answer a new URL with old content: during a
rolling deploy, collect the new files on every node before it renders pages that name them. Stamped URLs may be given a
long `Cache-Control`; GDAPS leaves that to the web server.

#### A tab open during an update

A browser cannot swap the import map, the library stylesheets or the shell of a running page. A tab that stayed open
across a deploy keeps importing new bundles against the old map — the same blank slot. The page therefore carries an
`assets` hash of those URLs in the shell config, and the registry document carries the current one. When they differ,
the shell fires `gdaps:update-available` once, before mounting from the new document. Reloading is the host's call:

```javascript
window.gdaps.events.addEventListener("gdaps:update-available", () => {
  // At once, on the next navigation, or after asking the user.
  needsReload = true;
});
```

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

and `manage.py buildfrontend` (or, without a host, `python -m gdaps.frontend.svelte frontend` and then
`npm run build` in `frontend/`) has to run **before** the wheel is built — in CI, that is one step in front of
`python -m build`.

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

### The single instance rule

Shell and every plugin bundle must share **one** instance of everything they have in common — starting with the
framework runtime. Two copies of Svelte break context, stores and cross-plugin reactivity; two copies of a shared
library mean two sets of stores and two stylesheets. Both fail silently, and both are painful to debug.

That is what the import map is for. Each plugin builds in library mode with the framework marked external:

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
`svelte/internal/client`, so the pattern has to cover the subpaths too. Once the host shares libraries as well, do not
maintain that list by hand — take it from the [generated externals file](#the-generated-externals-file).

`buildfrontend` verifies this and **fails the build** if a bundle carries its own copy of the runtime or of a library,
detected by a marker string that only the shared build contains and by a size threshold
(`GDAPS["FRONTEND_MAX_BUNDLE_SIZE"]`, 300 KiB). A correctly externalised Svelte card bundle is a couple of kilobytes.

**One Svelte version, too — and it comes from GDAPS.** A bundle compiled by one Svelte imports internals of exactly
that version; a newer compiler may ask for a `svelte/internal/…` module the runtime does not have, which fails only when
the screen is opened. So compiler and runtime are one installation: `gdaps/frontend/svelte/runtime/package.json` pins
`svelte` and `@sveltejs/vite-plugin-svelte` exactly, `buildfrontend` installs them next to the runtime
(`.gdaps-frontend/svelte/`) and, after every install, links both into each plugin's and library's `node_modules`.
`vite.config.js` keeps `import { svelte } from "@sveltejs/vite-plugin-svelte"` — it now resolves to GDAPS' copy, and so
does the `svelte/compiler` that plugin loads.

A plugin or library therefore **does not declare `svelte` or `@sveltejs/vite-plugin-svelte`** in its `package.json` —
not in `dependencies`, `devDependencies`, `peerDependencies` or `optionalDependencies`. `buildfrontend` fails the build
if it does, naming the file: a second version number is exactly what this removes, and the package manager would keep
reinstalling the copy the link has to replace. A `svelte` installed only transitively (e.g. as an auto-installed peer of
`svelte-check`) is replaced by the link silently. The plugin keeps its own `vite` (6.3 or later, or 7).

Raising Svelte means raising the pin in GDAPS and releasing it — nothing in a plugin changes.

#### Without a host project, type checking and editors

Nothing installs a Node package unless a frontend is built or linked — a backend-only project never needs Node.

A plugin repository on its own (CI before `uv build`, a fresh clone) has no host to run `buildfrontend` in. Link the
toolchain directly, after the frontend's own install:

```
cd frontend && npm install
python -m gdaps.frontend.svelte .
npm run build
```

It installs the pinned packages once into the user cache (`$XDG_CACHE_HOME/gdaps/svelte-<hash>/`, keyed by the
runtime's `package.json`) and links them like `buildfrontend` does — with the same refusal of a declared `svelte`. It
needs neither Django settings nor a host.

`svelte-check` and the Svelte language server resolve `svelte` from the frontend's `node_modules`, i.e. from that link —
no `tsconfig` paths, no second version. pnpm, yarn and bun leave the link alone on later installs; **npm prunes it** on
every `npm install`, so link again afterwards.

`emitCss: false` keeps component styles inside the bundle. The shell loads a bundle by importing one module URL; a
separately emitted `.css` file would never be applied. A shared *library* is the exception — see below.

## Sharing a library between plugins

The rule above applies one level up too. A host that hands its plugins a design system, a set of reactive stores, an API
client or an i18n runtime does not want every plugin bundle to inline its own copy: two copies of a store means two
plugins no longer see the same state, stylesheets are duplicated, and every bundle grows by the size of the library.

An `IFrontendLibrary` puts those specifiers into the import map, exactly as the engine does for the framework:

```python
# myproject/core/frontend/__init__.py
from pathlib import Path

from gdaps.frontend.libraries import IFrontendLibrary


class AcmeUI(IFrontendLibrary):
    name = "acme-ui"                        # build output directory and error-message name
    specifiers = ["@acme/ui", "@acme/ui/"]  # what it claims in the import map
    version = "1.2.0"                       # what plugins declare they built against
    marker = "__ACME_UI_BUILD__"            # a string only this library's own build contains

    @classmethod
    def source_dir(cls) -> Path:
        return Path(__file__).parent / "library"
```

!!! warning "Only a non-disableable app may provide a library"

    An `IFrontendLibrary` must be declared by an app without a `PluginMeta`, or by one whose
    `PluginMeta.obligatory` is True. A provider that is an ordinary plugin is reported as `gdaps.E101` and contributes
    nothing.

    Gating is a per-plugin promise ("*this* plugin's code stops being fetchable"), while a library is a cross-plugin
    contract. If a library entry disappeared, every bundle built against it would die at module-resolution time — the
    shell could not even mount it, and the blast radius would be *other* plugins. Library discovery therefore
    deliberately ignores the enabled state: the merged import map is byte-identical whatever you toggle.

### The build contract

`source_dir()` points at an npm project whose `build` script writes into `$GDAPS_OUT_DIR` — the same contract the
engine's runtime build follows. `buildfrontend` copies that directory (without `node_modules/` and `dist/`) into
`BASE_DIR/.gdaps-frontend/lib/<name>/`, installs there and runs the build, so a library shipped inside an installed
package never grows a `node_modules` in site-packages.

A build that depends on what the host installed — a list every app contributes to — cannot read it from the copied
sources, which are the same in every host. The library writes it into the working directory in `prepare(work_dir)`,
which `buildfrontend` calls after the copy and before the build:

```python
    @classmethod
    def prepare(cls, work_dir: Path) -> None:
        (work_dir / "icons.generated.json").write_text(json.dumps(collect_icon_names()))
```

The build emits a manifest next to what it built:

```json
{
  "imports": { "@acme/ui": "index.js", "@acme/ui/": "./" },
  "styles": ["index.css"],
  "version": "1.2.0"
}
```

Paths are **relative**. GDAPS prefixes them with `gdaps/frontend/lib/<name>/` and runs them through `static()` at
request time, so a hashing static files storage rewrites them. Prefixing is central, so a provider that overrides
`manifest()` cannot get it wrong. A trailing-slash entry is a prefix mapping and resolves to a directory URL, which no
hashing storage can rename — declare explicit file specifiers for anything that needs cache busting.

A manifest may also record **Subresource Integrity** hashes, keyed by the same relative paths:

```json
{
  "imports": { "@acme/crypto": "index.js" },
  "integrity": { "index.js": "sha384-…" },
  "version": "1.0.0"
}
```

GDAPS then puts each hash into the import map's `integrity` section (keyed by the entry's URL) and onto its
`<link rel="modulepreload" integrity="…">`, so the browser refuses the module if its bytes differ from what was built —
however it is reached. Worth it for code a deployment wants auditable, such as a library that decrypts data. A build in
watch mode must leave the hashes out: it rewrites the file without rewriting the manifest. A hashing static files
storage keeps the hash valid as long as it leaves the file's content alone (Django's `ManifestStaticFilesStorage` only
rewrites JS imports when `support_js_module_import_aggregation` is on).

The `version` appears both in the class and in the manifest on purpose: the class is the single source for the runtime
gate, and `buildfrontend` fails if the built `package.json` disagrees with it, so the two cannot drift.

**A library must externalise the framework itself.** It sits one level above Svelte, not next to it — inlining the
runtime there breaks the single instance rule just as badly as inlining it in a plugin bundle.

The merged map as delivered:

```json
{
  "imports": {
    "svelte": "/static/gdaps/frontend/svelte/svelte.abc123.js",
    "svelte/store": "/static/gdaps/frontend/svelte/store.def456.js",
    "@acme/ui": "/static/gdaps/frontend/lib/acme-ui/index.789abc.js",
    "@acme/ui/": "/static/gdaps/frontend/lib/acme-ui/"
  }
}
```

A specifier claimed twice — by two libraries, or by a library shadowing one of the engine's — is a hard
`ImproperlyConfigured` from `gdaps.frontend.importmap()`, and `gdaps.E100` from `manage.py check`. Picking a winner
would let some consumer silently resolve to foreign code, which is worse than not booting; dropping both would break
every dependent bundle with an unresolvable bare specifier and no hint why.

### The generated externals file

Before each plugin's build, `buildfrontend` writes `<plugin>/frontend/.gdaps/externals.js`:

```js
// Generated by `manage.py buildfrontend`. Do not edit, do not commit.
export const external = [/^svelte($|\/)/, /^@acme\/ui($|\/)/];

// What the host currently ships. Compared against PluginMeta.frontend_libraries.
export const libraries = { "@acme/ui": "1.2.0" };
```

and the plugin's `vite.config.js` consumes it:

```js
// Written by `manage.py buildfrontend` right before this build runs. The
// fallback keeps a plain `npm run build` outside Django working.
let external = [/^svelte($|\/)/];
try {
  ({ external } = await import("./.gdaps/externals.js"));
} catch {}

export default defineConfig({
  plugins: [svelte({ emitCss: false })],
  build: {
    outDir: "dist",
    emptyOutDir: true,
    lib: { entry: "src/index.js", formats: ["es"], fileName: () => "index.js" },
    rollupOptions: { external },
  },
});
```

A per-plugin file, not a central one: each plugin is its own npm project in its own repository, possibly installed into
site-packages, so only a path relative to its own `vite.config.js` is stable. It is regenerated on every build and
belongs in `.gitignore` — a file written by the build that is about to consume it cannot go stale.

The plugin also needs the library as an ordinary npm dependency of its own, so its bundler can *resolve* the import in
the first place:

```json
"devDependencies": { "@acme/ui": "^1.2.0" }
```

Resolvable and external are not the same thing: without the dependency the build fails to resolve `@acme/ui` at all;
without `external` it resolves it and inlines it. Both are errors, and `buildfrontend` names which one you hit.

### What `buildfrontend` rejects

For every library, on every built bundle:

1. **Marker match** — the library's `marker` inside a plugin bundle is a hard error. This is the load-bearing check;
   leave `marker` empty only if the library genuinely has no such string.
2. **Undeclared use** — a bundle importing a library specifier the plugin does not name in
   `PluginMeta.frontend_libraries`. The declaration is what the registry gate relies on at runtime, so it is enforced at
   the only moment the author is present.
3. **Declared but absent** — a plugin naming a library that no bundle imports. The universal fallback for libraries
   without a marker, and an error rather than a warning because the plugin explicitly declared the dependency.

For every library, on its own build, the same contract one level up — see below.

### A library built on another library

A host library often builds on one a framework provides: `@acme/ui` re-exports and extends `@base/ui`, and the host's
plugins import only `@acme/ui`. The floor on `@base/ui` belongs to `@acme/ui`, not to every plugin — a plugin naming
`@base/ui` without importing it fails the build as *declared but absent*. The library declares it, in the same format
and with the same caret semantics as `PluginMeta.frontend_libraries`:

```python
class AcmeUI(IFrontendLibrary):
    name = "acme-ui"
    specifiers = ["@acme/ui", "@acme/ui/"]
    version = "1.2.0"
    frontend_libraries = {"@base/ui": "1.43"}
```

Its own build must list `@base/ui` as external — `buildfrontend` writes no `externals.js` for a library. After building
it, `buildfrontend` checks the output like a plugin bundle: another library's `marker` in it is an error, and so is a
declared library that is not provided, not new enough, or not imported. Importing another library *without* declaring
it is only a warning, so libraries written before the declaration existed keep building.

On the host, an unmet floor — the provider of `@base/ui` is too old, or missing — is `gdaps.E105` from
`manage.py check`, because the import map is one per document and no request can work around it. A production server
does not run the system checks, so the registry gate follows the declarations transitively as well: a plugin declaring
`@acme/ui` is not mounted, with one WARNING, while `@acme/ui`'s own floor is unmet — exactly as if its own declaration
were.

### Stylesheets

`{% frontend_head %}` renders one `<link rel="stylesheet">` per entry of every library's `styles`, libraries ordered by
`name`. GDAPS emits the links; it does not bundle, order or scope CSS. A library that must win the cascade over another
is your stylesheet architecture's problem, not the plugin framework's.

The host cannot hand-write those `<link>` elements: the moment a hashing static files storage renames the file, the host
would have to hardcode a path GDAPS generated. The library build already knows what it emitted.

### No new settings

This feature deliberately introduces **none**. `GDAPS["FRONTEND_BUILD_DIR"]` decides where libraries are built, and
`GDAPS["FRONTEND_MAX_BUNDLE_SIZE"]` catches the bundle that inlined one.

## How the shell reacts to changes

The shell re-reads `registry.json` and compares the `version` hash. On a change it unmounts the components that
vanished and mounts the ones that appeared, using Svelte 5's `mount()` and `unmount()`. Everything else stays as it is.

The mounts of one pass run **in parallel**: each component waits only for its own bundle, never for the one in front
of it. `weight` decides where a component *stands* in its slot, not when it mounts — a host is inserted at its
weight-ranked position among the hosts already there, so a slot with components from four plugins reads in registry
order whichever bundle arrived first. A component must not assume the one above it is mounted yet.

It re-reads on three occasions: when the host calls `window.gdaps.refresh()`, when the tab becomes visible again, and
on a fallback interval of `GDAPS["FRONTEND_POLL_INTERVAL"]` seconds (120 by default; `0` turns it off). The interval is
a safety net, not the mechanism: a registry build runs every `is_available()` there is, and a practice with ten open
tabs polling every few seconds spends a measurable share of a worker on nothing. A host that can push to its tabs
should tell them instead — see below — and leave the interval long.

### The first read, without the round trip

The shell's very first read is a round trip nothing else fills: no slot can be mounted until the answer is in. A host
that resolved the registry while rendering the page can hand it over instead:

```django
{% frontend_head embed_registry=True %}
```

The resolved document then travels in the shell config as `initialRegistry`, the shell adopts it and starts mounting at
once. Everything after that is unchanged — the push, the interval and `refresh()` all still read `registry.json`, and
the first of those finds the same `version` and does nothing.

**Off by default, and deliberately per template.** The registry of a host with two dozen plugins is tens of kilobytes,
and embedding puts them in *every* page carrying the tag, along with the resolution cost (every `is_available()` there
is) in the document's own render. That pays for itself in a single-document app, whose one page is the whole
application. It does not pay on a server-rendered site whose pages mostly show no components at all — there the shell's
own read, cheap and revalidated, is the better trade.

Two things to know before switching it on:

- It needs `request` in the template context: the registry resolves per user. Without one the tag logs a warning and
  the shell falls back to fetching, rather than silently embedding somebody else's registry.
- The embedded document is as old as the page. A document served from the browser's back/forward cache carries the
  registry of whenever it was rendered; the shell corrects itself on the next push, visibility change or interval, so
  this heals on its own — but do not put a long `max-age` on a page that embeds it.

`window.gdaps` exposes:

| | |
| --- | --- |
| `events` | an `EventTarget` emitting `gdaps:registry-changed` (a new document arrived; `detail.registry`), `gdaps:mounted`, `gdaps:unmounted`, `gdaps:slot-stale`, `gdaps:routes-changed` and `gdaps:update-available` (the server ships a newer import map, library stylesheet or shell than this page loaded; `detail.assets`) |
| `registry` | the registry document the mounted set was built from |
| `routes` | the client routes of that document, in precedence order |
| `refresh()` | re-read the registry now — call this when the server pushed `registry_changed`, or after an htmx swap |
| `sync()` | re-fill the slots from the registry already in hand, without a network request — call this after a client-side route change inserted new slot elements |
| `release(slot, plugin, component)` | withdraw an unmount veto, see below |
| `stop()` | stop the fallback interval |

### Pushing changes to the shell

GDAPS sends `gdaps.frontend.signals.registry_changed` whenever a registry may have changed: a plugin was enabled,
disabled, hidden or shown (a `GdapsPlugin` save or delete, or `set_plugin_enabled()`), or a user's permissions changed
(their groups, their own permissions, or the permissions of a group). The keyword argument `user` names whose registry
is affected; `None` means everyone's. The signal is sent once the change is committed, so a receiver may push at once.

A host with a Server-Sent Events or WebSocket channel forwards it, and the tab calls `refresh()`:

```python
from django.dispatch import receiver
from gdaps.frontend.signals import registry_changed

@receiver(registry_changed)
def push_to_tabs(sender, user, **kwargs):
    channel = "everyone" if user is None else f"user-{user.pk}"
    bus.publish(channel, {"topic": "registry"})
```

```js
stream.on("registry", () => window.gdaps.refresh());
```

`refresh()` coalesces: calls that arrive while a request is in flight wait for it and share one more, so a burst —
every plugin re-synced on a deploy — costs two reads per tab, not one per push. GDAPS does not know what changes an
`is_available()` beyond permissions; a host whose checks depend on something else (a tenant setting, a feature flag)
sends the signal itself: `gdaps.frontend.signals.send_registry_changed(sender, user=None)`.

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
mechanism is needed: the screen's components vanish from `slots` in the same read, so the normal sync tears them down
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
  "assets": "681c483c951d4708",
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
      "plugin": "patients", "label": "Patients", "icon": "users", "weight": 10, "nav": true,
      "area": "records" },
    { "name": "patients.detail", "path": "/patients/:patientId", "slot": "patients.detail.screen",
      "plugin": "patients", "label": "Patient", "icon": null, "weight": 20, "nav": false,
      "area": "records" }
  ],
  "families": {
    "patients.file.tab": [
      { "slot": "patients.file.tab.history", "slug": "history", "label": "History", "weight": 10 }
    ]
  }
}
```

Components are dropped when their plugin is not installed, is disabled, is marked hidden, declares an unsupported
frontend API version, or when `is_available(request)` returns False. What remains is sorted by `weight`, then by plugin
name, so the order is stable across requests and workers. Routes go through exactly the same chain, plus the route-only
checks above, and arrive in precedence order. A route entry carries no bundle URL and no component name — it names a
slot, and that slot's entries say what to mount.

`version` is a hash of the resolved slots, routes **and** families *for that request*, plus `assets`. Two users with different permissions see
different registries and different hashes, which is what the shell's change detection needs — and a route appearing or
disappearing on its own is a change the shell notices too, as is a shared library rebuilt on its own. `assets` hashes
the import map, the library stylesheets and the shell URL, see [A tab open during an update](#a-tab-open-during-an-update).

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

### `PluginMeta.frontend_libraries`

Shared libraries have their own, independent contract. A plugin declares what it built against:

```python
class PluginMeta:
    frontend_api_version = "1.1"
    frontend_libraries = {"@acme/ui": "1.2"}
```

Compatibility is caret semantics: `"1.2"` is satisfied by `X.Y.Z` iff `X == 1` and `(Y, Z) >= (2, 0)`. There is no
second range field on the library — one version per document is the rule, so the only question is whether *this* build
is new enough.

Checked in both places: `buildfrontend` fails the plugin's build on a mismatch, so the author fixes it while looking at
it; and `resolve()` drops that plugin's components with one WARNING, because a plugin shipped as a prebuilt wheel is
never rebuilt on the host and mounting it against an incompatible library produces a broken UI rather than a missing
card.

A plugin declares only the libraries it imports. Floors of the libraries *those* build on are declared by the
libraries themselves, in `IFrontendLibrary.frontend_libraries`, and gate the plugin all the same — see
[A library built on another library](#a-library-built-on-another-library).

Import map `scopes` — letting two plugins each get their own version of a library — are deliberately not supported.
That reintroduces exactly the duplicate-store problem shared libraries exist to remove.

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

Shared libraries are **never** served from a dev server — `--dev` builds them as ordinary static files first. The import
map points at those static URLs, and a dev server would apply its own resolution to the same specifier; two competing
mechanisms is precisely the fiddly part above. Use `--watch` to work on a library and a plugin in one session: libraries
whose `package.json` defines a `watch` script are watched alongside the plugin watchers.

## Content Security Policy

Import maps must be inline — browsers do not support external ones — and there may be only one per document, which is
why GDAPS owns it. Under a CSP your `script-src` therefore has to allow that inline `<script type="importmap">`, either
by nonce or by hash.

`{% frontend_head %}` finds the nonce under either convention — django-csp's `request.csp_nonce`, or Django 6's own CSP
middleware, which keeps it private and publishes `django.middleware.csp.get_nonce()` — and puts it on both the import
map and the shell script. With either in place, nothing further is needed. Without one, add the map's hash to your
policy.

The tag resolves the nonce to a string itself rather than leaving that to the template. Both implementations generate it
*lazily*, and an ungenerated nonce is falsy: a template-side `{% if nonce %}` would skip the attribute and, by never
asking for the value, also keep `'nonce-…'` out of the response header — losing both halves of the protection and
emitting a bare map. Under an enforcing `script-src` the browser then drops the map, and the frontend fails to boot with
nothing to go on but *"… was a bare specifier, but was not remapped to anything"*.

!!! warning "Whitelisting the map by hash"

    If you whitelist the import map by **hash** instead of by nonce, recompute that hash whenever a shared library is
    added, removed or rebuilt: with a hashing static files storage the URLs *inside* the map change on every content
    change. A nonce does not care how large the map is or how many sources contributed to it.

!!! warning "The same symptom without any CSP: browser extensions"

    *"… was a bare specifier …"* on a page whose headers and map are provably correct is usually not CSP at all, but
    a browser extension. Firefox rejects an import map once **any** module load has started, and an extension content
    script running at `document_start` that injects a `<script type="module">` (Alpine.js devtools does, on every
    page) always wins that race — no server-side ordering can beat it. Chromium is unaffected: it implements the
    updated spec that accepts import maps after module loads. Diagnose by loading the page in a private window with
    extensions disabled; the fix is revoking the extension's site access or disabling it. GDAPS cannot defend
    against this.

The stylesheet links a library contributes are ordinary external resources: they are not covered by the script nonce,
and `style-src` has to allow the static origin — normally `'self'`.

If your project already emits its own import map, the two will conflict — merge yours into the engine's or drop it.

## Settings

| Setting | Default | |
| --- | --- | --- |
| `PLUGIN_STATE_TTL` | `5` | Seconds before a worker re-reads the plugin state. Also the cross-worker convergence window. |
| `FRONTEND_POLL_INTERVAL` | `120` | Seconds between the shell's fallback registry reads; `0` turns them off. |
| `FRONTEND_PKG_MANAGER` | `None` | Force a package manager instead of detecting one. |
| `FRONTEND_BUILD_DIR` | `None` | Where the shared runtime is built. Defaults to `STATICFILES_DIRS[0]/gdaps/frontend`. |
| `FRONTEND_MAX_BUNDLE_SIZE` | `307200` | Bundle size above which `buildfrontend` assumes the runtime was inlined. |
| `FRONTEND_SENDFILE` | `None` | `"nginx"` or `"apache"` to offload bundle delivery. |
| `FRONTEND_SENDFILE_ROOT` | `""` | Internal location prefix nginx maps to the bundle root. |
| `FRONTEND_DEV` | `False` | Serve from Vite dev servers. Requires `DEBUG`. |
| `FRONTEND_DEV_SERVERS` | `{}` | Dev server base URL per plugin app label. |

Shared libraries add **no** setting: `FRONTEND_BUILD_DIR` decides where they are built and `FRONTEND_MAX_BUNDLE_SIZE`
catches a bundle that inlined one.

## A working example

`demo/` in the GDAPS repository is a runnable project with two plugins contributing to one slot. Its README walks
through the things worth seeing: the shared runtime, one store shared across two independently built bundles, weight
ordering, disabling one plugin while the other keeps running with its state intact — and a *break it on purpose* step
that produces the library-inlining error.
