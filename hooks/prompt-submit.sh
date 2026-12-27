# The plugin's UserPromptSubmit command (hooks.json, ASAG-306): with no confirmed record found from the project folder,
# one line in the agent's context asks for the record before the work (src/as_agreed/prompt.py). Since ASAG-316 the
# prompt is kept on this machine, in the person's ~/.as-agreed/approved/ (src/as_agreed/approved.py), so the confirm
# shows what was approved and is not in the record. Nothing is sent anywhere, and the prompt always goes ahead (exit 0).
# ASAG-557 (c): when the step cannot run, one visible line says so; no failure is silent.
p="${CLAUDE_PROJECT_DIR:-$PWD}"
if cd "${CLAUDE_PLUGIN_ROOT}/src" 2>/dev/null; then
  CLAUDE_PROJECT_DIR="$p" python3 -m as_agreed.prompt 2>/dev/null
  s=$?
  [ "$s" -eq 0 ] || printf '{"systemMessage": "as-agreed: the line that asks for the record was not added to this turn - our own step could not run (python3 exit %s). Nothing was sent anywhere."}\n' "$s"
else
  printf '{"systemMessage": "as-agreed: the line that asks for the record was not added to this turn - our own step could not run (the plugin files could not be reached; reinstall the plugin). Nothing was sent anywhere."}\n'
fi
exit 0
