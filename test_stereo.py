"""Chemistry checks for curated exercises (requires RDKit)."""
import json
import unittest
from rdkit import Chem
from rdkit.Chem import rdCIPLabeler
from stereo import generate

class StereoBankTests(unittest.TestCase):
    def test_checked_in_bank_matches_generator(self):
        with open('stereo.json') as f:
            self.assertEqual(json.load(f), generate())

    def test_relations_survive_smiles_round_trip(self):
        with open('stereo.json') as f:
            pairs = json.load(f)
        self.assertEqual(len(pairs), 46)
        for p in pairs:
            with self.subTest(pair=p['id']):
                a, b = [Chem.MolFromSmiles(p['smiles'+side]) for side in ['A','B']]
                # Verify graph identity without relying on drawing position or atom order.
                plain = []
                for m in [a,b]:
                    copy = Chem.Mol(m)
                    Chem.RemoveStereochemistry(copy)
                    plain.append(Chem.MolToSmiles(copy))
                self.assertEqual(*plain)
                self.assertEqual(Chem.MolToSmiles(a)==Chem.MolToSmiles(b),p['relation']=='Identical')
                mirror = Chem.Mol(a)
                for atom in mirror.GetAtoms():
                    if atom.GetChiralTag()!=Chem.ChiralType.CHI_UNSPECIFIED:
                        atom.InvertChirality()
                # Enantiomers: B is A's mirror image. Diastereomers: it is not.
                # (For Identical pairs it depends on whether A is achiral, e.g. meso.)
                if p['relation']!='Identical':
                    self.assertEqual(Chem.MolToSmiles(mirror)==Chem.MolToSmiles(b), p['relation']=='Enantiomers')
                for side, m in [('A',a),('B',b)]:
                    rdCIPLabeler.AssignCIPLabels(m)
                    codes = sorted([atom.GetProp('_CIPCode') for atom in m.GetAtoms() if atom.HasProp('_CIPCode')] +
                                   [bond.GetProp('_CIPCode') for bond in m.GetBonds() if bond.HasProp('_CIPCode')])
                    self.assertEqual(codes, sorted(p['labels'+side]))
                    # meso: stereocenters present, yet identical to its own mirror image
                    mirror_side = Chem.Mol(m)
                    for atom in mirror_side.GetAtoms():
                        if atom.GetChiralTag()!=Chem.ChiralType.CHI_UNSPECIFIED:
                            atom.InvertChirality()
                    has_centers = any(atom.GetChiralTag()!=Chem.ChiralType.CHI_UNSPECIFIED for atom in m.GetAtoms())
                    self.assertEqual(has_centers and Chem.MolToSmiles(mirror_side)==Chem.MolToSmiles(m), p.get('meso'+side, False))
                if p['elements']:
                    differ = [n+1 for n,(x,y) in enumerate(zip(p['labelsA'],p['labelsB'])) if x!=y]
                    self.assertEqual(p['changed'], differ)
                    if p['relation']=='Identical':
                        self.assertEqual(p['changed'], [])
                    if p['relation']=='Enantiomers':
                        # a mirror image inverts every center and never changes E/Z
                        self.assertEqual(p['changed'], [n+1 for n,e in enumerate(p['elements']) if e.startswith('Center')])
                else:
                    self.assertEqual(p['set'], 'meso')
                    self.assertEqual(p['changed'], [])
                    self.assertEqual(p['isomers'], 3)
                self.assertTrue(all(p[k].count('<svg')==1 for k in ['a','b','revealA','revealB']))

class StereoisomerCountTests(unittest.TestCase):
    """The "How many stereoisomers?" quiz answers in data.json (made by process.py)."""
    def test_counts_survive_3d_check(self):
        # process.py skips ring systems where strain could rule out some
        # combinations; as a second check, build a 3D model of every isomer
        # and make sure each one really can exist.
        from rdkit.Chem.EnumerateStereoisomers import EnumerateStereoisomers, StereoEnumerationOptions
        with open('data.json') as f:
            drugs = json.load(f)['drugs']
        counted = [d for d in drugs if d['stereoisomers']]
        self.assertGreater(len(counted), 100)
        for d in counted:
            with self.subTest(drug=d['name']):
                s = d['stereoisomers']
                n = s['centers'] + s['doubleBonds']
                self.assertEqual(s['centers'], len(d['stereocenters']))
                self.assertEqual(len(s['bonds']), s['doubleBonds'])
                self.assertEqual(s['count'], 2**n if s['kind']=='rule' else 3)
                flat = Chem.MolFromSmiles(d['smiles'])
                Chem.RemoveStereochemistry(flat)
                opts = StereoEnumerationOptions(unique=True, tryEmbedding=True, rand=0xf00d)
                self.assertEqual(len({Chem.MolToSmiles(m) for m in EnumerateStereoisomers(flat, options=opts)}), s['count'])

if __name__ == '__main__':
    unittest.main()
