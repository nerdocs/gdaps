/**
 * Builds the shared @demo/ui library.
 *
 * The contract `manage.py buildfrontend` expects of any IFrontendLibrary:
 *
 *   in   GDAPS_OUT_DIR   absolute directory to write into
 *   out  index.js        the built library, one ES module
 *   out  index.css       the stylesheet {% frontend_head %} links
 *   out  gdaps-library.json   what was emitted, with *relative* paths
 *
 * Paths in the manifest stay relative: Django turns them into URLs at request
 * time via static(), which is what makes a hashing static files storage work.
 *
 * Note that this library externalises Svelte itself. It is one level above the
 * framework, not a replacement for it — inlining the runtime here would break
 * the single instance rule just as badly as inlining it in a plugin bundle.
 */

import { build } from "vite";
import { svelte } from "@sveltejs/vite-plugin-svelte";
import { copyFile, mkdir, readFile, writeFile } from "node:fs/promises";
import path from "node:path";

const outDir = process.env.GDAPS_OUT_DIR;

if (!outDir) {
  console.error("GDAPS_OUT_DIR must be set.");
  process.exit(1);
}

const watch = process.argv.includes("--watch");

await build({
  logLevel: "warn",
  // emitCss: false keeps the components' own styles inside the module. What
  // ships as a stylesheet is src/ui.css, copied below and declared in the
  // manifest — a plugin bundle imports one module URL and would never pull in
  // a separately emitted .css file.
  plugins: [svelte({ emitCss: false })],
  build: {
    outDir,
    emptyOutDir: true,
    target: "es2022",
    watch: watch ? {} : null,
    lib: {
      entry: "src/index.js",
      formats: ["es"],
      fileName: () => "index.js",
    },
    rollupOptions: {
      external: [/^svelte($|\/)/],
    },
  },
});

const pkg = JSON.parse(await readFile("package.json", "utf-8"));

await mkdir(outDir, { recursive: true });
await copyFile("src/ui.css", path.join(outDir, "index.css"));
await writeFile(
  path.join(outDir, "gdaps-library.json"),
  JSON.stringify(
    {
      imports: { "@demo/ui": "index.js", "@demo/ui/": "./" },
      styles: ["index.css"],
      version: pkg.version,
    },
    null,
    2,
  ) + "\n",
  "utf-8",
);

console.log(`Wrote ${path.join(outDir, "gdaps-library.json")}`);
