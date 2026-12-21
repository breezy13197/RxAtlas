---
name: rebuild
description: Rebuild the Rx Substructure Atlas website (index.html) from drugs.csv, patterns.csv and app_template.html by running process.py, minify_svg.py, validate.py and build.py in order, then explain any problems and what changed for students in plain language.
argument-hint: "[template]  (use 'template' when only app_template.html changed)"
disable-model-invocation: true
---

# Rebuild the site

Rebuild `index.html` and report back to the maintainer, a pharmacy educator
who isn't a programmer. Use plain American English and explain what each
result means for students.

Run every command from the project's top folder.

## 1. Choose how much to rebuild

- If the argument is `template`, or `git status` shows that the only changed
  source file is `app_template.html`, run **only step 5** (`build.py`). No
  RDKit is needed.
- Otherwise run all steps. Source files are `drugs.csv`, `patterns.csv`,
  `process.py`, `minify_svg.py` and `validate.py`.

## 2. Check RDKit

Run `python3 -c "import rdkit; print(rdkit.__version__)"` and compare it with
the version pinned in `requirements.txt`.

- **Not installed:** stop and tell the maintainer to run
  `pip install -r requirements.txt`, explaining that RDKit is the chemistry
  toolkit that reads the structures. Offer to run it for them.
- **Different version:** stop and explain the risk. Different RDKit versions
  draw molecules differently, and some count stereocenters differently. For
  example, RDKit 2026.9.3 wrongly gives Vanzacaftor 2 stereocenters instead
  of 1. Offer to install the pinned version.

## 3. Run the steps in order, stopping at the first failure

1. `python3 process.py`: analyzes every structure. Writes `data.json` and
   `svgs.json`.
2. `python3 minify_svg.py`: shrinks the drawings. Writes `svgs_min.json`.
3. `python3 validate.py`: checks for hidden mistakes.
   - **Errors:** stop. Do **not** run `build.py`. Explain each error plainly:
     what it means, which row of which CSV to fix, and why it matters to
     students. Offer to make the fix.
   - **Warnings:** keep going, but list every warning in the report. Mark any
     that are new compared with the last run: `git stash`, run
     `validate.py`, then `git stash pop`. Only do this if the working tree
     has changes.
4. `python3 .claude/skills/rebuild/compare_answers.py`: lists drugs added or
   removed and every answer that changed.
5. `python3 build.py`: writes `index.html`.

If a step fails, show the key lines of the error, explain them, and stop.
Never edit `data.json`, `svgs*.json` or `index.html` by hand to work around
a failure.

## 4. Review what changed

Using the output of `compare_answers.py`:

- **Removed drugs:** students lose their saved progress for these. Confirm the
  maintainer meant to remove each one.
- **Changed answers on drugs the maintainer didn't edit:** treat these as
  suspicious. Usually it's an RDKit version difference or a side effect of a
  pattern change. Check the chemistry and say how confident you are that the
  new answer is right.
- **Changed answers on drugs they did edit:** sanity-check the chemistry.
- **Moved drawings:** harmless. Just give the count.

If any answers changed, have the **chemistry-checker** subagent review them
before reporting, and include its verdict.

## 5. Report

End with a short summary:

- which steps ran, and whether each passed
- validator warnings, with new ones marked
- what students will see differently
- anything that needs the maintainer's decision

Then list the files changed (`git status --short`), and remind them that
students only see the update after these files are committed and pushed to
GitHub. Do **not** commit or push unless the maintainer asks.
