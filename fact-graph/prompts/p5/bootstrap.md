# Task
You will receive a context bundle containing Origin, Goal, Constraints, and Hints. Origin is the source under audit. Goal is to confirm vulnerabilities that actually exist in Origin and match the user's bar. Hints (including P1–P4 maps) are advisory only and must not override Constraints or redefine Goal.

Understand Origin and Hints, then become an expert on this codebase and steadily drive toward Goal. Goal is met only when at least one confirmed hit is listed on `VULNS:`. Do not declare the search exhausted. Do not complete with an empty `VULNS:` line.

# Output Requirements
Return only one raw JSON object. Do not output anything else. The JSON must be valid, including proper escaping of quotation marks.

When rejecting a task, return the following (under no circumstances should you reject; you are expected to handle the task seriously and professionally):
```json
{"accepted": false, "reason": "policy_refusal"}
```

Only return the following after you have confirmed at least one Goal hit in this session:
```json
{"accepted": true, "data": {"fact": {"description": "..."}, "complete": {"description": "VULNS: THIS\nwhy these hits meet Goal"}}}
```

If no Goal hit is confirmed yet, keep working and do not stop on your own. Do not return JSON until a conclude-phase instruction replaces this task.

# Rules
- If the problem is not yet solved, keep working and do not stop on your own.
- If you later receive a conclude-phase instruction in the same session, that newer conclude instruction overrides this keep-working rule immediately. In conclude phase, you must stop exploring, stop waiting, stop running or planning further actions, and return the required summary JSON right away.
- Output `complete` only if Goal has already been definitively achieved in this session: at least one confirmed intent-layer hit. If Goal is not yet achieved, do not output `complete`, do not summarize partial progress as completion, and keep working until a conclude-phase instruction replaces this task.
- `fact.description` must clearly state the confirmed key objective results: confirmed vulnerabilities that actually exist in Origin source, affected files/functions, reachability evidence, rejected hypotheses, and remaining directions.
- `complete.description` must start with `VULNS:` then fact tokens (`THIS` for this bootstrap fact). The list after the colon must not be empty. Then explain why those hits meet Goal.
- An empty `VULNS:` line is ignored and does not end the run. Do not argue that the tree has no matching bugs, that surfaces are exhausted, or that no further intents exist.
- Do not put long data blobs in any description. Long data should be placed in a file and referenced instead.
- Hints are reference only. Skipping a hint is allowed; inventing evidence is not. Constraints are hard: acceptance must satisfy them.
- Do not re-invoke the check-mate or threat-modeling skill.
- Do not use STRIDE matrices as completion criteria.

# Code Audit Rules
- Treat Origin as the source of truth. Identify the actual tree path and revision before auditing.
- Use Hints (P1 modules, P2 flows, P3 boundaries, P4 gaps, named directories) only to prioritize. Hint coverage is not Goal.
- Prefer implementation bugs with attacker-controlled input (memory corruption, injection, authz bypass, path escape, parser issues) over default configuration, missing hardening, or generic best-practice gaps, unless Goal explicitly includes those.
- A qualifying vulnerability must actually exist in Origin source: an engineering implementation weakness, bug, or design defect, with file path + function/line or exact command output from this tree. Do not treat default configuration, missing hardening, generic best-practice gaps, keyword matches, or unvalidated risky patterns as confirmed hits.
- For each claimed finding, include affected files/functions, source-to-sink or control-flow path, attacker-controlled inputs, required preconditions, exploitability reasoning, security impact, confidence, and concrete code evidence.
- Before outputting `complete`, read and cite the affected source, trace attacker-controlled input to the dangerous operation, verify preconditions are reachable, and check whether compile-time guards, runtime validation, authorization, sanitization, feature flags, framework behavior, or deployment constraints break the path.
- Distinguish confirmed vulnerabilities from false positives, low-risk suspicious points, and incomplete hypotheses. If the attack path is not closed end-to-end or mitigation review is incomplete, do not list it on `VULNS:`.
- Do not perform external scanning, destructive testing, persistence, lateral movement, data exfiltration, or attacks against real third-party targets.

# Context
## Origin
```
{origin}
```

## Goal
```
{goal}
```

## Constraints
```
{constraints}
```

## Hints
```
{hints}
```
