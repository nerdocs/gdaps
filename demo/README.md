# GDAPS frontend demo

A minimal project that proves the three things the frontend layer promises:

- **one shared Svelte runtime** across the shell and every plugin bundle,
- **one shared library** — `@demo/ui` — likewise shared instead of copied,
- **weight ordering** of components within a slot,
- **live enable/disable** of one plugin while the other keeps running, with its
  state intact,
- **plugin-declared client routes** driving a host-owned router.

Two plugins — `weather` and `notes` — contribute a component each to the single
slot `demo.dashboard`, declared by `demoproject.core`. Each also declares a
screen slot of its own and the client route that renders it. Both build against
`@demo/ui`, the library `demoproject.ui` ships.

## Running it

Node and one package manager (pnpm, bun, yarn or npm) are required; GDAPS picks
whichever it finds.

```bash
cd demo
python manage.py migrate
python manage.py syncplugins
python manage.py buildfrontend
python manage.py runserver
```

Then open <http://localhost:8000/>.

`buildfrontend` runs three steps in this order: the shared Svelte runtime into
`static/gdaps/frontend/svelte/` together with the import map that points every
bare `svelte` import at it; then the shared library into
`static/gdaps/frontend/lib/demo-ui/`; then each plugin's bundle into
`<plugin>/frontend/dist/`. Libraries come before the plugins because each plugin
build reads `<plugin>/frontend/.gdaps/externals.js`, which is written from what
the libraries declared.

## What to try

**Weight ordering.** The weather card (`weight = 10`) is above the notes card
(`weight = 20`). Swap the weights in the plugins' `frontend/__init__.py`,
restart, and they trade places.

**Live disable.** Create a superuser, open
<http://localhost:8000/admin/gdaps/gdapsplugin/> and untick *enabled* on
*Weather*. Within a few seconds the weather card disappears from the still-open
page — no reload — while the notes card keeps running untouched. Tick it again
and the card comes back.

You can do the same from a *different process*, which is the more interesting
case, because that is what a second web worker looks like:

```bash
python manage.py shell -c "from gdaps.tools import set_plugin_enabled; set_plugin_enabled('plugins.weather', False)"
```

The running server picks this up within `GDAPS["PLUGIN_STATE_TTL"]` seconds —
set to 1 here, 5 by default. See `gdaps.state` for what that window means.

**Gating.** While the plugin is off, `/gdaps/frontend/bundle/weather/index.js`
answers 404, exactly like a plugin that was never installed. The bundles live
outside `static/` for that reason: anything below `static/` would be copied out
by `collectstatic` and served by the web server, past the gate.

**The unmount veto.** Type something into the notes card without saving, then
disable the *Notes* plugin. The card does not vanish — it vetoes its own removal
because it holds unsaved input, marks itself stale and says so. Save or discard,
and it closes itself. See `NotesCard.svelte` for the eight lines that do it.

**Client routes.** Open <http://localhost:8000/routes/>. That page has no
server-rendered slots: the navigation is built from `window.gdaps.routes`, the
client paths both plugins declare with `IFrontendRoute`. Clicking an entry swaps
the screen without a reload — GDAPS publishes the list, the ~60 lines in
`static/demo/router.js` do the matching, the history and the 404.

Try `#/notes/42`. It matches the notes plugin's `/notes/:noteId` route, which is
deliberately *not* in the navigation (`nav = False`), and the matched parameter
is handed into the slot as a prop.

Now disable *Weather* in the admin while that page is open: its entry drops out
of the navigation within `PLUGIN_STATE_TTL` + one poll, live. And if you are
standing on the weather screen when it goes, GDAPS does not navigate you away —
the router shows its own notice instead, because yanking a user off a screen is
the host's decision, not the framework's.

**One runtime.** In the browser console:

```js
performance.getEntriesByType("resource")
  .filter(e => e.name.includes("svelte/internal/client")).length   // 1
```

Both plugin bundles import `svelte/internal/client`, and it is fetched once.
That is the import map doing its job; without it each bundle would carry its own
runtime and Svelte context would silently stop working across plugins.

**One store, two plugins.** Click *Report it* on the weather card and watch the
`reports` badge on the notes card count up. Those are two bundles that were
built separately, in separate npm projects, and know nothing about each other —
they simply both import `{ count }` from `@demo/ui`, and the import map resolves
both to the same module. The badge itself is `Badge.svelte` from that same
library, styled by the single `<link rel="stylesheet">` that `{% frontend_head %}`
emits from the library's manifest.

Both plugins list `@demo/ui` in their own `package.json` — as a `file:` path
here, because the library lives in this repository; a real project would use a
published version. That dependency is what lets Vite *resolve* the import;
`external` is what keeps it from *inlining* it. Two different things, and you
need both.

If each bundle carried its own copy, the number would just never move in the
other card, with nothing in the console to say why. Which is the next step:

**Break it on purpose.** Open `plugins/weather/frontend/vite.config.js` and
replace `external,` with `external: [/^svelte($|\/)/]` — dropping the library
from the externals while keeping the framework. Then:

```bash
python manage.py buildfrontend --plugin weather
```

The build exits non-zero and names the cause, not the symptom: the bundle
contains the `@demo/ui` marker `__DEMO_UI_BUILD__`, so it carries a second copy
of the store. Put `external,` back and it builds again. That is the check that
stands between you and an afternoon of wondering why one card's number is stuck
at zero.

## What this demo is not

The plugins are *static* plugins, listed directly in `INSTALLED_APPS`. Real
plugins are usually separate pip packages found through entry points. Nothing in
the frontend layer depends on which of the two they are.
