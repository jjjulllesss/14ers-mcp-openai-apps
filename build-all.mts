import { build, type InlineConfig, type Plugin } from "vite";
import react from "@vitejs/plugin-react";
import fg from "fast-glob";
import path from "path";
import fs from "fs";
import os from "node:os";
import crypto from "crypto";
import tailwindcss from "@tailwindcss/vite";

const entries = fg.sync("src/**/index.{tsx,jsx}");
const outDir = process.env.WIDGET_OUTPUT_DIR || "assets";

const PER_ENTRY_CSS_GLOB = "**/*.{css,pcss,scss,sass}";
const PER_ENTRY_CSS_IGNORE = "**/*.module.*".split(",").map((s) => s.trim());
const GLOBAL_CSS_LIST = [path.resolve("src/index.css")];

const targets: string[] = [
  "mountains",
  "mountain-info",
  "routes",
  "weather",
];

function wrapEntryPlugin(
  virtualId: string,
  entryFile: string,
  cssPaths: string[]
): Plugin {
  return {
    name: `virtual-entry-wrapper:${entryFile}`,
    resolveId(id) {
      if (id === virtualId) return id;
    },
    load(id) {
      if (id !== virtualId) {
        return null;
      }

      const cssImports = cssPaths
        .map((css) => `import ${JSON.stringify(css)};`)
        .join("\n");

      return `${cssImports}\nimport ${JSON.stringify(entryFile)};`;
    },
  };
}

const supabaseBase = "https://kxvaohpqmhdtptwnaoyb.supabase.co/storage/v1/object/public/widgets/";
const inlineWidgets = process.argv.includes("--alpic");
const alpicHost = process.env.ALPIC_HOST?.trim();
if (inlineWidgets && !alpicHost) {
  throw new Error("ALPIC_HOST is required to build Alpic widget URLs.");
}
const configuredBase = inlineWidgets
  ? `https://${alpicHost}/assets/`
  : process.argv.includes("--supabase")
    ? supabaseBase
    : (process.env.BASE_URL?.trim() || "http://localhost:4444");
const baseUrl = new URL(configuredBase.replace(/\/+$/, "") + "/");
if (
  (baseUrl.protocol !== "https:" && baseUrl.origin !== "http://localhost:4444")
  || baseUrl.username || baseUrl.password || baseUrl.search || baseUrl.hash
  || !/^\/[a-zA-Z0-9_./-]*$/.test(baseUrl.pathname)
) {
  throw new Error("BASE_URL must be an HTTPS asset base URL or the local widget server.");
}

const stagingDir = fs.mkdtempSync(path.join(os.tmpdir(), "14ers-widgets-"));
try {
  const builtNames: string[] = [];
  for (const file of entries) {
    const name = path.basename(path.dirname(file));
    if (targets.length && !targets.includes(name)) {
      continue;
    }

    const entryAbs = path.resolve(file);
    const entryDir = path.dirname(entryAbs);

    // Collect CSS for this entry using the glob(s) rooted at its directory
    const perEntryCss = fg.sync(PER_ENTRY_CSS_GLOB, {
      cwd: entryDir,
      absolute: true,
      dot: false,
      ignore: PER_ENTRY_CSS_IGNORE,
    });

    // Global CSS (Tailwind, etc.), only include those that exist
    const globalCss = GLOBAL_CSS_LIST.filter((p) => fs.existsSync(p));

    // Final CSS list (global first for predictable cascade)
    const cssToInclude = [...globalCss, ...perEntryCss].filter((p) =>
      fs.existsSync(p)
    );

    const virtualId = `\0virtual-entry:${entryAbs}`;

    const createConfig = (): InlineConfig => ({
      plugins: [
        wrapEntryPlugin(virtualId, entryAbs, cssToInclude),
        tailwindcss(),
        react(),
        {
          name: "remove-manual-chunks",
          outputOptions(options) {
            if ("manualChunks" in options) {
              delete (options as any).manualChunks;
            }
            return options;
          },
        },
      ],
      esbuild: {
        jsx: "automatic",
        jsxImportSource: "react",
        target: "es2022",
      },
      build: {
        target: "es2022",
        outDir: stagingDir,
        emptyOutDir: false,
        assetsInlineLimit: 64 * 1024,
        chunkSizeWarningLimit: 2000,
        minify: "esbuild",
        cssCodeSplit: false,
        rollupOptions: {
          input: virtualId,
          output: {
            format: "es",
            entryFileNames: `${name}.js`,
            inlineDynamicImports: true,
            assetFileNames: (info) =>
              (info.name || "").endsWith(".css")
                ? `${name}.css`
                : `[name]-[hash][extname]`,
          },
          preserveEntrySignatures: "allow-extension",
          treeshake: true,
        },
      },
    });

    console.group(`Building ${name} (react)`);
    await build(createConfig());
    console.groupEnd();
    builtNames.push(name);
    console.log(`Built ${name}`);
  }

  const outputs = fs
    .readdirSync(stagingDir)
    .filter((f) => f.endsWith(".js") || f.endsWith(".css"))
    .map((f) => path.join(stagingDir, f))
    .filter((p) => fs.existsSync(p));

  // Cache immutable files by their actual contents instead of the package version.
  const assetsByOutput = new Map<string, { filename: string; integrity: string }>();
  for (const out of outputs) {
    const { name, ext } = path.parse(out);
    const digest = crypto.createHash("sha256").update(fs.readFileSync(out)).digest();
    const filename = `${name}-${digest.toString("hex").slice(0, 20)}${ext}`;
    fs.renameSync(out, path.join(stagingDir, filename));
    assetsByOutput.set(`${name}${ext}`, { filename, integrity: `sha256-${digest.toString("base64")}` });
  }

  for (const name of builtNames) {
    const js = assetsByOutput.get(`${name}.js`);
    const css = assetsByOutput.get(`${name}.css`);
    if (!js || !css) throw new Error(`Missing built assets for ${name}.`);
    const styles = inlineWidgets
      ? `<style>${fs.readFileSync(path.join(stagingDir, css.filename), "utf8").replace(/<\/style/gi, "<\\/style")}</style>`
      : `<link rel="stylesheet" href="${new URL(css.filename, baseUrl)}" integrity="${css.integrity}" crossorigin="anonymous">`;
    const script = inlineWidgets
      ? `<script type="module">${fs.readFileSync(path.join(stagingDir, js.filename), "utf8").replace(/<\/script/gi, "<\\/script")}</script>`
      : `<script type="module" src="${new URL(js.filename, baseUrl)}" integrity="${js.integrity}" crossorigin="anonymous"></script>`;
    const html = `<!doctype html>
<html lang="en">
<head>
 <meta charset="utf-8">
 <meta name="viewport" content="width=device-width, initial-scale=1">
 <meta name="mcp-app-assets" content="${baseUrl.origin}">
 ${styles}
</head>
<body>
 <div id="${name}-root"><div class="widget-panel widget-status" role="status"><span class="widget-loading-text">Loading 14ers…</span></div></div>
 ${script}
</body>
</html>
`;
    fs.writeFileSync(path.join(stagingDir, `${name}.html`), html, "utf8");
  }

  fs.mkdirSync(outDir, { recursive: true });
  for (const { filename } of assetsByOutput.values()) {
    fs.copyFileSync(path.join(stagingDir, filename), path.join(outDir, filename));
  }
  for (const name of builtNames) {
    fs.copyFileSync(path.join(stagingDir, `${name}.html`), path.join(outDir, `${name}.html`));
  }
} finally {
  fs.rmSync(stagingDir, { recursive: true, force: true });
}
