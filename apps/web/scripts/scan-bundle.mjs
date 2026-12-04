// Fails if the production bundle contains credential-looking strings or the test hooks.
// Run after `npm run build` (without VITE_EXPOSE_TEST_HOOKS): npm run scan:bundle
import { readdirSync, readFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const dist = resolve(dirname(fileURLToPath(import.meta.url)), "../dist");
const files = [];
(function walk(dir) {
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const path = join(dir, entry.name);
    if (entry.isDirectory()) walk(path);
    else if (/\.(js|css|html|map|json)$/.test(entry.name)) files.push(path);
  }
})(dist);

const checks = [
  ["OpenAI-style key", /sk-[A-Za-z0-9_-]{20,}/],
  ["AWS access key id", /AKIA[0-9A-Z]{16}/],
  ["private key block", /BEGIN (RSA |EC |OPENSSH )?PRIVATE KEY/],
  ["bearer token literal", /Bearer\s+[A-Za-z0-9._-]{20,}/],
  ["api key assignment", /api[_-]?key["']?\s*[:=]\s*["'][A-Za-z0-9._-]{12,}["']/i],
  ["test hooks exposed", /__worldos(Live)?\b/],
];
let bad = 0;
for (const file of files) {
  const text = readFileSync(file, "utf8");
  for (const [label, re] of checks) {
    if (re.test(text)) {
      console.log(`FOUND ${label} in ${file}`);
      bad += 1;
    }
  }
}
console.log(`scanned ${files.length} files, ${bad} problem(s)`);
process.exit(bad ? 1 : 0);
