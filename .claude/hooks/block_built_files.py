#!/usr/bin/env python3
"""
Claude Code hook: stops Claude from editing files that the build creates.

index.html, data.json, svgs.json and svgs_min.json are rebuilt from scratch
by the build scripts, so any hand edit to them is silently lost the next time
someone runs the build. This hook runs just before Claude edits or writes a
file. If the file is one of those, it blocks the edit and tells Claude which
file to change instead.

Claude Code sends details about the edit as JSON on standard input.
Exit code 2 means "block this edit"; the message printed to stderr is shown
to Claude so it can correct course. Exit code 0 means "allow it".
"""
import json
import os
import sys

# Built file -> the file(s) to edit instead
BUILT_FILES = {
    "index.html": "app_template.html (then run: python3 build.py)",
    "data.json": "drugs.csv or patterns.csv (then run the full update steps in CLAUDE.md)",
    "svgs.json": "drugs.csv (then run the full update steps in CLAUDE.md)",
    "svgs_min.json": "drugs.csv (then run the full update steps in CLAUDE.md)",
}

try:
    event = json.load(sys.stdin)
except Exception:
    sys.exit(0)  # if the input can't be read, don't get in the way

tool_input = event.get("tool_input") or {}
path = tool_input.get("file_path") or tool_input.get("notebook_path") or ""
if not path:
    sys.exit(0)

project_dir = os.environ.get("CLAUDE_PROJECT_DIR") or event.get("cwd") or os.getcwd()
full_path = os.path.realpath(os.path.join(project_dir, path))
relative = os.path.relpath(full_path, os.path.realpath(project_dir))

# Only the copies in the top folder of the project are protected.
if relative in BUILT_FILES:
    print(
        f"Blocked: {relative} is created by the build and must not be edited by hand. "
        f"Any change made here would be overwritten the next time the build runs. "
        f"Edit {BUILT_FILES[relative]} instead.",
        file=sys.stderr,
    )
    sys.exit(2)

sys.exit(0)
