#!/usr/bin/env python3
"""Run a check-mate P5 fact-graph, harvest on every terminal, then start P6.

P5 may end as completed, stopped (SIGTERM / spawn-fail), budget_exceeded,
or an orchestrator crash. This wrapper always harvests what is on the board
and then launches a continuation agent for P6→P7→P8 so P6 does not depend
on the control session still being alive.

Workers still must not invoke check-mate. This process is the control
handoff, after workers have stopped.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import time
import tomllib
from datetime import datetime, timezone
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
ORCH_PY = SKILL_DIR / "fact-graph" / "scripts" / "orchestrator.py"
UI_PY = SKILL_DIR / "fact-graph" / "ui" / "serve.py"
HARVEST_PY = SKILL_DIR / "scripts" / "p5_harvest.py"
PHASE_DATA_PY = SKILL_DIR / "scripts" / "phase_data.py"
HANDOFF_TERMINAL = frozenset({"completed", "stopped", "budget_exceeded", "budget_exhausted"})
P6_TIMEOUT_DEFAULT = 172800  # 48h for P6 Gate B + P7 + P8


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def log(msg: str) -> None:
    print(f"[p5_run {now_iso()}] {msg}", flush=True)


def load_handoff(run_dir: Path) -> dict[str, str]:
    cfg_path = run_dir / "config.toml"
    if not cfg_path.is_file():
        return {}
    with open(cfg_path, "rb") as fh:
        raw = tomllib.load(fh)
    section = raw.get("handoff")
    if not isinstance(section, dict):
        return {}
    out = {
        "project_root": str(section.get("project_root") or "").strip(),
        "data_dir": str(section.get("data_dir") or "").strip(),
        "reports_dir": str(section.get("reports_dir") or "").strip(),
        "skill_dir": str(section.get("skill_dir") or "").strip() or str(SKILL_DIR),
    }
    if not out["project_root"] or not out["data_dir"] or not out["reports_dir"]:
        return {}
    return out


def read_json(path: Path) -> dict | None:
    if not path.is_file():
        return None
    try:
        obj = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return obj if isinstance(obj, dict) else None


def write_json(path: Path, payload: dict) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def handoff_ok(run_dir: Path) -> bool:
    payload = read_json(run_dir / "handoff.json")
    return bool(payload and payload.get("ok") is True)


def acquire_p6_lock(run_dir: Path) -> bool:
    """True if this process should spawn the P6 agent. False = another holder."""
    lock = run_dir / "p6_continue.lock"
    state = run_dir / "p6_continue.json"
    for _ in range(40):
        try:
            fd = os.open(str(lock), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, f"{os.getpid()}\n".encode())
            os.close(fd)
            return True
        except FileExistsError:
            existing = read_json(state)
            if existing and existing.get("status") == "done":
                return False
            pid = int((existing or {}).get("pid") or 0)
            if existing and existing.get("status") == "started" and pid_alive(pid):
                return False
            holder = 0
            try:
                holder = int((lock.read_text(encoding="utf-8") or "0").strip().split()[0])
            except (ValueError, OSError):
                holder = 0
            if holder == os.getpid():
                return False
            if holder and pid_alive(holder):
                time.sleep(0.25)
                continue
            try:
                lock.unlink()
            except OSError:
                time.sleep(0.1)
    return False


def pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def mark_board_stopped_if_active(run_dir: Path) -> str:
    board_path = run_dir / "board.json"
    board = read_json(board_path)
    if not board:
        return "unknown"
    status = str(board.get("status") or "unknown")
    if status == "active":
        board["status"] = "stopped"
        write_json(board_path, board)
        log("board 仍为 active（编排器异常退出），标为 stopped 后 harvest")
        return "stopped"
    return status


def ensure_handoff(run_dir: Path) -> dict:
    """Harvest + phase-end unless a successful handoff.json already exists."""
    cfg = load_handoff(run_dir)
    payload: dict = {
        "at": now_iso(),
        "ok": False,
        "run_dir": str(run_dir),
        "next": "P6",
        "source": "p5_run.ensure_handoff",
    }
    if not cfg:
        payload["error"] = "no_handoff_config"
        write_json(run_dir / "handoff.json", payload)
        return payload
    payload["project_root"] = cfg["project_root"]
    inv = Path(cfg["data_dir"]) / "P5_vulnerability_inventory.yaml"
    if handoff_ok(run_dir) and inv.is_file():
        existing = read_json(run_dir / "handoff.json") or payload
        existing["source"] = existing.get("source") or "orchestrator"
        board = read_json(run_dir / "board.json") or {}
        existing.setdefault("run_status", board.get("status") or "stopped")
        log("handoff.json 已 ok, 跳过重复 harvest")
        return existing
    payload["run_status"] = mark_board_stopped_if_active(run_dir)
    try:
        harvest = subprocess.run(
            [
                sys.executable, str(HARVEST_PY),
                "--run-dir", str(run_dir),
                "--data-dir", cfg["data_dir"],
                "--reports-dir", cfg["reports_dir"],
            ],
            capture_output=True,
            text=True,
            timeout=120,
        )
        payload["harvest"] = {
            "returncode": harvest.returncode,
            "stdout": (harvest.stdout or "")[-4000:],
            "stderr": (harvest.stderr or "")[-4000:],
        }
        if harvest.returncode != 0:
            payload["error"] = "harvest_failed"
            write_json(run_dir / "handoff.json", payload)
            log(f"harvest 失败 exit={harvest.returncode}")
            return payload
        phase_end = subprocess.run(
            [
                sys.executable, str(PHASE_DATA_PY),
                "--phase-end", "--phase", "5",
                "--root", cfg["project_root"],
            ],
            capture_output=True,
            text=True,
            timeout=180,
        )
        payload["phase_end"] = {
            "returncode": phase_end.returncode,
            "stdout": (phase_end.stdout or "")[-8000:],
            "stderr": (phase_end.stderr or "")[-4000:],
        }
        if phase_end.returncode != 0:
            payload["error"] = "phase_end_failed"
            log(f"--phase-end 失败 exit={phase_end.returncode}")
        else:
            payload["ok"] = True
            log("P5 harvest + phase-end 完成 → P6")
        write_json(run_dir / "handoff.json", payload)
        return payload
    except Exception as exc:
        payload["error"] = str(exc)
        log(f"handoff 异常: {exc}")
        try:
            write_json(run_dir / "handoff.json", payload)
        except OSError:
            pass
        return payload


def p6_prompt(cfg: dict[str, str], run_dir: Path, run_status: str) -> str:
    skill = cfg["skill_dir"]
    root = cfg["project_root"]
    data = cfg["data_dir"]
    reports = cfg["reports_dir"]
    inv = str(Path(data) / "P5_vulnerability_inventory.yaml")
    return f"""You are the check-mate continuation after Phase 5. P5 is finished. Start P6 now.

