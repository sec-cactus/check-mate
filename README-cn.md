<!-- check-mate | Version 4.0.0 -->

# check-mate v4.0.0

AI 原生、LLM 驱动的软件风险评估 Skill。check-mate 在真实代码库上执行代码优先的 8 阶段评估，产出专业风险报告。**P5 通过 fact-graph 黑板（blackboard）发现漏洞**，不再做 STRIDE 威胁枚举；输出是具体的 `VULN-xxx` 漏洞清单，而不是威胁列表。

- 仓库：<https://github.com/sec-cactus/check-mate>
- 许可证：BSD-3-Clause
- Skill 入口：`SKILL.md`（调用方式 `/check-mate`）
- 版本：见 [`VERSION`](VERSION) 与 [`CHANGELOG.md`](CHANGELOG.md)

## v4.0.0 新特性

- **P5 全面改为 fact-graph。** 移除 STRIDE 枚举。P5 运行内置的黑板编排器（`fact-graph/`），由 bootstrap → reason → explore workers 协作，最终汇总为 `P5_vulnerability_inventory.yaml`（`VULN-001`、`VULN-002`…）。空清单是合法结果；但空输出不会被静默当作“完成”。
- **P5 → P6 交接。** `scripts/p5_run.py` 包装编排器：无论以何种方式终止（completed / stopped / SIGTERM / 预算耗尽 / 崩溃），都会先 harvest 黑板、执行 `--phase-end --phase 5`，然后启动 continuation agent 继续 P6 → P7 → P8（P6 默认超时 48h）。
- **P5 UI。** `fact-graph/ui/serve.py` 提供实时黑板 UI；`p5_run.py` 在 P5 开始时拉起、结束时关闭。
- **P6 验证门。** Gate A（在本 checkout 上静态证明路径）+ Gate B（在由 Origin 构建的实验环境里动态证明 sink）。P6 应实际构建目标并运行 harness，而不是声明“环境不足”。
- **工具辅助分析**（继承自 v3.2.0）：Luoshu、Ghidra、CodeQL、Joern 能力见 `knowledge/tool-capabilities.yaml`，按需参考文档在 `references/`。
- **支持 opencode worker。** P5 worker 可运行 Cursor CLI `agent` 或 `opencode`（NDJSON 流式输出、会话续跑）。
- **Docker 镜像。** `Dockerfile` 内置 Skill、`opencode` CLI，以及 C/C++、Go、Java/Maven、PHP/Composer、Node/npm、Python 的 Gate B 工具链。

## 环境要求

### 宿主机安装

- Python **3.11+**（fact-graph runner 与阶段脚本）
- `git`、`curl`、`bash`
- `PATH` 中至少有一个 agent CLI：
  - Cursor CLI `agent`（`scripts/p5_run.py` 优先），或
  - `opencode`（Node.js 22+；内置 `fact-graph/config.p5.toml` 默认使用）
- P6 Gate B 需要 Docker（推荐）**或**宿主机工具链；Docker 镜像已包含常用栈，罕见栈（Rust、Ruby、.NET 等）由 `scripts/p6_lab.py --provision` 按需安装。
- 能访问目标的包镜像源，以及你的 LLM 提供方。

### Docker

- Docker Engine
- 运行时以只读方式挂载 `opencode` 凭据（`~/.local/share/opencode/auth.json`）；不要将密钥打进镜像。

## 安装

### Claude Code / Codex CLI / agentskills.io

```bash
# 全局 Skill（推荐）
git clone https://github.com/sec-cactus/check-mate.git \
    ~/.claude/skills/check-mate

# 项目内
mkdir -p .claude/skills
git clone https://github.com/sec-cactus/check-mate.git \
    .claude/skills/check-mate
```

Skill 通过 `SKILL_PATH` / `CLAUDE_SKILL_DIR` 解析自身目录；辅助脚本使用 `${SKILL_PATH:-$CLAUDE_SKILL_DIR}`，可跨运行时工作。

### Docker 镜像

```bash
docker build -t check-mate .
docker run --rm -it -v "$PWD:/work" check-mate
# 进入会话后执行：/check-mate
```

opencode 无头运行：

```bash
docker run --rm \
  -v "$PWD:/work" \
  -v ~/.local/share/opencode/auth.json:/root/.local/share/opencode/auth.json:ro \
  check-mate opencode run -m opencode-go/deepseek-v4-flash --auto --dir /work -- \
    "Read /opt/check-mate/SKILL.md and run check-mate on /work"
```

## 快速开始

```text
/check-mate Perform a complete risk assessment on @/path/to/project
```

常用参数：

| 参数 | 说明 | 默认 |
|------|------|------|
| `--debug` | 输出内部 YAML、KB 查询、覆盖率检查与评估报告 | 关闭 |
| `--lang=xx` | 输出语言：`en, zh, ja, ko, es, fr, de, pt, ru` | 自动识别 |
| `--detailed` | P8 后运行可选的 P8R 逐漏洞深度报告 | 关闭 |

示例：

```text
/check-mate @my-project
/check-mate @my-project --lang=zh --debug
/check-mate @my-project --detailed
```

## 工作流

```text
P1 → P2 → P3 → P4 → P5 → P6 → P7 → P8（→ P8R）
```

