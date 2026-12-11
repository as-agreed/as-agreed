---
name: help
description: Lists every As-Agreed command and what the two buttons on the band do. Use when the person types /as-agreed:help, or asks what As-Agreed does, how to use it, or which commands it has.
---

Reply with the text in the block below, unchanged, and nothing before or after it. Run no tool and change nothing: this command only shows.

```text
As-Agreed: what you agreed is what arrives.
Give a task with a limit, a date or a must-not. The agent writes the terms down, you confirm them,
and each step that owes a term is checked against what you confirmed.

The band above the prompt has two buttons:
  The mode word on the left: a click moves it Watch, Ask me, Proactive.
  Board ↗ on the right: the page of what was agreed and what arrived.

Modes
  /as-agreed watch       Watch: shows and counts each break, stops nothing.
  /as-agreed ask         Ask me: asks you at each break.
  /as-agreed proactive   Proactive: stops the step and has the agent redo it, then asks you after 2 tries.
Switch: type one of these lines, or click the mode on the band. Only you switch it, never the agent.
Board: the Board button on the band, from the first screen.
Statement: run `python3 <installPath>/bin/as-agreed statement <folder>` in your terminal; it writes the Statement page.

Commands
  /as-agreed             your version and mode
  /as-agreed:help        this list
  /as-agreed:update      how to update, and how to turn on auto-update
  /as-agreed:as-agreed   the agent's steps for writing the terms down; the agent uses it by itself

In a terminal: as-agreed --version shows the version; as-agreed demo shows a step held before it takes effect.
```
