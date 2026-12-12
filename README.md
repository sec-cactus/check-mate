<!-- check-mate | Version 4.0.0 -->

# check-mate v4.0.0

AI-native, LLM-driven software risk assessment skill. check-mate runs a code-first, 8-phase assessment over a real checkout and produces a professional risk report. **P5 discovers vulnerabilities with a fact-graph blackboard** instead of enumerating STRIDE threats; the result is a concrete `VULN-xxx` inventory, not a threat list.

- Repository: <https://github.com/sec-cactus/check-mate>
- License: BSD-3-Clause
- Skill entry point: `SKILL.md` (invoke as `/check-mate`)
- Version: see [`VERSION`](VERSION) and [`CHANGELOG.md`](CHANGELOG.md)

## What's new in v4.0.0

- **P5 rebuilt around fact-graph.** STRIDE enumeration is gone. P5 runs a vendored blackboard orchestrator (`fact-graph/`) with bootstrap → reason → explore workers and harvests confirmed vulnerabilities into `P5_vulnerability_inventory.yaml` (`VULN-001`, `VULN-002`, …). An empty inventory is a valid outcome; empty output is never silently treated as "done".
- **P5 → P6 handoff.** `scripts/p5_run.py` wraps the orchestrator: on *any* terminal (completed / stopped / SIGTERM / budget / crash) it harvests the board, runs `--phase-end --phase 5`, then starts a continuation agent for P6 → P7 → P8 (default P6 timeout 48h).
- **P5 UI.** `fact-graph/ui/serve.py` serves the live board; `p5_run.py` starts it and stops it when P5 ends.
- **P6 validation gates.** Gate A (static path on this checkout) then Gate B (dynamic sink on a lab built from Origin). P6 is expected to build the target and run a harness, not to declare "environment insufficient".
- **Tool-assisted analysis** (carried from v3.2.0): Luoshu, Ghidra, CodeQL and Joern capabilities are described in `knowledge/tool-capabilities.yaml` with references under `references/`.
- **opencode worker support.** P5 workers can run Cursor CLI `agent` or `opencode` (NDJSON streaming, session resume).
- **Docker image.** `Dockerfile` ships the skill, the `opencode` CLI, and Gate B toolchains for C/C++, Go, Java/Maven, PHP/Composer, Node/npm and Python.

## Requirements

### Host installation

- Python **3.11+** (the fact-graph runner and phase scripts)
- `git`, `curl`, `bash`
- One agent CLI on `PATH`:
  - Cursor CLI `agent` (preferred by `scripts/p5_run.py`), or
  - `opencode` (Node.js 22+; used by the bundled `fact-graph/config.p5.toml`)
- Docker (recommended) **or** host toolchains for P6 Gate B. The Docker image already includes the common stacks; rare stacks (Rust, Ruby, .NET, …) are installed on demand by `scripts/p6_lab.py --provision`.
- Network access to the target's package mirrors and to your LLM provider.

### Docker

- Docker Engine
- `opencode` credentials mounted read-only at runtime (`~/.local/share/opencode/auth.json`); never bake keys into the image.

## Installation

### Claude Code / Codex CLI / agentskills.io

```bash
# Global skill (recommended)
git clone https://github.com/sec-cactus/check-mate.git \
    ~/.claude/skills/check-mate

# Project-local
mkdir -p .claude/skills
git clone https://github.com/sec-cactus/check-mate.git \
    .claude/skills/check-mate
```

The skill resolves its own directory through `SKILL_PATH` / `CLAUDE_SKILL_DIR`; helper scripts use `${SKILL_PATH:-$CLAUDE_SKILL_DIR}` so they work across runtimes.

### Docker image

```bash
docker build -t check-mate .
docker run --rm -it -v "$PWD:/work" check-mate
# inside the session: /check-mate
```

Headless with opencode:

```bash
docker run --rm \
  -v "$PWD:/work" \
  -v ~/.local/share/opencode/auth.json:/root/.local/share/opencode/auth.json:ro \
  check-mate opencode run -m opencode-go/deepseek-v4-flash --auto --dir /work -- \
    "Read /opt/check-mate/SKILL.md and run check-mate on /work"
```

## Quick start

```text
/check-mate Perform a complete risk assessment on @/path/to/project
```

Useful flags:

| Flag | Description | Default |
|------|-------------|---------|
| `--debug` | Publish internal YAML, KB queries, coverage checks and the evaluation report | OFF |
| `--lang=xx` | Output language: `en, zh, ja, ko, es, fr, de, pt, ru` | Auto-detect |
| `--detailed` | Run optional P8R per-vulnerability deep reports after P8 | OFF |

Examples:

```text
/check-mate @my-project
/check-mate @my-project --lang=zh --debug
/check-mate @my-project --detailed
```

## Workflow

```text
P1 → P2 → P3 → P4 → P5 → P6 → P7 → P8 (→ P8R)
```

