"""Fit the narration's holds to a take, so typing plays at its real speed.

  python3 scripts/fit_holds.py <take> [voice]

The film plays each typed prompt (and each typed description) at 1x, anchored to the narration line
that introduces it, so that line must be followed by enough silence for the typing to finish (and,
for a prompt, for the agent's work to fast-forward) before the next line speaks. Reads the take's
events and the voice's timeline.json (from a first tts.py pass), and rewrites the {hold=N} of those
lines in narration.txt. Holds only add silence after their own line, so one more tts.py pass gives
the final timing.
"""
import json
import pathlib
import re
import sys

root = pathlib.Path(__file__).resolve().parent.parent
take = sys.argv[1]
voice = sys.argv[2] if len(sys.argv) > 2 else "af_heart"
events = {e["step"]: e for e in json.loads((root / f"build/ui/{take}/events.json").read_text())}
lines = json.loads((root / f"voice/{voice}/timeline.json").read_text())

# (opening of the line the typing is anchored to, step, extra seconds after the typing ends)
# Prompts: 0.5 s lead-in, the typing, then 0.4 s to send and at least 1.4 s of fast-forward.
# Descriptions: the typing is anchored to the line itself (read aloud while typed), plus 0.6 s.
ANCHORS = [
    ("Developers and testers may", "policy", 0.6, "self"),
    ("This agent is used by", "agent-policy-q", 0.6, "self"),
    ("Bob then sends the issue back", "a3-relabel", 2.3, "ask"),
    ("Alice then tries to label", "a3-label-alice", 2.3, "ask"),
    ("Alice asks the workbench", "a1-handover", 2.3, "ask"),
    ("Bob tests it", "a1-sendback", 2.3, "ask"),
    ("Alice pushes another", "a1-closehere", 2.3, "ask"),
    ("Next, Alice asks", "a1-close", 2.3, "ask"),
    ("Then Bob asks qa-signoff", "a1-signoff", 2.3, "ask"),
    ("Alice asks for the", "a2-handover", 2.3, "ask"),
    ("Bob sends the issue back", "a2-sendback", 2.3, "ask"),
    ("Again, after another", "a2-closehere", 2.3, "ask"),
    ("Bob asks the workbench again", "a2-override", 2.3, "ask"),
    ("Reopening the issue", "a2-relabel", 2.3, "ask"),
    ("Then Alice asks", "a2-close", 2.3, "ask"),
    ("With the issue reopened", "a2-signoff", 2.3, "ask"),
    ("After one more fix", "a3-close", 2.3, "ask"),
    ("Bob verifies the fix", "a3-signoff-email", 2.3, "ask"),
    ("Bob writes the sign-off", "a3-signoff", 2.3, "ask"),
    ("Alice hands the issue", "a3-handover", 2.3, "ask"),
    ("And Bob sends it", "a3-sendback", 2.3, "ask"),
    ("Alice asks qa-signoff only", "a3-read", 2.3, "ask"),
    ("Then she asks it to comment", "a2-block-comment", 2.3, "ask"),
]
GAP_LINE = 0.30

path = root / "scripts/narration.txt"
src = path.read_text().splitlines()
text_lines = [l for l in src if l.strip()]
assert len(text_lines) == len(lines), (len(text_lines), len(lines))
HOLD = re.compile(r"\s*\{hold=[0-9.]+\}\s*$")

for opening, step, extra, mode in ANCHORS:
    idx = [i for i, l in enumerate(lines) if l["text"].startswith(opening)]
    assert len(idx) == 1, (opening, idx)
    i = idx[0]
    ev = events[step]
    typing = ev["typed"] - ev["typing"]
    spoken = lines[i]["end"] - lines[i]["start"]
    # "ask": the typing starts 0.3 s before the line; "self": with it.
    need = (0.5 + typing + extra - 0.3) if mode == "ask" else (typing + extra)
    hold = round(max(0.0, need - spoken - GAP_LINE), 1)
    line = text_lines[i]
    new = HOLD.sub("", line) + (f" {{hold={hold}}}" if hold > 0 else "")
    src[src.index(line)] = new
    text_lines[i] = new
    print(f"{step:11s} typing {typing:5.1f}s  line {spoken:4.1f}s  hold {hold}")

path.write_text("\n".join(src) + "\n")
