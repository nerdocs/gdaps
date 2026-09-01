// The public surface of @demo/ui. Every plugin bundle resolves these through
// the import map, so there is exactly one `count` in the document — which is
// the whole point.
export { count } from "./count.js";
export { default as Badge } from "./Badge.svelte";
