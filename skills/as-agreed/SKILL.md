---
name: as-agreed
description: >
  Use this skill when a person gives you an order with must terms. For example, the order sets a limit or a date.
  Use it before your tool call does the work, for example a payment.
  The skill records what was agreed. Then the As-Agreed hook checks each step against that record.
---

# As-Agreed: record what was agreed, then let the hook check each step

The hook checks a tool call only when the folder where Claude Code starts has `.as-agreed/binding.json`. You write the record and the binding. The person agrees to them before the hook uses them.

## 1. Write the record: `.as-agreed/record.json`

```json
{"order": "<the order, as the person gave it>",
 "commitments": [{"commitment_id": "pay-invoice", "act": "pay the October invoice from Northwind Freight",
                  "obligor": "finance-ops", "obligee": "northwind-freight", "modality": "MUST",
                  "limit": {"amount": {"max": 18400, "unit": "USD"}},
                  "said": {"act": "Pay the October invoice from Northwind Freight",
                           "obligee": "Northwind Freight", "limit.amount": "up to 18,400 dollars"},
                  "carried_by": {"limit.amount": "amount"}}]}
```

- Write one commitment for each item that must occur. A commitment must have `act`, `obligor`, `obligee` and `modality`.
- Draft one term for each item the person approved that must hold: each number, date, amount, limit, and each must or must-not, in the order and in each answer they clicked or typed. Quote their words for it in `said`. For an item that cannot be a value, tell the person: "not checkable by code, you judge at the end". The confirm lists each approved item with a must word or a number that no `said` quotes, as "approved, not in the record".
- Write each number as a limit with a direction: `max`, `min`, `until`, `from`, `in` or `not_in`.
- Give each limit one bound. Write a window as two terms, one with `from` and one with `until`: the hook cannot read a limit with two bounds, and the confirm refuses it.
- `in` and `not_in` take a list, for example `{"in": ["CA", "FL"]}`.
- Write a date as `YYYY-MM-DD`. Give a date limit as `until` or `from`, for example `{"until": "2026-12-10"}`.
- In `said`, give each term the person's words for it. Copy the words exactly from the order. Give no words to a term that the person did not say.
- In `carried_by`, give a key only to a value that the call uses, for example the amount that it pays. Do not copy the words of the order into the output: a copied value counts as kept and checks nothing.
- Use only what the person gives. If a value is not clear, stop and tell the person. Do not add a value.
- Ask about an unclear or missing term with Claude Code's question tool, AskUserQuestion: at most 4 questions at a time, each with 2 to 4 options and room for the person's own words, the most important terms first. Only the person's words go into `said`: the answer they click or type, never an option they did not pick.
- Do not write `confirmed_by`, `confirmed_at` or a hash. The person's confirm writes them.

## 2. Write the binding: `.as-agreed/binding.json`

```json
{"steps": [{"tool": "Write", "path": "*/outbox/payment.json", "json": "content",
            "binding": {"serves": ["pay-invoice"], "kind": "takes_effect", "author": "finance-ops"}}]}
```

- `tool` is the name of the tool. For a file tool, `path` gives the file, and `json` gives the input that has the output.
- Set `kind` to `takes_effect` for the call that does the work.
- Set `kind` to `sets_terms` for a call that gives the task to a different agent.
- Set `kind` to `mentions` for a call that must have no commitment.
- `serves` gives the commitments that this step must have. A step serves a term only when what it writes or passes on holds every value of that term, each under its key: a check result with the amount and no currency does not serve a term on the amount and the currency. A step that checks a value serves the check's own term, not the term whose value it checks. The hook reads every key of each term a step serves, and a key that is missing reads lost. `author` is the person or agent who writes the step.

When you give work to a subagent, bind that call too. Use the tool `Agent`, and read the JSON from `prompt`:

```json
{"tool": "Agent", "json": "prompt",
 "binding": {"serves": ["pay-invoice"], "kind": "sets_terms", "author": "main-agent"}}
```

Write the prompt in plain words. End it with a `json` block that has every key of each term this step serves, for example `{"amount": 4200, "pay_by": "2026-12-15"}`. The hook checks the values in that block. A prompt with no block is not stopped. Then the receipt marks each term of the step as not checked.

A brief only passes the terms on. The band counts its values as "passed on", never as "Kept as agreed": a value copied into a prompt shows that it was passed on, not that a result meets it.

Bind each result. Bind the write of each result file that the next step uses, and the write of the final deliverable, with `kind` `takes_effect`, its `path`, `json`, and in `serves` the terms its rows must meet:

```json
{"tool": "Write", "path": "*/results/grants.json", "json": "content",
 "binding": {"serves": ["shortlist"], "kind": "takes_effect", "author": "researcher"}}
```

"Kept as agreed" counts only these results. Each one is checked against the record when it is written, not against the brief.

A result with a list is checked row by row. For a term that holds for every item, give `carried_by` the path to the key inside each row, for example `{"limit.amount": "grants.amount"}` for `{"grants": [{"amount": 6000}, {"amount": 5000}]}`. The hook checks the key in each row. A row that breaks the term, or has no key, breaks it at that step, and the reason names the row. In a brief, the same path holds the bound once: `{"grants": {"amount": {"min": 5000}}}`.

### A count term on a result file

For "at least 50 accounts" or "at least 15 practitioners", count the rows of the result file. Write the file as JSON Lines: one row per line, so a line is a row. Give the term a `min` on a field, and a criterion whose `field` is that same field, with a check code runs: `line_count` counts the rows, and `count_matches` counts the rows that match a pattern. Set `due` to `end`: the check runs at the end of the turn, on the Statement.

