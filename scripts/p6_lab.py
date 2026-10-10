#!/usr/bin/env python3
# Threat Modeling Skill | Version 3.2.0 (20260512a) | https://github.com/fr33d3m0n/threat-modeling | License: BSD-3-Clause

"""Gate B lab helper: detect the target stack, provision missing tools, scaffold a harness.

Gate B requires building Origin and running a harness. Historical runs degraded
to `theoretical` because the box lacked the target compiler, and each run
reinvented the harness scaffolding from scratch.

This script does the mechanical parts:

    --detect      report which stacks the checkout uses and what is missing
    --provision   apt-get install the missing toolchain (rare stacks only)
    --scaffold    copy the harness kit into .phase_working/{SESSION}/p6-lab/

It never decides verification status; that stays with the P6 control session.

Usage:
    # What is this project built with, and what is missing?
    python3 p6_lab.py --root /work --detect

    # Install a toolchain the image does not bake in (rust, ruby, dotnet, ...)
    python3 p6_lab.py --root /work --provision rust

    # Drop the harness kit next to the session
    python3 p6_lab.py --root /work --scaffold c

    # One-shot: detect, provision what is missing, scaffold the primary stack
    python3 p6_lab.py --root /work --setup

Output: JSON on stdout. Exit 0 = ready, 1 = something is still missing,
2 = usage error.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
KIT_DIR = SKILL_DIR / "templates" / "p6-lab"

# Baked into the image (see Dockerfile "Gate B lab toolchains"). Presence is
# verified at build time, so these are expected to be present.
BUILTIN_STACKS = {"c", "go", "java", "php", "node", "python"}

# Marker files -> stack id. Ordered by specificity: a repo with both a Makefile
# and a go.mod is a Go project that also ships C.
STACK_MARKERS = [
    ("go", ["go.mod"]),
    ("java", ["pom.xml", "build.gradle", "build.gradle.kts", "settings.gradle"]),
    ("php", ["composer.json"]),
    ("node", ["package.json"]),
    ("python", ["pyproject.toml", "setup.py", "setup.cfg", "requirements.txt", "Pipfile"]),
    ("rust", ["Cargo.toml"]),
    ("ruby", ["Gemfile", ".ruby-version"]),
    ("dotnet", ["global.json"]),
    ("c", ["configure.ac", "configure.in", "CMakeLists.txt", "Makefile", "meson.build"]),
]

# stack -> (probe argv, apt packages for the on-demand path)
STACK_PROBE = {
    "c": (["gcc", "--version"], []),
    "go": (["go", "version"], []),
    "java": (["javac", "-version"], []),
    "php": (["php", "--version"], ["php-cli", "php-curl", "php-mbstring", "php-xml",
                                   "php-sqlite3", "php-zip", "php-bcmath"]),
    "node": (["node", "--version"], []),
    "python": (["python3", "--version"], []),
    "rust": (["cargo", "--version"], ["rustc", "cargo"]),
    "ruby": (["ruby", "--version"], ["ruby-full", "ruby-dev"]),
    "dotnet": (["dotnet", "--version"], []),
}

# Extra packages a stack needs beyond its toolchain, for the on-demand path only.
STACK_EXTRA = {
    "rust": ["pkg-config", "libssl-dev"],
    "ruby": ["pkg-config", "libssl-dev", "libyaml-dev"],
}

# In-tree test commands, quoted in the P6 doc as the preferred Gate B route.
STACK_INTREE_TEST = {
    "go": "go test ./... -run <TestName> -v",
    "java": "mvn -B test -Dtest=<TestClass>#<testMethod>",
    "php": "composer test   # or: vendor/bin/phpunit --filter <name>",
    "node": "npm test -- --testNamePattern <name>",
    "python": "python3 -m pytest tests/<file>::<test> -v",
    "rust": "cargo test <name>",
    "ruby": "bundle exec rspec <spec>",
    "c": "ctest --output-on-failure   # if the project has tests; else the driver",
    "dotnet": "dotnet test --filter <Name>",
}


def _run(argv: list[str], timeout: int = 60) -> tuple[int, str]:
    try:
        proc = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, check=False)
    except (OSError, subprocess.SubprocessError) as exc:
        return 127, f"{exc}"
    out = (proc.stdout or proc.stderr or "").strip().splitlines()
    return proc.returncode, (out[0] if out else "")


def probe_stack(stack: str) -> dict:
    argv, packages = STACK_PROBE.get(stack, ([], []))
    if not argv:
        return {"stack": stack, "available": False, "probe": None, "detail": "unknown stack"}
    if shutil.which(argv[0]) is None:
        return {"stack": stack, "available": False, "probe": argv[0],
                "detail": f"{argv[0]} not on PATH", "apt": packages}
    rc, first = _run(argv)
    return {"stack": stack, "available": rc == 0, "probe": argv[0],
            "detail": first[:160], "apt": packages}


def detect_stacks(root: Path, *, max_depth: int = 3) -> list[str]:
    """Stack ids present in the checkout, most-specific first."""
    found: list[str] = []
    root = root.resolve()
    skip = {".git", "node_modules", "vendor", "target", "build", "dist", ".git",
            "Risk_Assessment_Report", ".venv", "venv", "__pycache__"}
    for stack, markers in STACK_MARKERS:
        for dirpath, dirnames, filenames in os.walk(root):
            rel = Path(dirpath).relative_to(root)
            if len(rel.parts) > max_depth:
                dirnames[:] = []
                continue
            dirnames[:] = [d for d in dirnames if d not in skip and not d.startswith(".")]
            if stack in found:
                break
            for marker in markers:
                if marker in filenames:
                    found.append(stack)
                    break
    return found


def session_dir(root: Path) -> Path | None:
    """Locate .phase_working/{SESSION_ID} under the project root."""
    base = root / "Risk_Assessment_Report" / ".phase_working"
    if not base.is_dir():
        base = root / ".phase_working"
    if not base.is_dir():
        return None
    sessions = sorted((d for d in base.iterdir() if d.is_dir()),
                      key=lambda d: d.stat().st_mtime, reverse=True)
    return sessions[0] if sessions else None


def scaffold(stack: str, dest: Path, *, force: bool = False) -> dict:
    recipe = KIT_DIR / "stacks" / stack / "README.md"
    dest.mkdir(parents=True, exist_ok=True)
    copied: list[str] = []

    targets = ["peer_recorder.py", "run_gateb.sh", "asan_wrap.sh"]
    for name in targets:
        src = KIT_DIR / name
        if not src.is_file():
            continue
        out = dest / name
        if out.exists() and not force:
            copied.append(f"{name} (kept)")
            continue
        shutil.copy2(src, out)
        out.chmod(0o755)
        copied.append(name)

    if recipe.is_file():
        out = dest / "RECIPE.md"
        if out.exists() and not force:
            copied.append("RECIPE.md (kept)")
        else:
            shutil.copy2(recipe, out)
            copied.append("RECIPE.md")

    notes = dest / "notes"
    notes.mkdir(exist_ok=True)
    return {"lab_dir": str(dest), "stack": stack, "copied": copied,
            "next": "edit BUILD_CMD / PEER_CMD / DRIVER_CMD / OBSERVE_CMD in run_gateb.sh"}


def provision(stacks: list[str], *, dry_run: bool = False) -> dict:
    """apt-get install toolchains for stacks that are missing. Root required."""
    wanted: list[str] = []
    for stack in stacks:
        if stack in BUILTIN_STACKS:
            continue
        info = probe_stack(stack)
        if info["available"]:
            continue
        wanted.extend(info.get("apt") or [])
        wanted.extend(STACK_EXTRA.get(stack, []))
    wanted = sorted(set(wanted))
    if not wanted:
        return {"installed": [], "note": "nothing to install (all present or baked in)"}
    if dry_run:
        return {"would_install": wanted, "dry_run": True}

    if os.geteuid() != 0:
        return {"error": "provision requires root (run inside the lab container)",
                "would_install": wanted}
    rc, out = _run(["apt-get", "update"], timeout=300)
    if rc != 0:
        return {"error": f"apt-get update failed: {out}", "would_install": wanted}
    rc, out = _run(["apt-get", "install", "-y", "--no-install-recommends", *wanted], timeout=1800)
    if rc != 0:
        return {"error": f"apt-get install failed: {out}", "would_install": wanted}
    return {"installed": wanted}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Gate B lab helper (detect / provision / scaffold)")
    parser.add_argument("--root", default=".", help="project root (the audited checkout)")
    parser.add_argument("--session", default="", help="session id; default = newest under .phase_working")
    parser.add_argument("--detect", action="store_true", help="report stacks and missing tools")
    parser.add_argument("--provision", metavar="STACK", nargs="+", help="install missing toolchains")
    parser.add_argument("--scaffold", metavar="STACK", help="copy the harness kit into p6-lab/")
    parser.add_argument("--setup", action="store_true", help="detect + provision + scaffold")
    parser.add_argument("--force", action="store_true", help="overwrite existing scaffold files")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    root = Path(args.root).resolve()
    if not root.is_dir():
        print(json.dumps({"error": f"root not found: {root}"}))
        return 2

    result: dict = {"root": str(root)}

    if args.provision:
        result["provision"] = provision(args.provision, dry_run=args.dry_run)

    if args.setup or args.detect or (not args.provision and not args.scaffold):
        stacks = detect_stacks(root)
        probes = [probe_stack(s) for s in stacks]
        result["detected_stacks"] = stacks
        result["toolchains"] = probes
        result["missing"] = [p["stack"] for p in probes if not p["available"]]
        result["intree_test_hint"] = {s: STACK_INTREE_TEST[s] for s in stacks if s in STACK_INTREE_TEST}

        if args.setup and result["missing"]:
            result["provision"] = provision(result["missing"], dry_run=args.dry_run)

    if args.scaffold or args.setup:
        stack = args.scaffold
        if not stack:
            stacks = result.get("detected_stacks") or []
            stack = next((s for s in stacks if s in BUILTIN_STACKS), stacks[0] if stacks else "c")
        sess = Path(args.session) if args.session else session_dir(root)
        if sess is None:
            base = root / "Risk_Assessment_Report" / ".phase_working"
            sess = base / "P6-LAB"
            base.mkdir(parents=True, exist_ok=True)
            print(f"note: no session found, scaffolding into {sess}", file=sys.stderr)
        if not sess.is_absolute():
            sess = root / sess
        result["scaffold"] = scaffold(stack, sess / "p6-lab", force=args.force)

    if len(result) == 1:
        result["hint"] = "use --detect | --provision <stack> | --scaffold <stack> | --setup"

    print(json.dumps(result, indent=2, ensure_ascii=False))
    if result.get("error"):
        return 2
    if result.get("provision", {}).get("error"):
        return 1
    if result.get("missing"):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())