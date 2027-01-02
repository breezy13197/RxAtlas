# Rx Substructure Atlas

A free practice website for core medicinal chemistry skills. Students look at the structures of about 400 real drugs and practice:

- naming heterocycles and functional groups
- deciding whether a group is acidic, basic, or neutral
- counting hydrogen-bond donors/acceptors and stereocenters
- finding each stereocenter by tapping it, and counting possible stereoisomers
- applying Lipinski's Rule of Five
- primary / secondary / tertiary amines and alcohols
- picking the most basic nitrogen
- picking the most acidic hydrogen (proton)
- finding a group by clicking on it
- picking which of four drugs contains a group (one answer, or select all that apply)
- deciding whether one marked atom is a hydrogen-bond donor, an acceptor, both, or neither
- working out a drug's charge in blood (pH 7.4) or an empty stomach (pH 2) from its pKa

The whole site is a single file, `index.html`. It needs no server, no logins, and no internet connection once it has loaded.

---

## What students get

| Tab | What it does |
|---|---|
| **Browse** | Every drug in the set. Pick a group to see every drug that contains it, highlighted. On a laptop, the chosen drug's large structure stays in view beside the list; on a phone it opens in a window. |
| **Learn** | Flashcards: name the highlighted group, flip, and rate yourself. Cards you're still learning come back more often. |
| **Quiz me** | Students pick a topic (heterocycles, functional groups, acids & bases, stereochemistry, H-bonds & Rule of 5, or a mix of everything) and get different kinds of questions about it, with an explanation after every answer. They can also choose exact question types, mark an answer as a guess, review questions they missed, or build a 5–25 question quiz set. |
| **Same or different?** (on a phone, inside **Quiz**) | Guided stereochemistry practice in six levels: compare rotated structures, identify enantiomers or diastereomers, and select which numbered centers (or double bonds) have opposite configurations. Later levels cover cis/trans rings, E/Z double bonds and meso compounds. |
| **My progress** | A dashboard showing mastery by question type, the groups they struggle with (with a one-click "Practice these" button), a 14-day activity chart, and a list of questions to review. |
| **Question Bank** | Students save questions here and download them as a Word document. Instructors can present them in class (see below). |

### Using it in class with live polling

**Class mode** shows questions one at a time on your projector, with the answer hidden until you reveal it. Students vote in a separate polling tool, such as Poll Everywhere, because this site has no way to collect votes.

**Before class**

1. **Save the questions you want.** In **Quiz me**, press **Add to bank** on each question you like. *Why:* the question bank is remembered by your browser, so your questions will still be there on the day. (Save them on the same computer and browser you will teach from.)
2. **Make one reusable poll** in your polling tool: multiple choice, with the choices A, B, C and D and no question text. Set responses to anonymous if you only want class totals. *Why:* the site shows the question and structure, so the poll only needs to collect letters.

**In class**

1. Open **Question bank** and press **Present in class**, then **Full screen**.
2. Let students vote. Switch to your polling tool to show the results, then come back.
3. Press **Reveal answer** (or the **R** key) to show the answer and explanation.
4. Clear the poll's responses, then move on with **Next** or the right arrow key. **Back** or the left arrow key returns to earlier questions. Many slide clickers work too, but try yours first.

Good to know:

- For a quick set of random questions, open **Quiz me**, pick a topic, then press **Quiz set → Generate set → Present in class**. The questions come from the topic you picked. That set is **not** remembered if you close or refresh the page.
- "Click the Group" and "Tap the Stereocenters" questions are skipped, because they have no A–D choices. "Select all that apply" questions are skipped too, because the reusable poll above takes one letter per student. They still appear in the Word file.
- Some questions have only two or three choices, so nobody should vote for the unused letters.
- You can press **Download .docx** in the question bank for a printed answer key. The letters match what Class mode shows. If a question was skipped, Class mode also shows its number in the Word file.
- Nothing you do in Class mode is saved to **My progress**.

### Where student progress is saved (and why it matters)

Progress is saved **only in the student's own web browser** (a browser feature called "local storage"). Nothing is sent to you or anyone else, so there are no accounts or student-privacy concerns. The trade-offs:

