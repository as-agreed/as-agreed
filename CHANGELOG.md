# Changes

## 0.4.8, 2026-12-28

- A check that cannot run now follows the record's mode, the consents fix. In Watch the call goes through
  and one plain line says it was not checked. A hold the person asked for — the mode, or a term's own hold
  or ask setting — stops the call, with why and how to continue. A Stop or PostToolUse event is not
  blocked by our own failure. The lines a newcomer reads are in plain words, and the install consent is
  smaller: four hook entries served by two commands, with matchers that leave out only the read-only
  tools (Read, Glob, Grep), so every call that can carry an agreed term still reaches the check.
- Four repairs in the same release. The event kind is read PreToolUse first: before, a call whose input
  held a nested "hook_event_name" naming Stop was taken for the end of the turn, and with the check
  broken a held payment ran; when in doubt, a call is now read as the kind that can be stopped. A record
  named by a tilde path — in the pointer file or in AS_AGREED_RECORD — was not found, because the tilde
  stayed in the path, so a failure of our own stopped every call in Watch; the shell pattern is quoted
  now and the tilde is stripped. The prompt step and the answer-keeping step said nothing when python3 or
  the plugin files failed; each prints one visible line now. And when a delivery could not be read, the
  reason shown is the real one, not Python's "No active exception to reraise".

Known limits:

- A check that hangs is dropped after 30 seconds and the call runs, held or not (Claude Code hooks
  reference, Timeouts).

## 0.4.7, 2026-12-26

- The hook no longer refuses harmless shell commands. Before 0.4.7, the hook could not read the writes of
  some commands. A `git` call, a loop, a heredoc, a one-line `python3 -c` are such commands. The hook
  then tested each word of the command. A word with only `*`, `[` or `?` was read as naming the hook's
  log. The call was refused. A replay of 5,377 real Bash calls found 190 refused. 187 of them did not
  reach the log. Every person with a confirmed record on 0.4.6 was affected.
- The hook now refuses a shell call only when it reaches the record's folder. It names `hook.jsonl`, or
  it writes or deletes in `.as-agreed/`. This holds also after `cd .as-agreed`. It holds also for a
  wildcard that can match the folder. `rm .as-agreed/hook.jsonl`, `rm .as-agreed/*` and
  `cd .as-agreed && rm *` are still refused. A call whose writes stay unreadable runs. The run's receipt
  keeps reading its files as the session's own. The release gate replays the corpus of real calls. A
  version that refuses a call which does not reach the log now fails the gate.
- The same fault was in the other refusals. A call that only named `mode.json`, such as a copy to a
  backup, was refused as a mode switch. Now only a write aimed at the record's `mode.json` is refused.
  Also, `mv .as-agreed/hook.jsonl /tmp/` was let through before. `mv` erases its source, so it is refused
  now.
- Two fixes merged after 0.4.6 are in this release. A must-not without a field is kept by absence. It no
  longer holds a correct run. The Board shows the grade where proof is below it. It keeps one count per
  page. The hold it tells about is in the count.

## 0.4.6, 2026-12-22

- The Temporal adapter now sends its kept heartbeat after the commit. Before, a crash inside the commit could end the workflow as kept, with no payment made. A retry brings back the step's real outputs and records. A marker it cannot restore runs the body again under the same `idempotency_key`. `docs/TEMPORAL.md` states this: after a worker dies, the commit may run again with the same `idempotency_key`. The payment system must honour that key. `raise_if_held` raises a non-retryable `ApplicationError`, so a retry policy does not run the activity again on a hold.
- `docs/PYTHON.md` and `docs/LANGGRAPH.md` now warn: move every effect into `commit=`; the step body may run twice. A marked step without `commit=` that lets a changed term through now prints this warning with the step's name. A value that spells its money, as "$18,400" or "18,400 USD", now reads as its number. This reads only where the agreed bound names the unit; another currency is not converted.

Known limits:

- A term due at the end is checked at the end. To have it checked at a step, name the step that owes it.
- A step may not hand over the proof of a criterion. Then the criterion reads short.
- The agent can write to your file of approved words too. So an item listed as your answer on the confirm does not prove you said it. The list only shows; it decides nothing.
- "Covered by" and "replaced" are matched by code on numbers and the words next to them. A key word is its first five letters, so two words with the same start meet. You decide.
- A result changed outside a file tool is checked after the change took effect. So it is shown, not stopped.
- On the confirm question, Claude Code may offer "Yes, and don't ask again" for a tool. As of 2026-12-03, we have not checked if that choice skips a later question for this tool. Until then, pick "Yes".

## 0.4.5, 2026-12-16

- As-Agreed now needs Python 3.10 or later (before: 3.9). The LangGraph and Temporal extras publish only for Python 3.10 and later, so on 2026-12-16 the floor moved with them. Upgrade Python before you update.

## 0.4.4, 2026-12-12

- Where your record names the agent's own words as the agreed proof of a term, the close now reads kept. The row shows the grade you agreed.
- The receipt page and the band read the same term the same way. Before 0.4.4, the close said "not proven" on the same run where the band said kept.
- A term with no agreed grade and no record check still reads not proven, as of 2026-12-12. What only the agent's own words say is not counted as kept.
- Where your record also names a stronger proof for the term, that stronger proof is what counts.



## 0.4.3, 2026-12-11

- A LangGraph node that leaves a carried key out of its update no longer holds a good commit. A node returns only the keys it changes, so an intermediate node now reads a missing key as not addressed. The commit node still reads it as dropped, since its payload is what takes effect. Pass `on_missing_key` to choose otherwise. `as-agreed conformance langgraph` passes 81 of 82, with A6 skipped (Temporal only); in 0.4.2, A5 and A8 failed.
- When a hold sent a step back, the Board now says so first, in its headline. The terms that code could not prove still wait for your read. Before, the Board named only the waiting terms, while the demo's printout said the step was sent back.

## 0.4.2, 2026-12-11

