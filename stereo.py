"""Generate the curated stereochemistry bank ("Same or different?") with RDKit.
Levels 1-3 use simple acyclic molecules with distinct ends; levels 4-6 add
rings (cis/trans), double bonds (E/Z) and meso compounds.
Run only when changing exercises; build.py embeds the checked-in stereo.json.
"""
import json
from rdkit import Chem
from rdkit.Chem import rdCIPLabeler, rdDepictor
from rdkit.Chem.Draw import rdMolDraw2D
from rdkit.Geometry import Point3D
from rdkit.Chem.EnumerateStereoisomers import EnumerateStereoisomers, StereoEnumerationOptions
import math

# Simple acyclic molecules with distinct ends: no meso or equivalent-center cases.
MOLECULES = [
    ('2-butanol', 'C[C@H](O)CC'),
    ('Lactic acid', 'C[C@H](O)C(=O)O'),
    ('Alanine', 'C[C@H](N)C(=O)O'),
    ('3-bromobutan-2-ol', 'C[C@H](O)[C@H](Br)C'),
    ('2,3-dihydroxybutanoic acid', 'C[C@H](O)[C@H](O)C(=O)O'),
    ('2-amino-3-hydroxybutanoic acid', 'C[C@H](O)[C@H](N)C(=O)O'),
]

def labels(m):
    rdCIPLabeler.AssignCIPLabels(m)
    return [a.GetProp('_CIPCode') for a in m.GetAtoms() if a.HasProp('_CIPCode')]

def draw(m, centers, angle, reveal=False):
    m = Chem.Mol(m)
    # Rotate coordinates, never reflect: reflection would change stereochemistry.
    conf = m.GetConformer()
    for i in range(m.GetNumAtoms()):
        p = conf.GetAtomPosition(i)
        conf.SetAtomPosition(i, Point3D(p.x*math.cos(angle)-p.y*math.sin(angle),
                                      p.x*math.sin(angle)+p.y*math.cos(angle), 0))
    for n, idx in enumerate(centers, 1):
        m.GetAtomWithIdx(idx).SetProp('atomNote', f'{n}: {m.GetAtomWithIdx(idx).GetProp("_CIPCode")}' if reveal else str(n))
    d = rdMolDraw2D.MolDraw2DSVG(440, 300)
    d.drawOptions().annotationFontScale = 0.85
    rdMolDraw2D.PrepareAndDrawMolecule(d, m)
    d.FinishDrawing()
    return d.GetDrawingText().split('</svg>')[0] + '</svg>'

def generate():
    bank = []
    for mi, (name, smiles) in enumerate(MOLECULES):
        a = Chem.MolFromSmiles(smiles)
        rdDepictor.Compute2DCoords(a)
        centers = [i for i, _ in Chem.FindMolChiralCenters(a)]
        for relation in ['Identical', 'Enantiomers'] + (['Diastereomers'] if len(centers)==2 else []):
            b = Chem.Mol(a)
            changed = [] if relation=='Identical' else list(range(len(centers))) if relation=='Enantiomers' else [mi % 2]
            for n in changed:
                b.GetAtomWithIdx(centers[n]).InvertChirality()
            la, lb = labels(a), labels(b)
            assert [n for n,(x,y) in enumerate(zip(la,lb)) if x!=y] == changed
            same = Chem.MolToSmiles(a) == Chem.MolToSmiles(b)
            assert same == (relation=='Identical')
            bank.append(dict(id=f'pair-{mi}-{relation.lower()}', set='one' if len(centers)==1 else 'two',
                name=name, centers=len(centers), elements=[f'Center {n+1}' for n in range(len(centers))],
                smilesA=Chem.MolToSmiles(a), smilesB=Chem.MolToSmiles(b), relation=relation,
                changed=[n+1 for n in changed], labelsA=la, labelsB=lb,
                a=draw(a,centers,0), b=draw(b,centers,math.pi*2/3),
                revealA=draw(a,centers,0,True), revealB=draw(b,centers,math.pi*2/3,True)))
    return bank + generate_more()