| Phase | Focus | Main output |
|-------|-------|-------------|
| **P1** | Project understanding: modules, entry points, call flow | `P1_project_context.yaml` |
| **P2** | DFD / data-flow and call-flow analysis | `P2_dfd_elements.yaml` |
| **P3** | Trust-boundary evaluation | `P3_trust_boundaries.yaml` |
| **P4** | Security design review across 16 domains | `P4_security_design_review.yaml` |
| **P5** | **Vulnerability discovery via fact-graph** | `P5_vulnerability_inventory.yaml` |
| **P6** | Risk validation: Gate A static path, Gate B dynamic lab | `P6_risk_validation.yaml` |
| **P7** | Mitigation planning | `P7_mitigation_plan.yaml` |
| **P8** | Final report generation | `Risk_Assessment_Report/` |
| **P8R** | Optional detailed per-vulnerability reports (`--detailed`) | Per-VR reports |

The phase contracts live in [`WORKFLOW.md`](WORKFLOW.md) and [`phases/`](phases/). P5 is controlled by [`phases/P5-VULNERABILITY-DISCOVERY.md`](phases/P5-VULNERABILITY-DISCOVERY.md); the STRIDE matrix is kept only as reference language for P4/P8, not as a P5 completion rule.

### P5: fact-graph in one minute

- The orchestrator is vendored in [`fact-graph/`](fact-graph/) and is **not** a standalone skill.
- Config template: [`fact-graph/config.p5.toml`](fact-graph/config.p5.toml) — copy it into the run directory and set `runtime.cwd` to the absolute project path.
- Workers are independent LLM quotas (`[[worker]]`). `fact-graph/config.p5.toml` defaults to `opencode` with `OPENCODE_MODEL=opencode-go/deepseek-v4-flash`; Cursor CLI `agent` is also supported.
- Default guards: `max_workers = 4` (1 reasoner + up to 3 explorers), `max_reason_rounds = 1000000`, `wallclock_budget = 10800` seconds (3h). The budget is configurable; on expiry the run drains in-flight workers, harvests, and continues to P6.
- Every terminal harvests `P5_vulnerability_inventory.yaml` and runs `--phase-end --phase 5`. A stopped run with no inventory falls back to claimed fact-graph entries; zero vulnerabilities is valid.

### P6: Gate A / Gate B

- **Gate A** proves the source path statically on this checkout.
- **Gate B** proves the sink dynamically on a lab built from Origin.
- P6/P7/P8 conserve the vulnerability count and join on `vuln_refs`.
- The Docker image bakes compilers and dev headers for common stacks; `scripts/p6_lab.py --provision` installs rarer toolchains from the same Debian mirror layer.

## Output layout

```text
{PROJECT_ROOT}/
├── Risk_Assessment_Report/                 # Final deliverables (P8)
│   ├── *-RISK-ASSESSMENT-REPORT.md
│   ├── *-RISK-INVENTORY.md
│   ├── *-PENETRATION-TEST-PLAN.md
│   └── ...
└── .phase_working/{SESSION_ID}/
    ├── data/                               # YAML phase contracts
    │   ├── P1_project_context.yaml
    │   ├── P2_dfd_elements.yaml
    │   ├── ...
    │   └── P5_vulnerability_inventory.yaml
    └── reports/                            # Per-phase Markdown
```

## Repository layout

```text
check-mate/
├── SKILL.md                 # Skill definition and invocation contract
├── WORKFLOW.md              # Phase FSM, data contracts, validation gates
├── VERSION                  # 4.0.0
├── phases/                  # P1–P8 (+P8R) control-plane instructions
├── fact-graph/              # Vendored P5 blackboard orchestrator + UI
│   ├── prompts/p5/          # P5 worker prompts
├── scripts/                 # p5_run.py, p5_harvest.py, p6_lab.py, phase_data.py, ...
├── knowledge/               # Security KB sources + tool capability matrix
├── references/              # On-demand tool/technique references
├── templates/               # Report templates
├── agents/                  # Agent definitions
├── docs/                    # Design notes
├── Dockerfile               # check-mate image (opencode + Gate B toolchains)
└── docker-entrypoint.sh
```

## Knowledge base

| Category | Coverage |
|----------|----------|
| Security controls | 16 domains, 107 controls |
| Threat patterns | CWE / CAPEC / ATT&CK (1,900+ patterns) |
| AI/LLM threats | 350+ threats |
| Standards | OWASP ASVS, WSTG, MASTG |
| Index | ~8 MB SQLite FTS index |

Query helpers: `kb --cwe CWE-89 --full-chain`, `kb --capec CAPEC-66`, `kb --wstg-category ATHN`, `kb --all-llm` (see `SKILL.md` for the full CLI).

## Compatibility

- Claude Code
- Codex CLI
- agentskills.io-compatible runtimes
- Cursor CLI `agent` and `opencode` as P5 worker CLIs

## Security notes

- Never commit a filled `config.toml`, `.env`, or provider credentials. `.env` is git-ignored; the Docker image expects `opencode` auth mounted read-only.
- Gate B stands up a lab built from Origin. Only run check-mate against code you are authorized to build and test.
- Generated reports and `.phase_working/` may contain sensitive vulnerability details; treat them as confidential.

## Links

- [CHANGELOG.md](CHANGELOG.md)
- [SKILL.md](SKILL.md)
- [WORKFLOW.md](WORKFLOW.md)
- [fact-graph/README.md](fact-graph/README.md)
- [Dockerfile](Dockerfile)

## License

BSD-3-Clause. See [LICENSE](LICENSE).