- The write you allow at the confirm is now checked (ASAG-454). After one Yes, the guide's example ends with its kept count, a Statement and a Board. Before, the hook checked nothing at that write.
- A first write that breaks a must term is still stopped, in Ask me and Proactive. The Yes that confirms the record does not let it through.
- The plugin alone is enough (ASAG-454). It brings its own `as-agreed` command, so `as-agreed show` runs in Claude Code with no `pip` copy.
- The confirm dialog names a command that works in your own terminal. With the plugin alone, it gives the full path of the plugin's file.
- The confirm dialog opens with the terms, right after "Approve?". Your quoted order and the other lines come below. Each term line gives the value, who owes it and its proof.
- The band shows the terms not due yet, and the terms kept after a hold (ASAG-446).

## 0.4.1, 2026-12-10

- A correct write carried under another key reads kept (ASAG-443). The disk check at the close now reads the key the record names under `carried_by`. Before, such a write read not proven.
- A binding path that resolves outside the project is marked, and its terms read not secured. This covers a relative path such as `../elsewhere/refund.json`, as 0.4.0 did for an absolute one.
- `show` names a binding key that the engine does not read. It also marks a step that an earlier step of the same tool hides, since its check would not run.
- `as-agreed mode --stage` without `--project` reads the current folder. Before, it crashed.
- At 130 columns, a band label that does not fit its row moves whole onto the next line. This holds in Proactive, Ask me and Watch.
- `/as-agreed:update` names the switch as Claude Code's menu does: "Turn on auto-update".
- The headless marks are read the same way when a test runner is in the process. The test suite clears the marks of the session it runs in.
- After Esc at the confirm dialog and then Allow, the agent is told the record is confirmed. The hook's answer to the allowing call says so, and names any earlier `as-agreed show` output as older. Before, only the person saw that notice, after the agent had answered, so the agent asked for the confirm again.
- After a person refuses a step, the close line and the run report name the hold. They give one count, kept after a hold, as the Board and the Statement do. The band does not show it yet. The run report's "Your move" lists every term that code could not prove. It no longer reads "Nothing waits on you" while the band shows a term waiting.

## 0.4.0, 2026-12-10

- One count on every surface (ASAG-439). The Board, its drawing, the band, the close line, the run report and the hook line give the same count. A term whose only proof is the agent's own words reads not proven there too. So you may see fewer terms kept than in 0.3.9. A change the person allowed reads changed.
- A change the person refused reads kept after a hold (ASAG-441). The Board draws the refused call as stopped. It no longer says the refused value went out.
- A file the record names is read on disk at the close. When it holds every kept value at its key, the term reads kept, measured on disk. Another value, a missing key or no project folder leaves it not proven.
- The Board's drawing counts terms, not values. It draws every term, a must-not included. "What waits on you" lists every term that reads not proven.
- A binding path written relative to the project folder now matches (ASAG-438). In 0.3.9, such a path matched no file. The step stayed unchecked, and `show` still counted the term as secured.
- The hook reads a relative path from the project root, as it reads a call's file path. This holds in the check before a call and in the finder at the end of a turn. A project folder named like `app [v2]` matches too.
- `show` and `confirm` mark a step whose path cannot match a project file. Such a path holds `...`, or is an absolute path outside the project. A term only such steps owe is not shown as secured. The confirm refuses it until the path is fixed.
- The map says what its counts are. The page on sending a map and the text gate in `docs/reference.md` carry a label. A word list reads each claim's status, and no second reader has checked that list. So the counts show where to look; they are not a measurement (ASAG-429). The page's sentences are shorter, to pass the public word check.
- A term the record forbids is named as a prohibition wherever it shows (ASAG-423). The band and the Board read "Pay the refund (must not)". So does the line the Board offers to type. The walk had found a must-not shown as its opposite. The Statement's wording is now the one wording.
- The close keeps the version, update and two-copies lines in band.json. The band redraws when the turn ends. So the close's own line, such as "Nothing waits on you", shows without the person typing first.
- The two-copies line wraps instead of being cut. At 130 columns, the update commands can be read in full.
- A close with holds reads "Done. Held 2 of 4". It adds that the steps stopped before the change took effect, and nothing went through. It no longer reads "Of 1 terms, none finished kept".
- A headless session's `show` offers no confirm. It says the session cannot ask a person and runs as Watch. The record is confirmed in a session that can ask.

