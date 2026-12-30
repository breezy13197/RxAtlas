# Rx Substructure Atlas: notes for Claude

A free medicinal chemistry practice website for pharmacy students. About 400 drug
structures; students name groups, judge acid/base character, count H-bond
donors/acceptors and stereocenters, apply Lipinski's rules, pick the most
basic nitrogen or most acidic proton, and work out how a drug is charged at a given pH. The whole site ships as one self-contained file, `index.html`,
hosted on GitHub Pages at https://breezy13197.github.io/RxAtlas/.

## About the maintainer

The maintainer is a pharmacy educator, not a programmer. When explaining
anything (in chat, commit messages, PR descriptions, or the README):

- Use plain language and explain what each step does and *why* it's needed.
- Use American English spelling (color, behavior, not colour, behaviour).
- Give terminal commands one per code block, so each can be copied on its own.

## Which file to edit

| To change... | Edit | Never edit |
|---|---|---|
| How the site looks or behaves | `app_template.html` | `index.html` |
| The drug list | `drugs.csv` | `data.json`, `svgs.json`, `svgs_min.json` |
| The groups (heterocycles / functional groups) | `patterns.csv` | `data.json` |
| How structures are analyzed | `process.py` | `data.json` |

`index.html`, `data.json`, `svgs.json` and `svgs_min.json` are **built files**:
the scripts below recreate them from scratch, so hand edits are lost. Hooks in
`.claude/settings.json`:

- block direct edits to these files
- run `build.py` automatically after every edit to `app_template.html`, so
  `index.html` stays current (a failed build is reported back to you)

## The build steps (always in this order)

1. `python3 process.py`: reads the two CSVs with RDKit, draws each drug and
   finds every group. Writes `data.json` and `svgs.json`.
2. `python3 minify_svg.py`: shrinks the drawings. Writes `svgs_min.json`.
3. `python3 validate.py`: checks for mistakes that would otherwise go
   unnoticed. **Errors must be fixed before building.** Warnings should be read
   and reported to the maintainer.
4. `python3 build.py`: recolors the drawings to match the site, embeds the font
   from `fonts/`, inserts the JSON into `app_template.html` (replacing
   `__DATA_JSON__` and `__SVGS_JSON__`) and writes `index.html`.

- The maintainer can type `/rebuild` (`.claude/skills/rebuild/`) to run the
  steps, explain the results, and list every answer students will see
  differently.
- After changing **only** `app_template.html`, just run step 4. The hook
  already does this.
- After changing a CSV or `process.py`, run all four steps.
- Steps 1 and 3 need RDKit (`pip install -r requirements.txt`). Step 4 needs only
  plain Python. If RDKit isn't installed, say so rather than skipping steps.
