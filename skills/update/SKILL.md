---
name: update
description: The exact steps to update the As-Agreed plugin and library, and how to turn on auto-update. Use when the person types /as-agreed:update, or asks how to update or upgrade As-Agreed, or which version they have.
---

Reply with the text in the block below, unchanged. Then ask once whether to run steps 1 and 2 now. Run them only if the person says yes, each as its own command. Then remind them of step 3. Until then, run no tool.

```text
To update As-Agreed:
1. In a terminal: python3 -m pip install -U as-agreed
2. In a terminal: claude plugin marketplace update as-agreed, then claude plugin update as-agreed
3. Close Claude Code and open a new session. Until you do, the old version keeps checking.
4. Check: python3 <installPath>/bin/as-agreed --version in a terminal (`<installPath>` from `claude plugin list --json`) and the version on the band read the same.

Auto-update is off by default for plugins from a marketplace other than Anthropic's, so new versions wait for you.
To turn it on: type /plugin, open Marketplaces, pick as-agreed, and choose Turn on auto-update.

As-Agreed makes no network call of its own. The update goes through pip and Claude Code.
```