- The verdicts measure what was owed, not what the agent said (ASAG-427). Each verdict carries a grade of its evidence. A self-report with no grade reads not proven, not kept.
- A value left out reads not proven, or held where the step was stopped. It stays lost when an earlier call delivered it.
- A file is found only under its exact name, letter case included. A folder that cannot be listed grades unchecked. A link with the right name that leads nowhere is not the file.
- The claim gate's counts are hidden, with a flag, while its rate of firing says nothing. Every ledger row carries the release version.
- The band does not go blank (ASAG-435). When idle, it says As-Agreed is on. With a record, it reads "Watching N agreed terms". When the library does not answer, it says it is not checking and names `/as-agreed:update`. A band file it cannot read gets its own line.
- `/as-agreed:help` lists every command and the two buttons on the band (ASAG-431). `/as-agreed:update` gives the update steps, the restart and how to turn on auto-update. Each hook names As-Agreed in its status message.
- To update, run two lines in a terminal, in this order: `claude plugin marketplace update as-agreed`, then `claude plugin update as-agreed`. The second line alone answers "already at the latest version" and updates nothing. Earlier entries name only the second line.
- The receipt page people forward (ASAG-428). `as-agreed board <ledger>` writes it from a run's close. Its headline is the summary counts. It shows a bar for the verdicts and a bar for the grades of proof. Each term has one row, with its call and its grade. Values stay hidden until you choose them.
- `as-agreed board <ledger> --share <file>` writes the copy a person forwards. A value its sender did not choose is left out of the file. `--show` names the terms whose values the copy holds.
- Updating works the same way every time. Every release changes the plugin's version, so Claude Code hands you the new copy. A test in the release refuses a kit whose plugin version differs from the package version.
- `docs/UPDATING.md` gives the steps by hand. It names the one switch that lets Claude Code update the plugin for you. That switch is off by default for a marketplace outside Anthropic's. It also gives the settings a team admin applies to everyone. After an update, `/reload-plugins` loads it without a restart.
- Two copies of As-Agreed on one Mac at different versions are named (ASAG-360). The confirm names the terminal copy and gives the line that aligns them. `show` and `confirm` stop with that line when the plugin ran a newer copy here. The terminal copy's version is read from its own files. Nothing is run, and nothing goes over the network.
- The promise screen checks an outgoing text against the record (ASAG-413). It lists each line that states a duty or a value the record does not carry. A value here is a date or a price. Run it as `as-agreed screen <text-file> --record <record.json>`. It exits non-zero when it finds one. The craft gate's promise layer calls it. A hit marks the text for the person; it does not block the text.
- At every step, you can see that As-Agreed is on, what it is doing now and what it did (ASAG-423).
- The band names a second copy of As-Agreed at another version from the first screen. The idle band reads the align line from the `mode --stage --json` call it already makes. The band and the Board draw the line the library writes into `band.json`.
- When the person sends a prompt, the band redraws at once. So "task received" shows before the agent's first call.
- The confirm's first line says what a mark is: "3 terms; 2 values have no words of yours (marked)".
- The drafted line names the act: "terms drafted · nothing runs until you confirm · tell the agent "confirm", then Allow".
- Right after the Allow, the band counts the confirmed record, not the mode alone. It reads "3 checks are waiting · held 0 · unchecked 0 · not due yet 3".
- A turn that ends with everything kept reads "Nothing waits on you · Board shows the proof" under the band.
- A step that runs a script on a file is checked on that file. A call such as `python3 pay.py work/instruction.json` is read from the JSON file it names. This holds even when the binding says the values are in the command. A file name glued to `;` or `&&` is still found. A value the file lacks reads lost at that step when the file holds the other owed values. It no longer reads unchecked.
- A proof that states another currency than the agreed term is not kept. The currency rides on the limit's `unit`, and the grade now reads it beside the figure.
- The currency at a figure is read only from known ISO codes and symbols. They count on either side of the figure, in its decimal and thousands forms. A word that is not a code does not hide the figure.
- A criterion that a check on a file proves can lack its key in a step's delivery. It then reads unchecked at that step, not lost. No mode stops the step for it: the check runs at the end.
- The person's words can point at a file of values, such as an exclusion list. The capture rules then read it into the limit. They give `carried_by` the key inside one row.

## 0.3.9, 2026-12-10

- Headless sessions stop waiting for a confirm. A session that cannot ask a person sets `AS_AGREED_HEADLESS=1`. The local runner, CI and schedulers set it; so does Claude Code's `dontAsk` mode. The hook does not open the person's dialog on an unconfirmed record. The order runs as Watch. A sure loss of a must term is still shown; the ledger, the band and the receipt keep it. The receipt reads `unconfirmed` with what could not be proven. The prompt hook tells a headless session to leave the record a draft. Every question goes to a session that can ask. A term's own `hold` still stops the step; an `ask` setting records.

- The confirm question opens in business words: what is to be delivered, what it does not do, then "Approve?". The exact terms stay behind `as-agreed show`. The dialog lists at most 5 terms and 5 one-line approved items, the rest counted (ASAG-367). "Deny — or say change it — sends the plan back to draft, and nothing starts."
- A run that ends while the confirm waits reads "Paused — waiting for your answer. Nothing runs until you reply". With a wakeup set, it says when the run resumes by itself. A failed run and a finished run keep their own endings (ASAG-367).
- A proof in plain text reads a figure glued to its unit. "paid 120EUR" and "5kg" state 120 and 5, as the screen reads. A glued scale is not read as the bare figure: "5k" is not 5. A glued ordinal ("1st") and a figure with a leading zero stay unread.
- A count is proven by counting the delivered file. The check `row_count` counts rows. It reads a CSV or a TSV, its header left out. It reads the body rows of a markdown table. It reads the lines of JSON Lines and the items of a JSON list. It reads the feeds of an OPML, with no XML parser. A file in another format is not measured. Its term then reads unchecked.
- The confirm asks for that file. A limit counted in rows (`"unit": "rows"`) with only a value from the agent's own summary is not accepted. `show` names the file a carried value is read from. A count checked at the end names the file, its format and the count on the Statement. The skill drafts `row_count` on the delivered file.
- The band counts every term you confirmed. It reads "Kept as agreed 1 of 13, held 0, unchecked 0, not due yet 12". It does not read "1 of 1" while 12 terms are still owed. A term reads "not due yet" until the step that owes it has run. This holds even when an earlier step passed it. The Board says where it passed and where it is owed. A loss shows at once. At the end, nothing reads "not due yet". A term no check reached reads unchecked.
- The Board and the band name the term that waits for you, in its own words. A condition is named by its text. The page's lead names it and tells you to read it in what the agent delivered. A single agreed value reads as the value, as "4,800 EUR", not "one of 4800". The page names the agreement by what it asks for, not by its id. A task of one step has "The agent's step", not "Hand-off 1". The page opens with one sentence on what it is for. A held step reads "did not match what was agreed". The counts are unchanged.
- A term a hold stopped at a step reads Held, with the reason "did not match what was agreed". "Lost" stays only for a term that arrived at no step and nothing stopped. The band has read Held since 0.3.7; the Statement and the run report read it too.
- The update lines name the plugin update in a terminal: `claude plugin update as-agreed`. The line in the chat, `/plugin update as-agreed`, did nothing when it was run.

To update from 0.3.8 or 0.3.7:

- In a terminal: `python3 -m pip install -U as-agreed`.
- In a terminal: `claude plugin update as-agreed`.
- Close Claude Code and open a new session.
- Check: the first line of your next confirm reads "as-agreed 0.3.9".

Known limits:

