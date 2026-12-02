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
