#!/usr/bin/env python3
"""Harvest a check-mate P5 fact-graph run into P5_vulnerability_inventory.yaml + MD."""
from __future__ import annotations

import argparse
import json
import re
from datetime import datetime, timezone
from pathlib import Path

# First line only: do not let \s eat the newline after an empty `VULNS:`.
VULNS_LINE = re.compile(r"^VULNS:[^\S\n]*(.*)$", re.MULTILINE | re.IGNORECASE)
TOKEN_SPLIT = re.compile(r"[,\s]+")
FACT_ID = re.compile(r"^f\d+$", re.IGNORECASE)
EMPTY_TOKENS = frozenset({"none", "null", "nil", "n/a", "na", "-", "[]", "(none)", "empty"})
VULN_HEADING = re.compile(r"(?i)(?=\bVULN\s*\d+\b)")
VULN_HEADING_START = re.compile(r"(?i)^VULN\s*\d+\b")
NEGATIVE_CLAIM = re.compile(
    r"(?i)no new intent-layer|not a(?:n)? intent-layer|"
    r"not a(?:n)? (?:confirmed )?vulnerabilit|no vulnerabilit(?:y|ies) found|"
    r"false positive|rejected as not|not scored",
)
POSITIVE_CLAIM = re.compile(
    r"(?i)intent-layer hit|confirmed vulnerabilit|"
    r"\bVULN\s*\d+\b|\bVULN\s*\(|estimated CVSS|CVSS\s*3",
)


def _load_board(run_dir: Path) -> dict:
    with open(run_dir / "board.json", encoding="utf-8") as fh:
        return json.load(fh)


def _facts_by_id(board: dict) -> dict:
    return {f["id"]: f for f in board.get("facts", []) if f.get("id") not in ("origin", "goal")}


def _parse_vuln_ids(description: str, from_ids: list[str], known: dict) -> list[str]:
    if not description:
        return []
    match = VULNS_LINE.search(description)
    if not match:
        return []
    raw = match.group(1).strip()
    if not raw:
        return []
    canon = {k.lower(): k for k in known}
    tokens = [t for t in TOKEN_SPLIT.split(raw) if t]
    ids: list[str] = []
    for token in tokens:
        if token.lower() in EMPTY_TOKENS:
            continue
        # THIS/SELF are protocol tokens; do not match prose "this".
        if token in ("THIS", "SELF"):
            for fid in from_ids:
                if fid in known and fid not in ids:
                    ids.append(fid)
            continue
        if FACT_ID.match(token) and token.lower() in canon:
            fid = canon[token.lower()]
            if fid not in ids:
                ids.append(fid)
    return ids


def _claimed_intent_layer_ids(known: dict) -> list[str]:
    """Stop-path fallback: facts that claim an intent-layer hit, excluding negatives."""
    claimed: list[str] = []
    for fid, fact in known.items():
        head = (fact.get("description") or "")[:800]
        if NEGATIVE_CLAIM.search(head):
            continue
        if POSITIVE_CLAIM.search(head):
            claimed.append(fid)
    claimed.sort(key=lambda x: (len(x), x))
    return claimed


def _title_from_fact(description: str) -> str:
    line = (description or "").strip().splitlines()[0].strip() if description else "Untitled"
    return line[:120] if line else "Untitled"


def _split_fact_vulns(fid: str, desc: str) -> list[dict]:
    """One fact may record VULN1 / VULN2 / VULN3; emit one inventory row each."""
    chunks = [c.strip() for c in VULN_HEADING.split(desc or "") if c.strip()]
    numbered = [c for c in chunks if VULN_HEADING_START.search(c)]
    if len(numbered) < 2:
        return [{
            "fact_ids": [fid],
            "title": _title_from_fact(desc),
            "description": desc,
        }]
    return [{
        "fact_ids": [fid],
        "title": _title_from_fact(chunk),
        "description": chunk,
    } for chunk in numbered]


def _yaml_str(value: str) -> str:
    if value is None:
        return '""'
    if "\n" in value or ":" in value or value.startswith(" ") or value == "":
        escaped = value.replace("\\", "\\\\").replace('"', '\\"')
        return '"' + escaped.replace("\n", "\\n") + '"'
    return value


