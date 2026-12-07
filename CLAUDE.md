# Rx Substructure Atlas: notes for Claude

A free medicinal chemistry practice website for pharmacy students. About 400 drug
structures; students name groups, judge acid/base character, count H-bond
donors/acceptors and stereocenters, apply Lipinski's rules, and pick the most
basic nitrogen. The whole site ships as one self-contained file, `index.html`,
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
the scripts below recreate them from scratch, so hand edits are lost. A hook in
`.claude/settings.json` blocks direct edits to them.

## The build steps (always in this order)

1. `python3 process.py`: reads the two CSVs with RDKit, draws each drug and
   finds every group. Writes `data.json` and `svgs.json`.
2. `python3 minify_svg.py`: shrinks the drawings. Writes `svgs_min.json`.
3. `python3 validate.py`: checks for mistakes that would otherwise go
   unnoticed. **Errors must be fixed before building.** Warnings should be read
   and reported to the maintainer.
4. `python3 build.py`: inserts the JSON into `app_template.html` (replacing
   `__DATA_JSON__` and `__SVGS_JSON__`) and writes `index.html`.

- After changing **only** `app_template.html`, just run step 4.
- After changing a CSV or `process.py`, run all four steps.
- Steps 1 and 3 need RDKit (`pip install -r requirements.txt`). Step 4 needs only
  plain Python. If RDKit isn't installed, say so rather than skipping steps.
- Commit the rebuilt files together with the source change. GitHub Pages serves
  `index.html` directly, so a source change pushed without a rebuild never
  reaches students.

## Rules that protect students

- **Never rename or remove a drug** in `drugs.csv` unless the maintainer asks
  explicitly. Students' saved progress and question banks refer to drugs by
  name (through `slugify()` in `process.py`), so a rename looks like a deletion
  and erases their history for that drug. `validate.py` checks for this.
- `slugify()` in `process.py` and in `validate.py` must stay identical.
- `patterns.csv`: `category` must be exactly `Heterocycle` or
  `Functional group`; `acid_base` must be exactly `acidic`, `basic`, or
  `neutral`.
- If a pattern is added or renamed, check `CONFUSE_GROUPS` in
  `app_template.html` (the look-alike groups used for wrong quiz answers);
  `validate.py` compares the two.
- Student progress lives only in the browser's local storage. Don't change the
  saved-data format, or the backup/restore format, in a way that would make
  existing saved progress or backup files unreadable.

## Chemistry accuracy comes first

Wrong chemistry teaches students the wrong thing, and that's worse than a broken
button. When changing SMARTS patterns, acid/base labels, pKa notes,
`classify_nitrogen()` in `process.py`, or any explanation text students see:

- Double-check the chemistry and say how sure you are.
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
  overflow on My Progress and quiz buttons reflowing.
- There are no automated tests; `validate.py` is the main safety net.
