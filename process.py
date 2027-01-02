import json, math, sys, re, csv
from rdkit import Chem
from rdkit.Chem import rdDepictor, Descriptors, rdMolDescriptors, Lipinski, FindMolChiralCenters, Crippen
from rdkit.Chem.Draw import rdMolDraw2D
from rdkit.Chem.EnumerateStereoisomers import EnumerateStereoisomers, StereoEnumerationOptions
import statistics
from rdkit.Geometry import Point2D

DRUGS_CSV = "drugs.csv"
PATTERNS_CSV = "patterns.csv"

def load_drugs(path):
    drugs = []
    with open(path, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        required = {"generic_name", "brand_example", "drug_class", "smiles"}
        missing = required - set(reader.fieldnames or [])
        if missing:
            sys.exit(f"ERROR: {path} is missing required column(s): {', '.join(sorted(missing))}\n"
                     f"Found columns: {reader.fieldnames}")
        for i, row in enumerate(reader, start=2):  # row 1 is the header
            name = (row.get("generic_name") or "").strip()
            if not name:
                continue  # skip blank rows (common when editing in Excel)
            smi = (row.get("smiles") or "").strip()
            if not smi:
                sys.exit(f"ERROR: {path} row {i} ('{name}') has no SMILES.")
            drugs.append((name, (row.get("brand_example") or "").strip(),
                          (row.get("drug_class") or "").strip(), smi))
    return drugs

def load_patterns(path):
    patterns = []
    with open(path, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        required = {"label", "category", "smarts", "acid_base", "pka_note"}
        missing = required - set(reader.fieldnames or [])
        if missing:
            sys.exit(f"ERROR: {path} is missing required column(s): {', '.join(sorted(missing))}\n"
                     f"Found columns: {reader.fieldnames}")
        for i, row in enumerate(reader, start=2):
            label = (row.get("label") or "").strip()
            if not label:
                continue
            smarts = (row.get("smarts") or "").strip()
            if not smarts:
                sys.exit(f"ERROR: {path} row {i} ('{label}') has no SMARTS string.")
            ab = (row.get("acid_base") or "").strip()
            if ab not in ("acidic", "basic", "neutral", "charged"):
                sys.exit(f"ERROR: {path} row {i} ('{label}') has acid_base='{ab}' — "
                         f"must be exactly 'acidic', 'basic', 'neutral', or 'charged'.")
            patterns.append((label, (row.get("category") or "").strip(), smarts, ab,
                             (row.get("pka_note") or "").strip()))
    return patterns

DRUGS = load_drugs(DRUGS_CSV)
PATTERNS = load_patterns(PATTERNS_CSV)

# Drugs whose automatic drawing puts one part on top of another. The atoms listed
# (by position in the SMILES) are placed by hand and RDKit draws the rest around them.
FIXED_LAYOUT = {
    # bridged ring drawn with one N at the top and the other at the bottom
    "Brepocitinib": {12: (-1.45, 0), 15: (1.45, 0), 17: (0, 1.0), 11: (-1.35, -1.5), 16: (1.35, -1.5),
                     10: (0, -2.2), 13: (-0.75, -0.95), 14: (0.75, -0.95)},
}

# ---------------------------------------------------------------------------
# "Most basic nitrogen" classifier — a rule-based RELATIVE ranking (not a
# real pKa calculation; RDKit has no pKa predictor). Each N atom gets a score
# that is roughly the pKa of its conjugate acid (pKaH), judged from the same
# structural cues a chemist reasons with by eye: does the N have a lone pair
# at all, is it delocalized (amide, aniline, enamine, aromatic ring), and how
# electron-poor is the ring it sits in.
#
# Scores near real pKaH values let basic_n_eligible() insist that the "most
# basic" answer is genuinely basic (MIN_BASIC_SCORE), not just the least
# non-basic of a bad bunch.
# ---------------------------------------------------------------------------
MIN_BASIC_SCORE = 5   # the correct answer must score at least this (≈ pyridine)
MIN_GAP = 3           # ...and beat every other marked N by at least this much

def _has_double(mol, atom, other_symbol):
    """True if `atom` has a double bond to an atom of element `other_symbol`."""
    return any(b.GetBondTypeAsDouble() == 2 and b.GetOtherAtom(atom).GetSymbol() == other_symbol
               for b in atom.GetBonds())

def _smallest_ring(mol, idx):
    rings = [r for r in mol.GetRingInfo().AtomRings() if idx in r]
    return min(rings, key=len) if rings else ()

def _ring_system(mol, idx):
    """All atoms in the fused ring system containing idx."""
    rings = [set(r) for r in mol.GetRingInfo().AtomRings() if idx in r]
    system = set().union(*rings) if rings else set()
    changed = True
    while changed:
        changed = False
        for r in mol.GetRingInfo().AtomRings():
            if system & set(r) and not set(r) <= system:
                system |= set(r); changed = True
    return system

def _electron_poor(mol, ring_atoms):
    """True if the ring carries an electron-withdrawing substituent (halogen,
    CF3, nitro, nitrile, carbonyl, sulfonyl) or has an exocyclic C=O / C=S
    (uracil/xanthine-type rings), which lowers the ring N's basicity a lot."""
    ring = set(ring_atoms)
    for i in ring:
        a = mol.GetAtomWithIdx(i)
        if _has_double(mol, a, 'O') or _has_double(mol, a, 'S'):
            return True
        for n in a.GetNeighbors():
            if n.GetIdx() in ring:
                continue
            sym = n.GetSymbol()
            if sym in ('F', 'Cl', 'Br', 'I'):
                return True
            if sym == 'N' and (n.GetFormalCharge() > 0 or any(b.GetBondTypeAsDouble() == 3 for b in n.GetBonds())):
                return True
            if sym == 'N' and any(m.GetSymbol() in ('C', 'S') and m.GetIdx() != i and
                                  (_has_double(mol, m, 'O') or _has_double(mol, m, 'S'))
                                  for m in n.GetNeighbors()):
                return True            # amide/carbamate/urea/sulfonamide N on the ring (e.g. 2-acylaminopyridine)
            if sym == 'C' and (_has_double(mol, n, 'O') or
                               sum(1 for m in n.GetNeighbors() if m.GetSymbol() == 'F') >= 2 or
                               any(b.GetBondTypeAsDouble() == 3 for b in n.GetBonds())):
                return True
            if sym == 'S' and _has_double(mol, n, 'O'):
                return True
    return False

def _is_amidine_carbon(c):
    """A non-aromatic C with one C=N double bond plus at least one more N attached
    (amidine, guanidine, isothiourea, 2-aminothiazoline...)."""
    if c.GetIsAromatic():
        return False
    n_neighbors = [b for b in c.GetBonds() if b.GetOtherAtom(c).GetSymbol() == 'N']
    return (len(n_neighbors) >= 2 and
            sum(1 for b in n_neighbors if b.GetBondTypeAsDouble() == 2) == 1)

def _acylated(n):
    """True if N atom `n` is attached to a C=O / C=S / S=O group."""
    return any(m.GetSymbol() in ('C', 'S') and
               any(b.GetBondTypeAsDouble() == 2 and b.GetOtherAtom(m).GetSymbol() in ('O', 'S') for b in m.GetBonds())
               for m in n.GetNeighbors())

PYRIMIDINE = Chem.MolFromSmarts('c1cncnc1')

def ring_amines(mol, ring):
    """The pyrimidine carbons that carry an amine N whose lone pair can feed the ring:
    {'2'} for the carbon between the two N's, '4' for the carbons next to one N.
    Amide and sulfonamide N's are not counted, and neither are aromatic N's."""
    found = set()
    for i in ring:
        c = mol.GetAtomWithIdx(i)
        next_to = sum(1 for n in c.GetNeighbors() if n.GetIdx() in ring and n.GetSymbol() == 'N')
        for n in c.GetNeighbors():
            if (next_to and n.GetIdx() not in ring and n.GetSymbol() == 'N' and not n.GetIsAromatic() and
                    n.GetTotalDegree() == 3 and n.GetFormalCharge() == 0 and not _acylated(n)):
                found.add('2' if next_to == 2 else '4')
    return found

def classify_nitrogen(mol, idx):
    atom = mol.GetAtomWithIdx(idx)
    neighbors = atom.GetNeighbors()
    bond = lambda n: mol.GetBondBetweenAtoms(idx, n.GetIdx())

    # --- no lone pair available -------------------------------------------
    if any(bond(n).GetBondTypeAsDouble() == 3 for n in neighbors):
        return ('Nitrile-type nitrogen — non-basic', -2)
    if atom.GetFormalCharge() > 0:
        if any(n.GetSymbol() == 'O' for n in neighbors):
            return ('Nitro/N-oxide-type nitrogen — non-basic', -2)
        return ('Quaternary or pyridinium-type nitrogen — permanently charged, no lone pair to accept a proton', -2)
    if any(n.GetSymbol() == 'S' and _has_double(mol, n, 'O') for n in neighbors):
        return ('Sulfonamide-type nitrogen — non-basic', -1)
    if any(n.GetSymbol() == 'C' and (_has_double(mol, n, 'O') or _has_double(mol, n, 'S')) for n in neighbors):
        return ('Amide-type nitrogen — non-basic (lone pair delocalized into the carbonyl)', 0)
    if any(n.GetSymbol() == 'P' for n in neighbors):
        return ('Phosphoramide-type nitrogen — non-basic', 0)

    # --- guanidine / amidine: very strong bases, but the charge is shared --------
    # Every N bonded to a non-aromatic C(=N)N carbon gets the same score on purpose:
    # the protonated form spreads its charge over those N's, so no single one can be
    # called "the most basic" and the eligibility check below rejects the question.
    amidine_cs = [n for n in neighbors if n.GetSymbol() == 'C' and _is_amidine_carbon(n)]
    if amidine_cs:
        if any(_acylated(x.GetOtherAtom(c)) for c in amidine_cs for x in c.GetBonds()
               if x.GetOtherAtom(c).GetSymbol() == 'N'):
            return ('Acyl-amidine/acylguanidine-type nitrogen — only weakly basic (the acyl group pulls electron density away)', 3)
        return ('Guanidine/amidine-type nitrogen — strongly basic, but the charge is shared across its N atoms', 13)

    # --- aromatic nitrogens ---------------------------------------------------
    if atom.GetIsAromatic():
        if atom.GetTotalDegree() == 3:      # [nH] or N-substituted: lone pair is part of the aromatic sextet
            return ('Pyrrole-type nitrogen — non-basic (lone pair is part of the aromatic sextet)', -1)
        ring = _smallest_ring(mol, idx)
        system = _ring_system(mol, idx)
        others = [mol.GetAtomWithIdx(i) for i in ring if i != idx]
        n_n = sum(1 for a in others if a.GetSymbol() == 'N')
        n_o = sum(1 for a in others if a.GetSymbol() == 'O')
        n_s = sum(1 for a in others if a.GetSymbol() == 'S')
        if _electron_poor(mol, system):
            return ('Pyridine-type nitrogen in an electron-poor ring — very weakly basic (lone pair available, but electron-withdrawing groups or C=O in the ring make it a poor base)', 1)
        if len(ring) == 6:
            if n_n == 0:
                return ('Pyridine-type nitrogen — weakly basic (pKaH ~5; lone pair in the plane of the ring)', 5)
            if n_n == 1 and mol.HasSubstructMatch(PYRIMIDINE) and any(idx in m and len(set(m) & set(ring)) == 6 for m in mol.GetSubstructMatches(PYRIMIDINE)) and ring_amines(mol, ring):
                return ('Aminopyrimidine-type nitrogen — weakly basic (an amine on the ring pushes electron density into it, raising its pKaH above plain pyrimidine\'s ~1.3)', 1)
            return ('Diazine/triazine-type nitrogen — very weakly basic (the extra ring N lowers pKaH to ~1–2)', 1)
        if n_o:
            return ('Oxazole/isoxazole-type nitrogen — essentially non-basic (the ring O pulls electron density away)', 0)
        if n_s:
            return ('Thiazole/thiadiazole-type nitrogen — very weakly basic (pKaH ≤ ~2.5)', 1)
        # only aromatic N's: one in a fused saturated ring (camizestrant) doesn't make it purine-like
        system_n = sum(1 for i in system if mol.GetAtomWithIdx(i).GetSymbol() == 'N' and mol.GetAtomWithIdx(i).GetIsAromatic())
        if system_n >= 3:
            if len(system) == len(ring):   # a lone triazole or tetrazole, not a fused ring
                return ('Pyrazole/triazole/tetrazole-type nitrogen — very weakly basic (pKaH ≤ ~2.5)', 3)
            return ('Pyridine-type nitrogen in an electron-poor fused azole (purine-like) — weakly basic (pKaH ~2–4)', 3)
        if n_n == 1 and not any(mol.GetBondBetweenAtoms(idx, a.GetIdx()) for a in others if a.GetSymbol() == 'N'):
            return ('Imidazole-type nitrogen — moderately basic (pKaH ~5–7)', 6)
        return ('Pyrazole/triazole/tetrazole-type nitrogen — very weakly basic (pKaH ≤ ~2.5)', 1)

    # --- non-aromatic sp2 nitrogen (imine, oxime, hydrazone, azo) -------------
    if any(b.GetBondTypeAsDouble() == 2 for b in atom.GetBonds()):
        return ('Imine/oxime-type nitrogen — sp2 N, only weakly basic', 2)

    # --- sp3 nitrogens with a delocalized or electron-poor lone pair ----------
    if any(n.GetIsAromatic() for n in neighbors):
        return ('Aniline-type nitrogen — weakly basic (lone pair pulled into the aromatic ring)', 3)
    if any(n.GetSymbol() == 'C' and any(b.GetBondTypeAsDouble() == 2 and b.GetOtherAtom(n).GetSymbol() == 'C' for b in n.GetBonds())
           for n in neighbors):
        return ('Enamine-type nitrogen — weakly basic (lone pair delocalized into the C=C)', 1)
    if any(n.GetSymbol() == 'N' and _acylated(n) for n in neighbors):
        return ('Hydrazine-type nitrogen next to an N–C=O (a hydrazide) — very weakly basic', 4)
    if any(n.GetSymbol() == 'N' for n in neighbors):
        return ('Hydrazine-type nitrogen — weaker than a simple amine (pKaH ~6–8) and ambiguous to rank', 4)
    if any(n.GetSymbol() in ('O', 'S') for n in neighbors):
        return ('Hydroxylamine-type nitrogen — weaker than a simple amine and ambiguous to rank', 4)
    for c in neighbors:
        for b in c.GetNeighbors():
            if b.GetIdx() == idx or b.GetIsAromatic():
                continue
            if _has_double(mol, b, 'O'):
                return ('Amine next to a carbonyl (α-amino carbonyl) — less basic than a simple amine (pKaH ~5–9)', 7)
            if any(x.GetSymbol() == 'F' for x in b.GetNeighbors()) or any(bb.GetBondTypeAsDouble() == 3 for bb in b.GetBonds()):
                return ('Amine next to a CF3/CF2 or nitrile — much less basic than a simple amine', 4)
    return ('Simple aliphatic amine — strongly basic, lone pair fully available', 10)

# ---------------------------------------------------------------------------
# Acid/base label of a saturated N ring, drug by drug.
#
# patterns.csv gives each group one label, but a piperidine is only basic when
# its N still has a free lone pair: haloperidol's is, loratadine's (a carbamate)
# is not. For these rings the label comes from the ring N in that drug:
#   basic    the ring has a simple amine N
#   neutral  every ring N is part of an amide, imide, carbamate, urea or sulfonamide
#   charged  the ring N is quaternary
#   unclear  anything a student couldn't fairly be asked to call, such as a ring
#            N attached to an aromatic ring. No acid/base question is made.
# ---------------------------------------------------------------------------
SATURATED_N_RINGS = ("Azetidine", "Piperidine", "Piperazine", "Morpholine", "Pyrrolidine")
RING_GROUP_NOTE = (". It depends on the drug: not basic when the ring N is part of an amide, imide, carbamate, urea or "
                   "sulfonamide, and much less basic when it is attached to an aromatic ring")

# Rings the rules below would call basic, but whose N is weakened by something
# the rules don't look for. {(drug, ring): note}
UNCLEAR_RINGS = {
    ("Aprepitant", "Morpholine"):
        "ring N is much less basic than a simple amine: the triazolone, aryl and acetal groups near it all pull electron density away",
    ("Rilzabrutinib", "Piperazine"):
        "both ring N's are less basic than simple amines: one carries an oxetane ring, and the other is near the electron-poor cyanoacrylamide",
    ("Elinzanetant", "Morpholine"):
        "ring N is less basic than a simple amine: the morpholine O and the other piperazine N, both two carbons away, pull electron density from it",
    ("Elinzanetant", "Piperazine"):
        "one ring N is attached to an aromatic ring; the other is shared with the morpholine ring, whose O makes it less basic than a simple amine",
    ("Moclobemide", "Morpholine"):
        "ring N is less basic than a simple amine: the morpholine O and the nearby amide pull electron density away, so it is mostly not protonated at pH 7.4",
    ("Pafolacianine", "Pyrrolidine"):
        "ring N is conjugated through the C=C chain to the positively charged N, so the two share the charge and it is not a base",
    ("Lorundrostat", "Piperazine"):
        "one ring N is attached to an aromatic ring; the other is one carbon away from an amide C=O. Both are less basic than simple amines",
}

def ring_acid_base(mol, matches, pka):
    """(label, note) for all the copies of one saturated N ring in a drug."""
    def one(match):
        ns = [i for i in match if mol.GetAtomWithIdx(i).GetSymbol() == 'N']
        kinds = [(classify_nitrogen(mol, i)[0].split('-type')[0], classify_nitrogen(mol, i)[1]) for i in ns]
        names = [k for k, _ in kinds]
        best = max(score for _, score in kinds)
        if any(mol.GetAtomWithIdx(i).GetFormalCharge() > 0 for i in ns):
            if len(ns) == 1:
                return ('charged', "ring N is quaternary: positive at every pH, with no lone pair to accept a proton")
            return ('unclear', "one ring N is quaternary (permanently charged), which makes the other ring N a much weaker base")
        if best >= 10 and 'Guanidine/amidine' not in names:
            others = {k for k, score in kinds if score < 10}
            if not others:
                return ('basic', pka)
            why = ("is part of an amide, imide, carbamate or urea, so it is not basic" if 'Amide' in others else
                   "is part of a sulfonamide, so it is not basic" if 'Sulfonamide' in others else
                   "is attached to an aromatic ring, so it is much less basic" if 'Aniline' in others else
                   "is less basic")
            return ('basic', f"one ring N is a simple amine, which is basic; the other {why}")
        if best >= 10:
            if any(k.startswith('Simple aliphatic') for k in names):
                return ('basic', "one ring N is a simple amine, which is basic; the other is part of an amidine")
            return ('unclear', "ring N shares its lone pair with a neighboring C=N, so it can't be judged like a simple amine")
        if best <= 0:
            if set(names) == {'Sulfonamide'}:
                return ('neutral', "ring N is part of a sulfonamide, so its lone pair is not available to accept a proton")
            both = "both ring N's are" if len(ns) > 1 else "ring N is"
            return ('neutral', f"{both} part of an amide, imide, carbamate or urea: the lone pair is delocalized into the C=O, so it is not basic")
        if len(ns) > 1 and set(names) == {'Aniline'}:
            return ('unclear', "both ring N's are attached to an aromatic ring, which draws in their lone pairs, so they are much less basic than simple amines")
        if len(ns) > 1 and 'Aniline' in names and 'Amide' in names:
            return ('unclear', "one ring N is part of an amide, imide, carbamate or urea, so it is not basic; the other is attached to an aromatic ring, so it is much less basic than a simple amine")
        if 'Aniline' in names:
            return ('unclear', "ring N is attached to an aromatic ring, which draws in its lone pair, so it is much less basic than a simple amine")
        if any(k.startswith('Hydrazine') for k in names):
            return ('unclear', "ring N is attached to another N, so it is less basic than a simple amine")
        return ('unclear', "ring N is near an electron-withdrawing group, so it is less basic than a simple amine")
    found = list(dict.fromkeys(one(m) for m in matches))
    if len({label for label, _ in found}) > 1:
        say = {"basic": "in one, the ring N is a simple amine, which is basic",
               "neutral": "in another, the ring N is part of an amide, imide, carbamate or urea, so it is not basic",
               "unclear": "in another, the ring N is attached to an aromatic ring, so it is much less basic"}
        labels = {label for label, _ in found}
        return ('unclear', "this drug has more than one of these rings: " + "; ".join(say[k] for k in say if k in labels).replace("in another", "in one", "basic" not in labels))
    return found[0]

# Primary, secondary and tertiary amines get the same treatment: propranolol's is basic,
# but the N in linezolid's ring or diclofenac's N-H is attached to an aromatic
# ring and is far less basic, so no acid/base question is made for it.
AMINE_LABELS = ("Primary amine", "Secondary amine", "Tertiary amine")
AMINE_GROUP_NOTE = (" It depends on the drug: an amine N attached to an aromatic ring, a C=C or an "
                    "electron-withdrawing group is much less basic than a simple amine.")

# Amines the rules below would get wrong. {(drug, amine): (label, note)}
AMINE_EXCEPTIONS = {
    ("Lidocaine", "Tertiary amine"):
        ('basic', "less basic than a simple amine because of the nearby amide C=O, but still basic enough to be mostly protonated at pH 7.4"),
    ("Vildagliptin", "Secondary amine"):
        ('basic', "less basic than a simple amine because of the nearby amide C=O, but still basic enough to be mostly protonated at pH 7.4"),
    ("Bupropion", "Secondary amine"):
        ('basic', "pKaH ~8: less basic than a simple amine because of the ketone C=O one carbon away, but still basic enough to be mostly protonated at pH 7.4"),
    ("Diltiazem", "Tertiary amine"):
        ('basic', "pKaH ~8: less basic than a simple amine because the amide N two carbons away pulls electron density from it, but still basic enough to be mostly protonated at pH 7.4"),
    ("Naloxone", "Tertiary amine"):
        ('basic', "pKaH ~8: less basic than a simple amine because the nearby C=C and OH pull electron density away, but still basic enough to be mostly protonated at pH 7.4"),
    ("Quetiapine", "Tertiary amine"):
        ('basic', "pKaH ~7: the drug's main base, but less basic than a simple amine because the ether O and the amidine, each two carbons away, pull electron density from it"),
    ("Olanzapine", "Tertiary amine"):
        ('basic', "pKaH ~7.4: the drug's main base, but less basic than a simple amine because the amidine two carbons away pulls electron density from it"),
    ("Oxybutynin", "Tertiary amine"):
        ('basic', "less basic than a simple amine because of the nearby C≡C, but still basic enough to be mostly protonated at pH 7.4"),
    ("Aprepitant", "Tertiary amine"): ('unclear', UNCLEAR_RINGS["Aprepitant", "Morpholine"].replace("ring N", "this N")),
    ("Rilzabrutinib", "Tertiary amine"): ('unclear', UNCLEAR_RINGS["Rilzabrutinib", "Piperazine"].replace("both ring N's", "both N's")),
    ("Moclobemide", "Tertiary amine"): ('unclear', UNCLEAR_RINGS["Moclobemide", "Morpholine"].replace("ring N", "this N")),
    ("Mavorixafor", "Tertiary amine"):
        ('unclear', "less basic than a simple amine: a pyridine ring and a benzimidazole ring, each one carbon away, pull electron density from it"),
    ("Lapatinib", "Secondary amine"):
        ('unclear', "one N is attached to an aromatic ring; the other is weakened by the nearby sulfone and furan, so it is less basic than a simple amine"),
    ("Enalapril", "Secondary amine"):
        ('basic', "less basic than a simple amine because it sits between two C=O groups, each one carbon away, but still a base"),
    ("Lisinopril", "Secondary amine"):
        ('basic', "less basic than a simple amine because it sits between two C=O groups, each one carbon away, but still a base"),
    ("Clopidogrel", "Tertiary amine"):
        ('unclear', "N is one carbon away from both an ester C=O and an aromatic ring, which pull electron density away, so it is much less basic than a simple amine"),
    ("Atrasentan", "Tertiary amine"):
        ('unclear', "N is one carbon away from both an amide C=O and an aromatic ring, which pull electron density away, so it is less basic than a simple amine"),
    ("Sarecycline", "Tertiary amine"):
        ('basic', "the dimethylamine on the ring is basic, as in other tetracyclines; the other N is attached to an O and is much less basic"),
    ("Linerixibat", "Secondary amine"):
        ('basic', "one N is a simple amine, which is basic; the other is in a ring with a sulfone, which makes it less basic"),
    ("Trazodone", "Tertiary amine"):
        ('basic', "the N on the propyl chain is the drug's basic center, though it is less basic than a simple amine; the other N is attached to an aromatic ring and is much less basic"),
    ("Aripiprazole", "Tertiary amine"):
        ('basic', "the N on the butoxy chain is the drug's basic center (pKaH ~7.6), though it is less basic than a simple amine; the other N is attached to an aromatic ring and is much less basic"),
    ("Ranolazine", "Tertiary amine"):
        ('basic', "the N on the hydroxypropyl chain is the drug's basic center, though it is less basic than a simple amine; the other N is one carbon away from an amide C=O and is much less basic"),
    **{(drug, "Tertiary amine"):
        ('basic', "the most basic N in this drug, though nearby electron-withdrawing atoms make it less basic than a simple amine")
       for drug in ("Sildenafil", "Eszopiclone", "Mitapivat", "Quizartinib", "Gefitinib", "Iberdomide")},
    ("Elinzanetant", "Tertiary amine"):
        ('unclear', "one N is attached to an aromatic ring; the other is weakened by the nearby morpholine O and piperazine N"),
    ("Maralixibat", "Tertiary amine"):
        ('unclear', "one N is attached to an aromatic ring; the other shares its ring with a permanently charged N, which makes it a much weaker base"),
}

# The amine itself isn't the base in these drugs, but the ring it is attached to is.
RING_N_IS_THE_BASE = {("Trimethoprim", "Primary amine"), ("Pyrimethamine", "Primary amine"), ("Methotrexate", "Primary amine"), ("Lamotrigine", "Primary amine"),
                      ("Chloroquine", "Secondary amine"), ("Hydroxychloroquine", "Secondary amine")}

# The basic center of these drugs is weaker than a simple amine (see their notes in
# AMINE_EXCEPTIONS), so their piperazine note and their "most basic nitrogen"
# explanation must not call it one. The answers themselves don't change.
WEAKER_BASIC_CENTER = {"Sildenafil", "Eszopiclone", "Mitapivat", "Quizartinib", "Gefitinib", "Iberdomide", "Ranolazine", "Trazodone", "Diltiazem", "Quetiapine", "Aripiprazole", "Olanzapine"}
WEAKER_CENTER_LABEL = "Aliphatic amine — the most basic N here, though nearby groups make it less basic than a simple amine"

# "Most basic nitrogen" isn't asked for these: the winner is right, but the
# explanation would overstate how basic it is.
WEAKENED_WINNER = {"Lapatinib", "Alpelisib",
                   "Zongertinib"}   # its benzimidazole N only narrowly beats its aminopyrimidine N's

def amine_acid_base(mol, matches, pka, label):
    """(label, note) for all the primary (or secondary, or tertiary) amine N's in a drug."""
    kinds = [classify_nitrogen(mol, m[0]) for m in matches]
    simple = [k for k, score in kinds if score >= 10]
    weak = list(dict.fromkeys(k for k, score in kinds if score < 10))
    def why(kind):
        if kind.startswith('Aniline'):
            return "attached to an aromatic ring, which draws in its lone pair"
        if kind.startswith('Enamine'):
            return "attached to a C=C, which draws in its lone pair"
        if kind.startswith('Hydroxylamine'):
            return "attached to an O"
        if kind.startswith('Hydrazine'):
            return "attached to another N"
        if kind.startswith('Amine next to a carbonyl'):
            return "one carbon away from a C=O, which pulls electron density away"
        return "near an electron-withdrawing group"
    # The NH2 of an amino acid or its amide (amoxicillin, melphalan) has a pKaH of
    # about 7-9: weaker than a simple amine, but still taught, and acting, as a base.
    if label == 'Primary amine' and weak and all(k.startswith('Amine next to a carbonyl') for k in weak) and not simple:
        return ('basic', "less basic than a simple amine because of the C=O one carbon away, but still a base")
    if simple and not weak:
        return ('basic', pka)
    if simple:
        return ('basic', "this drug has a simple amine N, which is basic; it also has an N that is " +
                " and one that is ".join(why(k) for k in weak) + ", so that N is less basic")
    if len(weak) == 1:
        start = "N is " if len(matches) == 1 else "each N is "
        return ('unclear', start + why(weak[0]) + ", so it is " +
                ("" if weak[0].startswith('Amine next to a carbonyl') else "much ") + "less basic than a simple amine")
    return ('unclear', "one N is " + "; another is ".join(why(k) for k in weak) + ". Both are less basic than simple amines")

# Other groups whose label in patterns.csv doesn't fit every drug.
NEEDS_NH = ("Sulfonamide", "Imide", "Tetrazole")   # acids only when their N has an H to lose
AROMATIC_N_RINGS = ("Pyridine", "Quinoline", "Isoquinoline", "Imidazole", "Benzimidazole", "Purine (xanthine/guanine core)")
# Still basic despite a group on the ring: the ring amine of the chloroquines makes
# their ring N a strong base, and the others are close to plain pyridine
# (zidesamtinib's F and baxdrostat's amide are not on the pyridine itself).
STILL_BASIC = {("Chloroquine", "Pyridine"), ("Chloroquine", "Quinoline"), ("Hydroxychloroquine", "Pyridine"),
               ("Hydroxychloroquine", "Quinoline"), ("Niacin", "Pyridine"), ("Loratadine", "Pyridine"),
               ("Zidesamtinib", "Pyridine"), ("Baxdrostat", "Pyridine")}
OTHER_GROUP_NOTES = {
    **{label: ". It depends on the drug: not acidic when the N has no H to lose" for label in NEEDS_NH if label != "Imide"},
    **{label: ". It depends on the drug: not basic when the ring N has no free lone pair, such as an N next to a C=O in the ring, and less basic when an "
            "electron-withdrawing group such as a halogen, CF3 or C=O is attached"
       for label in AROMATIC_N_RINGS},
    "Pyrimidine": ". It depends on the drug: an amine attached to the ring makes it more basic, up to pKaH ~7 with two amines, as in trimethoprim",
    "Imide": ". It depends on the drug: not acidic when the N has no H to lose, and a weaker acid (~11.4) in a glutarimide ring",
    "Hydrazide/hydrazine": ". It depends on the drug: a hydrazide (N next to a C=O) is treated as neutral",
}

# Groups that match a drug's pattern but shouldn't be named in it.
NOT_THIS_GROUP = {
    # Its OH carbon also holds the ring N (a hemiaminal), so it has only two carbon
    # neighbors: a student counting carbons, as the site teaches, would not get "tertiary".
    ("Chlorthalidone", "Tertiary alcohol"),
    # Same problem: the OH carbon has one carbon neighbor and one N, so it isn't "secondary".
    ("Lorazepam", "Secondary alcohol"),
    # Both OH's share one carbon (a ketone hydrate), which has two carbon neighbors, not three.
    ("Fosdenopterin", "Tertiary alcohol"),
    # A pyrrolidine fused to a cyclopropane (3-azabicyclo[3.1.0]hexane). The six-atom
    # path the pattern finds runs around the outside of the cyclopropane; it isn't a ring.
    ("Centanafadine", "Piperidine"), ("Zilurgisertib", "Piperidine"),
}

# Cases the rules below would get wrong. {(drug, group): (label, note)}
GROUP_EXCEPTIONS = {
    ("Levothyroxine", "Phenol"):
        ('acidic', "pKa ~6.7: much more acidic than a simple phenol (~10), because the two iodines next to the OH pull electron density away and help stabilize the negative charge"),
    ("Tiratricol", "Phenol"):
        ('acidic', "pKa ~8.5 (estimated from the closely related hormone T3): more acidic than a simple phenol (~10), because the iodine next to the OH pulls electron density away and helps stabilize the negative charge"),
    ("Warfarin", "Phenol"):
        ('acidic', "pKa ~5: much more acidic than a simple phenol (~10), because this OH is really an enol next to a C=O (a 4-hydroxycoumarin), which spreads out the negative charge"),
    **{(drug, "Phenol"):
        ('acidic', "more acidic than a simple phenol (~10): the phenol and the ketone and enol next to it act together as one acid (pKa ~7-8), which spreads out the negative charge")
       for drug in ("Doxycycline", "Sarecycline")},
    ("Cefiderocol", "Phenol"):
        ('acidic', "more acidic than a simple phenol (~10), because the chlorine and the C=O on the ring pull electron density away and help stabilize the negative charge. This is a catechol: two OH's side by side, which together grip iron"),
    ("Acetazolamide", "Sulfonamide"):
        ('acidic', "N-H pKa ~7.2: more acidic than a simple sulfonamide (~10), because the electron-poor thiadiazole ring it is attached to pulls electron density away"),
    ("Trimethoprim", "Pyrimidine"):
        ('basic', "pKaH ~7.1: far more basic than plain pyrimidine (~1.3), because the two amines push electron density into the ring. The proton goes on a ring N (N1)"),
    ("Pyrimethamine", "Pyrimidine"):
        ('basic', "pKaH ~7.3: far more basic than plain pyrimidine (~1.3), because the two amines push electron density into the ring. The proton goes on a ring N (N1)"),
    ("Methotrexate", "Pyrimidine"):
        ('basic', "pKaH ~5.7: far more basic than plain pyrimidine (~1.3), because the two amines push electron density into the ring. The proton goes on a ring N (N1)"),
    # The F is on another ring of the macrocycle, and the C=O is on the fused pyrazole.
    ("Repotrectinib", "Pyrimidine"):
        ('unclear', "this ring is probably more basic than plain pyrimidine (pKaH ~1.3), because the amine attached next to a ring N pushes electron density into the ring. But a C=O attached to the fused ring pulls electron density away, so it is still only a weak base"),
    ("Sepiapterin", "Pyrimidine"):
        ('unclear', "this ring is probably more basic than plain pyrimidine (pKaH ~1.3), because the amines attached next to the ring N's push electron density into the ring. But one C=O in the ring and one attached to the fused ring pull electron density away, so it is still only a weak base"),
    ("Deuruxolitinib", "Pyrimidine"):
        ('unclear', "more basic than plain pyrimidine (pKaH ~1.3), because the N of the fused pyrrole pushes electron density into the ring"),
    ("Minoxidil", "Pyrimidine"):
        ('unclear', "one ring N is an N-oxide, with no free lone pair, but the amines push electron density into the ring, so the drug is still a weak base (pKaH ~4.6)"),
    ("Meloxicam", "Enol"):
        ('acidic', "pKa ~4.1: far more acidic than an alcohol (~16), because the negative charge is shared, through the C=C, with the C=O"),
    **{(drug, "Enol"):
        ('acidic', "the OH next to the carbon that holds the CONH2 is the most acidic (pKa ~3.5), because the C=O groups around it share the negative charge. The other enol acts together with the phenol and ketone beside it (pKa ~7-8)")
       for drug in ("Doxycycline", "Sarecycline")},
    ("Naldemedine", "Enol"):
        ('unclear', "probably a weak acid, because the amide C=O next to its C=C helps spread out the negative charge, but no published pKa was found for this group"),
    ("Sotalol", "Sulfonamide"):
        ('acidic', "N-H pKa ~8.3: more acidic than a simple sulfonamide (~10), because the N is attached to an aromatic ring that helps spread out the negative charge"),
    ("Aztreonam", "Sulfonamide"):
        ('acidic', "the acid here is the SO3H on the ring N, a strong acid; the N itself has no H"),
    ("Daprodustat", "Barbiturate (pyrimidinetrione)"):
        ('acidic', "neither N has an H; the acidic H is on the ring carbon between the C=O groups"),
    ("Theophylline", "Imide"):
        ('neutral', "the N between the C=O groups has no H to lose; theophylline is a weak acid through the N-H of its imidazole ring instead"),
    ("Phenylbutazone", "Hydrazide/hydrazine"):
        ('neutral', "each N is next to a C=O that draws in its lone pair, so it is not basic; the drug itself is acidic, through the H on the ring carbon between the C=O groups"),
    ("Nitrofurantoin", "Hydrazide/hydrazine"):
        ('neutral', "one N is next to a C=O and the other is double-bonded to a carbon, so neither is treated as basic"),
    ("Famotidine", "Amidine"):
        ('neutral', "the SO2 attached to this amidine draws in its lone pairs, so it is essentially non-basic; the guanidine is the base in famotidine"),
    # Ring N's weakened (or partly made up for) by something withdrawing_groups() doesn't describe well.
    ("Vanzacaftor", "Pyridine"):
        ('unclear', "less basic than plain pyridine: one pyridine has an SO2 attached and the other has a C=O attached, and both pull electron density away from the ring N"),
    ("Acyclovir", "Purine (xanthine/guanine core)"):
        ('unclear', "only very weakly basic (pKaH ~2.3), about the same as plain purine. The ring N-H next to the C=O is weakly acidic"),
    ("Midazolam", "Imidazole"):
        ('basic', "pKaH ~6: somewhat less basic than plain imidazole (~7), but still basic enough for midazolam to form a water-soluble salt in acid"),
    **{("Maribavir", ring):
        ('unclear', "the two halogens pull electron density away from the ring N, but the amine attached next to it gives some back, so the effects partly cancel")
       for ring in ("Imidazole", "Benzimidazole")},
    **{("Netarsudil", ring):
        ('unclear', "an amide N is attached to the far ring, so its effect on the ring N is small and hard to judge")
       for ring in ("Pyridine", "Isoquinoline")},
    **{("Imlunestrant", ring):
        ('unclear', "a CF3 on a distant fused ring pulls some electron density away, but its effect on the ring N is small and hard to judge")
       for ring in ("Pyridine", "Quinoline")},
    ("Elinzanetant", "Pyridine"):
        ('unclear', "an amide N pulls electron density away from the ring, but the amine attached next to the ring N gives some back, so the two effects compete"),
    **{("Candesartan", ring):
        ('unclear', f"less basic than plain {ring.lower()}, because the ethoxy group next to the ring N and the C=O pull electron density away")
       for ring in ("Imidazole", "Benzimidazole")},
    ("Finerenone", "Pyridine"):
        ('unclear', "less basic than plain pyridine, because the ethoxy group next to the ring N and a nearby C=O pull electron density away"),
    ("Suzetrigine", "Pyridine"):
        ('unclear', "less basic than plain pyridine, because the C=O attached next to the ring N pulls electron density away"),
    ("Azathioprine", "Imidazole"):
        ('unclear', "less basic than plain imidazole: one imidazole has a nitro group attached, which pulls electron density away, and the other is part of the purine"),
    ("Mercaptopurine", "Purine (xanthine/guanine core)"):
        ('unclear', "less basic than plain purine, because a C=S in the ring pulls electron density away from the ring N. The ring N-H next to the C=S is weakly acidic"),
    ("Azathioprine", "Purine (xanthine/guanine core)"):
        ('unclear', "only very weakly basic: the other N's in the fused rings pull electron density away from each ring N. The ring N-H is weakly acidic"),
    ("Tenofovir alafenamide", "Purine (xanthine/guanine core)"):
        ('basic', "weakly basic, like adenine (pKaH ~4.2)"),
    ("Fruquintinib", "Quinazoline"):
        ('unclear', "only very weakly basic (pKaH ~2.8): each ring N pulls electron density away from the other"),
    **{(drug, "Imidazole"):
        ('unclear', "this ring is part of the drug's purine and is less basic than plain imidazole, so its acid/base character is judged there")
       for drug in ("Tenofovir alafenamide", "Duvelisib", "Islatravir")},
    ("Capmatinib", "Imidazole"):
        ('unclear', "less basic than plain imidazole, because it is fused to a ring with more N's, which pull electron density away"),
    **{(drug, "Imidazole"):
        ('unclear', "less basic than plain imidazole, because it is fused to a ring that contains another N, which pulls electron density away")
       for drug in ("Upadacitinib", "Taletrectinib")},
    ("Pralsetinib", "Pyridine"):
        ('unclear', "less basic than plain pyridine, because the pyrazole attached next to the ring N pulls electron density away"),
    ("Alpelisib", "Pyridine"):
        ('unclear', "less basic than plain pyridine, because the nearby CF3 pulls electron density away from the ring N"),
    ("Methaqualone", "Quinazoline"):
        ('unclear', "this is a quinazolinone: one ring N is next to a C=O, so it is not basic, and the other is only weakly basic"),
    ("Cimetidine", "Guanidine"):
        ('neutral', "the nitrile on this guanidine draws in its lone pairs, so it is essentially non-basic; the imidazole is the base in cimetidine"),
    ("Famotidine", "Guanidine"):
        ('basic', "pKaH ~7: much less basic than a simple guanidine, because it is attached to an electron-poor thiazole ring, but still the drug's main base"),
    **{(drug, "Guanidine"):
        ('basic', "much less basic than a simple guanidine, because one N is attached to an electron-poor aromatic ring system, but still the drug's main base")
       for drug in ("Tizanidine", "Brimonidine")},
    ("Clonidine", "Guanidine"):
        ('basic', "pKaH ~8: much less basic than a simple guanidine (~13.6), because one N is attached to an aromatic ring carrying two electron-withdrawing chlorines, but still the drug's base and mostly protonated at pH 7.4"),
    **{(drug, "Amidine"):
        ('unclear', f"much less basic than a simple amidine (~12), because the C=N is attached to an aromatic ring at both ends, which draws in its electrons; the main base in {drug.lower()} is the other piperazine N")
       for drug in ("Quetiapine", "Olanzapine")},
    # The Cl and F are on other rings of the macrocycle. The pKa is from the Nelkarmi label.
    ("Neladalkib", "Pyridine"):
        ('basic', "pKaH ~4.5: weakly basic, a little less than plain pyridine (~5.2)"),
    ("Zilurgisertib", "Pyridine"):
        ('unclear', "a C=O pulls electron density away from the ring, but the amine attached next to the ring N gives some back, so the two effects compete"),
    ("Islatravir", "Purine (xanthine/guanine core)"):
        ('unclear', "only weakly basic: less basic than adenine (pKaH ~4.2), because the fluorine pulls electron density away from the ring N's"),
    ("Tirabrutinib", "Purine (xanthine/guanine core)"):
        ('unclear', "only weakly basic: probably less basic than adenine (pKaH ~4.2), because the C=O in the fused ring pulls electron density away"),
    ("Dordaviprone", "Guanidine"):
        ('unclear', "a C=O is attached to one of the guanidine N's and pulls electron density away, so it is much less basic than a simple guanidine"),
}

def withdrawing_groups(mol, system, group):
    """Names of the electron-withdrawing groups _electron_poor() sees on a ring system."""
    found = set()
    for i in system:
        a = mol.GetAtomWithIdx(i)
        if a.GetSymbol() == 'C':
            found |= {f"a C={x} in {'the' if i in group else 'a fused'} ring" for x in 'OS' if _has_double(mol, a, x)}
        elif a.GetSymbol() == 'S' and _has_double(mol, a, 'O'):
            found.add(f"an S=O group in {'the' if i in group else 'a fused'} ring")
        for n in a.GetNeighbors():
            if n.GetIdx() in system:
                continue
            sym = n.GetSymbol()
            triple = any(b.GetBondTypeAsDouble() == 3 for b in n.GetBonds())
            if sym in ('F', 'Cl', 'Br', 'I'):
                found.add("a halogen")
            elif sym == 'N' and n.GetFormalCharge() > 0:
                found.add("a nitro group")
            elif sym == 'N' and any(m.GetIdx() != i and m.GetSymbol() == 'S' and _has_double(mol, m, 'O') for m in n.GetNeighbors()):
                found.add("a sulfonamide")
            elif sym == 'N' and _acylated(n):
                found.add("an N attached to a C=O")
            elif sym == 'C' and _has_double(mol, n, 'O'):
                found.add("a C=O")
            elif sym == 'C' and sum(m.GetSymbol() == 'F' for m in n.GetNeighbors()) >= 2:
                found.add("a CF3" if sum(m.GetSymbol() == 'F' for m in n.GetNeighbors()) == 3 else "a CF2")
            elif sym == 'C' and triple:
                found.add("a nitrile" if any(m.GetSymbol() == 'N' for m in n.GetNeighbors()) else "a C≡C")
            elif sym == 'S' and _has_double(mol, n, 'O'):
                found.add("an S=O group")
    return sorted(found)

def other_acid_base(name, mol, matches, label, acid_base, pka):
    """(label, note) for the remaining groups: the patterns.csv label unless this drug's N rules it out."""
    ns = [[i for i in m if mol.GetAtomWithIdx(i).GetAtomicNum() == 7] for m in matches]
    atom = mol.GetAtomWithIdx
    if label in NEEDS_NH:
        if not any(atom(i).GetTotalNumHs() or atom(i).GetFormalCharge() < 0 for m in ns for i in m):
            if label == "Tetrazole":
                return ('neutral', "no ring N has an H to lose, so this tetrazole is not acidic")
            return ('neutral', "the N has no H to lose, so this group is not acidic")
        if label == "Sulfonamide" and any(atom(i).GetTotalNumHs() == 1 and
                any(c.GetIsAromatic() and any(x.GetIsAromatic() and x.GetSymbol() in 'NOS' for x in c.GetNeighbors())
                    for c in atom(i).GetNeighbors()) for m in ns for i in m):
            return (acid_base, "N-H more acidic than in a simple sulfonamide (pKa ~10), because the aromatic heterocycle on the N helps spread out the negative charge")
    if label in AROMATIC_N_RINGS:
        kinds = [classify_nitrogen(mol, i) for m in ns for i in m]
        best = max(score for _, score in kinds)
        if best > 1 or (name, label) in STILL_BASIC:
            return (acid_base, pka)
        if best == 1:   # a free lone pair, but an electron-poor ring
            why = []
            for i in {i for m in ns for i in m if classify_nitrogen(mol, i)[1] == 1}:
                why += [w for w in withdrawing_groups(mol, _ring_system(mol, i), {a for m in matches for a in m}) if w not in why]
            if not why:
                sys.exit(f"{name}: no reason found for calling its {label} less basic. Check withdrawing_groups() in process.py.")
            why.sort(key=lambda x: (x.endswith(" ring"), x))
            return ('unclear', f"less basic than plain {label.split(' (')[0].lower()}, because " + (", ".join(why[:-1]) + " and " + why[-1] if len(why) > 1 else why[0]) +
                    (" pull" if len(why) > 1 else " pulls") + " electron density away from the ring N")
        names = [k for k, _ in kinds]
        if any(k.startswith('Quaternary') for k in names):
            return ('charged', "ring N carries a permanent positive charge, with no lone pair to accept a proton")
        if any(k.startswith('Nitro/N-oxide') for k in names):
            return ('neutral', "ring N is an N-oxide: its lone pair is used to bond the O, so it is not basic")
        if any(k.startswith('Amide') for k in names):
            return ('neutral', "ring N is next to a C=O and its lone pair is delocalized into it, so it is not basic")
        return ('neutral', "ring N has three single bonds and its lone pair is delocalized into the ring, toward the C=O, so it is not basic")
    if label == "Imide" and all(mol.GetSubstructMatch(GLUTARIMIDE) and set(m) <= set(mol.GetSubstructMatch(GLUTARIMIDE)) for m in matches):
        return (acid_base, "N-H pKa ~11.4 for the plain ring (a glutarimide): a weaker acid than most imides (~9-10)")
    if label == "Hydrazide/hydrazine" and all(any(_acylated(atom(i)) for i in m) for m in ns):
        return ('neutral', "this is a hydrazide: a C=O next to the N's draws in their lone pairs, so it is not treated as basic")
    if label == "Pyrimidine":
        for parent, core in (("quinazoline", QUINAZOLINE), ("purine", PURINE)):
            whole = mol.GetSubstructMatches(core)
            if whole and all(any(set(m) <= set(w) for w in whole) for m in matches):
                return ('unclear', f"this ring is part of the drug's {parent}, so its acid/base character is judged there")
        amines = [(m, ring_amines(mol, m)) for m in matches]
        amines = [(m, a) for m, a in amines if a and any(atom(i).GetTotalDegree() == 2 for i in m if atom(i).GetSymbol() == 'N')]   # a ring N with a free lone pair
        if amines:
            m, places = amines[0]
            several = len(amines) > 1
            which = ("each pyrimidine ring here is" if several else "this ring is" if len(matches) == 1 else "the pyrimidine with the amine attached is")
            n_amines = sum(1 for k in m for n in atom(k).GetNeighbors() if n.GetIdx() not in m and n.GetSymbol() == 'N'
                           and not n.GetIsAromatic() and n.GetTotalDegree() == 3 and not _acylated(n))
            push = ("amines attached next to the ring N's push" if n_amines > 1 and len(places) > 1 else "amine attached next to a ring N pushes")
            start = f"{which} more basic than plain pyrimidine (pKaH ~1.3), because the {push} electron density into the ring"
            pulling = withdrawing_groups(mol, _ring_system(mol, m[0]), set(m)) if _electron_poor(mol, _ring_system(mol, m[0])) else []
            if pulling:
                pulling.sort(key=lambda x: (x.endswith(" ring"), x))
                return ('unclear', start.replace(" more basic", " probably more basic") + ". But " + (", ".join(pulling[:-1]) + " and " + pulling[-1] if len(pulling) > 1 else pulling[0]) +
                        (" pull" if len(pulling) > 1 else " pulls") + " electron density away, so it is still only a weak base")
            if several:
                return ('unclear', start + ". Other groups on the amine or the ring change the value")
            plain = {('2',): "2-aminopyrimidine, pKaH ~3.5", ('4',): "4-aminopyrimidine, pKaH ~5.7", ('2', '4'): "2,4-diaminopyrimidine, pKaH ~7.3"}[tuple(sorted(places))]
            return ('unclear', start + f" (compare {plain}). Other groups on the amine or the ring change the value")
    return (acid_base, pka)

def basic_n_candidates(mol):
    out = []
    for a in mol.GetAtoms():
        if a.GetSymbol() == 'N':
            label, score = classify_nitrogen(mol, a.GetIdx())
            out.append({'idx': a.GetIdx(), 'label': label, 'score': score})
    return out

def basic_n_eligible(candidates):
    """Only molecules with a clear, unambiguous AND genuinely basic top pick
    qualify as a fair quiz question."""
    if len(candidates) < 2:
        return False, None
    scores = sorted(set(c['score'] for c in candidates), reverse=True)
    if scores[0] < MIN_BASIC_SCORE:
        return False, None            # none of the marked N's is actually basic
    if len(scores) < 2 or scores[0] - scores[1] < MIN_GAP:
        return False, None
    top = [c for c in candidates if c['score'] == scores[0]]
    if len(top) != 1:
        return False, None
    return True, top[0]

def pick_diverse_candidates(candidates, top, max_n=4):
    """Selects up to max_n candidates for display, prioritizing distinct
    basicity tiers over multiple examples from the same tier."""
    chosen = [top]
    remaining = sorted([c for c in candidates if c is not top], key=lambda c: -c['score'])
    seen_scores = {top['score']}
    for c in remaining:
        if len(chosen) >= max_n:
            break
        if c['score'] not in seen_scores:
            chosen.append(c)
            seen_scores.add(c['score'])
    for c in remaining:
        if len(chosen) >= max_n:
            break
        if c not in chosen:
            chosen.append(c)
    return chosen

compiled = []
for label, cat, smarts, acid_base, pka in PATTERNS:
    q = Chem.MolFromSmarts(smarts)
    if q is None:
        print(f"BAD SMARTS: {label} -> {smarts}", file=sys.stderr)
        continue
    compiled.append((label, cat, q, acid_base, pka))

def mirror_image(mol):
    """Return a copy with every tetrahedral center inverted (E/Z bonds are unchanged by reflection)."""
    m = Chem.Mol(mol)
    for atom in m.GetAtoms():
        tag = atom.GetChiralTag()
        if tag == Chem.ChiralType.CHI_TETRAHEDRAL_CW:
            atom.SetChiralTag(Chem.ChiralType.CHI_TETRAHEDRAL_CCW)
        elif tag == Chem.ChiralType.CHI_TETRAHEDRAL_CCW:
            atom.SetChiralTag(Chem.ChiralType.CHI_TETRAHEDRAL_CW)
    return m

# Drugs left out of "How many stereoisomers?" although the rules allow them.
NO_ISOMER_COUNT = {
    # Its cyanoacrylamide C=C switches between E and Z in the body (reversible
    # thiol addition) and the drug is registered as an E/Z mixture.
    "Rilzabrutinib",
}

def ring_systems(mol):
    """Group rings that share at least one atom (fused, bridged or spiro)."""
    systems = []
    for ring in mol.GetRingInfo().AtomRings():
        ring = set(ring)
        joined = [s for s in systems if s["atoms"] & ring]
        merged = {"atoms": set(ring), "rings": [ring]}
        for s in joined:
            merged["atoms"] |= s["atoms"]
            merged["rings"] += s["rings"]
            systems.remove(s)
        systems.append(merged)
    return systems

def stereoisomer_count(mol, center_atoms):
    """How many stereoisomers a drug's constitution allows, for the "How many
    stereoisomers?" quiz. Returns None when the drug should not be asked about.

    Only clear-cut textbook cases are used:
      - every stereo element is a tetrahedral CARBON stereocenter (the same atoms
        the Stereocenters quiz counts) or a non-ring C=C double bond (E/Z);
        sulfoxides, chiral N/P, C=N bonds and ring double bonds are left out
      - 1 to 4 stereo elements in total (answers up to 16), with at most one
        E/Z double bond (long conjugated chains, as in dyes, are left out)
      - every stereo element is in the drug itself, not in a salt partner such
        as meglumine
      - RDKit's count must agree with the 2^n rule, or be the classic meso case
        (2 stereocenters, 3 stereoisomers because one form is identical to its
        own mirror image). Ring systems where some combinations are impossible
        or not chiral (fused/bridged rings, cis/trans-only rings) are skipped.
      - no two stereocenters share a fused, bridged or spiro ring system, where
        ring strain can make some combinations impossible (cocaine's bridged
        rings allow only 8 of the 16 combinations its 4 centers suggest).
        test_stereo.py double-checks every counted drug by building a 3D model
        of each isomer.
      - drugs where find_stereocenters() removed a cage bridgehead, amine
        nitrogen or adamantane bridgehead are left out too: RDKit still treats that bridgehead as a stereo element, so its
        list no longer matches the counted stereocenters (and its enumeration
        overcounts: 4 stereoisomers for aceclidine instead of 2).
    """
    elements = Chem.FindPotentialStereo(mol)
    tet = sorted(e.centeredOn for e in elements if e.type == Chem.StereoType.Atom_Tetrahedral)
    dbl = [e for e in elements if e.type == Chem.StereoType.Bond_Double]
    if len(tet) + len(dbl) != len(elements):
        return None  # atropisomers or other unusual stereo elements
    if tet != sorted(center_atoms) or any(mol.GetAtomWithIdx(i).GetSymbol() != 'C' for i in tet):
        return None
    for e in dbl:
        b = mol.GetBondWithIdx(e.centeredOn)
        if b.IsInRing() or b.GetBeginAtom().GetSymbol() != 'C' or b.GetEndAtom().GetSymbol() != 'C':
            return None
    n = len(tet) + len(dbl)
    if not 1 <= n <= 4 or len(dbl) > 1:
        return None
    fragments = Chem.GetMolFrags(mol)
    if len(fragments) > 1:
        main = set(max(fragments, key=len))
        stereo_atoms = set(tet) | {mol.GetBondWithIdx(e.centeredOn).GetBeginAtomIdx() for e in dbl}
        if not stereo_atoms <= main:
            return None
    for system in ring_systems(mol):
        if len(system["rings"]) > 1 and sum(i in system["atoms"] for i in tet) > 1:
            return None
    flat = Chem.Mol(mol)
    Chem.RemoveStereochemistry(flat)
    isomers = {Chem.MolToSmiles(m) for m in
               EnumerateStereoisomers(flat, options=StereoEnumerationOptions(unique=True))}
    meso = [s for s in isomers if Chem.MolToSmiles(mirror_image(Chem.MolFromSmiles(s))) == s]
    count = len(isomers)
    if count == 2 ** n and not meso:
        kind = "rule"
    elif len(tet) == 2 and not dbl and count == 3 and len(meso) == 1:
        kind = "meso"
    else:
        return None
    return {"count": count, "centers": len(tet), "doubleBonds": len(dbl), "kind": kind,
            "bonds": [e.centeredOn for e in dbl]}

def _phosphate_acid(mol, p):
    """A P with both a P=O and a P-OH or P-O- oxygen (an acidic phosphate)."""
    double_o = any(n.GetSymbol() == "O" and mol.GetBondBetweenAtoms(p.GetIdx(), n.GetIdx()).GetBondTypeAsDouble() == 2
                   for n in p.GetNeighbors())
    acid_o = any(n.GetSymbol() == "O" and n.GetDegree() == 1
                 and mol.GetBondBetweenAtoms(p.GetIdx(), n.GetIdx()).GetBondTypeAsDouble() == 1
                 and (n.GetTotalNumHs() > 0 or n.GetFormalCharge() < 0)
                 for n in p.GetNeighbors())
    return double_o and acid_o

# tricyclo[3.3.1.1]decane, the adamantane cage, as carbons of any kind
ADAMANTANE = Chem.MolFromSmarts('[#6]1[#6]2[#6][#6]3[#6][#6]1[#6][#6]([#6]2)[#6]3')

def find_stereocenters(mol):
    """The stereocenters counted by every stereocenter question: atoms with
    four different groups attached (on a sulfoxide S, the lone pair counts as
    one of the four), R/S specified or not. This is the textbook test the
    maintainer teaches. RDKit's list is the starting point, minus:

    1. Atoms where two attached groups are identical (two symmetry-equivalent
       neighbors). Two kinds:
       - cage bridgeheads with two identical bridges (the N1 and C4 of
         quinuclidine in aceclidine and solifenacin, both DABCO nitrogens in
         maralixibat). These are not stereogenic at all: the rigid cage allows
         them only one arrangement. Returned as `cage`.
       - cis/trans ring atoms (glimepiride's 1,4-cyclohexane carbons,
         abrocitinib's 1,3-cyclobutane carbons, ipratropium's C3 and N8).
         These do give different isomers (cis/trans, endo/exo, syn/anti;
         chemists call them pseudo-asymmetric), but they fail the
         four-different-groups test, so they are not counted as
         stereocenters. Returned as `same_groups`.
       Fused-ring junction atoms with all groups different (cis/trans-decalin
       aside) and bridgeheads whose groups all differ (cocaine's C1 and C5,
       quinine's C4) are kept, as textbooks count them.

    2. A neutral amine nitrogen (three bonds and a lone pair), as in most
       textbooks and quinine's IUPAC name. Most amines, open-chain or ring,
       invert rapidly; in quinine's cage N1 cannot invert, but its
       arrangement is tied to C4 at the other end of the cage, so it gives no
       extra stereoisomer (quinine: 4, not 5). A few nitrogens are genuinely
       stereogenic (Troger's base); validate.py warns if any drug other than
       quinine loses a nitrogen here. Quaternary N+ with four different groups
       is still counted (sofpironium).

    3. The four bridgehead carbons of an adamantane cage (vildagliptin). RDKit
       marks them, but the rigid cage allows each only one arrangement, so none
       can give a different stereoisomer (IUPAC names and RDKit's own R/S
       labeler give them none). The other cage carbons (2, 4, 6, 9, 10) are
       kept, since they can be real stereocenters (1-methyl-2-adamantanol);
       validate.py warns if any drug other than vildagliptin loses an
       adamantane carbon here.

    4. A phosphorus carrying both P=O and P-OH (or P-O-), as in fosdenopterin's
       cyclic phosphate. The proton moves freely between those oxygens (and at
       body pH both are P-O-), so the phosphorus does not really have four
       different groups; IUPAC names give it no R/S. Phosphoramidate P with no
       OH (sofosbuvir, tenofovir alafenamide) is a real stereocenter and kept.
       Counted with same_groups.

    Returns (kept, cage, same_groups, amine_n, adamantane): the counted centers
    as (atom index, R/S/?) pairs, then the indices left out by each rule.
    """
    centers = FindMolChiralCenters(mol, includeUnassigned=True, useLegacyImplementation=False)
    bridgeheads = []
    rdMolDescriptors.CalcNumBridgeheadAtoms(mol, bridgeheads)
    ranks = list(Chem.CanonicalRankAtoms(mol, breakTies=False, includeChirality=False))
    # the four bridgeheads of each adamantane cage: bonded to three cage atoms
    in_adamantane = {i for match in mol.GetSubstructMatches(ADAMANTANE) for i in match
                     if sum(n.GetIdx() in match for n in mol.GetAtomWithIdx(i).GetNeighbors()) == 3}
    kept, cage, same_groups, amine_n, adamantane = [], [], [], [], []
    for idx, label in centers:
        atom = mol.GetAtomWithIdx(idx)
        if idx in in_adamantane:
            adamantane.append(idx)
            continue
        neighbor_ranks = [ranks[n.GetIdx()] for n in atom.GetNeighbors()]
        if len(set(neighbor_ranks)) != len(neighbor_ranks):
            (cage if idx in bridgeheads else same_groups).append(idx)
            continue
        if atom.GetSymbol() == "P" and _phosphate_acid(mol, atom):
            same_groups.append(idx)
            continue
        if (atom.GetSymbol() == "N" and atom.GetFormalCharge() == 0
                and atom.GetDegree() + atom.GetTotalNumHs() == 3):
            amine_n.append(idx)
            continue
        kept.append((idx, label))
    return kept, cage, same_groups, amine_n, adamantane

def tap_safe(mol, center_atoms, left_out=()):
    """Whether "Tap the Stereocenters" may ask about this drug. It is left out
    when any counted stereocenter is not a plain "four different groups" atom:
      - a nitrogen, sulfur or phosphorus center (sofpironium's N+, sulfoxide
        S), where textbooks disagree;
      - an atom with two symmetry-equivalent neighbors or more than one H
        (a safety net: find_stereocenters() already removes these);
      - a stereocenter inside a fused or bridged ring system that
        find_stereocenters() removed an atom from (aceclidine, solifenacin,
        quinine, ipratropium): the flat drawing of these cages puts a real
        stereocenter where bonds cross, and students would be likely to tap
        the uncounted atom.
    """
    for system in ring_systems(mol):
        if len(system["rings"]) > 1 and (system["atoms"] & set(left_out)) and (system["atoms"] & set(center_atoms)):
            return False
    ranks = list(Chem.CanonicalRankAtoms(mol, breakTies=False, includeChirality=False))
    for i in center_atoms:
        atom = mol.GetAtomWithIdx(i)
        if atom.GetSymbol() != "C":
            return False
        neighbor_ranks = [ranks[n.GetIdx()] for n in atom.GetNeighbors()]
        if len(set(neighbor_ranks)) != len(neighbor_ranks) or atom.GetTotalNumHs() > 1:
            return False
    return True

def slugify(name):
    return re.sub(r'[^a-z0-9]+', '_', name.lower()).strip('_')

# Drugs whose name was corrected: new name -> the name students' saved work
# still uses. The drug keeps the ID made from its old name, so quiz history
# and review lists still match, and the page updates the name in saved question
# banks and restored backups. Never remove an entry: a student may come back, or
# restore an old backup, at any time.
RENAMED = {"Fluticasone furoate": "Fluticasone fuorate"}

W, H = 260, 200
LETTER_R = 7.5   # radius of the lettered marks in "Most Acidic Proton", in drawing units

def highlight_path(mol, hit, xy):
    """SVG path for the soft highlight drawn behind one matched group: every
    bond between two matched atoms, plus the inside of every ring whose atoms
    all match. It traces the matched atoms themselves, so (unlike a box) it
    leaves neighboring atoms out. In a few crowded or bridged drawings (cocaine,
    morphine) another atom is drawn inside the ring; those rings are outlined
    but not filled, so that atom doesn't look like part of the group."""
    hit = set(hit)
    p = lambda i: f"{xy[i][0]:.0f} {xy[i][1]:.0f}"
    parts, bonded = [], set()
    for b in mol.GetBonds():
        i, j = b.GetBeginAtomIdx(), b.GetEndAtomIdx()
        if i in hit and j in hit:
            parts.append(f"M{p(i)}L{p(j)}")
            bonded |= {i, j}
    parts += [f"M{p(i)}L{p(i)}" for i in sorted(hit - bonded)]  # a lone matched atom: a dot
    def inside(pt, ring):
        """Is this point inside the ring as drawn? (counts edge crossings)"""
        odd = False
        for a, b in zip(ring, ring[1:] + ring[:1]):
            (ax, ay), (bx, by) = xy[a], xy[b]
            if (ay > pt[1]) != (by > pt[1]) and pt[0] < (bx - ax) * (pt[1] - ay) / (by - ay) + ax:
                odd = not odd
        return odd
    parts += ["M" + "L".join(p(i) for i in ring) + "Z"
              for ring in mol.GetRingInfo().AtomRings()
              if hit.issuperset(ring) and not any(inside(xy[i], ring) for i in xy if i not in hit)]
    return "".join(parts)


# The plain, textbook form of each heterocycle, drawn as a small icon beside its
# name in the group list. (Icons can't be taken from the drugs themselves: some
# rings there are unusual versions, such as a pyridazinone for pyridazine.)
# A group missing from this list simply has no icon.
PARENT_RINGS = {
    "Pyridine": "c1ccncc1", "Pyrimidine": "c1cncnc1", "Pyrazine": "c1cnccn1", "Pyridazine": "c1ccnnc1",
    "Piperidine": "C1CCNCC1", "Piperazine": "C1CNCCN1", "Morpholine": "C1COCCN1", "Pyrrolidine": "C1CCNC1",
    "Azetidine": "C1CNC1", "Oxetane": "C1COC1", "Oxirane/Epoxide": "C1CO1", "Tetrahydrofuran": "C1CCOC1",
    "Tetrahydrothiophene": "C1CCSC1", "Aziridine": "C1CN1",
    "Pyrrole": "c1cc[nH]c1", "Furan": "c1ccoc1", "Thiophene": "c1ccsc1", "Imidazole": "c1c[nH]cn1",
    "Pyrazole": "c1cn[nH]c1", "Oxazole": "c1cocn1", "Isoxazole": "c1cnoc1", "Thiazole": "c1cscn1", "Isothiazole": "c1cnsc1",
    "1,2,3-Triazole": "c1c[nH]nn1", "1,2,4-Triazole": "c1nc[nH]n1", "Tetrazole": "c1nnn[nH]1",
    "1,2,4-Oxadiazole": "c1ncon1", "1,3,4-Oxadiazole": "c1nnco1", "1,2,5-Oxadiazole": "c1cnon1",
    "1,2,4-Thiadiazole": "c1ncsn1", "1,2,5-Thiadiazole": "c1cnsn1", "1,3,4-Thiadiazole": "c1nncs1",
    "Indole": "c1ccc2[nH]ccc2c1", "Benzimidazole": "c1ccc2[nH]cnc2c1", "Benzofuran": "c1ccc2occc2c1",
    "Benzothiophene": "c1ccc2sccc2c1", "Benzoxazole": "c1ccc2ocnc2c1", "Benzothiazole": "c1ccc2scnc2c1",
    "Benzisoxazole": "c1ccc2oncc2c1", "Benzisothiazole": "c1ccc2sncc2c1",
    "Quinoline": "c1ccc2ncccc2c1", "Isoquinoline": "c1ccc2cnccc2c1", "Quinazoline": "c1ccc2ncncc2c1",
    "Quinoxaline": "c1ccc2nccnc2c1", "Purine (xanthine/guanine core)": "c1ncc2nc[nH]c2n1", "Phthalane": "c1ccc2COCc2c1",
    "beta-Lactam": "O=C1CCN1", "Hydantoin": "O=C1CNC(=O)N1", "Oxazolidinone": "O=C1NCCO1",
    "Thiazolidinedione": "O=C1CSC(=O)N1", "Barbiturate (pyrimidinetrione)": "O=C1CC(=O)NC(=O)N1",
    "Benzodiazepine (7-membered N,N)": "O=C1CN=Cc2ccccc2N1",
}

def ring_icon(smiles):
    """The drawing for one icon: lines (bonds) and letters (N, O, S)."""
    mol = Chem.MolFromSmiles(smiles)
    rdDepictor.Compute2DCoords(mol)
    pos = mol.GetConformer().GetPositions()
    x0, x1, y0, y1 = pos[:, 0].min(), pos[:, 0].max(), pos[:, 1].min(), pos[:, 1].max()
    k = 72 / max(x1 - x0, y1 - y0)
    q = [(50 + (p[0] - (x0 + x1) / 2) * k, 50 - (p[1] - (y0 + y1) / 2) * k) for p in pos]
    Chem.Kekulize(mol)
    line = lambda a, b: f"M{a[0]:.0f} {a[1]:.0f}L{b[0]:.0f} {b[1]:.0f}"
    d = ""
    for b in mol.GetBonds():
        i, j = b.GetBeginAtomIdx(), b.GetEndAtomIdx()
        d += line(q[i], q[j])
        if b.GetBondType() == Chem.BondType.DOUBLE:
            nx, ny = q[j][1] - q[i][1], q[i][0] - q[j][0]
            size = (nx * nx + ny * ny) ** 0.5
            nx, ny = nx / size * 8, ny / size * 8
            home = next((r for r in mol.GetRingInfo().AtomRings() if i in r and j in r), None)
            if home:  # put the second line on the inside of the ring
                cx, cy = (sum(q[a][n] for a in home) / len(home) for n in (0, 1))
                if nx * (cx - q[i][0]) + ny * (cy - q[i][1]) < 0:
                    nx, ny = -nx, -ny
            at = lambda t: (q[i][0] + (q[j][0] - q[i][0]) * t + nx, q[i][1] + (q[j][1] - q[i][1]) * t + ny)
            d += line(at(0.18), at(0.82))
    letters = [[round(q[a.GetIdx()][0]), round(q[a.GetIdx()][1]), a.GetSymbol()] for a in mol.GetAtoms() if a.GetSymbol() != "C"]
    return {"d": d, "t": letters}


QUINAZOLINE = next(q for label, _, q, _, _ in compiled if label == "Quinazoline")
# Any purine, including ones with C=O groups in the ring (caffeine, acyclovir).
GLUTARIMIDE = Chem.MolFromSmarts('[NX3;H1]1C(=O)[CX4][CX4][CX4]C1=O')
PURINE = Chem.MolFromSmarts('[#6]1~[#7]~[#6]~[#7]~[#6]2~[#6]~1~[#7]~[#6]~[#7]~2')

# ---------------------------------------------------------------------------
# "Which of these drugs contains a ...?" (contains_check)
#
# The right answer must clearly have the group, and every wrong answer must
# clearly NOT have it. A tag alone isn't enough for either: indole also matches
# the pyrrole pattern, and nifedipine's dihydropyridine is not tagged pyridine,
# though a student could fairly call it one. So:
#   clear    the drug's copy of the group is a plain, textbook one (it can be the right answer)
#   maybe    not tagged, but it has something that could be mistaken for the group
#            (it is never offered as a wrong answer)
# ---------------------------------------------------------------------------
DEGREE_LABELS = ("Primary amine", "Secondary amine", "Tertiary amine", "Primary alcohol", "Secondary alcohol", "Tertiary alcohol")
SATURATED_RINGS = SATURATED_N_RINGS + ("Aziridine", "Tetrahydrofuran", "Oxetane", "Oxirane/Epoxide", "Tetrahydrothiophene")
# Deliberately broad patterns: anything a student might take for the group.
LOOKALIKES = {label: Chem.MolFromSmarts(smarts) for label, smarts in {
    "Carboxylic acid": "[#6](=O)[OH,O-]",
    "Ester": "[$([#6](=[O,S])~[#8]~*),$([#6](=O)~[#16]~[#6]),$([S,P](=O)[OX2][#6]),$([#6]-[#8]-[#7+](=O)[O-])]",
    "Thioester": "[#6](=[O,S])~[#16]",
    "Amide": "[#6]~[#6](=[O,S])~[#7]",
    "Carbamate": "[#7]~[#6](=[O,S])~[#8,#16]",
    "Urea": "[#7]~[#6](=[O,S])~[#7]",
    "Imide": "[#6](=[O,S])~[#7]~[#6]=[O,S]",
    "Sulfonamide": "[#16](=O)~[#7]",
    "Acyl sulfonamide": "[#6](=O)~[#7]~[#16]=O",
    "Sulfonylurea": "[#16](=O)~[#7]~[#6]=[O,S]",
    "Guanidine": "[#7]~[#6](~[#7])~[#7]",
    "Amidine": "[#7]~[#6]~[#7]",
    "Nitrile": "[#6]#[#7]",
    "Nitro group": "[#7+](=O)[O-]",
    "Hydrazide/hydrazine": "[#7]~[#7]",
    "Ether": "[$([o]),$([#6][OX2][!#6;!#1]),$(C(=O)([OX2][#6])[OX2][#6])]",
    "Phenol": "[$([#6]=,:[#6][OX2H]),$(c~[#8-])]",
    "Enol": "[#6]=,:[#6][OX2H]",   # every phenol too, so none is offered as a drug without an enol
    "Alkyl halide": "[#6;A]~[F,Cl,Br,I]",
    "Aromatic halide": "[$([#6]=,:[#6][F,Cl,Br,I])]",
    "Ketone": "[#6]~[#6](=O)~[#6]",
    "Sulfoxide": "[$([#16;!$([#16](=O)=O)]=O),$([#16+][O-])]",
    "Sulfide": "[$([#16X2]),$([#16]=[#6])]",
    "Thiol": "[$([#16X2H]),$([#16]=[#6]),$([#16]~[#6]=[O,S])]",
    "Sulfone": "[#6]~[#16](=O)(=O)~[#6]",
    "Sulfonic acid": "[#16](=O)(=O)[OH,O-]",
    "Sulfate ester": "[#16](=O)(=O)[#8]",
    "Quaternary amine": "[#7+;!$([#7+](=O)[O-])]",
    "Azide": "[#7]~[#7]~[#7]",
    "N-oxide": "[$([#7]~[#8-]),$([#7][OX2])]",
}.items()}

def _exo_double(mol, ring):
    """True if a ring atom has a double bond leading out of the ring (C=O, C=S, C=N...)."""
    return any(b.GetBondTypeAsDouble() == 2 and b.GetOtherAtomIdx(i) not in ring
               for i in ring for b in mol.GetAtomWithIdx(i).GetBonds())

def _plain_saturated(mol, ring):
    return (all(mol.GetAtomWithIdx(i).GetHybridization() == Chem.HybridizationType.SP3
                for i in ring if mol.GetAtomWithIdx(i).GetSymbol() == 'C') and not _exo_double(mol, ring))

def _plain_aromatic(mol, ring):
    return (all(mol.GetAtomWithIdx(i).GetIsAromatic() and mol.GetAtomWithIdx(i).GetFormalCharge() == 0 for i in ring)
            and not _exo_double(mol, ring))

def _fused(mol, ring):
    info, bonds = mol.GetRingInfo(), [b for b in mol.GetBonds() if b.GetBeginAtomIdx() in ring and b.GetEndAtomIdx() in ring]
    return any(info.NumBondRings(b.GetIdx()) > 1 for b in bonds)

def _skeleton(smiles):
    """The ring atoms of a textbook ring as a pattern that ignores double bonds and aromaticity."""
    ring = Chem.MolFromSmiles(smiles)
    q = Chem.RWMol()
    index = {a.GetIdx(): q.AddAtom(Chem.AtomFromSmarts(f"[#{a.GetAtomicNum()};R]")) for a in ring.GetAtoms() if a.IsInRing()}
    for b in ring.GetBonds():
        if b.IsInRing():
            q.AddBond(index[b.GetBeginAtomIdx()], index[b.GetEndAtomIdx()], Chem.BondType.SINGLE)
            q.ReplaceBond(q.GetNumBonds() - 1, Chem.BondFromSmarts("~"))
    return q.GetMol()

def contains_check(mol, label, cat, matches):
    """'clear', 'maybe', 'other' (tagged, but not a textbook copy) or 'no' for one group in one drug."""
    atom = mol.GetAtomWithIdx
    if cat == "Heterocycle":
        parent = Chem.MolFromSmiles(PARENT_RINGS[label]) if label in PARENT_RINGS else None
        rings = parent.GetRingInfo().NumRings() if parent else 0
        aromatic = parent is not None and all(a.GetIsAromatic() for a in parent.GetAtoms())
        if matches:
            def plain(m):
                if label in SATURATED_RINGS:
                    return _plain_saturated(mol, m) and not _fused(mol, m)
                if aromatic and rings == 1:
                    return _plain_aromatic(mol, m) and not _fused(mol, m)
                if aromatic:   # a fused pair of rings, such as indole: not part of something bigger, such as carbazole
                    return _ring_system(mol, m[0]) == set(m) and (label.startswith("Purine") or _plain_aromatic(mol, m))
                return True    # hydantoin, beta-lactam...: the pattern itself is specific
            return 'clear' if any(plain(m) for m in matches) else 'other'
        if parent is None:
            return 'maybe'
        for m in mol.GetSubstructMatches(SKELETONS[label]):
            # a clean aromatic ring can't be mistaken for a saturated one, or the reverse
            if rings == 1 and ((label in SATURATED_RINGS and _plain_aromatic(mol, m)) or (aromatic and _plain_saturated(mol, m))):
                continue
            return 'maybe'
        # clobazam, clozapine and others are loosely called benzodiazepines
        if label.startswith("Benzodiazepine") and any(
                len(r) == 7 and sum(atom(i).GetSymbol() == 'N' for i in r) >= 2 for r in mol.GetRingInfo().AtomRings()):
            return 'maybe'
        return 'no'
    if not matches:
        return 'maybe' if mol.HasSubstructMatch(LOOKALIKES[label]) else 'no'
    if label == "Phenol":     # not a hydroxy group on a heterocycle such as pyridine
        ok = any(any(set(r) >= {m[0]} and all(atom(i).GetSymbol() == 'C' and atom(i).GetIsAromatic() for i in r)
                     for r in mol.GetRingInfo().AtomRings()) for m in matches)
    elif label == "Alkyl halide":   # one halogen on an sp3 carbon; a CF3 is a special case students may not count
        ok = any(atom(m[0]).GetHybridization() == Chem.HybridizationType.SP3 and
                 sum(n.GetSymbol() in ('F', 'Cl', 'Br', 'I') for n in atom(m[0]).GetNeighbors()) == 1 for m in matches)
    elif label == "Quaternary amine":   # four single bonds, not a pyridinium
        ok = any(atom(i).GetDegree() == 4 for m in matches for i in m if atom(i).GetSymbol() == 'N')
    elif label == "Imide":     # not the C(=O)-N-C(=O) inside an aromatic ring, as in caffeine and fluorouracil
        ok = any(not atom(i).GetIsAromatic() for m in matches for i in m if atom(i).GetSymbol() == 'N')
    elif label == "Aromatic halide":   # on a ring drawn as plainly aromatic, unlike fluorouracil's
        ok = any(set(m) & set(r) and _plain_aromatic(mol, r) for m in matches for r in mol.GetRingInfo().AtomRings())
    elif label == "Sulfonamide":   # C-SO2-N; aztreonam's N-SO3H has no carbon on the sulfur
        ok = any(atom(i).GetSymbol() == 'S' and any(n.GetSymbol() == 'C' for n in atom(i).GetNeighbors())
                 for m in matches for i in m)
    else:
        ok = True
    return 'clear' if ok else 'other'

# Tagged, but not a fair right answer to "Which drug contains...?"
NOT_CLEAR = {
    ("Nitrofurantoin", "Hydrazide/hydrazine"), ("Phenylbutazone", "Hydrazide/hydrazine"),   # a hydrazone and a pyrazolidinedione
    ("Famotidine", "Amidine"),                      # carries an SO2 on the N, so many would call it a sulfonyl amidine
    ("Lumateperone Tosylate", "Sulfonic acid"),     # in the salt partner, not the drug
    ("Daprodustat", "Imide"),                       # a barbiturate ring, like phenobarbital's
    ("Glimepiride", "Imide"),                       # between a lactam C=O and a urea C=O: an acylurea
    ("Pimicotinib", "Imide"),                       # the same: an acylurea
    ("Mirdametinib", "Amide"), ("Givinostat", "Amide"),   # hydroxamates, often taught as their own group
}
# Not tagged, but too easily argued about to be offered as a wrong answer
ALSO_MAYBE = {
    ("Allopurinol", "Purine (xanthine/guanine core)"),    # widely taught as a purine analog
    ("Daprodustat", "Enol"), ("Phenylbutazone", "Enol"),  # drawn as ketones, but each can also exist as an enol
    ("Centanafadine", "Piperidine"), ("Zilurgisertib", "Piperidine"),   # see NOT_THIS_GROUP
}

# ---------------------------------------------------------------------------
# "Donor, acceptor, both or neither?" for one marked atom (hbond_role)
#
# Only atoms every textbook would call the same way are used. Left out on
# purpose: the OH of an acid (this site counts it as a donor only; many books say
# both), the single-bonded O of an ester, aromatic O and S, thioethers, anilines,
# guanidines, substituted pyrrole-type N, S, P and F.
# The atom is judged as drawn, before it gains or loses a proton.
# ---------------------------------------------------------------------------
def hbond_role(mol, atom):
    """(role, kind) for one atom, or None when it isn't clear-cut. `kind` picks the explanation in app_template.html."""
    i, nbrs, h = atom.GetIdx(), list(atom.GetNeighbors()), atom.GetTotalNumHs()
    if atom.GetSymbol() == 'O' and atom.GetFormalCharge() == 0 and not atom.GetIsAromatic():
        if len(nbrs) == 1 and h == 0:
            x = nbrs[0]
            if x.GetSymbol() == 'C' and not x.GetIsAromatic():
                return ('acceptor', 'carbonyl')
            if x.GetSymbol() == 'S':
                return ('acceptor', 'sulfonyl')
        if len(nbrs) == 1 and h == 1:
            c = nbrs[0]
            if c.GetSymbol() == 'C' and c.GetHybridization() == Chem.HybridizationType.SP3:
                return ('both', 'alcohol')
            if c.GetIsAromatic() and any(c.GetIdx() in r and all(mol.GetAtomWithIdx(k).GetSymbol() == 'C' and mol.GetAtomWithIdx(k).GetIsAromatic() for k in r)
                                         for r in mol.GetRingInfo().AtomRings()):
                return ('both', 'phenol')
        if len(nbrs) == 2 and all(n.GetSymbol() == 'C' for n in nbrs):
            def plain(c):   # not an ester, enol ether, or O-CHF2/O-CF3 carbon
                return c.GetIsAromatic() or (c.GetHybridization() == Chem.HybridizationType.SP3 and
                                             not any(x.GetSymbol() == 'F' for x in c.GetNeighbors()))
            if all(plain(c) for c in nbrs) and not all(c.GetIsAromatic() for c in nbrs):
                return ('acceptor', 'ether')
        return None
    if atom.GetSymbol() != 'N':
        return None
    if atom.GetFormalCharge() > 0:
        return ('neither', 'quaternary') if len(nbrs) == 4 and h == 0 else None
    kind, score = classify_nitrogen(mol, i)
    if kind.startswith('Nitrile') and len(nbrs) == 1:
        return ('acceptor', 'nitrile')
    if atom.GetIsAromatic():
        if h:
            return ('donor', 'pyrroleNH')
        return ('acceptor', 'pyridineN') if atom.GetTotalDegree() == 2 else None
    acyl = [n for n in nbrs if n.GetSymbol() == 'C' and _has_double(mol, n, 'O')]
    sulfonyl = [n for n in nbrs if n.GetSymbol() == 'S' and _has_double(mol, n, 'O')]
    single = all(b.GetBondTypeAsDouble() == 1 for b in atom.GetBonds())
    if single and all(n.GetSymbol() == 'C' or n in sulfonyl or n.GetIdx() in [x.GetIdx() for x in sulfonyl] for n in nbrs):
        if sulfonyl:
            return ('donor', 'sulfonamideNH') if h else ('neither', 'sulfonamideN')
        if acyl:
            return ('donor', 'amideNH') if h else ('neither', 'amideN')
        if score >= 7 and not kind.startswith('Guanidine'):
            return ('both', 'amineNH') if h else ('acceptor', 'amineN')
    return None

def hbond_roles(name, mol, points, tap_radius):
    """[x, y, role, kind] for each atom that can be asked about. Stops the build if a
    role ever disagrees with the donor and acceptor counts students see elsewhere."""
    donors = {m[0] for m in mol.GetSubstructMatches(Lipinski.HDonorSmarts)}
    acceptors = {m[0] for m in mol.GetSubstructMatches(Lipinski.HAcceptorSmarts)}
    out = []
    for atom in mol.GetAtoms():
        found = hbond_role(mol, atom)
        if not found:
            continue
        i, (role, kind) = atom.GetIdx(), found
        counted = {(True, True): 'both', (True, False): 'donor', (False, True): 'acceptor', (False, False): 'neither'}[i in donors, i in acceptors]
        if counted != role:
            sys.exit(f"{name}: atom {i} ({kind}) is called {role!r} by hbond_role() but counted as {counted!r} in the H-bond totals.")
        x, y = points[i]
        # drawn too close to another atom to tell which one is marked
        if tap_radius < 6 or any(p and k != i and ((p[0] - x) ** 2 + (p[1] - y) ** 2) ** 0.5 < tap_radius for k, p in enumerate(points)):
            continue
        out.append([x, y, role, kind])
    return out

# ---------------------------------------------------------------------------
# "Which form is most common at this pH?" (ionization)
#
# pKa values from the literature, rounded to one decimal, listed by hand. For a base
# the number is the pKa of its protonated form. Published values vary by a few
# tenths, so a pH is only asked about when it is at least MIN_PH_GAP away from
# every pKa of the drug (about 90% or more in one form).
# Add a drug only if EVERY group that ionizes between about pH 1 and 12 is listed,
# or its pH is ruled out in NOT_AT_PH below.
# ---------------------------------------------------------------------------
PH_ASKED = {"7.4": 7.4, "2": 2.0}
MIN_PH_GAP = 1.0
# group: (acid or base, pattern whose first atom carries the charge)
IONIZABLE = {name: (kind, Chem.MolFromSmarts(smarts)) for name, kind, smarts in (
    ("carboxylic acid", "acid", "[OX2H][CX3]=O"),
    ("phenol", "acid", "[OX2H]c1ccccc1"),
    ("enol", "acid", "[OX2H]c1c(C)c(=O)oc2c1cccc2"),
    ("thiol", "acid", "[SX2H][CX4]"),
    ("sulfonamide", "acid", "[NX3;H1,H2;!$(NC=O)]S(=O)=O"),
    ("sulfonylurea", "acid", "[NX3;H1](S(=O)=O)C(=O)N"),
    ("tetrazole", "acid", "[nH]1nnnc1"),
    ("hydantoin N–H", "acid", "[NX3;H1](C=O)C=O"),
    ("amine", "base", "[NX3;!$(N[#6]=[O,S,N]);!$(NS(=O)=O);!$(NC=C);!$(Nc);!$(N[#7])]"),
    ("biguanide", "base", "[NX2]=C(N)NC(=N)N"),
    ("pyridine", "base", "[nX2]1ccccc1"),
    ("imidazole", "base", "[nX2]1ccnc1"),
    ("imine", "base", "[NX2;$(N(C)=C(c)c)]"),
    ("diaminopyrimidine", "base", "[nX2]1c(N)ncc(C)c1N"),
)}
PKA = {
    # acids
    "Aspirin": [("carboxylic acid", 3.5)], "Ibuprofen": [("carboxylic acid", 4.9)], "Naproxen": [("carboxylic acid", 4.2)],
    "Indomethacin": [("carboxylic acid", 4.5)], "Diclofenac": [("carboxylic acid", 4.0)], "Ketorolac": [("carboxylic acid", 3.5)],
    "Oxaprozin": [("carboxylic acid", 4.3)], "Valproic acid": [("carboxylic acid", 4.8)],
    "Penicillin G": [("carboxylic acid", 2.7)], "Dicloxacillin": [("carboxylic acid", 2.8)],
    "Atorvastatin": [("carboxylic acid", 4.5)], "Pravastatin": [("carboxylic acid", 4.7)], "Rosuvastatin": [("carboxylic acid", 4.6)],
    "Captopril": [("carboxylic acid", 3.7), ("thiol", 9.8)], "N-acetyl cysteine": [("carboxylic acid", 3.2), ("thiol", 9.5)],
    "Valsartan": [("carboxylic acid", 3.6), ("tetrazole", 4.7)], "Warfarin": [("enol", 5.0)],
    "Glyburide": [("sulfonylurea", 5.3)], "Glipizide": [("sulfonylurea", 5.9)], "Phenytoin": [("hydantoin N–H", 8.3)],
    "Acetaminophen": [("phenol", 9.5)], "Estradiol": [("phenol", 10.5)], "Celecoxib": [("sulfonamide", 11.1)],
    # bases
    "Propranolol": [("amine", 9.5)], "Metoprolol": [("amine", 9.7)], "Atenolol": [("amine", 9.6)], "Timolol": [("amine", 9.2)],
    "Carvedilol": [("amine", 7.8)], "Amlodipine": [("amine", 8.6)], "Verapamil": [("amine", 8.9)], "Diltiazem": [("amine", 8.0)],
    "Donepezil": [("amine", 8.9)], "Rivastigmine": [("amine", 8.8)], "Fluoxetine": [("amine", 9.8)], "Paroxetine": [("amine", 9.9)],
    "Sertraline": [("amine", 9.2)], "Citalopram": [("amine", 9.8)], "Venlafaxine": [("amine", 9.4)], "Duloxetine": [("amine", 9.7)],
    "Amitriptyline": [("amine", 9.4)], "Bupropion": [("amine", 8.2)], "Methylphenidate": [("amine", 8.8)],
    "Diphenhydramine": [("amine", 9.0)], "Chlorpheniramine": [("amine", 9.1), ("pyridine", 4.0)],
    "Meperidine": [("amine", 8.6)], "Oxycodone": [("amine", 8.5)], "Tramadol": [("amine", 9.4)], "Loperamide": [("amine", 8.7)],
    "Haloperidol": [("amine", 8.7)], "Lidocaine": [("amine", 7.9)], "Cocaine": [("amine", 8.6)], "Procainamide": [("amine", 9.3)],
    "Metoclopramide": [("amine", 9.3)], "Sitagliptin": [("amine", 7.7)], "Oseltamivir": [("amine", 7.7)],
    "Metformin": [("biguanide", 12.4)], "Trimethoprim": [("diaminopyrimidine", 7.1)], "Cimetidine": [("imidazole", 6.8)],
    # weak bases: charged in the stomach, uncharged in blood
    "Loratadine": [("pyridine", 5.3)], "Clotrimazole": [("imidazole", 6.1)], "Diazepam": [("imine", 3.4)],
    "Midazolam": [("imidazole", 6.0)], "Metronidazole": [("imidazole", 2.6)],
    # an acid and a base in one drug
    "Gabapentin": [("carboxylic acid", 3.7), ("amine", 10.7)], "Tiagabine": [("carboxylic acid", 3.3), ("amine", 9.4)],
    "Ciprofloxacin": [("carboxylic acid", 6.1), ("amine", 8.7)], "Levofloxacin": [("carboxylic acid", 6.2), ("amine", 8.1)],
    "Albuterol": [("amine", 9.3), ("phenol", 10.3)], "Morphine": [("amine", 8.2), ("phenol", 9.9)],
}
# Not asked at this pH although the numbers allow it: {(drug, pH)}
NOT_AT_PH = {
    ("Midazolam", "2"),       # its ring opens in acid, so the drawing no longer fits
    ("Metformin", "2"),       # a second pKa of about 2.8, so much of it carries two + charges
    ("Procainamide", "2"),    # its aromatic amine also has a pKa of about 2.8
    ("Haloperidol", "7.4"),   # published pKa values run from about 8.0 to 8.7, too close to 7.4 for some of them
}
# Groups that look ionizable but are left out of PKA on purpose, because they
# stay uncharged at every pH the drug is asked about: {(drug, group)}
IGNORED_GROUPS = {
    ("Diclofenac", "Secondary amine"), ("Timolol", "Morpholine"), ("Timolol", "Tertiary amine"),        # attached to an aromatic ring
    ("Procainamide", "Primary amine"), ("Metoclopramide", "Primary amine"),
    ("Amlodipine", "Secondary amine"),      # the ring N-H, attached to two C=C
    ("Trimethoprim", "Primary amine"),      # the proton goes on the ring N instead
    ("Ciprofloxacin", "Tertiary amine"), ("Levofloxacin", "Tertiary amine"),
}

def ionization(name, mol, matched, atoms_of, points):
    """The charge state of a drug in PKA at each pH asked about, or None.
    `atoms_of` gives the atoms of each tagged group, to check that no ionizable group was forgotten."""
    if name not in PKA:
        return None
    groups, used = [], set()
    for group, pka in PKA[name]:
        kind, q = IONIZABLE[group]
        hits = sorted({m[0] for m in mol.GetSubstructMatches(q)})
        if len(hits) != 1:
            sys.exit(f"{name}: PKA in process.py lists one {group}, but the structure has {len(hits)}.")
        x, y = points[hits[0]]
        used.add(hits[0])
        groups.append({"name": group, "kind": kind, "pka": pka, "x": x, "y": y})
    for m in matched:
        if m["acidBase"] != 'neutral' and not used & atoms_of[m["label"]] and (name, m["label"]) not in IGNORED_GROUPS:
            sys.exit(f"{name}: its {m['label']} ({m['acidBase']}) has no pKa in PKA in process.py. Add one, or list it in IGNORED_GROUPS if it never ionizes at the pH values asked.")
    forms = {}
    for ph, value in PH_ASKED.items():
        if (name, ph) in NOT_AT_PH or any(round(abs(value - g["pka"]), 2) < MIN_PH_GAP for g in groups):
            continue
        plus = any(g["kind"] == "base" and value < g["pka"] for g in groups)
        minus = any(g["kind"] == "acid" and value > g["pka"] for g in groups)
        forms[ph] = "zwitterion" if plus and minus else "cation" if plus else "anion" if minus else "neutral"
    return {"groups": groups, "forms": forms} if forms else None

# ---------------------------------------------------------------------------
# "Which marked hydrogen is most acidic?" (acidic_proton)
#
# Only the hand-picked drugs in MOST_ACIDIC are asked about: the winner loses its H
# at a pKa of about 10.5 or below and beats every other marked H by about 3 pKa
# units. The drug is judged as drawn, before it gains or loses a proton. Only H on
# O, N or S is marked. The build stops if a listed drug breaks one of these rules.
#
# A pKa in water can't be measured for the very weak acids, so their numbers are
# textbook approximations.
# ---------------------------------------------------------------------------
MAX_ACID_PKA = 10.5
MIN_ACID_GAP = 3
_ACID_WEAK = "far too weak an acid to lose its H in water"
# kind: (rough pKa used for ranking, name, pKa students see, why). First matching pattern wins;
# its first atom carries the H.
ACID_SITES = [(kind, Chem.MolFromSmarts(smarts), rough, title, shown, why) for kind, smarts, rough, title, shown, why in (
    ("sulfonic", "[OX2H]S(=O)(=O)", 0, "Sulfonic acid O–H", "pKa usually below 2", "The charge left behind is shared by three oxygens."),
    ("carboxylic", "[OX2H][CX3]=O", 4, "Carboxylic acid O–H", "pKa usually 2–5", "The charge left behind is shared equally by two oxygens."),
    ("acylsulfonamide", "[NX3;H1](C(=O)[#6])S(=O)=O", 4.5, "N–H between a C=O and an SO₂", "pKa usually 4–5", "Both groups pull electrons away from the N and share the charge left behind."),
    ("sulfonylurea", "[NX3;H1](S(=O)=O)C(=O)[NX3]", 5.5, "Sulfonylurea N–H next to the SO₂", "pKa usually 5–6", "It sits between the SO₂ and the C=O, and both share the charge left behind."),
    ("ureaside", "[NX3;H1]C(=O)NS(=O)=O", 13, "Sulfonylurea N–H away from the SO₂", "a much weaker acid", "It is next to the C=O only, not the SO₂."),
    ("tetrazole", "[nH]1nnnc1", 4.7, "Tetrazole N–H", "pKa usually 4–6", "The charge left behind is spread around the ring, mostly over its nitrogens."),
    ("imide", "[$([NX3;H1](C=O)C=O),$([nH](c=O)c=O)]", 9, "N–H between two C=O groups", "pKa usually 8–10", "Both C=O groups share the charge left behind."),
    ("sulfonamideHet", "[NX3;H1](c[n,o,s])S(=O)=O", 6.5, "Sulfonamide N–H on a heteroaromatic ring", "pKa usually 5–8", "The SO₂ and the electron-poor ring both share the charge left behind."),
    ("sulfonamideAryl", "[NX3;H1](c)S(=O)=O", 8.5, "Sulfonamide N–H on a benzene ring", "pKa usually 8–10", "The SO₂ and the ring both share the charge left behind."),
    ("sulfonamideNH2", "[NX3;H2]S(=O)(=O)c", 10, "Sulfonamide N–H", "pKa usually about 10", "The SO₂ pulls electrons away from the N and helps it hold the charge left behind."),
    ("ringEnol", "[OX2H]c~c=O", 7, "O–H on a ring with C=O groups", "pKa usually 6–9", "It behaves like a phenol, but the C=O groups pull electrons away from the ring and make it more acidic than a plain phenol."),
    ("hydroxypyridine", "[OX2H]c1cnccc1", 8, "O–H on a pyridine ring", "pKa usually 5–9", "It behaves like a phenol: the charge left behind spreads into the aromatic ring."),
    ("phenol", "[OX2H]c1ccccc1", 10, "Phenol O–H", "pKa usually about 10", "The charge left behind spreads into the aromatic ring."),
    ("enol", "[OX2H][CX3]=[CX3][CX3]=O", 6, "Enol O–H", "pKa varies widely", "The charge left behind is shared, through the C=C, with the C=O."),
    ("thiol", "[SX2H][CX4]", 9.5, "Thiol S–H", "pKa usually 8–10.5", "Sulfur is bigger than oxygen, so it holds a charge better than an alcohol O does, but no other atom shares it."),
    ("lactam", "[nH]c=O", 10, "Ring N–H next to a C=O", "pKa usually 9–12", "The charge left behind spreads onto the C=O and into the ring."),
    ("azole", "[nH]", 15, "Ring N–H", "pKa about 14–17", "The charge could spread into the ring, but no C=O or SO₂ helps to hold it."),
    ("carbamate", "[NX3;H1]C(=O)[OX2]", 15, "Carbamate N–H", "pKa about 13–15", "Only one C=O shares the charge left behind, and there is no SO₂ beside this N to help."),
    ("amide", "[NX3;!H0]C=O", 15, "Amide N–H", "pKa about 15", "Only one C=O shares the charge left behind, and nitrogen holds a charge less well than oxygen."),
    ("alcohol", "[OX2H][CX4]", 16, "Alcohol O–H", "pKa usually 13–16", "The charge would stay on one oxygen, with nothing to share it."),
    ("phosphoramidate", "[NX3;!H0]P=O", 15, "N–H on phosphorus", _ACID_WEAK, "The P=O helps a little, but far less than two C=O groups do, and nitrogen holds a negative charge poorly."),
    ("aryl amine", "[NX3;!H0]c", 20, "Amine N–H on an aromatic ring", _ACID_WEAK, "Nitrogen holds a negative charge poorly, even with the ring's help."),
    ("amine", "[NX3;!H0]", 35, "Amine N–H", _ACID_WEAK + " (pKa about 35)", "Nitrogen holds a negative charge poorly, so an amine acts as a base instead."),
)]
# drug: (the winning kind, its pKa, True if the pKa is an estimate from similar compounds[, wording when one number won't do])
MOST_ACIDIC = {
    "Acoramidis": ("carboxylic", 4, True), "Amoxicillin": ("carboxylic", 2.6, False), "Ampicillin": ("carboxylic", 2.5, False),
    "Atorvastatin": ("carboxylic", 4.5, False), "Captopril": ("carboxylic", 3.7, False), "Cefazolin": ("carboxylic", 2.5, True),
    "Ceftiofur": ("carboxylic", 2.5, True), "Cephalexin": ("carboxylic", 2.5, False), "Ciprofloxacin": ("carboxylic", 6.1, False),
    "Delafloxacin": ("carboxylic", 5.5, True), "Diclofenac": ("carboxylic", 4.0, False), "Dicloxacillin": ("carboxylic", 2.8, False),
    "Enalapril": ("carboxylic", 3.0, False), "Etrasimod": ("carboxylic", 4.5, True), "Fluorodopa F 18": ("carboxylic", 2, True),
    "Fluvastatin": ("carboxylic", 4.3, False), "Furosemide": ("carboxylic", 3.6, False), "Gabapentin": ("carboxylic", 3.7, False),
    "Iptacopan": ("carboxylic", 4, True), "Levacetylleucine": ("carboxylic", 3.5, True), "Levodopa": ("carboxylic", 2.3, False),
    "Levothyroxine": ("carboxylic", 2.2, False), "Montelukast": ("carboxylic", 4.5, True), "Mupirocin": ("carboxylic", 5, True),
    "N-acetyl cysteine": ("carboxylic", 3.2, False), "Penicillin G": ("carboxylic", 2.7, False), "Pravastatin": ("carboxylic", 4.7, False),
    "Rosuvastatin": ("carboxylic", 4.6, False), "Sulfasalazine": ("carboxylic", 2.4, False), "Trifarotene": ("carboxylic", 5.7, False),
    "Aztreonam": ("sulfonic", -0.5, True, "pKa below 0"), "Taurocholic acid": ("sulfonic", 2, False, "pKa below 2"),
    "Acyclovir": ("lactam", 9.3, False), "Glimepiride": ("sulfonylurea", 5.3, False), "Glipizide": ("sulfonylurea", 5.9, False),
    "Glyburide": ("sulfonylurea", 5.3, False), "Losartan": ("tetrazole", 5.5, False, "pKa 5–6"), "Phenytoin": ("imide", 8.3, False),
    "Sofosbuvir": ("imide", 9.3, False), "Sotalol": ("sulfonamideAryl", 8.3, False), "Sulfadiazine": ("sulfonamideHet", 6.4, False),
    "Sulfamethoxazole": ("sulfonamideHet", 5.6, False), "Sulfathiazole": ("sulfonamideHet", 7.1, False),
    "Tamsulosin": ("sulfonamideNH2", 10.2, False), "Zafirlukast": ("acylsulfonamide", 4, True), "Zidovudine": ("imide", 9.7, True),
    "Acetaminophen": ("phenol", 9.5, False), "Albuterol": ("phenol", 10.3, False), "Cabotegravir": ("ringEnol", 7.7, False),
    "Elacestrant": ("phenol", 10, True), "Estradiol": ("phenol", 10.5, False), "Ezetimibe": ("phenol", 10, True),
    "Meloxicam": ("enol", 4.1, False), "Morphine": ("phenol", 9.9, False), "Naloxone": ("phenol", 9.4, False),
    "Paltusotine": ("phenol", 7, True), "Pyridoxine": ("hydroxypyridine", 7, True, "pKa somewhere from 5 to 9"), "Raltegravir": ("ringEnol", 6.7, False),
}
# What to say instead about an H in one drug (for the winner, the pKa comes from MOST_ACIDIC): {(drug, kind): (pKa for ranking, name, pKa students see, why)}; None keeps the usual text
ACID_SITE_NOTES = {
    ("Captopril", "thiol"): (9.8, None, "pKa 9.8", None),
    ("N-acetyl cysteine", "thiol"): (9.5, None, "pKa 9.5", None),
    ("Levothyroxine", "phenol"): (6.7, None, "pKa 6.7", "The two iodines beside it pull electrons away, so it is more acidic than a plain phenol, but still much weaker than the carboxylic acid."),
    ("Cabotegravir", "amide"): (11.1, None, "pKa about 11 (calculated)", None),
    ("Phenytoin", "amide"): (15, "N–H next to only one C=O", "a much weaker acid", "Only one C=O shares the charge left behind."),
    ("Glimepiride", "amide"): (13, "N–H next to only one C=O", "a much weaker acid", "Only one C=O shares the charge left behind, and there is no SO₂ beside it."),
    ("Meloxicam", "amide"): (12, None, "a much weaker acid", "The C=O and the thiazole ring both share the charge left behind, but nitrogen holds a charge less well than oxygen."),
    ("Sulfasalazine", "phenol"): (11.5, None, "pKa about 11–12", "The charge left behind spreads into the aromatic ring, but by then the carboxylic acid beside it has lost its own H, and that group holds on to this one."),
    ("Sulfasalazine", "sulfonamideHet"): (6.5, None, "a weaker acid than the carboxylic acid", None),
    ("Paltusotine", "phenol"): (7, None, None, "The charge left behind spreads into the aromatic ring, and the nitrile (C≡N) beside it pulls electrons away, so it is more acidic than a plain phenol."),   # the winner: only its reason changes
    ("Acoramidis", "azole"): (14, "Pyrazole N–H", "pKa about 14", None),
    ("Etrasimod", "azole"): (17, "Indole N–H", "pKa about 17", None), ("Iptacopan", "azole"): (17, "Indole N–H", "pKa about 17", None),
}

def _glyph_boxes(svg):
    """Where the letters of the drawing are (one box for each O, N, H...), so a mark never covers them."""
    boxes = []
    for path in re.findall(r"<path[^>]*class='atom-\d+'[^>]*/>", svg):
        nums = [float(n) for n in re.findall(r"-?\d+\.?\d*", re.search(r" d='([^']*)'", path).group(1))]
        boxes.append((min(nums[::2]), min(nums[1::2]), max(nums[::2]), max(nums[1::2])))
    return boxes

def _segment_distance(p, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    t = max(0, min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / ((dx * dx + dy * dy) or 1)))
    return math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy)

def letter_spots(mol, atoms, xy, svg):
    """For each marked atom, the clearest spot beside it for its letter (a circle of radius LETTER_R)."""
    glyphs, spots = _glyph_boxes(svg), []
    for i in atoms:
        best = None
        for dist in (18, 21, 24):
            for k in range(24):
                x, y = xy[i][0] + dist * math.cos(k * math.pi / 12), xy[i][1] + dist * math.sin(k * math.pi / 12)
                if not (LETTER_R + 1 <= x <= W - LETTER_R - 1 and LETTER_R + 1 <= y <= H - LETTER_R - 1):
                    continue
                room = min([math.hypot(max(x0 - x, 0, x - x1), max(y0 - y, 0, y - y1)) for x0, y0, x1, y1 in glyphs] +
                           [_segment_distance((x, y), xy[b.GetBeginAtomIdx()], xy[b.GetEndAtomIdx()]) for b in mol.GetBonds()] +
                           [math.hypot(x - s[0], y - s[1]) - LETTER_R for s in spots] +
                           # closer to its own atom than to any other marked one
                           [math.hypot(x - xy[j][0], y - xy[j][1]) - dist + LETTER_R for j in atoms if j != i]) - LETTER_R
                score = min(room, 3) - dist / 10
                if best is None or score > best[0]:
                    best = (score, x, y, room)
        spots.append(best[1:])
    return spots

def acidic_proton(name, mol, xy, svg):
    """The marked hydrogens for "Most Acidic Proton", or None. At most four: the winner and its strongest rivals."""
    if name not in MOST_ACIDIC:
        return None
    winner, pka, estimate, *wording = MOST_ACIDIC[name]
    sites = {}
    for kind, q, rough, title, shown, why in ACID_SITES:
        for m in mol.GetSubstructMatches(q):
            if m[0] not in sites:
                r2, t2, s2, w2 = ACID_SITE_NOTES.get((name, kind), (None,) * 4)
                sites[m[0]] = {"atom": m[0], "kind": kind, "pka": r2 or rough, "name": t2 or title, "shown": s2 or shown, "why": w2 or why}
    unknown = [a.GetIdx() for a in mol.GetAtoms() if a.GetSymbol() in "ONS" and a.GetTotalNumHs() and a.GetIdx() not in sites]
    top = [s for s in sites.values() if s["kind"] == winner]
    rivals = sorted((s for s in sites.values() if s["kind"] != winner), key=lambda s: (s["pka"], s["atom"]))
    if unknown or len(top) != 1 or not rivals:
        sys.exit(f"{name}: MOST_ACIDIC in process.py needs exactly one {winner} H and something to compare it with "
                 f"(found {len(top)} and {len(rivals)}; {len(unknown)} H not recognized by ACID_SITES).")
    if pka > MAX_ACID_PKA or rivals[0]["pka"] - pka < MIN_ACID_GAP:
        sys.exit(f"{name}: its {winner} H (pKa {pka}) is not a clear winner over its {rivals[0]['kind']} H (pKa about {rivals[0]['pka']}). Check MOST_ACIDIC in process.py.")
    listed = dict(PKA.get(name, []))
    same = {"carboxylic": "carboxylic acid", "imide": "hydantoin N–H", "sulfonamideAryl": "sulfonamide"}.get(winner, winner)
    if same in listed and listed[same] != pka:
        sys.exit(f"{name}: MOST_ACIDIC gives its {winner} pKa as {pka}, but PKA gives {listed[same]}. Students would see two different numbers.")
    top[0].update(pka=pka, shown=(wording[0] if wording else f"pKa {'about ' if estimate else ''}{pka}") + (" (estimated)" if estimate else ""))
    chosen = top + rivals[:3]
    spots = letter_spots(mol, [s["atom"] for s in chosen], xy, svg)
    return [{"x": round(xy[s["atom"]][0], 1), "y": round(xy[s["atom"]][1], 1), "lx": round(lx, 1), "ly": round(ly, 1), "room": round(room, 1),
             "kind": s["kind"], "pka": s["pka"], "name": s["name"], "shown": s["shown"], "why": s["why"], "correct": s is top[0]}
            for s, (lx, ly, room) in zip(chosen, spots)]

# Every icon must contain the group it stands for, by the same pattern used on the drugs.
icons = {}
for label, cat, q, _, _ in compiled:
    if label in PARENT_RINGS:
        if not Chem.MolFromSmiles(PARENT_RINGS[label]).HasSubstructMatch(q):
            sys.exit(f"The icon ring for {label!r} does not match that group's pattern. Check PARENT_RINGS.")
        icons[label] = ring_icon(PARENT_RINGS[label])
SKELETONS = {label: _skeleton(smiles) for label, smiles in PARENT_RINGS.items()}
for label, cat, _, _, _ in compiled:
    if cat == "Functional group" and label not in DEGREE_LABELS and label not in LOOKALIKES:
        sys.exit(f"{label!r} has no entry in LOOKALIKES in process.py. Without one, a drug that nearly has this group could be marked wrong.")
for table, listed in (("PKA", PKA), ("MOST_ACIDIC", MOST_ACIDIC)):
    for name in listed:
        if name not in {d[0] for d in DRUGS}:
            sys.exit(f"{table} in process.py lists {name!r}, which is not in drugs.csv.")

results = []
errors = []
svg_by_drug = {}

for name, brand, cls, smi in DRUGS:
    mol = Chem.MolFromSmiles(smi)
    if mol is None:
        errors.append((name, smi))
        continue
    fixed = {i: Point2D(x, y) for i, (x, y) in FIXED_LAYOUT.get(name, {}).items()}
    rdDepictor.Compute2DCoords(mol, coordMap=fixed)

    drawer = rdMolDraw2D.MolDraw2DSVG(W, H)
    opts = drawer.drawOptions()
    opts.clearBackground = True
    opts.padding = 0.1
    rdMolDraw2D.PrepareAndDrawMolecule(drawer, mol)
    drawer.FinishDrawing()
    svg = drawer.GetDrawingText()
    slug = slugify(RENAMED.get(name, name))
    svg_by_drug[slug] = svg

    matched, maybe, atoms_of = [], [], {}
    for label, cat, q, acid_base, pka in compiled:
        matches = mol.GetSubstructMatches(q)
        contains = None if label in DEGREE_LABELS else contains_check(mol, label, cat, matches)
        if contains == 'maybe' or (name, label) in ALSO_MAYBE:
            maybe.append(label)
        if not matches or (name, label) in NOT_THIS_GROUP:
            continue
        if label in SATURATED_N_RINGS:
            acid_base, pka = ring_acid_base(mol, matches, pka)
            if (name, label) in UNCLEAR_RINGS:
                acid_base, pka = 'unclear', UNCLEAR_RINGS[name, label]
            if name in WEAKER_BASIC_CENTER:
                pka = pka.replace("one ring N is a simple amine, which is basic", "one ring N is the drug's basic center, though it is less basic than a simple amine")
        elif label in AMINE_LABELS:
            acid_base, pka = AMINE_EXCEPTIONS.get((name, label)) or amine_acid_base(mol, matches, pka, label)
            if (name, label) in RING_N_IS_THE_BASE:
                pka += ". When this part of the drug picks up a proton, it goes on a nitrogen in the ring"
        else:
            acid_base, pka = GROUP_EXCEPTIONS.get((name, label)) or other_acid_base(name, mol, matches, label, acid_base, pka)
        boxes = []
        xy = {i: (drawer.GetDrawCoords(i).x, drawer.GetDrawCoords(i).y) for i in range(mol.GetNumAtoms())}
        for m in matches:
            xs, ys = [], []
            for idx in m:
                pt = drawer.GetDrawCoords(idx)
                xs.append(pt.x); ys.append(pt.y)
            pad = 10
            x0, x1 = max(0, min(xs) - pad), min(W, max(xs) + pad)
            y0, y1 = max(0, min(ys) - pad), min(H, max(ys) + pad)
            boxes.append([round(x0, 1), round(y0, 1), round(x1, 1), round(y1, 1)])
        matched.append({
            "label": label, "category": cat,
            "acidBase": acid_base, "pka": pka,
            "boxes": boxes,
            "hl": "".join(highlight_path(mol, m, xy) for m in matches),
        })
        atoms_of[label] = {i for m in matches for i in m}
        if contains == 'clear' and (name, label) not in NOT_CLEAR:
            matched[-1]["clear"] = True   # can be the right answer to "Which drug contains...?"

    stereo_centers, cage_bridgeheads, same_groups, amine_n, adamantane = find_stereocenters(mol)
    stereo_points = []
    for atom_idx, chirality in stereo_centers:
        pt = drawer.GetDrawCoords(atom_idx)
        stereo_points.append({"x": round(pt.x, 1), "y": round(pt.y, 1), "chirality": chirality, "atom": atom_idx})

    # Drawing position of every atom, so "Tap the stereocenters" can snap a tap
    # to the nearest atom, and how close a tap must be (60% of a typical bond).
    # A lone ion (Br-, Cl-, Na+...) is null: it can't be a stereocenter, and it
    # is often drawn right next to one (ipratropium's Br- beside its N+).
    atom_points = []
    for atom in mol.GetAtoms():
        pt = drawer.GetDrawCoords(atom.GetIdx())
        atom_points.append(None if atom.GetDegree() == 0 else [round(pt.x), round(pt.y)])  # whole units are precise enough for a tap
    bond_lengths = [((atom_points[b.GetBeginAtomIdx()][0] - atom_points[b.GetEndAtomIdx()][0]) ** 2 +
                     (atom_points[b.GetBeginAtomIdx()][1] - atom_points[b.GetEndAtomIdx()][1]) ** 2) ** 0.5
                    for b in mol.GetBonds()]
    tap_radius = round(0.6 * statistics.median(bond_lengths), 1) if bond_lengths else 10.0

    isomers = None if name in NO_ISOMER_COUNT else stereoisomer_count(mol, [i for i, _ in stereo_centers])
    if isomers:
        # where to mark each E/Z double bond: the middle of the bond
        isomers["bonds"] = [{"x": round((atom_points[b.GetBeginAtomIdx()][0] + atom_points[b.GetEndAtomIdx()][0]) / 2, 1),
                             "y": round((atom_points[b.GetBeginAtomIdx()][1] + atom_points[b.GetEndAtomIdx()][1]) / 2, 1)}
                            for b in (mol.GetBondWithIdx(i) for i in isomers["bonds"])]

    basic_n_options = None
    all_n_candidates = basic_n_candidates(mol)
    eligible, top_candidate = basic_n_eligible(all_n_candidates)
    # Not asked when the winner is weakened by something its score doesn't see: a
    # drug listed in UNCLEAR_RINGS, or a quaternary N in the same ring (maralixibat).
    if eligible and (name in WEAKENED_WINNER or any(drug == name for drug, _ in UNCLEAR_RINGS) or
                     any(top_candidate['idx'] in ring and
                         any(mol.GetAtomWithIdx(i).GetFormalCharge() > 0 and mol.GetAtomWithIdx(i).GetSymbol() == 'N' for i in ring)
                         for ring in mol.GetRingInfo().AtomRings())):
        eligible = False
    if eligible:
        chosen = pick_diverse_candidates(all_n_candidates, top_candidate)
        basic_n_options = []
        for c in chosen:
            pt = drawer.GetDrawCoords(c['idx'])
            basic_n_options.append({
                "x": round(pt.x, 1), "y": round(pt.y, 1),
                "label": WEAKER_CENTER_LABEL if name in WEAKER_BASIC_CENTER and c is top_candidate else c['label'], "correct": c is top_candidate,
            })

    # HBD/HBA counts are defined here as direct atom-substructure matches (rather than
    # RDKit's more elaborate CalcNumHBD/CalcNumHBA) so the displayed count and the
    # revealed atom positions are *always* identical by construction — this is closer
    # to the original textbook Lipinski Rule-of-Five definition anyway. Note this means
    # HBA numbers here can run 1-2 higher (occasionally more) than RDKit's default
    # Lipinski.NumHAcceptors() for some molecules.
    hbd_matches = mol.GetSubstructMatches(Lipinski.HDonorSmarts)
    hbd_points = []
    for m in hbd_matches:
        pt = drawer.GetDrawCoords(m[0])
        hbd_points.append({"x": round(pt.x, 1), "y": round(pt.y, 1)})

    hba_matches = mol.GetSubstructMatches(Lipinski.HAcceptorSmarts)
    hba_points = []
    for m in hba_matches:
        pt = drawer.GetDrawCoords(m[0])
        hba_points.append({"x": round(pt.x, 1), "y": round(pt.y, 1)})

    results.append({
        "name": name,
        "brand": brand,
        "class": cls,
        "smiles": smi,
        "mw": round(Descriptors.MolWt(mol), 1),
        "logp": round(Crippen.MolLogP(mol), 2),
        "formula": rdMolDescriptors.CalcMolFormula(mol),
        "hbd": len(hbd_points),
        "hba": len(hba_points),
        "hbdAtoms": hbd_points,
        "hbaAtoms": hba_points,
        "stereocenters": stereo_points,
        "atoms": atom_points,
        "tapRadius": tap_radius,
        "tapSafe": tap_safe(mol, [i for i, _ in stereo_centers], cage_bridgeheads + same_groups + amine_n + adamantane),
        "stereoisomers": isomers,
        "basicNOptions": basic_n_options,
        "slug": slug,
        "matches": matched,
        "maybe": maybe,
        "hbRoles": hbond_roles(name, mol, atom_points, tap_radius),
    })
    ion = ionization(name, mol, matched, atoms_of, atom_points)
    if ion:
        results[-1]["ionization"] = ion
    acidic = acidic_proton(name, mol, [(drawer.GetDrawCoords(i).x, drawer.GetDrawCoords(i).y) for i in range(mol.GetNumAtoms())], svg)
    if acidic:
        results[-1]["acidicHOptions"] = acidic
    if cage_bridgeheads:
        # how many cage bridgeheads RDKit marked that are not counted, so the
        # explanation can say why (find_stereocenters)
        results[-1]["cageBridgeheads"] = len(cage_bridgeheads)
    if same_groups:
        # cis/trans-type atoms not counted (four-different-groups test), so the
        # explanation can say why
        results[-1]["sameGroups"] = len(same_groups)
    if amine_n:
        results[-1]["amineN"] = len(amine_n)  # explanation says why it isn't counted
    if adamantane:
        results[-1]["adamantane"] = len(adamantane)  # explanation says why they aren't counted

print(f"Processed {len(results)} drugs OK, {len(errors)} failed to parse.", file=sys.stderr)
for n, s in errors:
    print(f"  FAILED: {n} -> {s}", file=sys.stderr)

# What the group list and flashcards say about a group in general; each drug's
# own label is in its "matches".
groups = {label: {"acidBase": acid_base, "pka": pka + (RING_GROUP_NOTE if label in SATURATED_N_RINGS else
                                                              AMINE_GROUP_NOTE if label in AMINE_LABELS else
                                                              OTHER_GROUP_NOTES.get(label, ""))}
          for label, _, _, acid_base, pka in compiled}

with open("data.json", "w") as f:
    json.dump({"drugs": results, "canvas": [W, H], "letterR": LETTER_R, "icons": icons, "groups": groups,
               "renamed": {old: new for new, old in RENAMED.items()}}, f)

with open("svgs.json", "w") as f:
    json.dump(svg_by_drug, f)

from collections import Counter
c = Counter()
for d in results:
    for m in d["matches"]:
        c[m["label"]] += 1
print("\n--- Tag coverage ---", file=sys.stderr)
for label, cat, _, acid_base, pka in compiled:
    print(f"{label:35s} {c.get(label,0):4d}   {acid_base}", file=sys.stderr)
