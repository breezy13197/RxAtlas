# Rx Substructure Atlas

A free practice website for core medicinal chemistry skills. Students look at the structures of about 400 real drugs and practice:

- naming heterocycles and functional groups
- deciding whether a group is acidic, basic, or neutral
- counting hydrogen-bond donors/acceptors and stereocenters
- applying Lipinski's Rule of Five
- primary / secondary / tertiary amines and alcohols
- picking the most basic nitrogen
- finding a group by clicking on it

The whole site is a single file, `index.html`. It needs no server, no logins, and no internet connection once it has loaded.

---

## What students get

| Tab | What it does |
|---|---|
| **Browse** | Every drug in the set. Click a group on the left to see every drug that contains it, highlighted. |
| **Learn** | Flashcards: name the highlighted group, flip, and rate yourself. Cards you're still learning come back more often. |
| **Quiz Me** | Practice questions with an explanation after every answer. Students can mark an answer as a guess, review questions they missed, or build a 5–25 question quiz set. |
| **Same or different?** | Guided stereochemistry practice: compare rotated structures, identify enantiomers or diastereomers, and select which numbered centers have opposite configurations. |
| **My Progress** | A dashboard showing mastery by question type, the groups they struggle with (with a one-click "Practice these" button), a 14-day activity chart, and a list of questions to review. |
| **Question Bank** | Students save questions here and download them as a Word document. |

### Where student progress is saved (and why it matters)

Progress is saved **only in the student's own web browser** (a browser feature called "local storage"). Nothing is sent to you or anyone else, so there are no accounts or student-privacy concerns. The trade-offs:

- Progress is tied to **one browser on one device**. A student who switches from a laptop to a phone starts fresh on the phone.
- **Clearing browser history** or using a **private/incognito window** erases it.
- Students can protect themselves with **My Progress → Download backup**, and load it on any device with **Restore from backup**.
- If you want proof of practice, students can use **My Progress → Print / save as PDF** and upload the PDF to a Brightspace assignment.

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
   - `patterns.csv` columns: `label`, `category` (exactly `Heterocycle` or `Functional group`), `smarts` (the substructure pattern), `acid_base` (exactly `acidic`, `basic`, or `neutral`), `pka_note`.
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

> **Tip:** don't rename a drug in `drugs.csv` unless you need to. Students' saved progress and question banks refer to drugs by name, so a renamed drug looks like a deleted one, and their history for it is dropped.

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
| `data.json`, `svgs.json`, `svgs_min.json` | Intermediate files made by steps 2a–2b. |
| `requirements.txt` | Lists the Python tools to install (RDKit), pinned to one exact version. |
| `.nojekyll` | Tells GitHub Pages to publish files as-is. |
| `.github/workflows/check.yml` | The automatic checks GitHub runs on every pull request. |
| `CLAUDE.md`, `.claude/` | Instructions and safety checks for Claude Code: project notes, the `/rebuild` command, a chemistry-checker reviewer, a student-view tester that clicks through the site at phone and laptop sizes, a guard that blocks hand edits to built files, and an automatic rebuild of `index.html` whenever `app_template.html` changes. Students never see these. |

### How some answers are worked out

- **H-bond donors:** each N, O, or S atom with at least one H attached.
- **H-bond acceptors:** O and S atoms (except the OH of acids), nitrogens not attached to a C=O-type group, aromatic N without an H, and F. This can run 1–2 higher than the simpler "count every N and O" rule. Students see this definition with every question.
- **Stereocenters:** tetrahedral stereocenters only, including unspecified ones. E/Z double bonds aren't counted.
- **Most basic nitrogen:** a rule-of-thumb ranking, not a calculated pKa. Each nitrogen is scored by roughly the pKa of its conjugate acid (for example, simple amine ≈ 10, imidazole ≈ 6, pyridine ≈ 5). A question is only created when the winning nitrogen is **genuinely basic** (at least pyridine-like) **and** clearly more basic than every other marked nitrogen. Nitrogens with no available lone pair (amide, quaternary or pyridinium, nitro, nitrile), with a delocalized one (aniline, enamine, imine), or in an electron-poor ring (isoxazole, purine, rings carrying a halogen or C=O) never win. Guanidines and amidines are skipped because their charge is shared across several nitrogens. The wording students see after answering comes from `classify_nitrogen()` in `process.py`. `validate.py` stops the build if a non-basic nitrogen is ever marked as the correct answer.

## Same or different? stereochemistry activity

The activity uses six curated acyclic molecules with one or two tetrahedral stereocenters. The 15 structure pairs are reused across three levels (6, 6, and 9 questions). Symmetry, meso compounds, E/Z geometry, and 3D visualization are outside this first version.

Students select a relationship and which numbered centers have opposite configurations, then check both together. Feedback explains the relationship and each center's R/S configuration; students can reveal R/S annotations on the drawings. Rotations are performed on coordinates without reflecting the structures. Numbers identify corresponding centers, not CIP priorities.

Classification results appear in My Progress and its existing backup/export. Hinted answers are recorded as assisted, using the existing half-credit mastery policy. Center selections receive feedback but do not affect the classification score. These exercises are separate from Quiz Me sets, the automatic review list, and the question bank.

`stereo.py` generates and checks the bank using RDKit; `stereo.json` contains the generated structures and answer data. After editing the curated molecules, run `python stereo.py`. For interface-only edits, change `stereo_activity.html` or `stereo_activity.js`, then run `python build.py`. The build embeds all activity files into `index.html`, keeping the app usable offline without additional runtime dependencies.

Validation: `python -m unittest test_stereo.py`, `node test_stereo_activity.cjs`, and `python validate.py`.