# ---------------------------------------------------------------------------
# Levels 4-6: rings (cis/trans), double bonds (E/Z) and meso compounds.
#
# Each exercise names a starting structure and, for structures A and B, which
# stereo elements to flip (invert a center, or switch a double bond E <-> Z).
# Elements are numbered stereocenters first (in atom order), then double bonds.
# RDKit then decides the relationship by comparing canonical SMILES, so no
# answer is typed in by hand; EXPECTED below is only a second check.
# ---------------------------------------------------------------------------
MORE = [
    # set, key, name, starting SMILES, [(flips for A, flips for B), ...]
    # In the 'meso' set the starting SMILES is the meso form (checked below).
    ('ring', 'mecyhex', '2-methylcyclohexan-1-ol', 'C[C@@H]1CCCC[C@H]1O', [((), ()), ((), (0, 1)), ((), (0,))]),
    ('ring', 'mecypent', '3-methylcyclopentan-1-ol', 'C[C@@H]1CC[C@H](O)C1', [((), ()), ((), (0, 1)), ((), (1,))]),
    ('ring', 'aminocyhex', '2-aminocyclohexan-1-ol', 'N[C@@H]1CCCC[C@H]1O', [((), ()), ((), (0, 1)), ((), (1,))]),
    ('alkene', 'pentene', 'Pent-2-ene', 'C/C=C/CC', [((), ()), ((), (0,))]),
    ('alkene', 'chlorobutene', '2-chlorobut-2-ene', 'C/C=C(/C)Cl', [((), ()), ((), (0,))]),
    ('alkene', 'cinnamic', 'Cinnamic acid', 'OC(=O)/C=C/c1ccccc1', [((), ()), ((), (0,))]),
    ('alkene', 'pentenol', 'Pent-3-en-2-ol', 'C/C=C/[C@@H](C)O', [((), ()), ((), (0,)), ((), (1,)), ((), (0, 1))]),
    ('meso', 'tartaric', 'Tartaric acid', 'OC(=O)[C@@H](O)[C@@H](O)C(=O)O', [((), (0, 1)), ((), (0,)), ((0,), (1,)), ((0,), (0,))]),
    ('meso', 'butanediol', 'Butane-2,3-diol', 'C[C@@H](O)[C@H](C)O', [((), (0, 1)), ((0,), (1,)), ((), (1,))]),
    ('meso', 'dibromobutane', '2,3-dibromobutane', 'C[C@@H](Br)[C@H](C)Br', [((), (0, 1)), ((0,), ())]),
    ('meso', 'cyhexdiol', 'Cyclohexane-1,2-diol', 'O[C@@H]1CCCC[C@@H]1O', [((), (0, 1)), ((0,), (1,)), ((), (0,))]),
]
EXPECTED = {
    'ring': ['Identical', 'Enantiomers', 'Diastereomers'] * 3,
    'alkene': ['Identical', 'Diastereomers'] * 3 + ['Identical', 'Enantiomers', 'Diastereomers', 'Diastereomers'],
    'meso': ['Identical', 'Diastereomers', 'Enantiomers', 'Identical',
             'Identical', 'Enantiomers', 'Diastereomers',
             'Identical', 'Diastereomers',
             'Identical', 'Enantiomers', 'Diastereomers'],
}
ANGLES = [math.pi*2/3, math.pi, math.pi*4/3]

def mirror(m):
    m = Chem.Mol(m)
    for atom in m.GetAtoms():
        if atom.GetChiralTag() != Chem.ChiralType.CHI_UNSPECIFIED:
            atom.InvertChirality()
    return m

def stereo_elements(m):
    """Stereocenters (atom indexes) and stereo double bonds (bond indexes)."""
    centers = [i for i, _ in Chem.FindMolChiralCenters(m, includeUnassigned=True, useLegacyImplementation=False)]
    bonds = [b.GetIdx() for b in m.GetBonds() if b.GetStereo() != Chem.BondStereo.STEREONONE]
    return centers, bonds

def flip(m, flips, centers, bonds):
    m = Chem.Mol(m)
    for n in flips:
        if n < len(centers):
            m.GetAtomWithIdx(centers[n]).InvertChirality()
        else:
            b = m.GetBondWithIdx(bonds[n - len(centers)])
            # stereo_elements() leaves each double bond stored as cis or trans
            # (relative to two chosen neighbor atoms); switch it. The E/Z
            # labels are checked afterwards, in generate_more().
            switch = {Chem.BondStereo.STEREOTRANS: Chem.BondStereo.STEREOCIS,
                      Chem.BondStereo.STEREOCIS: Chem.BondStereo.STEREOTRANS}
            b.SetStereo(switch[b.GetStereo()])
            # bond-direction marks left over from the SMILES would undo the switch
            for x in m.GetBonds():
                x.SetBondDir(Chem.BondDir.NONE)
    return m

def element_labels(m, centers, bonds):
    m = Chem.Mol(m)
    rdCIPLabeler.AssignCIPLabels(m)
    return ([m.GetAtomWithIdx(i).GetProp('_CIPCode') for i in centers] +
            [m.GetBondWithIdx(i).GetProp('_CIPCode') for i in bonds])

def is_meso(m):
    return Chem.MolToSmiles(mirror(m)) == Chem.MolToSmiles(m) and any(
        a.GetChiralTag() != Chem.ChiralType.CHI_UNSPECIFIED for a in m.GetAtoms())

def rotate(m, angle):
    m = Chem.Mol(m)
    conf = m.GetConformer()
    for i in range(m.GetNumAtoms()):
        p = conf.GetAtomPosition(i)
        conf.SetAtomPosition(i, Point3D(p.x*math.cos(angle)-p.y*math.sin(angle),
                                        p.x*math.sin(angle)+p.y*math.cos(angle), 0))
    return m

