# The plugin's UserPromptSubmit command (hooks.json, ASAG-306): with no confirmed record found from the project folder,
# one line in the agent's context asks for the record before the work (src/as_agreed/prompt.py). Since ASAG-316 the
# prompt is kept on this machine, in the project's .as-agreed/approved.jsonl (src/as_agreed/approved.py), so the confirm
# shows what was approved and is not in the record. Nothing is sent anywhere, and the prompt always goes ahead (exit 0).
p="${CLAUDE_PROJECT_DIR:-$PWD}"
cd "${CLAUDE_PLUGIN_ROOT}/src" 2>/dev/null && CLAUDE_PROJECT_DIR="$p" python3 -m as_agreed.prompt 2>/dev/null
exit 0
