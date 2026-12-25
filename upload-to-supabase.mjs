import { createHash } from "node:crypto";
import { readFile } from "node:fs/promises";

const storage = "https://kxvaohpqmhdtptwnaoyb.supabase.co/storage/v1/object/";
const widgets = ["mountains", "mountain-info", "routes", "weather"];
const assets = new URL("./assets/", import.meta.url);

async function main() {
  const key = process.env.SUPABASE_SECRET_KEY;
  if (!key?.startsWith("sb_secret_")) {
    throw new Error("Set SUPABASE_SECRET_KEY to the 14ers project secret key in your local environment.");
  }

  // Verify every template and bundle before making remote changes.
  const files = [];
  for (const widget of widgets) {
    const html = await readFile(new URL(`${widget}.html`, assets), "utf8");
    for (const [extension, type] of [["js", "text/javascript"], ["css", "text/css"]]) {
      const match = html.match(new RegExp(`"${storage.replaceAll(".", "\\.")}public/widgets/(${widget}-([a-f0-9]{20})\\.${extension})"`));
      if (!match) throw new Error("Run pnpm build:supabase to generate the upload templates.");
      const [, name, expectedHash] = match;
      const body = await readFile(new URL(name, assets));
      const hash = createHash("sha256").update(body).digest("hex").slice(0, 20);
      if (hash !== expectedHash) throw new Error(`Asset content doesn't match its filename: ${name}.`);
      files.push({ name, type, body });
    }
  }

  for (const { name, type, body } of files) {
    const response = await fetch(`${storage}widgets/${name}`, {
      method: "POST",
      headers: {
        apikey: key,
        "Content-Type": type,
        "Cache-Control": "public, max-age=31536000, immutable",
      },
      body,
      redirect: "error",
      signal: AbortSignal.timeout(30_000),
    });
    if (!response.ok) {
      // An interrupted or repeated upload may have already created this immutable object.
      if (response.status !== 400 && response.status !== 409) {
        throw new Error(`Upload failed for ${name} (HTTP ${response.status}).`);
      }
      const existing = await fetch(`${storage}public/widgets/${name}`, {
        redirect: "error",
        signal: AbortSignal.timeout(30_000),
      });
      if (!existing.ok || !body.equals(Buffer.from(await existing.arrayBuffer()))) {
        throw new Error(`Upload failed for ${name} (HTTP ${response.status}).`);
      }
    }
    console.log(`Available: ${name}`);
  }
}

// Display only controlled messages and avoid logging remote response bodies or headers.
main().catch((error) => {
  console.error(error instanceof Error ? error.message : "The widget upload failed.");
  process.exitCode = 1;
});