- Progress is tied to **one browser on one device**. A student who switches from a laptop to a phone starts fresh on the phone.
- **Clearing browser history** or using a **private/incognito window** erases it.
- Students can protect themselves with **My progress → Download backup**, and load it on any device with **Restore from backup**.
- If you want proof of practice, students can use **My progress → Print / save as PDF** and upload the PDF to a Brightspace assignment.

---

## Putting it online with GitHub Pages (one-time setup)

GitHub Pages hosts the site for free. Every time you update the files on GitHub, students automatically see the new version the next time they open or refresh the page.

1. **Make the repository public.** On GitHub, open the repository → **Settings** → scroll to the bottom (**Danger Zone**) → **Change visibility** → **Make public**. *Why:* free GitHub accounts can only use Pages for public repositories.
2. **Turn on Pages.** **Settings** → **Pages** (left sidebar). Under **Build and deployment**, set **Source** to *Deploy from a branch*, choose the **main** branch and the **/ (root)** folder, then click **Save**.
3. **Wait a minute or two**, then refresh that page. GitHub shows your site's address, which will be:

   **https://breezy13197.github.io/RxAtlas/**

That's it. The small empty file `.nojekyll` in this repository tells GitHub to publish the files exactly as they are, without running them through its blog-building tool. That makes publishing faster and avoids surprises.

### Sharing it in Brightspace

Add the address above as a **link** (in Content: *Upload/Create → Create a Link*), and tick **Open as External Resource** so it opens in its own tab.

Please **don't** upload the `index.html` file itself or embed the page inside a Brightspace frame:

- An **uploaded copy never updates**. Students would be stuck on the old version.
- Browsers (especially Safari) often block or separate saved data for pages shown inside another site's frame, so students' **progress could seem to disappear**.

---

## Updating the drugs or groups

You only need this when you change the drug list or the group definitions. Changes to the app's look or behavior only need step 4.

### One-time: install the tools

You need [Python 3](https://www.python.org/downloads/) and RDKit (the chemistry toolkit that reads structures). Open a terminal (Mac: *Terminal*; Windows: *Command Prompt*) in this folder and run:

```
pip install -r requirements.txt
```

This reads `requirements.txt` and installs RDKit, version 2026.9.1 exactly. *Why that version:* different RDKit versions draw molecules differently and sometimes count stereocenters differently. For example, 2026.9.3 wrongly gives Vanzacaftor 2 stereocenters instead of 1. Version 2026.9.1 reproduces the current site exactly, so a rebuild changes only what you changed.

> **Using Claude Code?** Type `/rebuild` and Claude runs steps 2–4 below for you in the right order. It explains any problems in plain language and lists which answers students will see differently.

### Every update

1. **Edit the spreadsheets.** Open `drugs.csv` or `patterns.csv` in Excel (or Google Sheets) and save as CSV.
   - `drugs.csv` columns: `generic_name`, `brand_example`, `drug_class`, `smiles` (the structure written as a SMILES string; PubChem lists one for every drug).
   - `patterns.csv` columns: `label`, `category` (exactly `Heterocycle` or `Functional group`), `smarts` (the substructure pattern), `acid_base` (exactly `acidic`, `basic`, `neutral`, or `charged`, which means permanently charged, like a quaternary amine), `pka_note`.
2. **Process the structures.** Run each of these commands in the terminal, one at a time:
   ```
   python3 process.py
   python3 minify_svg.py
   ```
   `process.py` draws each drug and finds every group in it (creating `data.json` and `svgs.json`). `minify_svg.py` shrinks the drawings so the page loads faster (creating `svgs_min.json`).
3. **Check for problems.**
   ```
   python3 validate.py
   ```
   This catches mistakes that wouldn't otherwise show up, such as a typo in a category name, a pattern that matches no drugs, a group that can never be quizzed, or a drug removed by accident (which would erase students' saved progress for that drug). **Errors** must be fixed. **Warnings** are worth reading but won't break anything.
4. **Build the page.**
   ```
   python3 build.py
   ```
   This combines everything into `index.html`.
5. **Publish.** Upload the changed files to GitHub (or commit and push them). Students see the update within a few minutes.

### Automatic checks on GitHub

Every pull request into `main` is checked automatically. GitHub runs two
checks, and their results appear in the **Checks** section of the pull
request (a green ✓ or a red ✗):

- **Rebuild and validate** rebuilds the whole site from the spreadsheets and
  runs `validate.py`. It fails if the committed `index.html` (or the data
  files) doesn't match what the spreadsheets and template produce. That
  usually means something was changed without rebuilding, so students would
  never see it. Its summary page also lists every answer students would see
  differently.
