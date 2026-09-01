# GDAPS frontend demo

A minimal project that proves the three things the frontend layer promises:

- **one shared Svelte runtime** across the shell and every plugin bundle,
- **weight ordering** of components within a slot,
- **live enable/disable** of one plugin while the other keeps running, with its
  state intact.

Two plugins — `weather` and `notes` — contribute a component each to the single
slot `demo.dashboard`, declared by `demoproject.core`.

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

`buildfrontend` does two things: it builds the shared Svelte runtime into
`static/gdaps/frontend/svelte/` together with the import map that points every
bare `svelte` import at it, and it builds each plugin's bundle into
`<plugin>/frontend/dist/`.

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

**One runtime.** In the browser console:

```js
performance.getEntriesByType("resource")
  .filter(e => e.name.includes("svelte/internal/client")).length   // 1
```

Both plugin bundles import `svelte/internal/client`, and it is fetched once.
That is the import map doing its job; without it each bundle would carry its own
runtime and Svelte context would silently stop working across plugins.

## What this demo is not

The plugins are *static* plugins, listed directly in `INSTALLED_APPS`. Real
plugins are usually separate pip packages found through entry points. Nothing in
the frontend layer depends on which of the two they are.
