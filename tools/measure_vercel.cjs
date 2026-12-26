// Run against a clean, completed local "vercel build". No credentials or uploads.
const fs = require("node:fs");
const path = require("node:path");
const { FileFsRef, Lambda } = require("@vercel/build-utils");

async function measure() {
  const root = fs.realpathSync(process.argv[2] || ".");
  const output = path.join(root, ".vercel/output");
  const functions = path.join(output, "functions");
  const walk = (dir) => fs.readdirSync(dir, { recursive: true });
  const entries = walk(functions).filter((name) => name.endsWith(".func")).sort();
  if (!entries.length || !JSON.parse(fs.readFileSync(path.join(output, "config.json"))).routes) {
    throw new Error("Missing build output or routes");
  }

  const publicDir = path.join(output, "static");
  let staticBytes = 0;
  for (const name of walk(publicDir)) {
    const stat = fs.statSync(path.join(publicDir, name));
    if (stat.isFile()) staticBytes += stat.size;
  }
  console.log("Static output:", staticBytes, "bytes");

  let total = 0;
  let zipped = 0;
  for (const entry of entries) {
    const dir = path.join(functions, entry);
    const config = fs.readFileSync(path.join(dir, ".vc-config.json"), "utf8");
    const { handler, runtime, filePathMap } = JSON.parse(config);
    const files = Object.create(null);
    let bytes = 0;
    // Standard CLI output references the build tree. Count shared files per function.
    function include(name, source) {
      const fsPath = fs.realpathSync(source);
      if (!fsPath.startsWith(root + path.sep) || Object.hasOwn(files, name)) {
        throw new Error("External or duplicate function file");
      }
      const { size, mode } = fs.statSync(fsPath);
      bytes += size;
      files[name] = new FileFsRef({ fsPath, mode });
    }
    for (const [name, source] of Object.entries(filePathMap || {})) {
      include(name, path.resolve(root, source));
    }
    for (const name of walk(dir)) {
      const source = path.join(dir, name);
      if (name !== ".vc-config.json" && fs.statSync(source).isFile()) include(name, source);
    }
    const zip = await new Lambda({ handler, runtime, files }).createZip();
    total += bytes;
    zipped += zip.length;
    const names = Object.keys(files);
    const packages = names
      .filter((name) => /^_vendor\/[^/]+\.dist-info\/METADATA$/.test(name))
      .map((name) => name.split("/")[1].replace(/\.dist-info$/, ""))
      .sort();
    console.log(entry, names.length, "files,", bytes, "bytes,", zip.length, "ZIP bytes");
    console.log("  ", packages.join(", "));
  }
  console.log(entries.length, "functions,", total, "bytes,", zipped, "ZIP bytes");
}

measure();