- **Student view** opens the site in a real browser at phone and laptop size,
  clicks through every tab, answers quiz questions, and makes sure progress
  is saved. Its screenshots can be downloaded from the run's summary page.

If a check fails, click **Details** next to it to see why.

> **Tip:** don't rename a drug in `drugs.csv` unless you need to. Students' saved progress and question banks refer to drugs by name, so a renamed drug looks like a deleted one, and their history for it is dropped. To correct a name (as was done for fluticasone furoate), also list the old and new names in `RENAMED` in `process.py`. The site then keeps students' history and updates the name in their saved questions.

---

## What each file is

| File | Purpose |
|---|---|
| `index.html` | **The finished website.** This is what students use. Built automatically; don't edit it by hand. |
| `app_template.html` | The app's design and behavior. Edit this to change how the site looks or works, then run `build.py`. |
| `drugs.csv` | The list of drugs and their structures. |
| `patterns.csv` | The list of groups and how to recognize them. |
| `process.py` | Step 2a: analyzes every drug with RDKit. |
| `minify_svg.py` | Step 2b: shrinks the structure drawings. |
| `validate.py` | Step 3: checks the data for problems. |
| `build.py` | Step 4: produces `index.html`. |
| `fonts/` | The site's typeface, Nunito, and its free license. `build.py` copies the font into `index.html`, so the page never has to download it from another company. |
| `data.json`, `svgs.json`, `svgs_min.json` | Intermediate files made by steps 2a–2b. |
| `requirements.txt` | Lists the Python tools to install (RDKit), pinned to one exact version. |
| `.nojekyll` | Tells GitHub Pages to publish files as-is. |
| `.github/workflows/check.yml` | The automatic checks GitHub runs on every pull request. |
| `CLAUDE.md`, `.claude/` | Instructions and safety checks for Claude Code: project notes, the `/rebuild` command, a chemistry-checker reviewer, a student-view tester that clicks through the site at phone and laptop sizes, a guard that blocks hand edits to built files, and an automatic rebuild of `index.html` whenever `app_template.html` changes. Students never see these. |

### How some answers are worked out

- **H-bond donors:** each N, O, or S atom with at least one H attached.
- **H-bond acceptors:** O, S and N atoms, including alcohol and phenol OH. Not counted: an OH or N attached to C=O, S=O or P=O (acids, amides, sulfonamides), an N single-bonded to a C=N outside a ring (guanidines), the S of an S=O group, aromatic N–H, N with a + charge, and F (fluorine bonded to carbon is a very weak acceptor). Exception: in an aromatic ring, an N without an H counts even next to a C=O (as in caffeine). The simpler "count every N and O" rule often gives a slightly higher number. Students see this definition with every question.
- **Which Drug Contains…?:** one drug (or, for "select all that apply," one to three) has the group and the others don't. Two rules in `contains_check()` in `process.py` keep it fair:
  - The right answer must have a plain, textbook copy of the group. For example, chloroquine isn't used as the answer for pyridine, because its pyridine is part of a quinoline.
  - A drug with anything a student could mistake for the group is never offered as a wrong answer. For example, nifedipine's dihydropyridine keeps it out of pyridine questions.

  Very large molecules are left out, because four drawings share the space. Degree of substitution (primary, secondary, tertiary) has its own question type instead.