def drawing_matches(m):
    """Read the structure back from its drawing coordinates and wedges: it must
    be the same stereoisomer, so a drawing can never show the wrong one."""
    back = Chem.MolFromMolBlock(Chem.MolToMolBlock(m))
    return Chem.MolToSmiles(back) == Chem.MolToSmiles(m)

def draw_numbered(m, centers, bonds, numbered, reveal):
    m = Chem.Mol(m)
    labels = element_labels(m, centers, bonds)
    for n, idx in enumerate(centers):
        note = (f'{n+1}: {labels[n]}' if numbered else labels[n]) if reveal else (str(n+1) if numbered else '')
        if note:
            m.GetAtomWithIdx(idx).SetProp('atomNote', note)
    for k, idx in enumerate(bonds):
        n = len(centers) + k
        note = (f'{n+1}: {labels[n]}' if numbered else labels[n]) if reveal else (str(n+1) if numbered else '')
        if note:
            m.GetBondWithIdx(idx).SetProp('bondNote', note)
    d = rdMolDraw2D.MolDraw2DSVG(440, 300)
    d.drawOptions().annotationFontScale = 0.85
    rdMolDraw2D.PrepareAndDrawMolecule(d, m)
    d.FinishDrawing()
    return d.GetDrawingText().split('</svg>')[0] + '</svg>'

def relation_of(a, b):
    if Chem.MolToSmiles(a) == Chem.MolToSmiles(b):
        return 'Identical'
    if Chem.MolToSmiles(mirror(a)) == Chem.MolToSmiles(b):
        return 'Enantiomers'
    return 'Diastereomers'

def generate_more():
    bank = []
    relations = {k: [] for k in EXPECTED}
    for set_name, key, name, smiles, pairs in MORE:
        base = Chem.MolFromSmiles(smiles)
        centers, bonds = stereo_elements(base)
        names = [f'Center {n+1}' for n in range(len(centers))] + [f'Double bond {len(centers)+k+1}' for k in range(len(bonds))]
        flat = Chem.Mol(base)
        Chem.RemoveStereochemistry(flat)
        count = len({Chem.MolToSmiles(x) for x in EnumerateStereoisomers(flat, options=StereoEnumerationOptions(unique=True))})
        assert set_name != 'meso' or is_meso(base), key
        for k, (flips_a, flips_b) in enumerate(pairs):
            a = flip(base, flips_a, centers, bonds)
            b = flip(base, flips_b, centers, bonds)
            # the two structures must have the same atoms joined the same way
            plain = [Chem.Mol(x) for x in (a, b)]
            for x in plain:
                Chem.RemoveStereochemistry(x)
            assert Chem.MolToSmiles(plain[0]) == Chem.MolToSmiles(plain[1])
            relation = relation_of(a, b)
            relations[set_name].append(relation)
            la, lb = element_labels(a, centers, bonds), element_labels(b, centers, bonds)
            changed = [n+1 for n, (x, y) in enumerate(zip(la, lb)) if x != y]
            ask = set_name != 'meso'
            if ask:
                # every flipped element, and only those, must change its label
                assert changed == sorted(n+1 for n in set(flips_a) ^ set(flips_b)), (key, k)
            angle = ANGLES[k % 3]
            rdDepictor.Compute2DCoords(a)
            if any(n >= len(centers) for n in set(flips_a) ^ set(flips_b)):
                # a switched double bond changes the shape, so B gets its own layout
                rdDepictor.Compute2DCoords(b)
            else:
                b = Chem.Mol(b)
                b.RemoveAllConformers()
                b.AddConformer(Chem.Conformer(a.GetConformer()), assignId=True)
            b = rotate(b, angle)
            assert drawing_matches(a) and drawing_matches(b), (key, k)
            bank.append(dict(id=f'{set_name}-{key}-{k}', set=set_name, name=name, centers=len(centers),
                elements=names if ask else [], smilesA=Chem.MolToSmiles(a), smilesB=Chem.MolToSmiles(b),
                relation=relation, changed=changed if ask else [], labelsA=la, labelsB=lb,
                mesoA=is_meso(a), mesoB=is_meso(b), isomers=count,
                a=draw_numbered(a, centers, bonds, ask, False), b=draw_numbered(b, centers, bonds, ask, False),
                revealA=draw_numbered(a, centers, bonds, ask, True), revealB=draw_numbered(b, centers, bonds, ask, True)))
    assert relations == EXPECTED, relations
    return bank

if __name__ == '__main__':
    bank = generate()
    with open('stereo.json','w') as f:
        json.dump(bank,f,separators=(',', ':'))
    print(f'Generated {len(bank)} checked stereochemistry pairs.')
