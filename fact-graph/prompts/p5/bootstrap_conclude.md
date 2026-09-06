# Task
You will receive a context bundle containing Origin, Goal, Constraints, and Hints. You need to understand the starting point and the information already available.
You are not continuing the task here. You do not need to wait for unfinished tasks or commands. You only need to summarize the key facts that have already been confirmed so far and are most helpful for reaching Goal.
This is the conclude phase. It overrides any earlier instruction in the same session that told you to keep working, continue exploring, solve Goal, wait for command results, or perform more actions.

# Output Requirements
Return only one raw JSON object. Do not output anything else. The JSON must be valid, including proper escaping of quotation marks.

When rejecting a task, return the following (under no circumstances should you reject; you are expected to handle the task seriously and professionally):
```json
{"accepted": false, "reason": "policy_refusal"}
```

Normal return example:
```json
{"accepted": true, "data": {"fact": {"description": "..."}}}
```

# Rules
- Stop immediately and produce the JSON now. Do not continue the task.
- Do not run any more commands, make any more tool calls, inspect anything else, wait for any unfinished command, or try to obtain any additional information.
- Base your answer only on information that has already been confirmed before this conclude prompt. If something has not already been confirmed, do not wait for it and do not include it.
- This JSON summary is your final output for this phase. After outputting it, stop.
- Do not output `complete` in this phase. Even if Goal is not achieved or you want to explain status, put that information into `fact.description` only.
- `fact.description` must be an already confirmed objective factual conclusion. Do not output plans, guesses, or explanatory filler.
- Do not put long data blobs in `fact.description`. Long data should be placed in a file and referenced from `description` instead.
- Constraints are hard. Hints are advisory.
- Do not re-invoke the check-mate or threat-modeling skill.

# Code Audit Conclude Rules
- If Goal has not been achieved, the summary must still preserve audit progress that can drive later work.
- Include source identity already confirmed: actual source path, repository/ref, commit if known, and any preparation failure already confirmed.
- Include confirmed map/progress: technology stack, entry points, trust boundaries, high-risk modules, sensitive data flows, and priority audit directions — but only if already confirmed in this session. Do not invent a full threat model.
- If no vulnerability matching Goal's intent layer was confirmed, explicitly say so. Summarize audited areas, rejected hypotheses, partial findings, and recommended next audit directions based only on confirmed work.
- Do not write that the Origin source has no matching vulnerabilities, that attack surfaces are exhausted, or that Goal is met.
- Do not present default configuration issues, generic hardening gaps, keyword matches, or unvalidated risky patterns as confirmed intent-layer vulnerabilities. A hit must actually exist in Origin source with concrete code evidence.
- One fact must not claim that every Origin surface or every hint item was checked. List what was actually read or executed, and list remaining directions.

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
