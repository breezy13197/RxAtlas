"""
Post-build validation for the Rx Substructure Atlas pipeline.

Run this AFTER process.py + minify_svg.py and BEFORE build.py. It catches the
failure modes that are silent at runtime — a new group that never appears in a
quiz, a renamed drug that wipes out students' saved progress for it, a pattern
that matches nothing.

Usage:
    python3 validate.py
    python3 validate.py --strict        # warnings also exit non-zero

Exit codes:  0 = clean (or warnings only)   1 = errors found
"""

import argparse, csv, json, os, re, subprocess, sys
from collections import Counter

# --- pretty output ---------------------------------------------------------
ERRORS, WARNINGS, NOTES = [], [], []
def error(msg, detail=""): ERRORS.append((msg, detail))
def warn(msg, detail=""): WARNINGS.append((msg, detail))
def note(msg, detail=""): NOTES.append((msg, detail))

def slugify(name):
    """Must stay identical to slugify() in process.py."""
    return re.sub(r'[^a-z0-9]+', '_', name.lower()).strip('_')


def read_csv(path):
    if not os.path.exists(path):
        sys.exit(f"ERROR: {path} not found. Run this from the pipeline directory.")
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def extract_confuse_groups(template_path):
    """Parses CONFUSE_GROUPS out of app_template.html so the quiz's distractor
    table can be checked against patterns.csv. Returns None if it can't be found."""
    if not os.path.exists(template_path):
        return None
    src = open(template_path, encoding="utf-8").read()
    try:
        block = src[src.index("const CONFUSE_GROUPS"):src.index("function confusablesFor")]
    except ValueError:
        return None
    return [re.findall(r'"([^"]+)"', line) for line in block.split("\n") if '["' in line]


