"""Apply the update-path changes (0.3.9 round 2, red item 2): the README Updating section, the CHANGELOG 0.3.9
entry (one section, the update lines that work), and version.py's hint. Throwaway; deleted after the commit."""
import re
from pathlib import Path

# --- README: the Updating section as notes-update.md has it (the old lines came in with d2c55bd)
p = Path("README.md")
t = p.read_text()
old = """## Updating

- In Claude Code: /plugin update as-agreed, then start a new session.
- In a terminal: python3 -m pip install -U as-agreed
- Check your version: python3 -m pip show as-agreed
"""
new = """## Updating

- In a terminal: python3 -m pip install -U as-agreed
- In a terminal: claude plugin update as-agreed
- Close Claude Code and open a new session.
- Check: the first line of your next confirm reads "as-agreed" with the new version.
"""
assert old in t, "README updating"
p.write_text(t.replace(old, new))

# --- version.py: the in-product hint names the plugin update too
p = Path("src/as_agreed/version.py")
t = p.read_text()
old = 'DEFAULT_COMMAND = "python3 -m pip install -U as-agreed"  # ASAG-360\'s documented terminal line'
new = ("DEFAULT_COMMAND = \"python3 -m pip install -U as-agreed\"  # ASAG-360's documented terminal line\n"
       'PLUGIN_COMMAND = "claude plugin update as-agreed"  # the plugin updates in a terminal, never in the chat')
assert old in t, "version constants"
t = t.replace(old, new)
old = '''    return f"{out}. To update: {DEFAULT_COMMAND}."'''
new = '''    return f"{out}. To update: {DEFAULT_COMMAND}, then {PLUGIN_COMMAND}, both in a terminal."'''
assert old in t, "version hint"
t = t.replace(old, new)
old = '''says>. To update: <one command>."'''
new = '''says>. To update: <the two terminal commands>."'''
assert old in t, "version docstring"
t = t.replace(old, new)
p.write_text(t)

# --- CHANGELOG: one 0.3.9 section; the identical released copies deduped; the update lines that work
p = Path("CHANGELOG.md")
lines = p.read_text().splitlines(keepends=True)

starts = [i for i, ln in enumerate(lines) if ln.startswith("## ")]
seen, drop = {}, []
for idx, start in enumerate(starts):
    head = lines[start].lstrip("# ").strip()
    end = starts[idx + 1] if idx + 1 < len(starts) else len(lines)
    if head in seen:
        drop.append((start, end))
    else:
        seen[head] = start
for start, end in reversed(drop):
    del lines[start:end]

t = "".join(lines)
secs = list(re.finditer(r"(?ms)^## (0\.3\.9[^\n]*)\n(.*?)(?=^## |\Z)", t))
assert len(secs) == 2, [m.group(1) for m in secs]  # the stale twin was dropped with the identical copies
batch, mid = secs
body = mid.group(2)
cut = body.index("To update from 0.3.8:")
entry, tail = body[:cut], body[cut:]
known = tail.index("Known limits:")
tail = tail[known:]

held_line = ('- A term a hold stopped at a step reads Held, with the reason "did not match what was agreed". '
             '"Lost" stays only for a term that never arrived and nothing stopped. The band has read Held since '
             "0.3.7; the Statement and the run report read it too.\n")
upd_line = ("- The update lines name the plugin update in a terminal: `claude plugin update as-agreed`. The line "
            "in the chat, `/plugin update as-agreed`, did nothing when it was run.\n")
update_block = ("To update from 0.3.8 or 0.3.7:\n\n"
                "- In a terminal: `python3 -m pip install -U as-agreed`.\n"
                "- In a terminal: `claude plugin update as-agreed`.\n"
                "- Close Claude Code and open a new session.\n"
                '- Check: the first line of your next confirm reads "as-agreed 0.3.9".\n\n')

new_section = ("## 0.3.9 (batch, not released)\n\n"
               + batch.group(2).rstrip("\n") + "\n"
               + entry.rstrip("\n") + "\n"
               + held_line + upd_line + "\n"
               + update_block + tail)
out = t[:batch.start()] + new_section + t[mid.end():]
p.write_text(out)

n = len(re.findall(r"(?m)^## ", out))
first_39 = out[:out.index("## 0.3.8")]
print("CHANGELOG headings:", n)
print("old command in the 0.3.9 section:", "/plugin update" in first_39)
print("0.3.9 headings:", len(re.findall(r"(?m)^## 0\.3\.9", out)))