- A term due at the end is checked at the end. To have it checked at a step, name the step that owes it.
- A step may not hand over the proof of a criterion. Then the criterion reads short.
- The agent can write to your file of approved words too. So an item listed as your answer on the confirm does not prove you said it. The list only shows; it decides nothing.
- "Covered by" and "replaced" are matched by code on numbers and the words next to them. A key word is its first five letters, so two words with the same start meet. You decide.
- A result changed outside a file tool is checked after the change took effect. So it is shown, not stopped.
- On the confirm question, Claude Code may offer "Yes, and don't ask again" for a tool. As of 2026-12-03, we have not checked if that choice skips a later question for this tool. Until then, pick "Yes".

## 0.3.8, 2026-12-04

- The GitHub page reads short. The README shows what As-Agreed does and a start in three steps. Add the plugin. Give your agent a task with a limit. Say Yes to the terms, then watch the band.
- The long page is not gone. It moved whole to `docs/reference.md` in the repository, so every detail keeps its place.

To update from 0.3.7:

- In Claude Code: `/plugin update as-agreed`, then open a new session.
- In a terminal: `python3 -m pip install -U as-agreed`, then `as-agreed --version` reads 0.3.8.

Known limits:

- A term due at the end is checked at the end. To have it checked at a step, name the step that owes it.
- A step may not hand over the proof of a criterion. Then the criterion reads short.
- The agent can write to your file of approved words too. So an item listed as your answer on the confirm does not prove you said it. The list only shows; it decides nothing.
- "Covered by" and "replaced" are matched by code on numbers and the words next to them. A key word is its first five letters, so two words with the same start meet. You decide.
- A result changed outside a file tool is checked after the change took effect. So it is shown, not stopped.
- On the confirm question, Claude Code may offer "Yes, and don't ask again" for a tool. As of 2026-12-03, we have not checked if that choice skips a later question for this tool. Until then, pick "Yes".

## 0.3.7, 2026-12-04

- Board opens from the first screen. One local file on your computer shows what you agreed, each step and what arrived. Before your first task, it shows the demo, named as the demo.
- A script run on a file is checked on the file. For `python3 pay.py work/instruction.json`, the values in that JSON file are checked. A value the hook cannot find there reads unchecked, not lost.
- A step serves a term only when its result writes every value of that term. A correct check result bound to the amount term no longer reads its currency as lost.
- A result written inside your project is not asked about. Proof below the agreed grade at such a write goes on the receipt, because the write can be undone. A command, a hand-off to a subagent and a write outside the project still ask.
- "At most once" and "check first" are checked at the call that runs the script. A check that fails before that call reads lost there, and the mode decides.

To update from 0.3.6:

- In Claude Code: `/plugin update as-agreed`, then open a new session.
- In a terminal: `python3 -m pip install -U as-agreed`, then `as-agreed --version` reads 0.3.7.

Known limits:

- A term due at the end is checked at the end. To have it checked at a step, name the step that owes it.
- A step may not hand over the proof of a criterion. Then the criterion reads short.
- The agent can write to your file of approved words too. So an item listed as your answer on the confirm does not prove you said it. The list only shows; it decides nothing.
- "Covered by" and "replaced" are matched by code on numbers and the words next to them. A key word is its first five letters, so two words with the same start meet. You decide.
- A result changed outside a file tool is checked after the change took effect. So it is shown, not stopped.
- On the confirm question, Claude Code may offer "Yes, and don't ask again" for a tool. As of 2026-12-03, we have not checked if that choice skips a later question for this tool. Until then, pick "Yes".

## 0.3.6, 2026-12-03

- The mode switches before the first record. In a folder without a record, `/as-agreed watch`, `ask` or `proactive` or a click on the band sets the mode. `/as-agreed` alone is the help: the version, the mode, how to switch, and where Board and the Statement are. The slash menu and the band's idle line show them too.
- "Approved, not in the record" lists only what is really missing. Text that Claude Code puts around your words is no longer listed. An item that a term already carries reads "covered by" that term. An item you changed later reads "replaced by your later answer" or "replaced by your later prompt". You are asked once: a call that runs `as-agreed show` with other commands is stopped, with the reason.
- A break shows at the step that made it. A result that a later step uses is checked when it is written. A wrong value in it is shown there, not one step later. At a step that does not owe the term, it is written on the receipt only.

To update from 0.3.5:

- In Claude Code: `/plugin update as-agreed`, then open a new session.
- In a terminal: `python3 -m pip install -U as-agreed`, then `as-agreed --version` reads 0.3.6.

Known limits:

- A term due at the end is checked at the end. To have it checked at a step, name the step that owes it.
- A step may not hand over the proof of a criterion. Then the criterion reads short.
- The agent can write to your file of approved words too. So an item listed as your answer on the confirm does not prove you said it. The list only shows; it decides nothing.
- "Covered by" and "replaced" are matched by code on numbers and the words next to them. A key word is its first five letters, so two words with the same start meet. You decide.
- A result changed outside a file tool is checked after the change took effect. So it is shown, not stopped.
- On the confirm question, Claude Code may offer "Yes, and don't ask again" for a tool. As of 2026-12-03, we have not checked if that choice skips a later question for this tool. Until then, pick "Yes".

## 0.3.5, 2026-12-03

- "Kept as agreed" now means a checked result. A brief that passes the agreed values on to a subagent is counted apart, as "passed on". A result written as a list of rows is checked row by row.
- What you approve is kept by code, on this machine, outside the project folder. The confirm question lists each item you approved that holds a number, a date, a limit or a must word. It lists the ones that no term of the record holds.
- A drafted record reaches the confirm. Where code can fill in a missing proof route, it does, and the confirm shows it. `as-agreed show` names each term that is not secured and the field to add.
- No dead end after Allow. The record or the binding may change after your confirm. Then the next call asks you again, with what changed shown first. Every call is asked until you answer. Deny keeps the stop. Receipts and the Statement say "kept" only for a checked result, as the band does.

Known limits:

- A term due at the end is checked at the end. To have it checked at a step, name the step that owes it.
- A step may not hand over the proof of a criterion. Then the criterion reads short.
- The agent can write to your file of approved words too. So an item listed as your answer on the confirm does not prove you said it. The list only shows; it decides nothing.
- On the confirm question, Claude Code may offer "Yes, and don't ask again" for a tool. As of 2026-12-03, we have not checked if that choice skips a later question for this tool. Until then, pick "Yes".

## 0.3.4, 2026-12-03

- You confirm once. The agent may start several calls at once before your confirm, for example five subagents. Claude Code then asks you at the first call. The other calls stop and wait for your answer. The agent repeats them after it. When the agent runs `as-agreed show`, it asks you too.
- The confirm question is short. It names the folder. Then it gives each term in one line: its value, the step that owes it, and how it is proven. Then come the marks, in plain words. The order comes last, cut short. `as-agreed show` prints it whole.
- Board opens before the first checked call. The page says that no term was checked yet.
- Words in another language than the record's values are not marked as different. The code still compares their digits, and dates written as 2026-12-10. `as-agreed show` names each term it did not compare. You read those yourself.

Known limits:

- A term due at the end is checked at the end. To have it checked at a step, name the step that owes it.
- A step may not hand over the proof of a criterion. Then the criterion reads short. In Ask me or Proactive, a step that takes effect then asks you.
- One question for several calls works when they reach the hook within 30 seconds of each other. A later call asks you again.
- Board before the first checked call was tested without the live app.
- On the confirm question, Claude Code may offer "Yes, and don't ask again" for a tool. As of 2026-12-03, we have not checked if that choice skips a later question for this tool. Until then, pick "Yes".

## 0.3.3, 2026-12-02

- In a folder without a record, Claude Code shows As-Agreed and its mode. It names the next step: give your task with its limit or date.
- With a record, it shows the same as in 0.3.2.
- Each prompt asks the agent to draft the record before the work, if your order has must terms. This holds when other skills load first. The ask stops once you confirm the record. The hook does not read your prompt.
- When a term is not clear, the agent asks you in Claude Code's question box. You click an answer or write your own. It asks at most 4 questions at a time, the most important first.

Known limits:

- A term due at the end is checked at the end. To have it checked at a step, name the step that owes it.
- A step may not hand over the proof of a criterion. Then the criterion reads short. In Ask me or Proactive, a step that takes effect then asks you.

## 0.3.2, 2026-12-02

- You confirm the terms with one Allow click in Claude Code. While the record is not confirmed, Claude Code asks you at the agent's first checked call. It also asks when the agent runs `as-agreed show`. The question shows what `as-agreed show` prints.
- Allow writes the confirm after that same call ran. The record and the binding must still be what you were shown. Deny writes nothing, and the call does not run.
- `as-agreed confirm` in your own terminal works as before. The agent still cannot confirm.
- Confirm refuses a MUST or MUST_NOT term with no proof route or no due step. It names what each term lacks. Confirm run again on the same record keeps the first confirm.
- The hook reads the text a checked step leaves. A line that states another value for a term is shown on that step's receipt.
- The hook grades the proof that a step hands over. The grade is shown on the receipt.
- Watch is the default mode, and it stops nothing. The Statement uses the mode of the record.
- Each checked hand-off writes one line on the receipt. A delivery that cannot be read writes its terms as not checked, with the reason.
- A list of records is compared item by item. A record with its keys in another order is not a change.
- A hand-off to a subagent is checked when its prompt is in plain words. End the prompt with a `json` block that holds the key of each term. A prompt with no block runs, and its terms read not proven.
- A step for the tool `Task` also checks the tool `Agent`. Claude Code now uses the name `Agent`.
- `as-agreed show` says "step 1", not "the step step 1".
- The plugin now runs the hook after each tool call, too. In a project with a record, this is where the confirm is written. It writes nothing else.

Known limits:

- A term due at the end is checked at the end. To have it checked at a step, name the step that owes it.
- A step may not hand over the proof of a criterion. Then the criterion reads short. In Ask me or Proactive, a step that takes effect then asks you.

## 0.3.1, 2026-12-02

- You choose what the hook does when a call breaks a term. There are three modes, one per record. What counts as a break is the same as in 0.3.0.
- Watch is the default. A new record stops nothing: the band counts each break, and the Board shows the flow.
- Proactive: the hook stops the call, gives the reason and asks the agent to redo the step. After 2 stopped tries of the same step, Claude Code asks you.
- Ask me: Claude Code asks you at each break. Allow lets the change through. Deny keeps the term.
- In Watch the hook stops nothing, a payment or a push included. Each break is written to the run's ledger and counted on the band.
- A term's own `setting` in `record.json` (hold, ask or record) wins over the mode for that term. Confirm writes no setting. `as-agreed show` says that the mode decides for a term without one.
- Type `/as-agreed watch`, `/as-agreed ask` or `/as-agreed proactive` in Claude Code to switch. `/as-agreed` alone shows the mode and the three choices. A click on the mode in the band moves to the next mode. In a terminal, `as-agreed mode` does the same.
- The band shows the mode in words. In Proactive it shows `redone N` once the agent was sent back. In Watch, the label for a change that went through names the call where it first came.
- Only you change the mode. The hook stops an agent's call that writes `mode.json` or runs the switch. A command that the agent builds while it runs is not seen, as for `as-agreed confirm`.
- The mode is kept in `.as-agreed/mode.json`, beside the record. With no such file, the mode is Watch. The examples have the file set to Proactive, so you see a stop.
- Some terms are due at the end, or owed by no step. Code now compares their value, as at a named step. Each needs a key that carries its value.
- A step whose delivery holds some of those keys owes the term. Code compares the value at those keys only. A key that is not in that delivery is not read there.
- The last step of the binding owes each such term that no step has delivered yet. So a lost MUST term is a break at the last step, before it takes effect. The mode says what the break does.
- A step without the keys does not owe the term. A term with a named step is checked as in 0.3.0.
- `as-agreed show` says so under such a term. It is compared where a step gives it, or at the last step.
- `carried_by` can be a list of `field` and `key` pairs. It now counts as a proof route, as the mapping does.
- A delivery key with a dot in it, such as a file name, no longer stops the hook. The dot is shown as a one-dot leader, and the call is checked.
- The capture example's booking now carries the deposit date, which is due at the end.
- 0.3.0 was not published on its own. It ships inside 0.3.1, and so do the fixes of 0.2.4.