Do not ask the user for confirmation. Do not restart P1–P5. Do not run fact-graph, orchestrator.py, or p5_run.py. Do not invoke /check-mate from scratch.

Environment:
- Skill root: {skill}
- Project root (cwd / --workspace): {root}
- P5 run dir: {run_dir}
- P5 run_status: {run_status}
- Session data: {data}
- Session reports: {reports}

P5 ended by completion, manual stop, wall-clock budget, spawn-fail, or an abnormal orchestrator exit. Inventory is at:
  {inv}
Zero vulnerabilities is valid if the run stopped without a hit. Use SKILL_PATH={skill} (also CLAUDE_SKILL_DIR).

Required:
1. Read {skill}/SKILL.md
2. Read {skill}/WORKFLOW.md
3. Read {skill}/phases/P6-RISK-VALIDATION.md
4. Set up the Gate B lab once, before validating any VULN:
   python3 {skill}/scripts/p6_lab.py --root {root} --setup
   This detects the target stack, installs any missing toolchain, and copies the harness kit
   (peer_recorder.py, run_gateb.sh, asan_wrap.sh, per-stack recipe) into the session p6-lab/.
   The compilers (gcc/clang/cmake, go, javac+maven, php+composer, node, python) and package
   mirrors are already in this image, so "no compiler for this stack" is NOT a pending reason.
   Prefer in-tree tests (go test / pytest / ctest / mvn test / composer test / npm test);
   write a custom driver only when no in-tree test reaches the sink. A missing toolchain is
   pending only after a real install attempt, with the command and stderr in prerequisites.
5. Execute P6 fully (Gate A then Gate B). Write YAML then MD under the session data/reports dirs. Run:
   python3 {skill}/scripts/phase_data.py --phase-end --phase 6 --root {root}