- **Donor or Acceptor?:** follows the same definitions as the two counts above, and the build stops if the two ever disagree. Only atoms that textbooks treat the same way are used. Left out: the OH of an acid (counted here as a donor only, but many books say both), the single-bonded O of an ester, O and S in aromatic rings, thioethers, anilines, guanidines, and F. The atom is judged as drawn, before it gains or loses a proton. A protonated amine, for example, can only donate.
- **Ionization at a pH:** uses published pKa values, listed by hand in `PKA` in `process.py`. For a base, the number is the pKa of its protonated form. Students see the numbers but must work out from the structure whether each belongs to an acid or a base. Published values vary by a few tenths, so a pH is only asked about when it is at least 1 unit from every pKa of the drug, which means about 90% or more is in one form. The build stops if a listed drug has an ionizable group without a pKa.
- **Stereocenters:** the textbook test: an atom with four different groups attached (usually carbon; a lone pair can be one of the four, as on a sulfoxide S), including ones whose R/S configuration isn't specified. E/Z double bonds aren't counted. RDKit finds the candidates, then `find_stereocenters()` in `process.py` leaves out:
  - **atoms with two identical groups.** Cis/trans ring atoms such as glimepiride's 1,4-cyclohexane carbons and abrocitinib's 1,3-cyclobutane carbons do give different isomers (cis or trans), but two of their groups are the identical paths around the ring, so they fail the test. The same goes for ipratropium's C3 (endo/exo ester) and N8 (its two bridgehead neighbors are identical). These atoms are stereogenic, but they aren't chirality centers, and some textbooks don't call them stereocenters. A phosphorus carrying both P=O and P–OH (fosdenopterin's cyclic phosphate) is left out too: the H moves freely between those oxygens, so they aren't different groups. Phosphorus centers without an OH (sofosbuvir, tenofovir alafenamide) are counted. Cage bridgeheads with two identical bridges (the N1 and C4 of the quinuclidine cage in aceclidine and solifenacin, and both nitrogens of maralixibat's DABCO cage) are left out for the same reason, and they don't give extra isomers at all. Students answering about these drugs are told why the atoms don't count.
  - **a neutral amine nitrogen** (three bonds and a lone pair), as in most textbooks and in quinine's IUPAC name: most amines, open-chain or ring, flip (invert) rapidly, and quinine's caged N1, which can't flip, has its arrangement tied to C4 at the other end of the cage, so it gives no extra stereoisomer. (A few unusual nitrogens can't flip and are true stereocenters, such as those in Tröger's base; `validate.py` warns if the rule ever removes a nitrogen from a drug other than quinine, so a person can check it.) Quinine counts 4 (C3, C4, C8, C9).
  - **the four bridgehead carbons of an adamantane cage** (vildagliptin). RDKit marks them, but the rigid cage allows each only one arrangement and vildagliptin's cage has a mirror plane, so none can give a different stereoisomer. Other adamantane carbons can be real stereocenters, so they are still counted, and `validate.py` warns if this rule ever removes an atom from a drug other than vildagliptin. Vildagliptin counts 1.

  Bridgeheads whose four groups all differ are counted, as textbooks count them (cocaine's C1 and C5; quinine's C4; ipratropium's C1 and C5, so ipratropium counts 3 with its tropic acid carbon).
- **Tap the Stereocenters:** uses the same stereocenters. A tap snaps to the nearest atom; the answer is right only when every stereocenter, and nothing else, is marked. About 200 drugs are asked. Left out:
  - drugs with more than 8 stereocenters, drawn too small to tap accurately on a phone (7 very large molecules), or drawn with another atom almost on top of a stereocenter (3 drugs);
  - drugs with a stereocenter inside a fused or bridged ring system that also holds an uncounted atom (aceclidine, solifenacin, quinine, ipratropium): the flat drawing of these cages puts a stereocenter where bonds cross, so students would tap the wrong atom;
  - drugs with a sulfur, phosphorus or nitrogen stereocenter, where textbooks disagree.
- **Stereoisomer Count:** *n* stereocenters plus E/Z double bonds give 2ⁿ stereoisomers. RDKit lists every possible stereoisomer to confirm the count. A drug is only asked about when the answer is clear-cut:
  - every stereocenter is a carbon (no sulfoxides or chiral N/P);
  - each double bond is an ordinary C=C outside a ring, with at most one per drug;
  - there are 1 to 4 stereo elements in all;
  - no two stereocenters share a fused, bridged or spiro ring system, where strain can rule out some combinations (cocaine's 4 centers allow only 8 of 16);
  - every stereo element is in the drug itself, not in a salt partner;
  - no atom was removed from RDKit's stereocenter list (see **Stereocenters** above), because RDKit's list of possible stereoisomers still includes those atoms, and cis/trans rings make the 2ⁿ rule unreliable;
  - not rilzabrutinib, whose cyanoacrylamide double bond switches between E and Z in the body (it is registered as an E/Z mixture).

  The only exception to 2ⁿ that is asked about is the classic meso case: two identical halves, so (R,S) and (S,R) are one achiral compound and there are 3 stereoisomers, not 4 (Iomeprol, Vorasidenib and Treosulfan). `test_stereo.py` double-checks every count by building a 3D model of each stereoisomer. 164 drugs qualify.
- **Acidic, basic, or neutral:** the answer comes from the `acid_base` column of `patterns.csv`, except for the groups below, which are judged drug by drug.
  - **Piperidine, pyrrolidine, piperazine, morpholine and azetidine** are judged by their ring nitrogen in each drug (`ring_acid_base()` in `process.py`). The ring is basic when it has a simple amine nitrogen (haloperidol), and neutral when every ring nitrogen is part of an amide, imide, carbamate, urea or sulfonamide (loratadine, enalapril). A ring whose only nitrogen is quaternary (cefepime, ipratropium) is labeled "permanently charged." When the call isn't clear-cut, such as a ring nitrogen attached to an aromatic ring, the site explains why and doesn't ask the question. A few drugs the rules would get wrong, such as aprepitant, are listed by hand in `UNCLEAR_RINGS`.
  - **Primary, secondary and tertiary amines** are judged the same way (`amine_acid_base()` in `process.py`). They are basic when the drug has a simple amine nitrogen (gabapentin, propranolol, haloperidol). When every such nitrogen is attached to an aromatic ring (sulfamethoxazole, diclofenac, linezolid) or a C=C, or a secondary or tertiary amine is weakened by nearby groups (clopidogrel's sits close to both an ester C=O and an aromatic ring), the site explains why it is less basic and doesn't ask the question. Drugs the rules would get wrong, such as lidocaine and enalapril, which are weaker than a simple amine but still basic, are listed by hand in `AMINE_EXCEPTIONS`.
  - **Quaternary amines** are marked `charged` in `patterns.csv`. Students see "permanently charged" and aren't asked about, because they are neither acids nor bases.

  - **Sulfonamides, imides and tetrazoles** are acidic only when their nitrogen has an H to lose. Without one (sildenafil's sulfonamide, caffeine's imide) they are neutral. This and the next two rules are in `other_acid_base()` in `process.py`.
  - **Pyridine, quinoline, isoquinoline, imidazole, benzimidazole and purine** are neutral when the ring nitrogen has no free lone pair, such as one next to a C=O in the ring (trazodone, domperidone) or an N-oxide. A pyridine with a permanent positive charge (pyridostigmine) is labeled "permanently charged." When the nitrogen has a free lone pair but an electron-withdrawing group such as a halogen, CF3, nitro or C=O is attached to the ring system (metronidazole, mefloquine, losartan), the site explains why it is less basic and doesn't ask the question. The few that stay basic anyway, such as chloroquine, are listed in `STILL_BASIC`.
  - **Enols** (an OH on a C=C with a C=O next to it) are acidic in meloxicam, doxycycline and sarecycline. Naldemedine's isn't asked about, because no published pKa was found. An OH on an aromatic ring, such as warfarin's, is still tagged as a phenol.
  - **Hydrazides** (isoniazid) are neutral; **hydrazines** (hydralazine) are basic.
  - **The pyrimidine inside a quinazoline or purine** (prazosin, caffeine) isn't asked about, because the larger ring system already covers it.
  - **A pyrimidine with an amine attached** (imatinib, flucytosine) isn't asked about. The amine pushes electron density into the ring, so it is more basic than plain pyrimidine (pKaH ~1.3), but how much depends on the rest of the drug. An N that is part of an amide or sulfonamide (sulfadiazine) doesn't count as an amine here. Trimethoprim, pyrimethamine and methotrexate carry two amines and are labeled basic (pKaH ~5.7 to 7.3).
  - **A glutarimide** (vepdegestrant) is a weaker acid (pKa ~11.4) than other imides (~9-10).
  - The few drugs these rules would get wrong, such as aztreonam, are listed by hand in `GROUP_EXCEPTIONS`.

  Some groups contain a smaller one, and only the more specific name is used: a sulfonylurea or acyl sulfonamide isn't also tagged as a sulfonamide, and a hydantoin, thiazolidinedione or barbiturate with N–H groups isn't also tagged as an imide or urea.

  If a label is corrected later, acid/base questions students already saved to their question bank use the corrected answer. If the group itself is no longer listed on that drug, the saved question is marked out of date and left out of exports.
- **Most basic nitrogen:** a rule-of-thumb ranking, not a calculated pKa. Each nitrogen is scored by roughly the pKa of its conjugate acid (for example, simple amine ≈ 10, imidazole ≈ 6, pyridine ≈ 5). A question is only created when the winning nitrogen is **genuinely basic** (at least pyridine-like) **and** clearly more basic than every other marked nitrogen. Nitrogens with no available lone pair (amide, quaternary or pyridinium, nitro, nitrile), with a delocalized one (aniline, enamine, imine), or in an electron-poor ring (isoxazole, purine, rings carrying a halogen or C=O) never win. Guanidines and amidines are skipped because their charge is shared across several nitrogens. So are drugs whose best nitrogen is weakened by its surroundings in a way the score misses: those in `UNCLEAR_RINGS` (such as aprepitant), lapatinib, alpelisib, and maralixibat, where a permanently charged nitrogen sits in the same ring. The wording students see after answering comes from `classify_nitrogen()` in `process.py`. `validate.py` stops the build if a non-basic nitrogen is ever marked as the correct answer.

- **Most acidic proton:** asked about 58 hand-picked drugs, listed with their pKa values in `MOST_ACIDIC` in `process.py`. Each has one hydrogen that is clearly the most acidic: its pKa is about 10.5 or lower, and at least 3 units below every other marked hydrogen. For a few very weak rivals, a pKa in water can't be measured, so a textbook approximation is used.
  - The drug is judged **as drawn**, before it gains or loses a proton. That matters for amino acids and other drugs that carry charges in blood.
  - Only hydrogens on O, N or S are marked, up to four per drug. If a drug has more, its strongest rivals are used. Some drugs have only two to compare.
  - A pKa marked "estimated" comes from similar compounds because no published value was found. In those drugs it is clear which hydrogen wins, but the exact number is less certain.
  - The explanations come from `ACID_SITES` in `process.py`. The build stops if a listed drug no longer has one clear winner, or if its pKa disagrees with the one used in "Ionization at a pH."

## Same or different? stereochemistry activity

The activity has six levels (46 structure pairs in all). Each level uses small practice molecules, not drugs:

| Level | Pairs | What it practices |
|---|---|---|
| 1 · Same or different? | 6 | One stereocenter: same molecule or not |
| 2 · Identical or enantiomers? | 6 (same pairs as level 1) | One stereocenter: name the relationship |
| 3 · Two stereocenters | 9 | Identical, enantiomers or diastereomers |
| 4 · Rings: cis and trans | 9 | Two stereocenters in a ring; changing one switches cis ↔ trans (diastereomers) |
| 5 · Double bonds: E and Z | 10 | E/Z isomers are diastereomers; a mirror image changes R/S but never E/Z; E/Z can disagree with cis/trans (2-chlorobut-2-ene) |
| 6 · Meso compounds | 12 | Recognize a meso form (identical to its own mirror image); why there are 3 stereoisomers, not 4 |

Students select a relationship and which numbered centers (or double bonds) have opposite configurations, then check both together. Level 6 asks for the relationship only: in a symmetric molecule the two centers can't be told apart, so "which center changed" has no single answer. Feedback explains the relationship and each center's R/S (or each double bond's E/Z) label; students can reveal the labels on the drawings. Rotations are performed on coordinates without reflecting the structures. Numbers identify corresponding centers or double bonds, not CIP priorities.

Nobody types in the answers. For each pair, `stereo.py` says only which centers or double bonds to flip. RDKit then works out the relationship by comparing the two structures. It also confirms that each drawing, read back from its coordinates and wedges, is the intended stereoisomer. A small list of expected answers in `stereo.py` is a second check: if RDKit and the list ever disagree, `stereo.py` stops with an error.

Classification results appear in My progress and its existing backup/export. Hinted answers are recorded as assisted, using the existing half-credit mastery policy. Center selections receive feedback but do not affect the classification score. These exercises are separate from Quiz Me sets, the automatic review list, and the question bank.

`stereo.py` generates and checks the bank using RDKit; `stereo.json` contains the generated structures and answer data. After editing the curated molecules, run `python stereo.py`. For interface-only edits, change `stereo_activity.html` or `stereo_activity.js`, then run `python build.py`. The build embeds all activity files into `index.html`, keeping the app usable offline without additional runtime dependencies.

Validation: `python -m unittest test_stereo.py` (takes about a minute, because it builds a 3D model of every counted stereoisomer), `node test_stereo_activity.cjs`, and `python validate.py`.
