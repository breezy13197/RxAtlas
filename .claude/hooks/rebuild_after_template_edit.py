#!/usr/bin/env python3
"""
Claude Code hook: rebuilds index.html every time Claude changes app_template.html.

index.html is the file students actually load, and it is made by build.py from
app_template.html. Without this hook, a change to the template does nothing
for students until someone remembers to run build.py. This hook runs right
after Claude edits or writes a file. If that file was app_template.html, it
runs build.py so index.html is always up to date.

Claude Code sends details about the edit as JSON on standard input.
- Build worked: a short note is passed back to Claude (exit code 0).
- Build failed: the error is shown to Claude so it can fix it (exit code 2).
"""
import json
import os
import subprocess
import sys

try:
    event = json.load(sys.stdin)
except Exception:
    sys.exit(0)  # if the input can't be read, don't get in the way

tool_input = event.get("tool_input") or {}
path = tool_input.get("file_path") or ""
if not path:
    sys.exit(0)

project_dir = os.path.realpath(
    os.environ.get("CLAUDE_PROJECT_DIR") or event.get("cwd") or os.getcwd()
)
full_path = os.path.realpath(os.path.join(project_dir, path))

# Only the template in the top folder of the project triggers a rebuild.
if os.path.relpath(full_path, project_dir) != "app_template.html":
    sys.exit(0)

try:
    result = subprocess.run(
        [sys.executable, "build.py"],
        cwd=project_dir,
        capture_output=True,
        text=True,
        timeout=120,
    )
except subprocess.TimeoutExpired:
    print("Auto-rebuild: build.py took over 2 minutes and was stopped. "
          "index.html was NOT updated. Run python3 build.py to see why.",
          file=sys.stderr)
    sys.exit(2)

output = (result.stdout + result.stderr).strip()
if result.returncode != 0:
    print("Auto-rebuild FAILED after editing app_template.html, so index.html "
          "was NOT updated. Fix the problem below, then the next edit will "
          f"rebuild again.\n\n{output}", file=sys.stderr)
    sys.exit(2)

print(json.dumps({
    "hookSpecificOutput": {
        "hookEventName": "PostToolUse",
        "additionalContext": f"Auto-rebuild: ran build.py after the template edit. {output}",
    }
}))
sys.exit(0)