def confusables_for(label, groups, match_counts=None):
    """Mirrors confusablesFor() in app_template.html, which skips labels that
    match zero drugs."""
    for g in groups:
        if label in g:
            return [x for x in g if x != label and (match_counts is None or match_counts[x] > 0)]
    return []


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--template", default="app_template.html")
    ap.add_argument("--drugs", default="drugs.csv")
    ap.add_argument("--patterns", default="patterns.csv")
    ap.add_argument("--data", default="data.json")
    ap.add_argument("--svgs", default="svgs_min.json")
    ap.add_argument("--strict", action="store_true", help="treat warnings as failures")
    args = ap.parse_args()

    drugs_csv = read_csv(args.drugs)
    patterns_csv = read_csv(args.patterns)

    for p in (args.data, args.svgs):
        if not os.path.exists(p):
            sys.exit(f"ERROR: {p} not found — run process.py and minify_svg.py first.")
    data = json.load(open(args.data))
    svgs = json.load(open(args.svgs))
    drugs = data["drugs"]

    # ---- 1. source CSV integrity ------------------------------------------
    names = [d["generic_name"].strip() for d in drugs_csv if d.get("generic_name", "").strip()]
    for name, n in Counter(names).items():
        if n > 1:
            error(f"duplicate generic_name in drugs.csv: {name!r} appears {n}x")

    slug_owners = {}
    for name in names:
        slug_owners.setdefault(slugify(name), []).append(name)
    for slug, owners in slug_owners.items():
        if len(owners) > 1:
            error(f"slug collision: {' and '.join(repr(o) for o in owners)} both slugify to {slug!r}",
                  "One will silently overwrite the other's structure drawing.")

    labels = [p["label"].strip() for p in patterns_csv if p.get("label", "").strip()]
    for label, n in Counter(labels).items():
        if n > 1:
            error(f"duplicate label in patterns.csv: {label!r} appears {n}x")

    for p in patterns_csv:
        label = p.get("label", "").strip()
        if not label:
            continue
        cat = p.get("category", "").strip()
        if cat not in ("Heterocycle", "Functional group"):
            error(f"{label!r} has category={cat!r}",
                  "Must be exactly 'Heterocycle' or 'Functional group' — anything else "
                  "vanishes from the sidebar and the quiz category filter.")
        if not p.get("pka_note", "").strip():
            warn(f"{label!r} has a blank pka_note", "Feedback text will show an empty parenthetical.")

    # ---- 2. did every drug survive processing? ----------------------------
    processed = {d["name"] for d in drugs}
    for name in names:
        if name not in processed:
            error(f"{name!r} is in drugs.csv but not in data.json",
                  "RDKit could not parse its SMILES — check process.py's stderr output.")

    # ---- 3. data.json <-> svgs_min.json coherence -------------------------
    data_slugs = {d["slug"] for d in drugs}
    svg_slugs = set(svgs)
    if data_slugs - svg_slugs:
        error(f"{len(data_slugs - svg_slugs)} drug(s) have no SVG: {sorted(data_slugs - svg_slugs)[:5]}",
              "Structures will render blank. Re-run minify_svg.py.")
    if svg_slugs - data_slugs:
        warn(f"{len(svg_slugs - data_slugs)} orphan SVG(s) with no drug record",
             "Harmless, but they inflate the payload — regenerate both files together.")

    W, H = data["canvas"]
    for d in drugs:
        for m in d["matches"]:
            for box in m["boxes"]:
                x0, y0, x1, y1 = box
                if not (0 <= x0 <= x1 <= W and 0 <= y0 <= y1 <= H):
                    error(f"{d['name']}: highlight box {box} falls outside the {W}x{H} canvas",
                          "data.json and svgs_min.json are probably from different runs.")
                    break

    # ---- 4. drug stability vs. the last committed version -----------------
    # Students' saved progress refers to drugs by slug, and their question banks
    # by name. A drug that disappears takes that saved history with it.
    try:
        committed = subprocess.run(["git", "show", f"HEAD:{args.data}"], capture_output=True, text=True, check=True).stdout
        old_data = json.loads(committed)
        old_drugs = old_data["drugs"]
    except Exception:
        old_drugs = None
    if old_drugs is not None:
        renamed = data.get("renamed", {})  # old name -> new name
        now = {d["name"] for d in drugs}
        for old, new in renamed.items():
            if new not in now or old in now:
                error(f"RENAMED in process.py says {old!r} is now {new!r}, but drugs.csv doesn't agree",
                      "drugs.csv must have the new name and not the old one, or saved work for this drug is lost.")
        dropped = old_data.get("renamed", {}).keys() - renamed.keys()
        if dropped:
            error(f"renamed drug(s) are missing from RENAMED in process.py: {sorted(dropped)}",
                  "Saved question banks and old backups that use the old name would lose this drug. Put the entry back.")
        lost = {d["slug"] for d in old_drugs} - data_slugs
        if lost:
            warn(f"{len(lost)} drug(s) in the last committed version have disappeared: {sorted(lost)[:8]}",
                 "Students' saved progress and question-bank entries for these drugs will be dropped "
                 "the next time they open the page. Fine if intended; otherwise check for a renamed drug, and list it in RENAMED in process.py.")
        added = data_slugs - {d["slug"] for d in old_drugs}
        if added:
            note(f"{len(added)} new drug(s) since the last commit")
    else:
        note("no committed data.json found to compare against — skipping drug-stability check")

    # ---- 5. quiz reachability (the silent one) ----------------------------
    match_counts = Counter()
    for d in drugs:
        for m in d["matches"]:
            match_counts[m["label"]] += 1

    for label in labels:
        if match_counts[label] == 0:
            warn(f"{label!r} matches zero drugs",
                 "Its SMARTS may be wrong, or no drug in the set contains it. "
                 "It will not appear anywhere in the app.")

    groups = extract_confuse_groups(args.template)
    if groups is None:
        warn(f"could not read CONFUSE_GROUPS from {args.template} — skipping quiz-reachability check")
    else:
        # The six degree-of-substitution labels are deliberately excluded: they're
        # quizzed by the 'degree' question type instead of 'identify'.
        DEGREE_LABELS = {'Primary amine', 'Secondary amine', 'Tertiary amine',
                         'Primary alcohol', 'Secondary alcohol', 'Tertiary alcohol'}
        in_groups = {x for g in groups for x in g}

        for label in labels:
            if label in DEGREE_LABELS or match_counts[label] == 0:
                continue
            n = len(confusables_for(label, groups, match_counts))
            if n < 3:
                warn(f"{label!r} ({match_counts[label]} drugs) can never appear in an identify-type quiz",
                     f"It has {n} confusable(s) in CONFUSE_GROUPS; buildCandidatePool() requires 3. "
                     f"Add it to a row in CONFUSE_GROUPS in app_template.html. (It is still reachable in "
                     f"'Click the Group' mode, which needs no confusables.)")

        for stale in sorted(in_groups - set(labels)):
            warn(f"CONFUSE_GROUPS lists {stale!r}, which is not in patterns.csv",
                 "The app skips it automatically, so it is never offered as an answer; "
                 "remove it or fix the spelling.")

        for label in labels:
            if label in DEGREE_LABELS and match_counts[label] == 0:
                warn(f"degree-of-substitution label {label!r} matches no drugs",
                     "The 'Degree of Substitution' quiz mode depends on these six exact labels.")

    # ---- 5a. acid/base labels that depend on the drug ------------------------
    # process.py judges piperidine-type rings (ring_acid_base) and primary, secondary
    # and tertiary amines (amine_acid_base) by their N in each drug. These clear-cut cases guard against sliding back to one label for all.
    by_name = {d["name"]: {m["label"]: m["acidBase"] for m in d["matches"]} for d in drugs}
    for (name, label), want in {
        ("Haloperidol", "Piperidine"): "basic", ("Loratadine", "Piperidine"): "neutral",
        ("Enalapril", "Pyrrolidine"): "neutral", ("Rivaroxaban", "Morpholine"): "neutral",
        ("Cetirizine", "Piperazine"): "basic", ("Ipratropium bromide", "Quaternary amine"): "charged",
        ("Gabapentin", "Primary amine"): "basic", ("Sulfamethoxazole", "Primary amine"): "unclear",
        ("Amoxicillin", "Primary amine"): "basic", ("Propranolol", "Secondary amine"): "basic", ("Diclofenac", "Secondary amine"): "unclear",
        ("Haloperidol", "Tertiary amine"): "basic", ("Lidocaine", "Tertiary amine"): "basic",
        ("Linezolid", "Tertiary amine"): "unclear", ("Moclobemide", "Tertiary amine"): "unclear",
        ("Enalapril", "Secondary amine"): "basic", ("Lisinopril", "Secondary amine"): "basic",
        ("Sildenafil", "Sulfonamide"): "neutral", ("Celecoxib", "Sulfonamide"): "acidic",
        ("Caffeine", "Imide"): "neutral", ("Losartan", "Tetrazole"): "acidic", ("Cefazolin", "Tetrazole"): "neutral",
        ("Trazodone", "Pyridine"): "neutral", ("Nicotine", "Pyridine"): "basic", ("Domperidone", "Benzimidazole"): "neutral",
        ("Pyridostigmine", "Pyridine"): "charged", ("Zafirlukast", "Acyl sulfonamide"): "acidic",
        ("Metronidazole", "Imidazole"): "unclear", ("Midazolam", "Imidazole"): "basic", ("Caffeine", "Pyrimidine"): "unclear", ("Tenofovir alafenamide", "Pyrimidine"): "unclear",
        ("Azathioprine", "Imidazole"): "unclear", ("Tenofovir alafenamide", "Imidazole"): "unclear", ("Fruquintinib", "Quinazoline"): "unclear", ("Mefloquine", "Quinoline"): "unclear", ("Omeprazole", "Pyridine"): "basic",
        ("Chloroquine", "Quinoline"): "basic", ("Ketoconazole", "Imidazole"): "basic", ("Cimetidine", "Guanidine"): "neutral",
        ("Meloxicam", "Enol"): "acidic", ("Doxycycline", "Enol"): "acidic", ("Naldemedine", "Enol"): "unclear",
        ("Isoniazid", "Hydrazide/hydrazine"): "neutral", ("Hydralazine", "Hydrazide/hydrazine"): "basic",
    }.items():
        got = by_name.get(name, {}).get(label)
        if name in by_name and got != want:
            error(f"{name}: {label} is labeled {got!r}, but it should be {want!r}",
                  "Check ring_acid_base(), amine_acid_base() and other_acid_base() in process.py and the acid_base column of patterns.csv.")
    for d in drugs:
        for m in d["matches"]:
            if m["acidBase"] not in ("acidic", "basic", "neutral", "charged", "unclear"):
                error(f"{d['name']}: {m['label']} has the unknown acid/base label {m['acidBase']!r}")

    # ---- 5b. "Most Basic Nitrogen" answers must actually be basic ------------
    # process.py only offers a question when its correct answer scores as a real
    # base. This guards against the classifier regressing to the old behavior of
    # calling a non-basic N (isoxazole, pyridinium, imine...) "the most basic".
    BASIC_FAMILIES = ("Simple aliphatic amine", "Aliphatic amine — the most basic N here", "Amine next to a carbonyl",
                      "Imidazole-type nitrogen", "Pyridine-type nitrogen —")
    for d in drugs:
        for o in d.get("basicNOptions") or []:
            if o["correct"] and not o["label"].startswith(BASIC_FAMILIES):
                error(f"{d['name']}: 'Most Basic Nitrogen' answer is not a basic group",
                      f"The marked correct answer is: {o['label']!r}. Students would be told a "
                      f"non-basic nitrogen is the most basic. Check classify_nitrogen() in process.py.")

    # ---- 5c. stereochemistry answers (Tap the Stereocenters, Stereoisomer Count)
    # Each stereocenter must point at a real atom, so taps on it are marked right;
    # each stereoisomer count must follow the 2^n rule or the meso exception.
    for d in drugs:
        atoms = d.get("atoms") or []
        for pt in d["stereocenters"]:
            if not 0 <= pt.get("atom", -1) < len(atoms) or atoms[pt["atom"]] is None:
                error(f"{d['name']}: a stereocenter is not linked to an atom",
                      "'Tap the Stereocenters' could never mark it correct. Re-run process.py.")
        s = d.get("stereoisomers")
        if s:
            n = s["centers"] + s["doubleBonds"]
            if s["centers"] != len(d["stereocenters"]):
                error(f"{d['name']}: stereoisomer count uses {s['centers']} stereocenters, "
                      f"but the Stereocenters quiz counts {len(d['stereocenters'])}",
                      "The two questions would contradict each other. Check stereoisomer_count() in process.py.")
            expected = 3 if s["kind"] == "meso" else 2 ** n
            if s["count"] != expected or (s["kind"] == "meso" and (s["centers"], s["doubleBonds"]) != (2, 0)):
                error(f"{d['name']}: stereoisomer count {s['count']} does not fit the {s['kind']!r} rule",
                      "Students would be given an unexplained count. Check stereoisomer_count() in process.py.")
    # An amine nitrogen is left out of the stereocenters (process.py
    # find_stereocenters). That is right for quinine's cage N1, but a few
    # nitrogens are real stereocenters (Troger's base), so a new case needs a look.
    for d in drugs:
        if d.get("amineN") and d["name"] != "Quinine":
            warn(f"{d['name']}: an amine nitrogen was left out of its stereocenters",
                 "Check that this nitrogen really can't be a stereocenter (it isn't one only if "
                 "it flips rapidly or is tied to another stereocenter, as in quinine).")
    # Adamantane bridgeheads are left out of the stereocenters (process.py
    # find_stereocenters). Checked for vildagliptin; a new drug needs a look.
    for d in drugs:
        if d.get("adamantane") and d["name"] != "Vildagliptin":
            warn(f"{d['name']}: adamantane bridgehead(s) were left out of its stereocenters",
                 "Check that none of them is a real stereocenter in this drug.")
    isomer_drugs = [d for d in drugs if d.get("stereoisomers")]
    meso = [d["name"] for d in isomer_drugs if d["stereoisomers"]["kind"] == "meso"]
    if meso:
        note(f"{len(meso)} drug(s) are asked about as meso exceptions (3 stereoisomers, not 4)", ", ".join(meso))

    # ---- 5d. "Which drug contains", "Donor or acceptor" and "Ionization" -------
    by = {d["name"]: d for d in drugs}
    for d in drugs:
        both = {m["label"] for m in d["matches"]} & set(d["maybe"])
        if both:
            error(f"{d['name']}: {sorted(both)} is both found and 'maybe'", "Check contains_check() in process.py.")
        ion = d.get("ionization")
        for ph, form in (ion or {}).get("forms", {}).items():
            # work the answer out again from the pKa values, independently of process.py
            charges = {"-" if g["kind"] == "acid" else "+" for g in ion["groups"]
                       if (float(ph) > g["pka"]) == (g["kind"] == "acid")}
            want = {"": "neutral", "+": "cation", "-": "anion", "+-": "zwitterion"}["".join(sorted(charges))]
            if form != want or any(abs(float(ph) - g["pka"]) < 0.99 for g in ion["groups"]):
                error(f"{d['name']}: the ionization answer at pH {ph} is {form!r}, but its pKa values give {want!r} or are too close to call",
                      "Check PKA and ionization() in process.py.")
    # Clear-cut textbook cases: (drug, group) that must, or must never, be offered as containing the group.
    for (name, label), want in {
        ("Nicotine", "Pyridine"): "clear", ("Nifedipine", "Pyridine"): "maybe", ("Chloroquine", "Pyridine"): "tagged",
        ("Ciprofloxacin", "Quinoline"): "tagged", ("Indomethacin", "Pyrrole"): "tagged", ("Ketoconazole", "Imidazole"): "clear",
        ("Caffeine", "Imide"): "tagged", ("Alprazolam", "Benzodiazepine (7-membered N,N)"): "maybe", ("Diazepam", "Benzodiazepine (7-membered N,N)"): "clear",
        ("Albendazole", "Ester"): "maybe", ("Zofenopril", "Ester"): "maybe", ("Allopurinol", "Purine (xanthine/guanine core)"): "maybe", ("Fluorouracil", "Aromatic halide"): "tagged", ("Aztreonam", "Sulfonamide"): "tagged", ("Lidocaine", "Ester"): "no", ("Glyburide", "Urea"): "maybe", ("Haloperidol", "Pyridine"): "no",
        ("Aspirin", "Carboxylic acid"): "clear", ("Bicalutamide", "Sulfoxide"): "no", ("Meloxicam", "Enol"): "clear", ("Warfarin", "Enol"): "maybe",
    }.items():
        if name not in by:
            continue
        m = next((m for m in by[name]["matches"] if m["label"] == label), None)
        got = ("clear" if m.get("clear") else "tagged") if m else "maybe" if label in by[name]["maybe"] else "no"
        if got != want:
            error(f"{name}: 'Which drug contains' treats {label} as {got!r}, but it should be {want!r}", "Check contains_check() and LOOKALIKES in process.py.")
    for (name, kind), want in {
        ("Propranolol", "alcohol"): "both", ("Propranolol", "amineNH"): "both", ("Propranolol", "ether"): "acceptor",
        ("Pantoprazole", "pyrroleNH"): "donor", ("Pantoprazole", "pyridineN"): "acceptor", ("Lidocaine", "amideNH"): "donor",
        ("Diazepam", "amideN"): "neither", ("Neostigmine", "quaternary"): "neither", ("Acetaminophen", "phenol"): "both",
    }.items():
        got = {r[2] for r in by[name]["hbRoles"] if r[3] == kind} if name in by else {want}
        if got != {want}:
            error(f"{name}: its {kind} atom is called {sorted(got)}, but it should be {want!r}", "Check hbond_role() in process.py.")

    # ---- 5e. "Most Acidic Proton": one clear, genuinely acidic winner per drug --------
    # Worked out again from data.json, separately from acidic_proton() in process.py.
    for d in drugs:
        marks = d.get("acidicHOptions")
        if not marks:
            continue
        right, wrong = [m for m in marks if m["correct"]], [m for m in marks if not m["correct"]]
        if len(right) != 1 or not 1 <= len(wrong) <= 3:
            error(f"{d['name']}: 'Most Acidic Proton' has {len(right)} right and {len(wrong)} wrong choices",
                  "It needs exactly one right answer and one to three others. Check MOST_ACIDIC in process.py.")
        elif right[0]["pka"] > 10.5 or min(m["pka"] for m in wrong) - right[0]["pka"] < 3:
            error(f"{d['name']}: its most acidic proton is not a clear winner", "Check MOST_ACIDIC in process.py.")
        donors = {(p["x"], p["y"]) for p in d["hbdAtoms"]}
        if any((m["x"], m["y"]) not in donors for m in marks):
            error(f"{d['name']}: 'Most Acidic Proton' marks an atom that isn't an H-bond donor", "Every marked O, N or S must carry an H.")
        if any(m["room"] < 1 for m in marks):
            error(f"{d['name']}: a letter in 'Most Acidic Proton' covers part of the drawing", "See letter_spots() in process.py.")
    # Clear-cut cases: (drug, what the winning H must be)
    for name, want in {"Captopril": "carboxylic", "Glipizide": "sulfonylurea", "Losartan": "tetrazole", "Phenytoin": "imide",
                       "Morphine": "phenol", "Meloxicam": "enol", "Aztreonam": "sulfonic", "Sulfamethoxazole": "sulfonamideHet"}.items():
        got = [m["kind"] for m in by.get(name, {}).get("acidicHOptions") or [] if m["correct"]]
        if name in by and got != [want]:
            error(f"{name}: its most acidic proton is {got}, but it should be {want!r}", "Check ACID_SITES and MOST_ACIDIC in process.py.")

    # ---- 6. coverage summary ---------------------------------------------
    basic_n = sum(1 for d in drugs if d.get("basicNOptions"))
    stereo = sum(1 for d in drugs if d["stereocenters"])
    ro5_eligible = sum(1 for d in drugs
                       if sum([d["mw"] > 500, d["logp"] > 5, d["hbd"] > 5, d["hba"] > 10]) <= 1)
    contains = sum(1 for d in drugs for m in d["matches"] if m.get("clear"))
    roles = sum(1 for d in drugs if len({r[2] for r in d["hbRoles"]}) > 1)
    ionize = sum(len(d["ionization"]["forms"]) for d in drugs if d.get("ionization"))
    acidic = sum(1 for d in drugs if d.get("acidicHOptions"))
    payload = (os.path.getsize(args.data) + os.path.getsize(args.svgs)) / 1e6

    print(f"\n{'='*66}")
    print(f"  {len(drugs)} drugs | {len(labels)} patterns "
          f"({sum(1 for p in patterns_csv if p.get('category','').strip()=='Heterocycle')} heterocycles, "
          f"{sum(1 for p in patterns_csv if p.get('category','').strip()=='Functional group')} functional groups)")
    print(f"  quiz pools: {basic_n} basic-N | {stereo} stereo | {len(isomer_drugs)} stereoisomer count | {ro5_eligible} Rule-of-5")
    print(f"              {contains} which-drug-contains | {roles} donor/acceptor drugs | {ionize} ionization | {acidic} most acidic proton")
    print(f"  payload: {payload:.2f} MB uncompressed ({payload/max(len(drugs),1)*1000:.1f} KB per drug)")
    print(f"{'='*66}")

    for bucket, tag in ((ERRORS, "ERROR"), (WARNINGS, "WARN"), (NOTES, "note")):
        for msg, detail in bucket:
            print(f"\n[{tag}] {msg}")
            if detail:
                print(f"        {detail}")

    print(f"\n{len(ERRORS)} error(s), {len(WARNINGS)} warning(s).")
    if ERRORS:
        print("Do not deploy until the errors are resolved.")
        return 1
    if WARNINGS and args.strict:
        return 1
    print("Safe to run build.py.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
