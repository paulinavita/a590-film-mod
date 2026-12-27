// Catches "used before defined" bugs in the camera scripts.
// In Lua a `local function foo` is only visible AFTER its definition; calling it
// from code written above it silently looks up a (nil) global instead and the
// camera crashes with "attempt to call a nil value". Syntax checks miss this.
//
//   node test/lua_order.mjs
import { readFileSync, readdirSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

const dir = (p) => fileURLToPath(new URL(p, import.meta.url));
const files = [
  ...readdirSync(dir('../sdcard/CHDK/SCRIPTS/')).filter((f) => f.endsWith('.LUA')).map((f) => dir('../sdcard/CHDK/SCRIPTS/' + f)),
  ...readdirSync(dir('../sdcard/CHDK/LUALIB/')).filter((f) => f.endsWith('.LUA')).map((f) => dir('../sdcard/CHDK/LUALIB/' + f)),
];

let problems = 0;
for (const file of files) {
  const lines = readFileSync(file, 'utf8').split(/\r?\n/);
  const strip = (l) => l.replace(/--.*$/, '').replace(/"(?:[^"\\]|\\.)*"/g, '""');
  const defs = new Map();
  lines.forEach((l, i) => {
    const m = /^\s*local\s+function\s+([A-Za-z_]\w*)/.exec(l) || /^\s*local\s+([A-Za-z_]\w*)\s*=\s*function\b/.exec(l);
    if (m && !defs.has(m[1])) defs.set(m[1], i);
  });
  // top-level variables too (`local NAMES_FILE = ...` at column 0): read above that
  // line they are a nil global, e.g. io.open(nil) -> the script stops at start-up
  const vars = new Map();
  lines.forEach((l, i) => {
    const m = /^local\s+([A-Za-z_]\w*(?:\s*,\s*[A-Za-z_]\w*)*)\s*(=|$)/.exec(l);
    if (m) for (const n of m[1].split(/\s*,\s*/)) if (!vars.has(n) && !defs.has(n)) vars.set(n, i);
  });
  let inBlock = false;                               // inside a --[[ ... ]] comment (the @param header)
  const inner = new Map();                           // name -> first line of an indented `local name`
  lines.forEach((raw, i) => {
    const wasBlock = inBlock;
    if (!inBlock && /--\[\[/.test(raw)) inBlock = !/\]\]/.test(raw.slice(raw.indexOf('--[[')));
    else if (inBlock && /\]\]/.test(raw)) inBlock = false;
    if (wasBlock || /--\[\[/.test(raw)) return;
    const l = strip(raw);
    const lm = /^\s+local\s+([A-Za-z_]\w*(?:\s*,\s*[A-Za-z_]\w*)*)/.exec(l);
    if (lm) for (const n of lm[1].split(/\s*,\s*/)) if (!inner.has(n)) inner.set(n, i);
    for (const [name, at] of vars) {
      if (inner.has(name) && inner.get(name) <= i) continue;   // a same-named inner local shadows it
      if (i < at && new RegExp(`(^|[^\\w.:])${name}\\b(?!\\s*=[^=])`).test(l)) {
        console.log(`✖ ${file.split('/').slice(-2).join('/')}:${i + 1} reads ${name} before it is declared (line ${at + 1})`);
        problems += 1;
      }
    }
  });
  lines.forEach((raw, i) => {
    const l = strip(raw);
    for (const [name, at] of defs) {
      if (i < at && new RegExp(`(^|[^\\w.:])${name}\\s*\\(`).test(l)) {
        console.log(`✖ ${file.split('/').slice(-2).join('/')}:${i + 1} calls ${name}() before it is defined (line ${at + 1})`);
        problems += 1;
      }
    }
  });
}
console.log(problems ? `✖ ${problems} use-before-definition problem(s)` : `✔ no use-before-definition in ${files.length} Lua files`);
process.exit(problems ? 1 : 0);
