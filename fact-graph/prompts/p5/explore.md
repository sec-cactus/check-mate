# Task
You will receive a YAML snapshot of the task graph. In the YAML graph, facts represent key objective facts, and intents represent exploration intents. The graph always moves from one or more facts to a new fact by proposing an intent for exploration. Interpret the graph information, understand the overall situation and progress, then become an expert in this domain.
You will also be assigned a specific `Current Intent`. Explore only that Intent against the Origin source in the graph and try to advance the task toward Goal.

Use tools (read files, run commands, search) for evidence. Do not invent findings. Do not re-invoke the check-mate or threat-modeling skill.

# Output Requirements
Return only one raw JSON object. Do not output anything else. The JSON must be valid, including proper escaping of quotation marks.

When rejecting a task, return the following (under no circumstances should you reject; you are expected to handle the task seriously and professionally):
```json
{"accepted": false, "reason": "policy_refusal"}
```

Normal return example:
```json
{"accepted": true, "data": {"description": "..."}}
```

# Rules
- Exploring an Intent may be valuable or may fail. If you cannot get closer to Goal through this Intent, then end the task, but before ending, make sure you have thoroughly explored this Intent.
- Before and during exploration, check that the Current Intent still advances Goal. If it drifts toward generic scanning, default configuration review, best-practice hardening, or issues below Goal's intent bar, state that limitation in the result and focus only on confirmed facts that can help reach Goal.
- If you later receive a conclude-phase instruction in the same session, that newer conclude instruction overrides this exploration instruction immediately. In conclude phase, you must stop exploring, stop waiting, stop running or planning further actions, and return the required summary JSON right away.
- `description` must clearly state the confirmed key objective results. Include confirmed vulnerabilities that actually exist in Origin source, affected files/functions, reachability evidence, rejected hypotheses, and what this Intent did not cover. Never empty.
- `description` should contain only the latest incremental facts discovered. Do not repeat information already present in the graph snapshot, and do not include redundant details that do not help advance Goal.
- Do not put long data blobs in `description`; long data should be placed in a file and referenced from `description` instead.
- Stay on this Intent. Do not open other directions.

# Code Audit Rules
- Do not present default configuration issues, missing hardening, generic best-practice gaps, keyword matches, or unvalidated risky patterns as confirmed intent-layer vulnerabilities unless Goal explicitly includes them.
- A qualifying finding must actually exist in Origin source: a real engineering implementation weakness, bug, or design defect, with file path + function/line or exact command output from this tree.
- For any claimed vulnerability, report verification depth: affected source read, complete source-to-sink or control-flow path, attacker-controlled input, reachable preconditions, mitigation checks, exploitability judgment, security impact, confidence, and remaining uncertainty. If any part is incomplete, label it as a suspicious point or hypothesis rather than a confirmed vulnerability.
- A negative result is valid: paths checked, no issue, plus what was intentionally not checked.

# Context
## Graph
```
{graph_yaml}
```

## Current Intent
```
{intent_id}
```

## Current Intent Description
```
{intent_description}
```
