# The plugin's PostToolUse command on AskUserQuestion (hooks.json, ASAG-316): keeps each question with the answer the
# person chose or typed in the project's .as-agreed/approved.jsonl, until the record is confirmed
# (src/as_agreed/approved.py). It prints nothing, sends nothing, and never stops a call (exit 0).
p="${CLAUDE_PROJECT_DIR:-$PWD}"
cd "${CLAUDE_PLUGIN_ROOT}/src" 2>/dev/null && CLAUDE_PROJECT_DIR="$p" python3 -m as_agreed.approved >/dev/null 2>&1
exit 0
