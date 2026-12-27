# The plugin's command for PreToolUse, PostToolUse and Stop (hooks.json): start the library's check only where a
# record may be found, so a project with none pays no Python start. It errs toward starting the check; the check
# itself decides (src/as_agreed/locate.py): the project's .as-agreed/binding.json, AS_AGREED_RECORD, or a
# .as-agreed-record pointer in the start folder or a parent. A start folder with a . or .. segment always starts
# it: the shell follows links before .., the check does not, so the two could read different folders.
# ASAG-556, Yuri's words of 2026-12-27 evening: a check that cannot run no longer stops the call everywhere. The
# event kind, the record's mode and any term with its own hold or ask setting decide: in Watch the call goes
# through and one plain line says it was not checked; a hold the person asked for - the mode, or a term's own
# setting - stops a PreToolUse call, with why and how to continue; a Stop or PostToolUse event is never blocked
# (the call has run, and a Stop hook that exits 2 keeps the agent working). No failure is silent. The event kind
# is read as Claude Code writes it; a call whose own text embeds another kind's line can be sorted wrong - only
# here, only while the check is broken, and the line still says what happened.
# An AskUserQuestion call is the person's answer, not a step: it goes to as_agreed.approved (which never stops a
# call and prints nothing), with no second command of its own.
input=$(cat)
p="${CLAUDE_PROJECT_DIR:-$PWD}"
case "$p" in /*) ;; *) p="$PWD/$p" ;; esac
case "$p/" in */./* | */../*) dotted=1 ;; *) dotted= ;; esac
d="$p"
while [ ! -e "$d/.as-agreed-record" ] && [ ! -L "$d/.as-agreed-record" ] && [ "${d%/*}" != "$d" ]; do
  d="${d%/*}"
done
# ASAG-557 (a): PreToolUse is read first. A call whose input holds a nested "hook_event_name" of another kind
# (a tool sending a hook payload through its own fields) was taken for that event - Stop was read first, so with
# the check broken a held payment ran. When in doubt the call is read as the kind that can be stopped.
kind=pre
if printf '%s' "$input" | grep -q '"hook_event_name": *"PreToolUse"'; then
  kind=pre
elif printf '%s' "$input" | grep -q '"hook_event_name": *"PostToolUse"'; then
  kind=post
elif printf '%s' "$input" | grep -q '"hook_event_name": *"Stop"'; then
  kind=stop
fi
if [ "$kind" = post ] && printf '%s' "$input" | grep -q '"tool_name": *"AskUserQuestion"'; then
  # ASAG-557 (c): the person's answer is kept after the fact, so this never stops work - but its own failure is
  # said in one visible line, never silent.
  if cd "${CLAUDE_PLUGIN_ROOT}/src" 2>/dev/null; then
    printf '%s' "$input" | CLAUDE_PROJECT_DIR="$p" python3 -m as_agreed.approved >/dev/null 2>&1
    s=$?
    [ "$s" -eq 0 ] || printf '{"systemMessage": "as-agreed: your answer was not kept - our own step could not run (python3 exit %s). Nothing was written to the record."}\n' "$s"
  else
    printf '{"systemMessage": "as-agreed: your answer was not kept - our own step could not run (the plugin files could not be reached; reinstall the plugin). Nothing was written to the record."}\n'
  fi
  exit 0
fi
if [ -z "$dotted" ] && [ ! -f "$p/.as-agreed/binding.json" ] && [ -z "${AS_AGREED_RECORD:-}" ] &&
   [ ! -e "$d/.as-agreed-record" ] && [ ! -L "$d/.as-agreed-record" ]; then
  exit 0
fi

# A failure of our own: the mode the person chose decides the call's fate, read as as_agreed.mode reads it (no
# file, or one that cannot be read, is Watch); a mode we could not read at all stops the call.
note() {
  why="$1"
  if [ "$kind" = pre ]; then
    rec=""
    if [ -f "$p/.as-agreed/binding.json" ]; then
      rec="$p/.as-agreed"
    elif [ -n "${AS_AGREED_RECORD:-}" ]; then
      case "$AS_AGREED_RECORD" in
        "~"*) rec="$HOME/${AS_AGREED_RECORD#"~/"}" ;;  # ASAG-557 (b): quoted, or the tilde stays in the path
        /*) rec="$AS_AGREED_RECORD" ;;
        *) rec="$p/$AS_AGREED_RECORD" ;;
      esac
    elif [ -e "$d/.as-agreed-record" ] || [ -L "$d/.as-agreed-record" ]; then
      line=$(cat "$d/.as-agreed-record" 2>/dev/null) || line=""
      if [ -n "$line" ]; then
        case "$line" in
          "~"*) rec="$HOME/${line#"~/"}" ;;  # ASAG-557 (b): quoted, or the tilde stays in the path
          /*) rec="$line" ;;
          *) rec="$d/$line" ;;
        esac
      fi
    fi
    m=$(sed -n 's/.*"mode"[[:space:]]*:[[:space:]]*"\([a-z][a-z]*\)".*/\1/p' "$rec/mode.json" 2>/dev/null | head -1)
    n=$(grep -c -E '"setting"[[:space:]]*:[[:space:]]*"(hold|ask)"' "$rec/record.json" 2>/dev/null)
    case "$n" in '' | *[!0-9]*) n=1 ;; esac  # unreadable: pass only when the count is 0
    if [ -n "$rec" ] && [ "$m" != proactive ] && [ "$m" != ask ] && [ "$n" -eq 0 ]; then
      printf '{"systemMessage": "as-agreed: this call was not checked. Our own check could not run (%s). Watch is on, so the call ran; nothing was compared with the record."}\n' "$why"
      exit 0
    fi
    echo "as-agreed: this call did not run. Our own check could not run ($why)." >&2
    echo 'The record asks for holds here (the mode, or a term with its own hold or ask), so a call that could not be checked is stopped rather than let through. How to continue: tell the person - repair the plugin (reinstall it) and repeat this call; when only the mode held it, they can run `as-agreed mode watch` to let calls run while the check is broken; a term with its own hold or ask stays either way. Nothing was compared with the record.' >&2
    exit 2
  fi
  printf '{"systemMessage": "as-agreed: not checked - our own check could not run (%s); nothing was compared with the record."}\n' "$why"
  exit 0
}

if ! cd "${CLAUDE_PLUGIN_ROOT}/src" 2>/dev/null; then
  note "the plugin's src folder could not be reached; reinstall the plugin"
fi
printf '%s' "$input" | CLAUDE_PROJECT_DIR="$p" python3 -m as_agreed hook
s=$?
case "$s" in
  0) exit 0 ;;
  2) if [ "$kind" = pre ]; then exit 2; fi  # the check's own refusal, its reason already printed
    printf '{"systemMessage": "as-agreed: not checked - our own check could not finish; nothing was compared with the record."}\n'
    exit 0 ;;
  *) note "the check crashed before it could decide (python3 exit $s)" ;;
esac
