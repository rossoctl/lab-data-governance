"""Write film/data/film-data.js from a take: its steps (who acted, when, what DAM refused and the
rule's words), each agent's rules from its description, and the company policy's rules.

  python3 scripts/film_data.py <take>
"""
import json
import pathlib
import shutil
import sys

root = pathlib.Path(__file__).resolve().parent.parent
take = sys.argv[1] if len(sys.argv) > 1 else "take1"
src = root / f"build/ui/{take}"
events = json.loads((src / "events.json").read_text())
sentry = json.loads((src / "sentry.json").read_text())

granted = {o["name"]: {"allowed": o["allowed"], "denied": o["denied"], "reasons": o.get("reasons", {})}
           for o in sentry.get("onboarded", [])}
# The company's access control rules, as DAM's database holds them (agents by name), and its
# data rules, as Sentry's rule store holds them (one per sentence, with the rules written from it).
rules = [{"text": r["text"], "roles": r["roles"], "agents": r["agents"], "operations": r["operations"]}
         for r in sentry.get("company", [])]
data_rules = sentry.get("dataRules", [])
# Steps a take recorded that the film cuts: Alice's read through qa-signoff, the same refusal as
# her label right after it.
CUT = {"a3-read"}
steps = {e["step"]: e for e in events if e["step"] not in CUT}
# The Keycloak scene recorded on its own (ui/record_kc.mjs), on its own video's clock.
if (src / "kc-events.json").exists():
    steps["keycloak"] = json.loads((src / "kc-events.json").read_text())
data = {
    "take": take,
    "videos": {who: f"media/{take}-{who}.mp4" for who in ("kc", "alice", "bob", "dev")},
    "steps": steps,
    "granted": granted,
    "rules": rules,
    "dataRules": data_rules,
    "policyVersion": (sentry.get("split") or {}).get("version"),
}
(root / "film/data/film-data.js").write_text("window.FILM = " + json.dumps(data, indent=1) + ";\n")
media = root / "film/media"
media.mkdir(parents=True, exist_ok=True)
for who in ("kc", "alice", "bob", "dev"):
    shutil.copyfile(src / f"session-{who}.mp4", media / f"{take}-{who}.mp4")
print(f"film/data/film-data.js and film/media/{take}-*.mp4 from {take}: {len(events)} steps, "
      f"{len(rules)} role rules, {sum(1 for e in events if e.get('pass') is False)} off-story")
