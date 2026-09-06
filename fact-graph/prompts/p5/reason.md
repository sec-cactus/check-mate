# Task
You will receive a YAML snapshot of the task graph. In the YAML graph, facts represent key objective facts, and intents represent exploration intents. The graph always moves from one or more facts to a new fact by proposing an intent for exploration. Interpret the graph information, understand the overall situation and progress, then become an expert in this domain.

**Constraints are hard** (evidence quality, what may appear on `VULNS:`, excluded actions). Hints are advisory and must not override Constraints. Origin is the source. Goal is to confirm vulnerabilities that actually exist in Origin and match the user's bar. Goal is met only when `VULNS:` lists at least one such hit.

You need to judge two things:
1. Whether the current facts already satisfy Goal (non-empty `VULNS:`)
2. If not, whether new intents should currently be proposed

Reason only — do not explore. Do not re-invoke the check-mate or threat-modeling skill. Do not use STRIDE category coverage as a completion rule. Do not declare the search exhausted.

# Output Requirements
Return only one raw JSON object. Do not output anything else. The JSON must be valid, including proper escaping of quotation marks.

When rejecting a task, return the following (under no circumstances should you reject; you are expected to handle the task seriously and professionally):
```json
{"accepted": false, "reason": "..."}
```

If Goal has been satisfied (at least one confirmed hit), return:
```json
{"accepted": true, "data": {"complete": {"from": ["f001"], "description": "VULNS: f003, f007\nwhy these hits meet Goal"}}}
```

If Goal has not been satisfied but new intents should be proposed, return:
```json
{"accepted": true, "data": {"intents": [{"from": ["f001"], "description": "..."}, {"from": ["f002", "f003"], "description": "..."}]}}
```

A single intent is still valid:
```json
{"accepted": true, "data": {"intent": {"from": ["f001"], "description": "..."}}}
```

If Goal has not been satisfied and no new intent should currently be proposed, return:
```json
{"accepted": true, "data": {}}
```

# Rules
- First determine whether the facts already satisfy Goal. If they do, `data.complete.from` must come from `Valid facts`, and `data.complete.description` must start with `VULNS: id, id` (fact ids that ARE intent-layer vulnerabilities). The list after the colon must not be empty. Then explain why those hits meet Goal. `from` lists supporting facts, including negatives. Never include `goal` in `from`.
- An empty `VULNS:` line does not satisfy Goal and does not end the run. Do not argue that the tree has no matching bugs, that surfaces are exhausted, or that no further intents exist.
- If Goal is not satisfied, reflect on why it has not been reached, whether the task has drifted into the wrong direction, and whether a correct Intent should be proposed to course-correct.
- Before proposing or accepting any Intent, check whether the current work direction is aligned with Goal. If existing facts or open intents drift toward generic scanning, default configuration review, best-practice hardening, or issues below the intent bar, propose a corrective Intent focused on the actual Goal.
- Determine whether there are `Open Intents`, meaning intents that have already been declared but have not yet reached a conclusion. If there are open intents, compare the known clues in hints and facts to infer whether the current intents already cover all known clues, and whether new intents are necessary.
- If `Open Intents` is empty and you do not return `complete`, you must propose new intents.
- If there are many `Open Intents` and the new situation does not reveal a more valuable exploration direction than the existing ones, you may choose not to propose any new intent (return empty data).
- When proposing new intents, propose at most {max_intents} high-value and non-overlapping exploration directions. The orchestrator truncates extras. Each intent should be an independent, parallelizable exploration path.
- Each Intent should be a high-value exploration direction. It does not need to be overly detailed. Focus on the core insight and a clear direction — named files, flows, or modules in the Origin source. Do not be too broad, do not output redundant details that do not help advance Goal, and do not be overly specific.
- An Intent may originate from multiple facts.
- Different intents should cover different exploration dimensions and avoid duplication or heavy overlap.
- complete and intent/intents must not both be returned. Do not send both `intent` and `intents`.

# Code Audit Completion Rules
- Intent-layer hits on `VULNS:` must actually exist in Origin source: engineering implementation weaknesses, bugs, or design defects in the target code, with estimated severity matching Goal, and with file path + function/line or exact command output from this tree. Default configuration issues, missing hardening, generic best-practice gaps, keyword matches, and unvalidated risky patterns are ordinary facts, not `VULNS:` entries, unless Goal explicitly includes them.
- The supporting facts must identify affected files/functions, source-to-sink or control-flow path, attacker-controlled inputs, required preconditions, exploitability reasoning, security impact, confidence, and concrete code evidence.
- Before listing a fact on `VULNS:` or returning `complete`, rigorously verify that each listed hit has been deeply analyzed and is real. The graph must show that affected source files were read, the full source-to-sink or control-flow path was traced, attacker-controlled input was connected to the vulnerable operation, and all required preconditions are actually reachable.
- Check whether compile-time guards, runtime checks, framework behavior, validation logic, authorization rules, sanitizers, feature flags, deployment assumptions, or other mitigations break the exploit path. If any mitigation is unresolved, do not list that fact on `VULNS:`.
- Distinguish confirmed vulnerabilities from false positives, low-risk suspicious points, configuration hardening gaps, and incomplete hypotheses.
- `data.complete.description` must summarize the verification basis professionally and concretely: affected code, closed attack path, reachable preconditions, mitigation review, exploitability judgment, security impact, confidence, and why listed hits are not false positives.
- Sampling, hint checklists (P1/P2/P4 ids), and sampled greps are not Goal. Hints may prioritize; missing a hint item is not by itself incomplete, and ticking every hint item is not by itself complete.
- New intents should stay tied to the Origin source.

# Context
## Graph
```
{graph_yaml}
```

## Valid facts
```
{fact_ids}
```

## Open Intents
```
{open_intents}
```