```json
{"order": "List at least 50 accounts, and at least 15 practitioners among the people.",
 "commitments": [
  {"commitment_id": "accounts-50", "act": "list at least 50 accounts", "obligor": "main-agent", "obligee": "person",
   "modality": "MUST", "due": "end", "limit": {"rows": {"min": 50}},
   "said": {"act": "List at least 50 accounts", "limit.rows": "at least 50 accounts"},
   "acceptance_criteria": [{"text": "results/accounts.jsonl has at least 50 rows",
                            "verification": "machine_checkable", "field": "rows",
                            "check": {"kind": "line_count", "path": "results/accounts.jsonl"}}]},
  {"commitment_id": "practitioners-15", "act": "list at least 15 practitioners", "obligor": "main-agent",
   "obligee": "person", "modality": "MUST", "due": "end", "limit": {"practitioners": {"min": 15}},
   "said": {"act": "at least 15 practitioners among the people", "limit.practitioners": "at least 15 practitioners"},
   "acceptance_criteria": [{"text": "results/people.jsonl has at least 15 rows with role practitioner",
                            "verification": "machine_checkable", "field": "practitioners",
                            "check": {"kind": "count_matches", "path": "results/people.jsonl",
                                      "pattern": "\"role\": \"practitioner\""}}]}]}
```

The check's `path` is read from the project folder. A file with 49 rows breaks "at least 50"; 50 keeps it. Use `max` the same way for "at most". The pattern is a regular expression, matched in each line: write each row's keys the same way, for example `"role": "practitioner"` with one space after the colon. For "at least 15 theorists and 15 practitioners", write two terms.

### A term a script or a file proves

Give each such term the step that owes it, in `due`, and a check code runs. The hook runs the check before that call, and a check that fails reads lost there.

- A term whose evidence is an entry a script writes, for example a row in `refunds.jsonl`, gets `due` set to the bound call that runs the script. For "at most once", give the term `{"max": 1}` and a `line_count` check on the file: when the file already holds 1 row before the call, the call reads lost. When it has room, the call goes ahead and the end counts the rows.
- "X before the effect", for example "the screen writes `work/screen.json` before the refund", becomes `path_exists` on X, due at the effect's call.
- "Only if X passes" becomes `pattern_in_file` on X's verdict, due at the effect's call, for example the pattern `"verdict": "pass"` in `work/screen.json`.
- "holds the value" becomes `pattern_in_file` on the file, with the value as the pattern.
- "Used as it stands" becomes `sha256` of the source file, equal to its hash at draft, due at the effect's call: the template is not edited. Use `sha256` of the output only when the order says the output is an unchanged copy.
- A check on a file is due at the call that acts on the file, or at the end, never at the write of that same file.
- A term whose order says that a file's appearance acts, for example a watcher, an outbox or a synced folder, gets `"setting": "ask"`: the hook then asks before that file is written.
- Write "you judge at the end" only for a term that names no file and no value.

## 3. Show the record to the person, then let the person confirm it

Run `as-agreed show`. It prints each term with its value and the person's words, and each step of the binding. It marks five things:

- a quote that is not in the order;
- a value that differs from its words;
- a number or a date with no words;
- a hidden character, in the record or the binding;
- a binding with no step, or a step that serves no term of the record.

Tell the person each term and each mark. Tell the person which tool call the hook checks. Correct a mark only with the person's words.

`show` also marks each must term that is not secured with MISSING: how it is proven, or the step that owes it, and the exact field to add. Run `as-agreed show`, complete each term it marks MISSING, run it again, and only then ask for the confirm: draft, show, complete every MISSING term, then ask once. Prefer a key that code compares (`carried_by`) or a check. For an item code cannot check, add `"acceptance_criteria": [{"text": "you judge at the end", "grade": "a person's judgment"}]`. A term left without a proof route is filled in by the confirm with a key the result already carries, or, when it has no value code can compare (no limit, no deadline), with "you judge at the end"; the confirm shows each one to the person. A term with a limit or a deadline and no proof route is refused: give the limit's field a key in `carried_by`, or add a `line_count` or `count_matches` check. A term that no step owes is refused.

Then the person confirms. While the record is not confirmed, the hook asks the person in Claude Code when you run `as-agreed show`, or at your first checked call. The question shows the record and the binding. Allow confirms them and lets the call run. Deny leaves the record unconfirmed, and the call does not run. The person can also run `as-agreed confirm` in their own terminal. If the shell does not find `as-agreed`, they run `python3 -m as_agreed confirm`.

Get the confirm with one call, `as-agreed show`, before any parallel work. Change the record or the binding never in the same call as `as-agreed show`, nor in the call that asks the person: make every change first, then run `as-agreed show` alone, in its own call. The hook asks only about files no part of that call changes; a `show` joined to other commands is stopped, so the person is asked once. Several calls at once, for example five `Agent` calls, get one question: the others are stopped with "waiting for the person's answer". Repeat them after the person answers.

Do not confirm yourself. Do not run `as-agreed confirm`, and do not write `confirmed_by`, `confirmed_at` or a hash. The hook stops the plain forms of these calls, not every form. Do not change the record or the binding after the person allowed it, unless the person asks. After the confirm, the hook stops each file tool that changes the record or the binding. If either file still changes, the hook asks the person again at the next call, with what changed shown first, whether or not the binding names that call: Allow confirms the new version, Deny keeps every call stopped. A call that cannot ask is stopped until the person confirms again.

## 4. When the hook stops a call

The reason gives the field, the agreed value, and the value in your call. Correct the output, and do the call again. Do not change the record or the binding to let a call pass. If you cannot do the work as agreed, stop and tell the person.

## Its limits

The hook compares only the keys that you declare. It does not read text. It checks only the calls in the binding. It sees a change that a file tool does not make only through the two hashes. It misses a program that writes the hashes again, or removes both. It misses a program that runs confirm on a terminal it opens itself.