- RDKit is pinned to **2026.9.1** because that version reproduces the committed
  files exactly. Other versions redraw many molecules and change some answers.
  For example, 2026.9.3 gives Vanzacaftor 2 stereocenters (wrong; its
  dispiroheptane carbon isn't stereogenic) and 2025.3.6 changes Sonrotoclax.
  Don't upgrade RDKit without running
  `.claude/skills/rebuild/compare_answers.py` and checking every changed answer.
- Commit the rebuilt files together with the source change. GitHub Pages serves
  `index.html` directly, so a source change pushed without a rebuild never
  reaches students.

## Rules that protect students

- **Never rename or remove a drug** in `drugs.csv` unless the maintainer asks
  explicitly. Students' saved progress and question banks refer to drugs by
  name (through `slugify()` in `process.py`), so a rename looks like a deletion
  and erases their history for that drug. When the maintainer does ask for a
  rename, add the old and new names to `RENAMED` in `process.py`, which keeps the
  drug's ID and saved work. Never remove an entry from `RENAMED`. `validate.py` checks for this.
- `slugify()` in `process.py` and in `validate.py` must stay identical.
- `patterns.csv`: `category` must be exactly `Heterocycle` or
  `Functional group`; `acid_base` must be exactly `acidic`, `basic`,
  `neutral`, or `charged` (permanently charged; no acid/base question is asked).
- Piperidine, pyrrolidine, piperazine, morpholine and azetidine get their
  acid/base label drug by drug from `ring_acid_base()` in `process.py`, not
  from `patterns.csv`. It can also say `unclear`, which means no question.
- Primary, secondary and tertiary amines are labeled drug by drug too, by
  `amine_acid_base()` in `process.py`, with hand-listed exceptions in
  `AMINE_EXCEPTIONS`.
- Sulfonamides, imides, tetrazoles, hydrazides, pyrimidines and the aromatic N
  rings (pyridine, quinoline, isoquinoline, imidazole, benzimidazole, purine) are also
  checked drug by drug, by `other_acid_base()` in `process.py`, with exceptions
  in `GROUP_EXCEPTIONS` and `STILL_BASIC`.
- If a heterocycle is added or renamed, add its plain textbook ring to
  `PARENT_RINGS` in `process.py` so it gets an icon in the group list. The build
  stops if the ring doesn't match the group's own pattern.
- If a pattern is added or renamed, check `CONFUSE_GROUPS` in
  `app_template.html` (the look-alike groups used for wrong quiz answers);
  `validate.py` compares the two.
  Also add a new group to `ADDED_LATER` in `app_template.html`, so the A-D letters
  of drugs already saved from Browse don't change.
- "Which Drug Contains…?" relies on `contains_check()` in `process.py`: only a
  textbook copy of a group can be the right answer, and a drug with a look-alike
  (`maybe`) is never offered as a wrong one. A new functional group needs an
  entry in `LOOKALIKES`; the build stops without it. `NOT_CLEAR` holds
  exceptions.
- "Donor or Acceptor?" uses `hbond_role()`, which skips atoms textbooks
  disagree on. The build stops if it ever contradicts the H-bond counts.
- "Ionization at a pH" uses the hand-listed pKa values in `PKA`. List **every**
  group of the drug that ionizes, use published values, and have the
  chemistry-checker confirm them.
- "Most Acidic Proton" asks only about the drugs in `MOST_ACIDIC`, whose pKa
  values are listed by hand (mark a value `True` if it is an estimate). Add a
  drug only if one H on O, N or S clearly wins with the drug as drawn, and have
  the chemistry-checker confirm it. `acidic_proton()` stops the build if the
  winner isn't at least 3 pKa units ahead.
- Students start a quiz by topic. `TOPICS` in `app_template.html` lists which
  question types each topic uses. A new question type must be added to a topic
  there, or students can only meet it in "Mix of everything"; the student-view
  check fails if one is missing. Within a topic, every question type comes up
  equally often, however many questions it has (`candidatePools()`).
- Class mode (`openClass()` in `app_template.html`) must never show an answer
  before "Reveal answer" or save anything to My progress. If a question type is
  added, teach `bankToClassQuestion()` about it, or saved ones are skipped.
- Student progress lives only in the browser's local storage. Don't change the
  saved-data format, or the backup/restore format, in a way that would make
  existing saved progress or backup files unreadable.

## Chemistry accuracy comes first

Wrong chemistry teaches students the wrong thing, and that's worse than a broken
button. When changing SMARTS patterns, acid/base labels, pKa notes,
`classify_nitrogen()` in `process.py`, or any explanation text students see:

- Double-check the chemistry and say how sure you are.
- Before calling a chemistry change finished, have the **chemistry-checker**
  subagent (`.claude/agents/chemistry-checker.md`) review it. It's read-only
  and reports findings with a confidence level; fix what it finds or pass its
  report to the maintainer.
- "Most basic nitrogen" is a rule-of-thumb ranking, not a calculated pKa. A
  question is only made when the winner is genuinely basic and clearly beats
  every other nitrogen. `validate.py` stops the build if a non-basic nitrogen
  is marked correct; don't weaken that check.
- The H-bond donor/acceptor and stereocenter definitions are documented in
  `README.md` ("How some answers are worked out"). Keep the code, the text
  students see, and the README in agreement.

## Checking changes to the site

- `index.html` is large (about 4 MB) because every drawing is embedded. Search
  it rather than reading it whole; read `app_template.html` instead.
- Test layout changes at both phone and laptop widths. Past bugs included mobile
  overflow on My progress and quiz buttons reflowing. After changing
  `app_template.html`, have the **student-view-tester** subagent
  (`.claude/agents/student-view-tester.md`) check the rebuilt site. It runs
  `.claude/scripts/student_view_check.js` (needs Playwright), looks at the
  screenshots and explores the change. It's read-only.
- GitHub runs automatic checks on every pull request into `main`
  (`.github/workflows/check.yml`):
  - **Rebuild and validate:** runs the four build steps with the pinned RDKit,
    fails if the committed built files don't match the rebuild, and lists
    changed answers.
  - **Student view:** runs `student_view_check.js` on the committed
    `index.html`.

  Read a failing check's summary before changing anything. Never weaken a
  check to make it pass.
