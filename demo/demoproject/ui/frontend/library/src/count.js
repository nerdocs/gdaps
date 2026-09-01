import { writable } from "svelte/store";

/**
 * One counter, shared by every plugin. The weather card writes to it, the notes
 * card reads it — two independently built bundles moving one number.
 */
export const count = writable(0);

// IFrontendLibrary.marker. It rides along with `count`, so it survives into any
// bundle that inlined the store instead of importing it — which is exactly the
// case `buildfrontend` has to catch. It is never present in a correctly
// externalised bundle.
count.__DEMO_UI_BUILD__ = "1.0.0";
