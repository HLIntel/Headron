import { build } from "esbuild";

const common = { bundle: true, target: "es2022", logLevel: "warning" };

if (process.argv.includes("--test")) {
  await build({
    ...common,
    entryPoints: ["test/cli.ts", "test/verify.test.ts"],
    outdir: "build",
    outExtension: { ".js": ".mjs" },
    format: "esm",
    platform: "node",
  });
} else {
  await build({
    ...common,
    entryPoints: ["src/main.ts"],
    outfile: "main.js",
    format: "cjs",
    external: ["obsidian", "node:fs/promises"],
    // Obsidian's window would fetch import("node:…") as a URL; require() reaches Node.
    supported: { "dynamic-import": false },
  });
}
