/**
 * Builds the single Svelte runtime that the shell and every plugin bundle share.
 *
 * Plugin bundles mark `svelte` and `svelte/*` as external, so they contain no
 * runtime of their own. What resolves those bare specifiers in the browser is
 * the import map this script emits alongside the built files — generated from
 * what was actually built, not hand-maintained, because Svelte's set of subpath
 * exports moves between versions and a stale list fails only at runtime.
 *
 * Driven by `manage.py buildfrontend`, which supplies:
 *   GDAPS_OUT_DIR  absolute directory to write into
 *
 * The generated import map holds paths *relative* to that directory, not URLs.
 * Django turns them into URLs at request time via `static()`, which is what
 * makes the map survive a hashing static files storage.
 */

import { build } from "vite";
import { createRequire } from "node:module";
import { realpathSync } from "node:fs";
import { mkdir, readFile, writeFile } from "node:fs/promises";
import path from "node:path";

const outDir = process.env.GDAPS_OUT_DIR;

if (!outDir) {
  console.error("GDAPS_OUT_DIR must be set.");
  process.exit(1);
}

const require = createRequire(import.meta.url);

/**
 * Subpaths that must not end up in a browser runtime: build-time tooling,
 * server-side rendering, and type-only entries. Everything else Svelte exports
 * is fair game — a plugin may legitimately import from it.
 */
const EXCLUDED = new Set([
  "./package.json",
  "./compiler",
  "./server",
  "./internal/server",
  "./elements",
]);

/**
 * Pick the browser implementation out of an export entry.
 *
 * Deliberately not `import.meta.resolve()`: that resolves under Node's
 * conditions and would hand back Svelte's *server* build for the bare `svelte`
 * specifier — which then fails in a browser in ways that look like anything but
 * a resolution problem.
 */
function pickTarget(value) {
  if (typeof value === "string") {
    return value.endsWith(".d.ts") ? null : value;
  }
  if (value === null || typeof value !== "object") return null;
  for (const condition of ["browser", "import", "module", "default"]) {
    if (condition in value) {
      const target = pickTarget(value[condition]);
      if (target) return target;
    }
  }
  return null;
}

/** Collect the specifiers to build, mapped to absolute source paths. */
async function collectEntries() {
  const pkgPath = require.resolve("svelte/package.json");
  const pkgDir = path.dirname(pkgPath);
  const pkg = JSON.parse(await readFile(pkgPath, "utf-8"));
  const entries = {};

  for (const [key, value] of Object.entries(pkg.exports ?? {})) {
    if (key.includes("*")) continue;
    if (key !== "." && !key.startsWith("./")) continue;
    if (key !== "." && EXCLUDED.has(key)) continue;

    const target = pickTarget(value);
    if (!target) continue;

    const specifier = key === "." ? "svelte" : `svelte/${key.slice(2)}`;
    // Vite's lib entries are paths, not specifiers — a bare "svelte" here is
    // looked up as a file relative to the project root and is not found.
    entries[specifier] = path.resolve(pkgDir, target);
  }
  return entries;
}

const entries = await collectEntries();

/**
 * Make one entry reach another through its bare specifier, not a relative path.
 *
 * Left to itself, Rollup links `svelte/internal/client` to `svelte/attachments`
 * as `../attachments.js`, while the import map resolves `svelte/attachments` to
 * a `?v=`-stamped URL. The browser keys modules by URL, so the same file would
 * run twice — two instances of whatever state it holds — and the relative copy
 * would escape the stamp. Externalised under its specifier, every import of an
 * entry goes through the map and lands on the one URL it names.
 */
// Real paths on both sides: Vite resolves through symlinks, and a toolchain
// linked into node_modules is one.
const specifierOf = new Map(
  Object.entries(entries).map(([specifier, file]) => [realpathSync(file), specifier]),
);
const entriesBySpecifier = {
  name: "gdaps-entries-by-specifier",
  // Ahead of Vite's own resolver, which would otherwise answer first.
  enforce: "pre",
  async resolveId(source, importer, options) {
    if (!importer || options.isEntry) return null;
    const resolved = await this.resolve(source, importer, {
      ...options,
      skipSelf: true,
    });
    const specifier = resolved && specifierOf.get(realpathSync(resolved.id.split("?")[0]));
    return specifier ? { id: specifier, external: true } : null;
  },
};
console.log(
  `Building the shared Svelte runtime (${Object.keys(entries).length} entries):`,
);
for (const name of Object.keys(entries)) console.log(`  ${name}`);

await build({
  logLevel: "warn",
  plugins: [entriesBySpecifier],
  // Svelte's own internal imports must resolve to their browser variants too,
  // not just the entry points.
  resolve: { conditions: ["browser", "import", "module", "default"] },
  build: {
    outDir,
    emptyOutDir: true,
    target: "es2022",
    lib: {
      entry: entries,
      formats: ["es"],
    },
    rollupOptions: {
      output: {
        // The entry name is the bare specifier, so "svelte/store" becomes
        // svelte/store.js — the output tree mirrors the specifier tree, which
        // keeps the generated import map trivially readable.
        entryFileNames: "[name].js",
        chunkFileNames: "chunks/[name]-[hash].js",
        // Code shared between entries lands in chunks/, imported relatively.
        // Relative imports need no import map entry, so only the entries below
        // ever have to be declared.
      },
    },
  },
});

const imports = {};
for (const specifier of Object.keys(entries)) {
  imports[specifier] = specifier === "svelte" ? "svelte.js" : `${specifier}.js`;
}

await mkdir(outDir, { recursive: true });
await writeFile(
  path.join(outDir, "importmap.json"),
  JSON.stringify({ imports }, null, 2) + "\n",
  "utf-8",
);

console.log(`Wrote ${path.join(outDir, "importmap.json")}`);
