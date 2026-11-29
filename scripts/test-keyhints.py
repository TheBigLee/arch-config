#!/usr/bin/env python3
"""Every row in the SUPER+H cheat sheet (KeyHints.sh) must be a real bind in
hypr/keybinds.lua. Rows that are not chords (ESC, mouse, ranges) are skipped."""
import os, re, subprocess, sys
src = os.environ.get("CHEZMOI_SOURCE", os.path.expanduser("~/.local/share/chezmoi")) + "/dot_config/hypr"
out = subprocess.run([sys.executable, src + "/scripts/executable_keybinds_parser.py", src + "/keybinds.lua"],
                     capture_output=True, text=True).stdout
ALIAS = {"ENTER": "RETURN", "SPACEBAR": "SPACE", "DEL": "DELETE"}
def norm(chord):
    parts = [ALIAS.get(p.upper(), p.upper()) for p in re.split(r"[+\s]+", chord.strip()) if p]
    return (frozenset(parts[:-1]), parts[-1]) if parts else None
binds = {norm(l.split(" — ")[0]) for l in out.splitlines() if " — " in l}
rows = re.findall(r'^\s*"([^"]*)" "([^"]*)" "[^"]*" \\$', open(src + "/scripts/executable_KeyHints.sh").read(), re.M)
fail = 0
for chord, desc in rows:
    c = re.sub(r"[\ue000-\uf8ff]", " SUPER ", chord)  # Nerd Font SUPER glyph
    if not c.strip() or c.strip() == "SUPER" or any(x in c for x in ("ESC", "mouse", "/", "=")):
        continue
    if norm(c) not in binds:
        print(f"FAIL: cheat sheet lists '{chord.strip()}' ({desc}) but no such bind"); fail = 1
print("PASS: all cheat sheet rows are real binds" if not fail else "")
sys.exit(fail)