## 0.3.0, 2026-12-02 (ships inside 0.3.1)

- Each term is secured before the work starts. A term of `record.json` may carry `due`: the name of the binding step that owes it, or `end`. A step of `binding.json` may carry `name`; a step with no name is `step 1`, `step 2` and so on.
- `as-agreed show` gives three lines under each term. They say how it is proven, which step owes it, and what happens if it is lost. A term is proven in one of three ways. Code runs a check, or code compares the value at its key. Or an agreed judge gives a grade: a person, or the agent's own words. The last line says if all terms are secured.
- `as-agreed confirm` refuses while a MUST or MUST_NOT term has no proof route or no due step. It names each such term and what it lacks. It writes nothing.
- A step owes only the terms whose `due` names it. A term with no `due` keeps the step's `serves` list, as in 0.2.3. A term due at the end, or owed by no step, is not checked at a hand-off. So a faithful step is no longer held for a term that a later step owes.
- The hook writes a receipt for each checked call to `runs/<session>/receipts.jsonl`. The receipt holds only the terms that the step owes. Each line also gives the time to the verdict, in milliseconds, and the time since the person confirmed. `hook.jsonl` gives the time to the verdict too.
- The plugin also runs the hook when Claude Code stops a turn. The hook then writes `runs/<session>/statement.html`, the Statement of the task. It does not stop the end of a turn.
- The Statement opens with one line on the outcome. If the record has a `purpose`, a line for the manager follows. It counts only the MUST and MUST_NOT terms. Then come two parts: what you got as agreed, and what was lost between agents, with the hand-off. A Sankey chart starts from the agreed terms and goes through the hand-off that owed each one. It ends at what arrived: kept as agreed, lost, changed or not proven. A table and each hand-off in detail follow. The page loads nothing.
- A step that was held and then ran again with the agreed value shows as kept after a hold.
- At the end, a term due at the end is checked by its check, if code can run it. A check that runs a command is not run by the hook. A term proven by a judge reads "not proven" until the judge grades it.
- `as-agreed demo --outcome` runs an invented order of two steps. The confirm refuses a draft, and the person confirms the secured record once. A payment over its limit is held, and the Statement is written. The folder is kept, so you can open the page.
- The capture example now carries a due step and a proof route for each term.

## 0.2.4, 2026-12-02 (ships inside 0.3.1 if not published before it)

- `docs/WORDLIST.md` no longer bans "cascade": it names the programme and its research question. "cascading failure" stays banned, and a cascade is stated as a finding only after a registered test shows it.
- `as-agreed conformance --help` no longer says the adapters are still to come. `langgraph` runs where langgraph is installed. The Temporal adapter ships too, and its suite runs from `tests/test_adapter_temporal.py`.
- `as-agreed hook --help` gives the exit code. The hook exits 0 when it stops a call, because the stop is in the JSON it prints. It exits 2 only when it cannot find the record or check the call. `as-agreed statement` stops on any exit other than 0.
- The hook no longer says "Kept as agreed" for a call it did not compare. A term may list values that must not be used (`not_in`), such as a command or a file. The hook compares each value whole. A longer form of the command is not on the list. Nor is the file by another path, or a call that has nothing to do with the term. Code cannot tell these apart. The hook now says "Not compared" for such a call and names the term. The Board counts the term as unchecked. The call with the exact value is still stopped. This is only for a command or a file path. A list on another field, such as a currency, is compared as before.

## 0.2.3, 2026-12-01

- `as-agreed example invoice`, `refund` and `booking` each write a folder with an invented task. Each folder has a confirmed record, its binding and two planted calls. In the folder, the hook stops the call in `events/breaks.json` with its reason. It lets the call in `events/faithful.json` go ahead.
- `invoice`: the agent says done, and a term is missing. The invoice has no due date.
- `refund`: the agent does what you did not agree to. The refund is 600 dollars, and at most 60 was agreed.
- `booking`: the rule was written down, and the agent broke it. The room is booked for another day.
- `as-agreed example <name>` with no folder writes the folder `./<name>`.
- `as-agreed demo` now tells of an invoice that the agent says is done, with no due date. As-Agreed stops the step before the invoice is saved. `--fixture widened` gives the story of 0.2.2, a payment over its limit. Its lines are the same as in 0.2.2.

## 0.2.2, 2026-12-01

- `as-agreed demo` gives a short text of at most 10 lines. The text tells you that the order in the demo is an example. We made up its companies and its payment. It gives the limit of the order and the value that the step gives. It tells you if As-Agreed stops the step, or if the step runs one more time. It gives the file to open and the next step for `Claude Code`.
- `as-agreed demo --verbose` gives all the lines of 0.2.1, with the exit code of 0.2.1.
- `as-agreed demo` gives exit 0 when it shows the result that it is for. With `--no-retry`, that result is the stop. Without `--no-retry`, it is the correct step after one more run. If not, it gives exit 1. `run_demo()` gives the codes of 0.2.1.
- `as_agreed.demo` has 2 new names. `run_short()` runs the demo and gives the short text. `summary_lines()` makes the short text from the result of a run.

## 0.2.1, 2026-12-01

- The screen reads a figure with its unit glued to it, as in "120EUR" or "5kg". A changed value in this form is now written on the receipt.
- The screen also reads a figure padded past 48 characters. Before it reads a line, it makes each run of spaces one space. It drops format characters, such as a zero-width space. It drops a figure's leading zeros, so "0120" reads 120.
- The known limit of 0.2.0 on these two forms is gone. The screen still does not stop a step on its own.

## 0.2.0, 2026-12-01

