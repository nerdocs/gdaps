/**
 * The demo's own hash router — about sixty lines, and that is the point.
 *
 * GDAPS publishes which client routes exist for this request; matching, history
 * and the 404 screen belong to the host. This file is the host part.
 */

const nav = document.getElementById("nav");
const screen = document.getElementById("screen");
const notice = document.getElementById("notice");

let routes = window.gdaps.routes;
let rendered;

/** Match one pattern against a path, returning its params or null. */
function matchPattern(pattern, path) {
  const expected = pattern.split("/").slice(1);
  const actual = path.split("/").slice(1);
  const params = {};

  for (let i = 0; i < expected.length; i++) {
    const segment = expected[i];
    if (segment.startsWith("*")) {
      params[segment.slice(1)] = actual.slice(i).join("/");
      return params;
    }
    if (actual[i] === undefined) return null;
    if (segment.startsWith(":")) params[segment.slice(1)] = actual[i];
    else if (segment !== actual[i]) return null;
  }
  return actual.length === expected.length ? params : null;
}

function currentPath() {
  return location.hash.slice(1) || "/weather";
}

function match(path) {
  // The registry hands the routes over in precedence order, so first match wins.
  for (const route of routes) {
    const params = matchPattern(route.path, path);
    if (params) return { route, params };
  }
  return null;
}

function renderNav() {
  nav.replaceChildren(
    ...routes
      .filter((route) => route.nav)
      .map((route) => {
        const link = document.createElement("a");
        link.href = `#${route.path}`;
        link.textContent = route.label ?? route.name;
        return link;
      }),
  );
}

async function render() {
  notice.hidden = true;
  const path = currentPath();
  const current = match(path);
  const key = current ? JSON.stringify(current) : null;
  if (key === rendered) return;
  rendered = key;

  if (!current) {
    const message = document.createElement("p");
    message.textContent = `Nothing is routed to ${path}.`;
    screen.replaceChildren(message);
    return;
  }

  const slot = document.createElement("div");
  slot.dataset.gdapsSlot = current.route.slot;
  slot.dataset.gdapsProps = JSON.stringify(current.params);
  screen.replaceChildren(slot);
  // The shell only fills slots it can find, so sync *after* the element is in
  // the DOM. sync() reuses the registry it already has — no round trip.
  await window.gdaps.sync();
}

window.gdaps.events.addEventListener("gdaps:routes-changed", (event) => {
  routes = event.detail.routes;
  renderNav();

  if (rendered && !match(currentPath())) {
    // The route we are on just disappeared, because its plugin was disabled.
    // Do not yank the user off the screen — the shell tears the components down
    // through the unmount veto, so a card holding unsaved input stays put and
    // says so. Offering to leave is the host's job, and this is the offer.
    notice.hidden = false;
    return;
  }
  render();
});

window.addEventListener("hashchange", render);
renderNav();
render();
