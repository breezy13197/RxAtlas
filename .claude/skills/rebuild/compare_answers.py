#!/usr/bin/env python3
"""
Used by the /rebuild skill. Compares the freshly built data.json with the
version in the last commit and reports, in plain language, what students
will see differently:

  - drugs added or removed (a removed drug erases students' progress for it)
  - changed answers: formula, MW, logP, H-bond donors/acceptors,
    stereocenters, groups found (with each group's category, acid/base
    answer and pKa note), and the "most basic nitrogen" and "most acidic
    proton" answers and choices
  - how many drawings moved (harmless, but worth knowing)

Usage (from the project folder):
    python3 .claude/skills/rebuild/compare_answers.py
    python3 .claude/skills/rebuild/compare_answers.py --base origin/main
        (compare with another version instead of the last commit; the
        automatic check on pull requests uses this to compare with main)
"""
import json
import subprocess
import sys


BASE = "HEAD"
if "--base" in sys.argv:
    BASE = sys.argv[sys.argv.index("--base") + 1]


def load_committed():
    try:
        raw = subprocess.check_output(["git", "show", f"{BASE}:data.json"],
                                      stderr=subprocess.DEVNULL)
    except Exception:
        sys.exit(f"No data.json in {BASE} to compare with (is this a git repository?).")
    return {d["name"]: d for d in json.loads(raw)["drugs"]}


def summarize(d):
    """The parts of a drug record that are answers, without drawing positions."""
    n_options = d.get("basicNOptions") or []
    basic = [o["label"] for o in n_options if o.get("correct")]
    return {
        "formula": d.get("formula"),
        "molecular weight": d.get("mw"),
        "logP": d.get("logp"),
        "H-bond donors": d.get("hbd"),
        "H-bond acceptors": d.get("hba"),
        "stereocenters": len(d.get("stereocenters") or []),
        "stereoisomer count": (f"{d['stereoisomers']['count']} ({d['stereoisomers']['kind']})"
                               if d.get("stereoisomers") else "(no question)"),
        # Each group with everything students are shown about it: how many
        # times it occurs, its category, the acid/base answer and the pKa note.
        "groups found": sorted(
            f"{m['label']} x{len(m.get('boxes') or [])} "
            f"[{m.get('category')}; {m.get('acidBase')}; {m.get('pka')}]"
            for m in (d.get("matches") or [])),
        "most basic nitrogen answer": basic[0] if basic else "(no question)",
        # The wording of every nitrogen choice, right or wrong, since students
        # read the explanation for whichever one they pick.
        "nitrogen choices": sorted(
            ("CORRECT: " if o.get("correct") else "") + o.get("label", "")
            for o in n_options),
        "groups used in 'Which drug contains'": sorted(m["label"] for m in d.get("matches") or [] if m.get("clear")) if "maybe" in d else None,
        "never offered as lacking": sorted(d["maybe"]) if "maybe" in d else None,
        "donor/acceptor atoms": sorted(f"{kind}: {role}" for _, _, role, kind in d["hbRoles"]) if "hbRoles" in d else None,
        "ionization": (f"{d['ionization']['forms']} from " + ", ".join(f"{g['name']} {g['pka']}" for g in d["ionization"]["groups"])
                       if d.get("ionization") else "(no question)") if "hbRoles" in d else None,
        "most acidic proton choices": sorted(("CORRECT: " if m["correct"] else "") + f"{m['name']}: {m['shown']}. {m['why']}"
                                             for m in d.get("acidicHOptions") or []) or "(no question)",
    }


def common(x, other):
    """x with only the fields that `other` also has, so a field added in this
    update (such as atom positions) doesn't count as a moved drawing."""
    if isinstance(x, dict) and isinstance(other, dict):
        return {k: common(v, other[k]) for k, v in x.items() if k in other}
    if isinstance(x, list) and isinstance(other, list) and len(x) == len(other):
        return [common(v, o) for v, o in zip(x, other)]
    return x


old = load_committed()
data = json.load(open("data.json"))
new = {d["name"]: d for d in data["drugs"]}
# A renamed drug (RENAMED in process.py) keeps its ID and saved progress, so
# compare it with its old self instead of calling it removed and added.
renamed = {o: n for o, n in data.get("renamed", {}).items() if o in old and n in new and n not in old}
for o, n in renamed.items():
    old[n] = old.pop(o)

removed = sorted(set(old) - set(new))
added = sorted(set(new) - set(old))
changed, redrawn = [], 0
for name in sorted(set(old) & set(new)):
    a, b = summarize(old[name]), summarize(new[name])
    diffs = [(k, a[k], b[k]) for k in a if a[k] != b[k] and a[k] is not None]  # None: the older version didn't have this question type
    if diffs:
        changed.append((name, diffs))
    elif common(old[name], new[name]) != common(new[name], old[name]):
        redrawn += 1

print(f"Drugs before: {len(old)}   Drugs now: {len(new)}")
for o, n in renamed.items():
    print(f"\nRENAMED (saved progress is kept): {o} -> {n}")
if removed:
    print(f"\nREMOVED ({len(removed)}) - students lose saved progress for these:")
    for n in removed:
        print(f"  - {n}")
if added:
    print(f"\nADDED ({len(added)}):")
    for n in added:
        print(f"  + {n}")
if changed:
    print(f"\nANSWERS CHANGED for {len(changed)} existing drug(s) - check the chemistry:")
    for name, diffs in changed:
        print(f"  {name}")
        for k, a, b in diffs:
            if isinstance(a, list) and isinstance(b, list):
                # Show only the entries that changed, not the whole list.
                print(f"      {k}:")
                for item in a:
                    if item not in b:
                        print(f"          was: {item}")
                for item in b:
                    if item not in a:
                        print(f"          now: {item}")
            else:
                print(f"      {k}: {a}  ->  {b}")
print(f"\nDrawings that moved but answers unchanged: {redrawn}")
if not (removed or added or changed or redrawn):
    print("No differences from " + ("the last commit." if BASE == "HEAD" else f"{BASE}."))