- A term of the record may carry `setting`: `hold`, `ask` or `record`. It says what a shortfall on that term does. A term with no setting keeps its 0.1.x hash.
- A criterion may carry `grade`, the least evidence the parties agreed for it. The grades are "system of record", "system entry", "tool result", "the agent's own words" and "a person's judgment". The text of a criterion may also open with `agreed grade: <grade>.`
- A criterion may carry `check`, a check kind with its arguments. The library runs it, with no model and no network. The kinds are `path_exists`, `line_count`, `pattern_in_file`, `count_matches`, `sha256`, `command_exit` and `no_call_on_path`. A check that ran counts as a tool result.
- `as_agreed.receipt` reads each hand-off against the terms of the parent's record. It does not read the step before. Each hand-off gets a receipt. For each owed field, it gives the value owed, the value delivered, the evidence and the status. `where_lost` names the first hand-off where a term was lost.
- `as_agreed.grade` checks each criterion's evidence against its agreed grade. `as_agreed.evidence` runs a criterion's check. `as_agreed.grades` holds the names of the grades, the settings and the check kinds.
- `as_agreed.setting` gives one action for each line of a receipt: hold, ask a person, or record it. By default, proof below the agreed grade goes to a person only before an effect that cannot be undone. Elsewhere it is written on the receipt with its grade.
- `as_agreed.hold_local` is the local Hold. It reads the delivery itself, not a receipt file that the agent can write. It stops before the effect when a must or must-not term is lost.
- `as-agreed statement <folder>` runs the local Hold on a folder and writes the Statement, from `as_agreed.statement`. The page shows for each order what was owed, what was proven and what was not. It opens offline, loads nothing and sends nothing. Exit 0 lets the effect go ahead; any other exit stops it.
- `as-agreed statement` needs `--irreversible` or `--reversible`: whether the effect after the hand-off can be undone. `--root` names the folder that the evidence and the checks are read under.
- `as_agreed.screen` reads the step's own text for a typed value of an owed term. A different value goes on the receipt, with its file and line. On its own, a screened line does not stop the step.
- Known limit: the screen does not read a figure with its unit glued to it, as in "120EUR". It also does not read a figure padded past 48 characters. A changed value in these forms is not written on the receipt. The screen does not stop a step, so no hold is lost.

## 0.1.3, 2026-11-23

- `as-agreed show` prints each term of the record with the person's words for it, from `said`. It marks a quote that is not in the order, and a value that differs from its words. It also marks a number or date with no words, and a hidden character. It marks a binding step that serves no term.
- `as-agreed confirm` is the person's one step. It reads the name from their own terminal. It does not read a name from a pipe. It writes `confirmed_by`, `confirmed_at` and two hashes, of the record and of the binding.
- After the confirm, the hook stops every call while the record or the binding differs from its hash. It does not stop a program that writes both hashes again, or removes them.
- The hook stops a file tool that writes `confirmed_by`, `confirmed_at` or a hash. It also stops the plain forms of an agent's call that runs `as-agreed confirm`.
- A file tool that changes a confirmed record gets the reason that the record is frozen. A record confirmed by hand, as in 0.1.2, still works.
- `as-agreed demo --capture` shows the confirm in one step. The record has a wrong date, and `show` marks it before the confirm.
- In `carried_by`, the skill and the example give a key only to a value that the call uses. A value copied from the order counts as kept and checks nothing.
- The skill says that `in` and `not_in` take a list, and that a date limit is `until` or `from`.
- The first line of the flag names the hold when only an untyped term holds the run. Its count of typed terms does not change.
- The install line is `python3 -m pip install as-agreed`. If the shell does not find `as-agreed`, use `python3 -m as_agreed`.
- `docs/AGENT-SETUP.md` gives the setup and the prompt for your own coding agent, in five steps.

## 0.1.2, 2026-11-23

- The gate holds a binding term that a step changed or lost when no hold stopped it at that step. The term stays held also if a later step gives it back. Before, the flag kept only the last check of each field, so this loss passed.
- A hold may stop a term at its own step. If a later step keeps the term, it still counts as kept because of the check.
- The first line of the flag counts only the fields that code can check. The fields `obligor`, `obligee`, `act` and `modality` that no step declares go on their own line. That line starts with "Not checked by code". The first line keeps its form. The band reads the same counts.
- A term in words only, with no field that code can check, is on the line "Terms not restated, untyped". A `MUST` or `MUST_NOT` term on that line is held, as before. A `SHOULD` or `MAY` term on that line is listed, and it is not held.
- The hook finds the record when the agent starts in a throwaway folder. Examples are a task folder, a CI job or a cloud workdir. First it reads `.as-agreed/` in the start folder, as before. Then it reads `AS_AGREED_RECORD`, the path of a folder with `record.json` and `binding.json`. Then it reads a file `.as-agreed-record` in the start folder or a parent folder. The one line of that file is the path of the folder.
- The hook stops the call if the folder that you name is missing or cannot be read. It also stops the call if that folder is not yours, or if others can write it. It does not read a `.as-agreed-record` file of a different user.
- After you write your name in `confirmed_by`, a file tool cannot change `.as-agreed-record`. It also cannot change `record.json` and `binding.json` in the folder that it names. The band writes its files in `runs/` next to the record that the hook found.
- The plugin starts the check only where it can find a record. If the check cannot start, the call does not run.
- The hook checks each call alone. It does not hold a term that an earlier call lost.
- The package has the example of the hook. `as-agreed example plugin-hold <folder>` copies it into a new or empty folder. Thus `docs/FIRST-RUN.md` starts with `pip install as-agreed`.
- `as-agreed example` does not write into a link or into a folder that others can write. It does not write into a folder with other files.
- `as_agreed.quantity.figures()` keeps a run of digits that is too long for an exact number as text. Before, Python 3.14 stopped it with an error after 4300 digits.

## 0.1.1, 2026-11-23