6. Then read {skill}/phases/P7-MITIGATION-PLANNING.md and complete P7 + --phase-end --phase 7.
7. Then read {skill}/phases/P8-REPORT-GENERATION.md and complete P8 + --phase-end --phase 8.

If {inv} is missing, run this first, then continue P6:
  python3 {skill}/scripts/p5_harvest.py --run-dir {run_dir} --data-dir {data} --reports-dir {reports}
  python3 {skill}/scripts/phase_data.py --phase-end --phase 5 --root {root}

Work only in {root}. No user checkpoint between P6, P7, and P8.
"""


def find_agent() -> tuple[str, str] | None:
    """Locate the agent CLI. Returns (command, kind) where kind is 'cursor' or 'opencode'."""
    found = shutil.which("agent")
    if found:
        return found, "cursor"
    fallback = Path.home() / ".local" / "bin" / "agent"
    if fallback.is_file() and os.access(fallback, os.X_OK):
        return str(fallback), "cursor"
    found = shutil.which("opencode")
    if found:
        return found, "opencode"
    return None


def spawn_p6(cfg: dict[str, str], run_dir: Path, run_status: str, timeout: float) -> dict:
    state_path = run_dir / "p6_continue.json"
    existing = read_json(state_path)
    if existing and existing.get("status") == "done":
        log("P6 continuation 已完成, 不重复启动")
        return existing
    if existing and existing.get("status") == "started":
        pid = int(existing.get("pid") or 0)
        if pid_alive(pid):
            log(f"P6 continuation 已在运行 pid={pid}, 等待它结束")
            return _wait_existing_p6(existing, timeout, state_path)

    if not acquire_p6_lock(run_dir):
        existing = read_json(state_path) or existing
        if existing and existing.get("status") == "done":
            return existing
        if existing and int(existing.get("pid") or 0):
            log("未拿到 P6 lock, 等待已有 continuation")
            return _wait_existing_p6(existing, timeout, state_path)
        return existing or {"status": "failed", "error": "p6_lock_busy"}

    found = find_agent()
    if not found:
        payload = {
            "at": now_iso(),
            "status": "failed",
            "error": "agent CLI not found on PATH",
            "next": "P6",
        }
        write_json(state_path, payload)
        log("找不到 agent CLI, 无法自动启动 P6")
        try:
            (run_dir / "p6_continue.lock").unlink()
        except OSError:
            pass
        return payload

    agent, kind = found
    prompt_path = run_dir / "p6_continue_prompt.md"
    prompt_path.write_text(p6_prompt(cfg, run_dir, run_status), encoding="utf-8")
    short = (
        f"Read and follow {prompt_path} exactly. P5 is done. Start check-mate P6 now, "
        f"then P7 then P8. No confirmation. Do not restart P1-P5 or fact-graph."
    )
    log_path = run_dir / "p6_continue.log"
    if kind == "opencode":
        model = os.environ.get("OPENCODE_MODEL", "opencode-go/deepseek-v4-flash")
        cmd = [
            agent, "run", "-m", model, "--auto", "--dir", cfg["project_root"],
            "--", short,
        ]
    else:
        cmd = [
            agent, "-p", "--output-format", "text", "--trust",
            "--force", "--approve-mcps", "--sandbox", "disabled",
            "--workspace", cfg["project_root"],
            "--", short,
        ]
    # Cairn build_exec_process analog: kernel-enforced hard timeout on the agent.
    cmd = ["timeout", "-k", "10", f"{int(timeout)}s"] + cmd
    env = os.environ.copy()
    env["SKILL_PATH"] = cfg["skill_dir"]
    env["CLAUDE_SKILL_DIR"] = cfg["skill_dir"]
    if not env.get("CURSOR_API_KEY") and env.get("ANTHROPIC_AUTH_TOKEN"):
        env["CURSOR_API_KEY"] = env["ANTHROPIC_AUTH_TOKEN"]
    if not env.get("CURSOR_API_ENDPOINT") and env.get("ANTHROPIC_BASE_URL"):
        env["CURSOR_API_ENDPOINT"] = env["ANTHROPIC_BASE_URL"]

    log_fh = open(log_path, "ab")
    try:
        proc = subprocess.Popen(
            cmd,
            cwd=cfg["project_root"],
            env=env,
            stdout=log_fh,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
    except OSError as exc:
        log_fh.close()
        payload = {"at": now_iso(), "status": "failed", "error": f"spawn P6 agent: {exc}"}
        write_json(state_path, payload)
        log(f"启动 P6 agent 失败: {exc}")
        try:
            (run_dir / "p6_continue.lock").unlink()
        except OSError:
            pass
        return payload

    payload = {
        "at": now_iso(),
        "status": "started",
        "pid": proc.pid,
        "cmd": cmd[:6] + ["..."],
        "prompt": str(prompt_path),
        "log": str(log_path),
        "project_root": cfg["project_root"],
        "p5_run_status": run_status,
    }
    write_json(state_path, payload)
    WATCH.proc = proc
    log(f"P6_CONTINUE_STARTED pid={proc.pid} log={log_path}")
    print(f"P6_CONTINUE_STARTED pid={proc.pid}", flush=True)
    return _wait_p6_proc(proc, state_path, payload, timeout, log_fh)


def _wait_existing_p6(existing: dict, timeout: float, state_path: Path | None = None) -> dict:
    pid = int(existing.get("pid") or 0)
    deadline = time.monotonic() + timeout
    while pid_alive(pid) and time.monotonic() < deadline:
        time.sleep(5)
    if pid_alive(pid):
        # PIC: terminal failure instead of an indefinite "started".
        existing["status"] = "failed"
        existing["error"] = "wait_timeout"
        existing["ended_at"] = now_iso()
    else:
        existing["status"] = "done"
        existing["ended_at"] = now_iso()
    if state_path is not None:
        write_json(state_path, existing)
    return existing


def _wait_p6_proc(proc: subprocess.Popen, state_path: Path, payload: dict,
                  timeout: float, log_fh) -> dict:
    try:
        code = proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        log(f"P6 continuation 超过 {timeout:.0f}s, 发送 SIGTERM (不 SIGKILL)")
        try:
            os.killpg(proc.pid, signal.SIGTERM)
        except (ProcessLookupError, PermissionError, OSError):
            proc.send_signal(signal.SIGTERM)
        try:
            code = proc.wait(timeout=120)
        except subprocess.TimeoutExpired:
            # PIC: emit a TERMINAL state so the supervisor stops waiting.
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError, OSError):
                pass
            payload["status"] = "failed"
            payload["error"] = "p6_timeout_still_running"
            payload["pid"] = proc.pid
            payload["ended_at"] = now_iso()
            write_json(state_path, payload)
            log("P6 超时且不退出, 已 SIGKILL, 标记 failed")
            return payload
    finally:
        try:
            log_fh.close()
        except OSError:
            pass
    payload["exit_code"] = code
    payload["ended_at"] = now_iso()
    payload["status"] = "done" if code == 0 else "failed"
    write_json(state_path, payload)
    log(f"P6_CONTINUE_DONE status={payload['status']} exit={code}")
    print(f"P6_CONTINUE_DONE status={payload['status']} exit={code}", flush=True)
    return payload


class ChildWatch:
    def __init__(self) -> None:
        self.proc: subprocess.Popen | None = None

    def send_stop(self, *_args) -> None:
        proc = self.proc
        if proc is None or proc.poll() is not None:
            return
        log(f"转发 SIGTERM 给 pid={proc.pid} (drain, 不杀)")
        try:
            os.killpg(proc.pid, signal.SIGTERM)
        except (ProcessLookupError, PermissionError, OSError):
            try:
                proc.send_signal(signal.SIGTERM)
            except OSError:
                pass


WATCH = ChildWatch()


def _port_free(host: str, port: int) -> bool:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(("" if host in ("0.0.0.0", "::") else host, port))
        return True
    except OSError:
        return False
    finally:
        sock.close()


def _env_flag(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in {"1", "true", "yes", "on"}


def start_ui(run_root: Path, host: str, port: int) -> subprocess.Popen | None:
    if not UI_PY.is_file():
        log(f"找不到 UI: {UI_PY}")
        return None
    chosen = next((p for p in range(port, port + 10) if _port_free(host, p)), None)
    if chosen is None:
        log(f"端口 {port}-{port + 9} 均占用, 跳过 UI")
        return None
    proc = subprocess.Popen(
        [sys.executable, str(UI_PY), "--root", str(run_root),
         "--host", host, "--port", str(chosen)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    log(f"P5 UI http://{host}:{chosen}/ pid={proc.pid}")
    print(f"P5_UI http://{host}:{chosen}/", flush=True)
    return proc


def stop_ui(proc: subprocess.Popen | None) -> None:
    if proc is None or proc.poll() is not None:
        return
    log(f"停止 UI pid={proc.pid} (SIGTERM, 不杀)")
    try:
        os.killpg(proc.pid, signal.SIGTERM)
    except (ProcessLookupError, PermissionError, OSError):
        try:
            proc.send_signal(signal.SIGTERM)
        except OSError:
            return
    try:
        proc.wait(timeout=8)
    except subprocess.TimeoutExpired:
        log(f"UI pid={proc.pid} 未退出, 不 SIGKILL")


def should_skip_orchestrator(run_dir: Path) -> str | None:
    board = read_json(run_dir / "board.json") or {}
    status = str(board.get("status") or "")
    if status == "completed":
        return status
    if status in ("budget_exceeded", "budget_exhausted"):
        return status
    return None


def run_orchestrator(run_dir: Path) -> int:
    signal.signal(signal.SIGINT, WATCH.send_stop)
    signal.signal(signal.SIGTERM, WATCH.send_stop)
    cmd = [sys.executable, str(ORCH_PY), "run", "--run-dir", str(run_dir)]
    log("启动 orchestrator: " + " ".join(cmd))
    WATCH.proc = subprocess.Popen(cmd, cwd=str(run_dir.parent), start_new_session=True)
    code = WATCH.proc.wait()
    log(f"orchestrator 退出 code={code}")
    return code


def main() -> int:
    parser = argparse.ArgumentParser(description="P5 run + harvest + auto P6")
    parser.add_argument("--run-dir", required=True)
    parser.add_argument("--no-p6", action="store_true", help="只 harvest, 不启动 P6 agent")
    parser.add_argument("--p6-only", action="store_true",
                        help="跳过编排器, 只 harvest（若需要）并启动 P6")
    parser.add_argument("--p6-timeout", type=float, default=P6_TIMEOUT_DEFAULT)
    parser.add_argument("--no-ui", action="store_true", help="不启动 fact-graph UI")
    parser.add_argument("--ui-host", default="0.0.0.0")
    parser.add_argument("--ui-port", type=int, default=8720)
    args = parser.parse_args()
    run_dir = Path(args.run_dir).resolve()
    try:
        (run_dir / ".p5_run.pid").write_text(str(os.getpid()), encoding="utf-8")
    except OSError:
        pass
    if not (run_dir / "board.json").is_file():
        print(f"run-dir 缺少 board.json: {run_dir}", file=sys.stderr)
        return 1

    orch_code = 0
    ui_proc = None
    try:
        if not args.p6_only:
            if not ORCH_PY.is_file():
                print(f"找不到 orchestrator: {ORCH_PY}", file=sys.stderr)
                return 1
            skip = should_skip_orchestrator(run_dir)
            if skip:
                log(f"board 已是 {skip}, 跳过编排器, 直接 harvest/P6")
            else:
                if not (args.no_ui or _env_flag("FLAME_NO_P5_UI")):
                    ui_proc = start_ui(run_dir.parent, args.ui_host, args.ui_port)
                else:
                    log("跳过 fact-graph UI (--no-ui / FLAME_NO_P5_UI)")
                try:
                    orch_code = run_orchestrator(run_dir)
                except Exception as exc:
                    log(f"orchestrator 包装异常: {exc}")
                    orch_code = 1
    finally:
        stop_ui(ui_proc)

    payload = ensure_handoff(run_dir)
    run_status = str(payload.get("run_status") or "stopped")
    print(
        f"P5_HANDOFF_READY next=P6 status={run_status} ok={payload.get('ok')} "
        f"handoff={run_dir / 'handoff.json'}",
        flush=True,
    )

    cfg = load_handoff(run_dir)
    if args.no_p6:
        log("--no-p6, 不启动 continuation")
        return 0 if payload.get("ok") else 1
    if not cfg:
        log("无 [handoff], 跳过 P6 continuation")
        return 0 if orch_code == 0 else 1

    p6 = spawn_p6(cfg, run_dir, run_status, args.p6_timeout)
    if p6.get("status") == "failed":
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
