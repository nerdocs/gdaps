import { defineConfig } from "vite";
import { svelte } from "@sveltejs/vite-plugin-svelte";

// Written by `manage.py buildfrontend` right before this build runs: the
// framework plus every library the host shares. The fallback keeps a plain
// `npm run build` outside Django working — the marker check in buildfrontend is
// what catches a library that got inlined that way.
let external = [/^svelte($|\/)/];
try {
  ({ external } = await import("./.gdaps/externals.js"));
} catch {}

export default defineConfig({
  // emitCss: false keeps component styles inside the bundle instead of in a
  // separate .css file. A plugin bundle is loaded dynamically by the shell,
  // which imports one module URL — there is nothing that would also pull in a
  // stylesheet, so an emitted .css file would simply never be applied.
  plugins: [svelte({ emitCss: false })],
  build: {
    // NOT under static/ — bundles are served through the gated bundle view, so
    // that a disabled plugin's code stops being fetchable. Anything below
    // static/ would be copied out by collectstatic and served directly.
    outDir: "dist",
    emptyOutDir: true,
    lib: {
      entry: "src/index.js",
      formats: ["es"],
      fileName: () => "index.js",
    },
    rollupOptions: {
      // The single most important line in this file: without it Vite inlines
      // its own copy of the Svelte runtime — and of @demo/ui — and two
      // instances break context, stores and cross-plugin reactivity, silently.
      // `buildfrontend` fails the build if this is missing.
      external,
    },
  },
});