| 阶段 | 重点 | 主要输出 |
|------|------|----------|
| **P1** | 项目理解：模块、入口点、调用流 | `P1_project_context.yaml` |
| **P2** | DFD / 数据流与调用流分析 | `P2_dfd_elements.yaml` |
| **P3** | 信任边界评估 | `P3_trust_boundaries.yaml` |
| **P4** | 16 个领域的安全设计审查 | `P4_security_design_review.yaml` |
| **P5** | **fact-graph 漏洞发现** | `P5_vulnerability_inventory.yaml` |
| **P6** | 风险验证：Gate A 静态路径 + Gate B 动态实验 | `P6_risk_validation.yaml` |
| **P7** | 缓解规划 | `P7_mitigation_plan.yaml` |
| **P8** | 最终报告生成 | `Risk_Assessment_Report/` |
| **P8R** | 可选的逐漏洞深度报告（`--detailed`） | 逐 VR 报告 |

阶段契约见 [`WORKFLOW.md`](WORKFLOW.md) 与 [`phases/`](phases/)。P5 由 [`phases/P5-VULNERABILITY-DISCOVERY.md`](phases/P5-VULNERABILITY-DISCOVERY.md) 控制；STRIDE 矩阵仅作为 P4/P8 的参考语言，不再作为 P5 完成条件。

### P5：一分钟了解 fact-graph

- 编排器内置于 [`fact-graph/`](fact-graph/)，**不是**独立 Skill。
- 配置模板：[`fact-graph/config.p5.toml`](fact-graph/config.p5.toml)，复制到 run 目录并把 `runtime.cwd` 设为项目绝对路径。
- Worker 是独立的 LLM 配额单元（`[[worker]]`）。`fact-graph/config.p5.toml` 默认使用 `opencode`，模型 `OPENCODE_MODEL=opencode-go/deepseek-v4-flash`；也支持 Cursor CLI `agent`。
- 默认护栏：`max_workers = 4`（1 个 reasoner + 最多 3 个 explorer）、`max_reason_rounds = 1000000`、`wallclock_budget = 10800` 秒（3h）。预算可配置；到期时会 drain 在跑 worker、harvest，然后进入 P6。
- 任何终止路径都会 harvest `P5_vulnerability_inventory.yaml` 并执行 `--phase-end --phase 5`。若停止时没有清单，则回退到已认领的 fact-graph 条目；零漏洞是合法结果。

### P6：Gate A / Gate B

- **Gate A**：在本 checkout 上静态证明源码路径。
- **Gate B**：在由 Origin 构建的实验环境中动态证明 sink。
- P6/P7/P8 通过 `vuln_refs` 保证漏洞数量守恒。
- Docker 镜像内置常用栈的编译器与开发头文件；`scripts/p6_lab.py --provision` 会从同一 Debian 镜像层安装更罕见的工具链。

## 输出结构

```text
{PROJECT_ROOT}/
├── Risk_Assessment_Report/                 # 最终交付物（P8）
│   ├── *-RISK-ASSESSMENT-REPORT.md
│   ├── *-RISK-INVENTORY.md
│   ├── *-PENETRATION-TEST-PLAN.md
│   └── ...
└── .phase_working/{SESSION_ID}/
    ├── data/                               # 各阶段 YAML 契约
    │   ├── P1_project_context.yaml
    │   ├── P2_dfd_elements.yaml
    │   ├── ...
    │   └── P5_vulnerability_inventory.yaml
    └── reports/                            # 各阶段 Markdown
```

## 仓库结构

```text
check-mate/
├── SKILL.md                 # Skill 定义与调用契约
├── WORKFLOW.md              # 阶段 FSM、数据契约、验证门
├── VERSION                  # 4.0.0
├── phases/                  # P1–P8（+P8R）控制面说明
├── fact-graph/              # 内置 P5 黑板编排器 + UI
│   ├── prompts/p5/          # P5 worker prompts
├── scripts/                 # p5_run.py、p5_harvest.py、p6_lab.py、phase_data.py 等
├── knowledge/               # 安全知识库源与工具能力矩阵
├── references/              # 按需工具/技术参考
├── templates/               # 报告模板
├── agents/                  # Agent 定义
├── docs/                    # 设计说明
├── Dockerfile               # check-mate 镜像（opencode + Gate B 工具链）
└── docker-entrypoint.sh
```

## 知识库

| 类别 | 覆盖范围 |
|------|----------|
| 安全控制 | 16 个领域，107 个控制项 |
| 威胁模式 | CWE / CAPEC / ATT&CK（1,900+ 模式） |
| AI/LLM 威胁 | 350+ 威胁 |
| 标准 | OWASP ASVS、WSTG、MASTG |
| 索引 | 约 8 MB SQLite FTS 索引 |

查询示例：`kb --cwe CWE-89 --full-chain`、`kb --capec CAPEC-66`、`kb --wstg-category ATHN`、`kb --all-llm`（完整 CLI 见 `SKILL.md`）。

## 兼容性

- Claude Code
- Codex CLI
- agentskills.io 兼容运行时
- P5 worker 支持 Cursor CLI `agent` 与 `opencode`

## 安全提示

- 不要提交填写过的 `config.toml`、`.env` 或模型凭据。`.env` 已被 git 忽略；Docker 镜像要求只读挂载 `opencode` 凭据。
- Gate B 会基于 Origin 构建实验环境。请只对你有权构建和测试的代码运行 check-mate。
- 生成的报告和 `.phase_working/` 可能包含敏感漏洞细节，请按机密信息处理。

## 相关链接

- [CHANGELOG.md](CHANGELOG.md)
- [SKILL.md](SKILL.md)
- [WORKFLOW.md](WORKFLOW.md)
- [fact-graph/README.md](fact-graph/README.md)
- [Dockerfile](Dockerfile)

## 许可证

BSD-3-Clause，见 [LICENSE](LICENSE)。