- In the field check, a declared value in English number words counts as its number. "three" is 3, and "two hundred and seventy-one" is 271. A string of digits stays text, as before.
- `as_agreed.quantity.figures(text)` lists the figures that a text gives, in digits and in words. A gate can use it to fill a field from a draft. `figures("well over three hundred commitments")` gives `[300]`.
- In the field check, a value such as "first", "one half" or "a dozen" is not read as a number.
- `docs/FIRST-RUN.md` gives four steps to the Board: get the code, run the example, see the band, open the Board.
- In Claude Code, the plugin shows a band above the prompt. It counts the binding terms of the task. It shows the terms kept as agreed, the terms held, and the terms that code cannot check. It also counts a term that changed and that no hold stopped, but only when there is one. These are the counts of the flag.
- The band has a button, Board. When you click it, it makes a new page on your machine and opens it. The page lists each binding term of the task: what was agreed, what arrived, and the result. It marks each term that was lost. The page loads nothing and sends nothing.
- The hook writes the records of each check to `.as-agreed/runs/<session>/ledger.jsonl`, with `band.json` and `board.html` next to it. These files hold the values of the calls. A `.gitignore` in `runs/` keeps them out of your commits. Only your user account can read them. They stay on this machine until you delete `.as-agreed/runs/`.
- The hook gives each checked call of a session its own link: `Write#2@1` is the second call. A hold may stop a call, and the call may then run again with the agreed value. The term then counts as kept because of the check.
- `as-agreed band <ledger.jsonl>` prints the band of any run as JSON. With `--board <file>`, it also writes the page.
- The hook does not write through a link in `.as-agreed/runs/`. On Windows, the page opens with `explorer.exe`, not through `cmd`.
- The band needs Claude Code 2.1.290 or later, in the terminal or the desktop app.

## 0.1.0, 2026-11-15

- A step can have a `binding`: the commitments that it `serves`, its `kind`, its `author` and its `recipient`. As-Agreed then checks only those commitments at that step.
- A key that the step must have and that is not in its output gives `DROPPED`. As-Agreed does the same with `on_missing_key="undeclared"`. A field that the step does not have to give is not `DROPPED`. A different value of that field counts.
- A `takes_effect` step must have `obligor` only if its `author` or its `recipient` is the `obligor`.
- After each run, the report and the demo show the flag. The first line counts the binding terms that arrived as agreed. It also counts the terms that a hold stops, and the terms that code cannot check. It names a changed term that no hold stops. The next line counts the terms that arrived as agreed only because a hold made the step run again. Each step writes the flag to `ledger.jsonl`. Thus each step adds one record and one more read of `ledger.jsonl`.
- Give `baseline_minutes` to `report`, or `--baseline-minutes` to `as-agreed`, as your time for a manual check of one run. Then the flag shows that time when no person must look at the run.
- `as-agreed hook` reads a Claude Code `PreToolUse` input. It checks a tool call that `.as-agreed/binding.json` names against `.as-agreed/record.json`. It stops the call if a term changed, or if a must term is missing. It also stops the call if `confirmed_by` has no name, or if the check cannot run. A file tool cannot write `confirmed_by`. After a person writes it, a file tool cannot change `record.json` or `binding.json`.
- The repository is also a Claude Code plugin, `as-agreed`, with a skill and the hook. The example `examples/plugin-hold/` has a record, a binding, and a tool call for each result: pass, `DROPPED` and `WIDENED`.
- `docs/WORDLIST.md` adds the names hook, plugin, skill, binding, flag, Claude and Code.

## 0.0.3, 2026-11-07

- `as-agreed import langsmith` reads LangSmith runs: a JSON list, the API data of `/runs/query`, one run with its `child_runs`, a `.jsonl` file, or a CSV file with the same column names. It orders the runs by `dotted_order`. The order is the input of the run whose `id` is the `trace_id`.
- Each link from LangSmith keeps the `status` of its run, and its `error`. A run with `status` `error` and no output is a link with the text `error: ...`.
- `as-agreed import otlp` reads OpenTelemetry spans: OTLP JSON, one `TracesData` in a file or one on each line. The type of a step is `gen_ai.operation.name`. An agent is `gen_ai.agent.name` or `gen_ai.agent.id`. The text comes from `gen_ai.output.messages` or `gen_ai.tool.call.result`.
- A span with no text gives a link with no text. The output line tells how many, and names `OTEL_INSTRUMENTATION_GENAI_CAPTURE_CONTENT`. A trace with no text for the order stops with code 2 and tells you to use `--commitment`.
- If two traces in one import have the same first 8 characters in their id, `import langsmith` and `import otlp` name each stage folder with the full id.
- The tests `I4` and `I5` run on this new code. Thus 78 of the 82 tests of `conformance` pass, and 4 do not run.
- `README.md` names the three commands. Its line on version 0.2 is removed.

## 0.0.2, 2026-11-07

- The README starts with `pip install as-agreed`, since 0.0.1 is on PyPI.
- `as-agreed import langfuse` reads Langfuse traces: the API data, or a file from `observations_v2/`, with `camelCase` or `snake_case` keys. It writes one stage folder for each trace. With `--commitment`, the order is your file. Without it, the order is the input at the top of the trace, marked `proxy: true`.
- In each stage folder, `trace-meta.json` names each agent that the trace declares, each hand-off, and `delivered`.
- The test `I3` runs on this new code. Thus 76 of the 82 tests of `conformance` pass, and 6 do not run.

- In the last stage, the text gate marks `not found` with no date as `DANGER` (`undated absence`).
- In the last stage, the text gate marks `the only` with no dated source as `DANGER` (`unsourced superlative`).
- A line with the mark `[!]` is a claim, also when it is short.
- The first lines of `README.md` are new: they tell what the library does today.
- `readings/README.md` uses the name "hand-off" for the point between one step and the next.
- `README.md` tells which result a value below an agreed minimum gets: `WIDENED`.
- `README.md` tells which result a key such as `done` gets when it has `false` where `true` was agreed: `WEAKENED`.

## 0.0.1, 2026-11-07

- The first public release.
