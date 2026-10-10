# Node / TypeScript — build + driver recipe

Node 22 and npm are baked in, with the registry pointed at npmmirror.

## Build

```bash
node --version
npm ci                      # lockfile-exact; falls back to npm install
npm run build               # tsc / swc / rollup, if the project compiles
```

If the project needs a specific runtime version, check `.nvmrc` / `engines` and
either install that Node via `p6_lab.py --provision` or record the mismatch as a
pending prerequisite.

## Driver shape

In-tree tests first:

```bash
DRIVER_CMD="npm test -- --testNamePattern '<pattern>'"
DRIVER_CMD="npx jest tests/<file> -t '<name>'"
DRIVER_CMD="npx mocha tests/<file>.js --grep '<pattern>'"
```

Otherwise drive the module directly from a throwaway file inside the project so
module resolution works:

```js
// driver.mjs
import { readFileSync } from 'node:fs';
import { vulnerableFn } from './dist/index.js';   // <-- cited sink

const input = readFileSync(process.argv[2] ?? 'input.bin');
const out = await vulnerableFn(input);
console.log('driver: out =', out);
```

```bash
DRIVER_CMD="node $LAB/driver.mjs $LAB/input.bin"
```

For HTTP/SSRF/deserialization sinks, start the server on loopback
(`PORT=0 node server.js`) and point `peer_recorder.py` at the peer side.

## Observe

```bash
OBSERVE_CMD="grep -nE 'Error|at .*\(.*node_modules|at Object|driver:' $LAB/driver.log | head -40"
```

Quote the stack frame naming the cited sink plus the observed effect. Note that
`node --stack-trace-limit=50` keeps deep prototype-pollution stacks readable.