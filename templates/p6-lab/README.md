# Gate B harness kit

Gate B is not "write a PoC". It is **build Origin, stand up a lab, drive the
vulnerable path, and prove the cited sink ran**. This kit is the scaffold for
that, so a control session writes the four variable parts instead of inventing
the whole harness each time.

Historical runs each reinvented this (nginx: upstream + RST client + sweep
driver; Guzzle: loopback router + client + runner). Both worked, both cost a lot
of the phase budget, and the Go/Java runs skipped Gate B entirely because the
box had no compiler. The kit fixes the second problem in the image and the first
problem here.

## Layout

```text
p6-lab/                         <- .phase_working/{SESSION_ID}/p6-lab/
├── peer_recorder.py            loopback peer / sink recorder (HTTP + raw TCP)
├── run_gateb.sh                runner contract: BUILD -> PEER -> DRIVER -> OBSERVE
├── asan_wrap.sh                ASan/Valgrind wrapper, reports into one known dir
├── stacks/<stack>/README.md    build + driver recipe per language
└── notes/                      your build logs, input fixtures, captures
```

## How to use it

```bash
cd /work/Risk_Assessment_Report/.phase_working/$SESSION_ID
python3 /opt/check-mate/scripts/p6_lab.py --root . --detect      # what stack is this?
python3 /opt/check-mate/scripts/p6_lab.py --root . --scaffold c  # copy the recipe in
cd p6-lab && ls
```

Then edit `run_gateb.sh`'s four marked variables and run it:

```bash
BUILD_CMD='./configure --with-cc-opt="-fsanitize=address -g -O1" && make -j"$(nproc)"'
PEER_CMD="python3 peer_recorder.py --mode http --port 8090 --log peer_hits.log --body-size 16777216"
DRIVER_CMD="python3 driver.py"
OBSERVE_CMD="grep -m1 -A15 'ERROR: AddressSanitizer' asan_logs/asan.* 2>/dev/null; cat peer_hits.log"
./run_gateb.sh
```

It exits `0` sink reached, `1` ran but sink not reached, `2` setup blocked, and
prints a `RESULT:` line you can quote.

## The four parts

| Part | Question | Typical artifact |
|------|----------|------------------|
| **BUILD** | Does Origin compile here, with instrumentation? | `configure`/`cmake`/`go build`/`mvn package`/`composer install` |
| **PEER** | Who is the non-Origin party? | `peer_recorder.py` on 127.0.0.1, or nothing if the sink is a pure function |
| **DRIVER** | What attacker input reaches the sink? | a client script, a fuzz target, an in-tree test name |
| **OBSERVE** | What proves the sink ran? | ASan frame, peer hit line, panic frame, exception frame, status code |

## Rules

- **In-tree tests first.** Most projects already ship a unit or fuzz test that
  enters the sink (`go test`, `pytest`, `ctest`, `mvn test`, `composer test`,
  `npm test`, `cargo test`). That is the cheapest Gate B and the most
  reproducible. Write a custom driver only when no in-tree test reaches it.
- **Loopback only.** Every harness binds or targets `127.0.0.1`. No traffic to
  any host other than this Origin. If the sink genuinely requires a second party
  that cannot be stubbed, that is a `pending` reason — with the command and
  stderr — not a reason to skip.
- **Instrument memory-safety targets.** C/C++ builds go through
  `asan_wrap.sh`; without ASan a UAF often just corrupts silently and you
  cannot honestly claim `verified`.
- **`verified` needs the sink named.** The observation must contain the cited
  `file:function` (or the peer line proving the sink's output was produced). A
  driver that ran and printed nothing is exit 1, not `verified`.
- **Do not ship the harness.** `p6-lab/` is not a deliverable. Quote the
  `harness` command and the observation in the YAML; never paste exploit source
  into published Markdown.

## Common sink shapes

| Claim shape | Peer | Driver | Observation |
|---|---|---|---|
| SSRF / host confusion / request smuggling | `peer_recorder.py --mode http` | client library call | peer line showing the forged `Host`/path reached it |
| Parser / decoder overflow (C, Rust) | none (or `--mode tcp` for wire format) | library call or fuzz target | ASan frame in the cited function |
| Race / ordering / UAF | `peer_recorder.py --mode http --body-size N --chunk-delay D` | client that resets mid-stream | ASan use-after-free frame; sweep parameters until it lands |
| Deserialization (Java, Python, PHP) | none | deserialize a crafted payload | exception/gadget chain frame naming the sink |
| Auth/authz bypass | none | in-tree test or direct API call | assertion that the forbidden action succeeded |
| Path traversal / file read | none | request with `../` or an absolute path | the file's contents (or its marker) in the response |

## Scaffolding a new shape

Copy the closest recipe, keep the four-part structure, and keep the `RESULT:`
line. The contract in `run_gateb.sh` is the only thing `p6_lab.py` and the
control session rely on.