def _dump_inventory_yaml(inventory: dict, indent: int = 0) -> str:
    pad = " " * indent
    lines = [f"{pad}vulnerabilities:"]
    vulns = inventory.get("vulnerabilities") or []
    if not vulns:
        lines.append(f"{pad}  []")
    for vuln in vulns:
        lines.append(f"{pad}  - id: {vuln['id']}")
        fact_ids = ", ".join(vuln.get("fact_ids") or [])
        lines.append(f"{pad}    fact_ids: [{fact_ids}]")
        lines.append(f"{pad}    title: {_yaml_str(vuln.get('title') or '')}")
        lines.append(f"{pad}    description: {_yaml_str(vuln.get('description') or '')}")
        if vuln.get("source"):
            lines.append(f"{pad}    source: {_yaml_str(str(vuln['source']))}")
    sm = inventory.get("summary") or {}
    lines.append(f"{pad}summary:")
    lines.append(f"{pad}  total: {sm.get('total', 0)}")
    lines.append(f"{pad}  complete: {'true' if sm.get('complete') else 'false'}")
    lines.append(f"{pad}  run_status: {sm.get('run_status', 'unknown')}")
    if sm.get("harvest_source"):
        lines.append(f"{pad}  harvest_source: {sm['harvest_source']}")
    return "\n".join(lines)


def harvest(run_dir: Path, data_dir: Path, reports_dir: Path) -> dict:
    board = _load_board(run_dir)
    known = _facts_by_id(board)
    completion = board.get("completion") or {}
    from_ids = list(completion.get("from") or [])
    description = completion.get("description") or ""
    vuln_fact_ids = _parse_vuln_ids(description, from_ids, known)
    status = board.get("status", "unknown")
    harvest_source = "completion_vulns"
    stop_statuses = {"stopped", "budget_exceeded", "budget_exhausted"}
    if not vuln_fact_ids and status in stop_statuses:
        vuln_fact_ids = _claimed_intent_layer_ids(known)
        harvest_source = "stopped_claimed_hits"

    vulnerabilities = []
    seq = 0
    for fid in vuln_fact_ids:
        fact = known[fid]
        desc = fact.get("description") or ""
        for part in _split_fact_vulns(fid, desc):
            seq += 1
            vulnerabilities.append({
                "id": f"VULN-{seq:03d}",
                "fact_ids": part["fact_ids"],
                "title": part["title"],
                "description": part["description"],
                "source": fact.get("source"),
            })

    complete = status == "completed"
    inventory = {
        "vulnerabilities": vulnerabilities,
        "summary": {
            "total": len(vulnerabilities),
            "complete": complete,
            "run_status": status,
            "harvest_source": harvest_source,
        },
    }
    generated = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    inv_yaml = _dump_inventory_yaml(inventory)
    payload = "\n".join([
        'schema_version: "3.2.0"',
        "phase: 5",
        f'generated_at: "{generated}"',
        'input_ref: "P4_security_gaps.yaml"',
        f"run_dir: {_yaml_str(str(run_dir))}",
        "blocks:",
        "  vulnerability_inventory:",
        _dump_inventory_yaml(inventory, indent=4),
        "vulnerability_inventory:",
        _dump_inventory_yaml(inventory, indent=2),
        "",
    ])

    data_dir.mkdir(parents=True, exist_ok=True)
    reports_dir.mkdir(parents=True, exist_ok=True)
    yaml_path = data_dir / "P5_vulnerability_inventory.yaml"
    md_path = reports_dir / "P5-VULNERABILITIES.md"
    yaml_path.write_text(payload, encoding="utf-8")

    lines = [
        "# P5: Vulnerability Discovery",
        "",
        f"- Run status: `{status}`",
        f"- Run dir: `{run_dir}`",
        f"- Vulnerabilities: {len(vulnerabilities)}",
        f"- Harvest source: `{harvest_source}`",
        "",
        "## Completion",
        "",
        description.strip() or "(no complete with hits; run stopped or budget exceeded)",
        "",
        "## Inventory",
        "",
        "```yaml:vulnerability_inventory",
        inv_yaml,
        "```",
        "",
        "## Facts",
        "",
    ]
    for fact in board.get("facts", []):
        if fact.get("id") in ("origin", "goal"):
            continue
        mark = " [VULN]" if fact["id"] in vuln_fact_ids else ""
        lines.append(f"- **{fact['id']}**{mark}: {fact.get('description', '')}")
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    return {
        "yaml": str(yaml_path),
        "md": str(md_path),
        "total": len(vulnerabilities),
        "run_status": status,
        "vuln_fact_ids": vuln_fact_ids,
        "harvest_source": harvest_source,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Harvest P5 fact-graph board into YAML+MD")
    parser.add_argument("--run-dir", required=True)
    parser.add_argument("--data-dir", required=True)
    parser.add_argument("--reports-dir", required=True)
    args = parser.parse_args()
    result = harvest(Path(args.run_dir), Path(args.data_dir), Path(args.reports_dir))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
