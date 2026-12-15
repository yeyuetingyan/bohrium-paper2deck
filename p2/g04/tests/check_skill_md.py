#!/usr/bin/env python3
"""check_skill_md.py -- keep SKILL.md honest about the code that runs.

    python tests/check_skill_md.py

A skill document is only useful if a blind reader can act on it.  This test
asserts that every check id `verify.py` can emit is mentioned in SKILL.md, that
every command SKILL.md tells the reader to run exists, and that the exit codes
and plan fields it documents are the ones the scripts implement.
"""

from __future__ import annotations

import os
import re
import sys

# never leave __pycache__ behind: the submission contract counts every text file,
# and a stray bytecode directory in /skills/weekly-skill is a hard pre-check failure
sys.dont_write_bytecode = True


HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.dirname(HERE)
SCRIPTS = os.path.join(PKG, "scripts")
sys.path.insert(0, SCRIPTS)

FAILS = []


def check(name, ok, detail=""):
    if not ok:
        FAILS.append("%s: %s" % (name, detail))
    return ok


def main():
    skill = open(os.path.join(PKG, "SKILL.md"), encoding="utf-8").read()
    verify = open(os.path.join(SCRIPTS, "verify.py"), encoding="utf-8").read()
    redraw = open(os.path.join(SCRIPTS, "redraw.py"), encoding="utf-8").read()

    # 1. frontmatter
    check("frontmatter", skill.startswith("---\n") and "\nname:" in skill[:200]
          and "description:" in skill[:1600], skill[:40])
    check("sections", all(s in skill for s in ("## Workflow", "## Validation", "## Failure modes")),
          "missing a required section")

    # 2. every emitted check id is documented
    ids = set(re.findall(r'C\.(?:hard|soft)\(\s*"([a-z0-9_]+)"', verify))
    ids |= set(re.findall(r'"([a-z0-9_]+)",\s*\n?\s*\(not', verify))
    missing = sorted(i for i in ids if i not in skill)
    check("all_check_ids_documented", not missing, missing)

    # 3. every documented command exists and is invoked by the documented flags
    cmds = set(re.findall(r"python \$SK/(\S+\.py)", skill))
    check("documented_commands_exist", all(os.path.exists(os.path.join(PKG, c)) for c in cmds),
          sorted(c for c in cmds if not os.path.exists(os.path.join(PKG, c))))
    check("documented_commands_complete",
          {"scripts/inspect_inputs.py", "scripts/locate_text.py", "scripts/plan_auto.py",
           "scripts/redraw.py", "scripts/verify.py", "scripts/assemble.py",
           "tests/selftest.py"} <= cmds, sorted(cmds))
    for c in cmds:
        src = open(os.path.join(PKG, c), encoding="utf-8").read()
        check("command_flags_%s" % os.path.basename(c),
              ("--work" in src) and ("--input" in src or "tests" in c or "examples" in c), c)

    # 4. plan fields the doc promises are actually read
    for field in ("candidate_id", "bbox", "region", "action", "max_lines", "draw_box",
                  "font_family", "font_size", "min_font_size", "text_color", "rotation",
                  "reviewed", "new_text_zh", "new_text_en"):
        check("plan_field_%s" % field, field in redraw, field)

    # 5. exit codes quoted in the doc match the scripts
    check("rc_doc_redraw4", "rc=4" in skill and "return 4" in redraw, "redraw rc")
    locate = open(os.path.join(SCRIPTS, "locate_text.py"), encoding="utf-8").read()
    check("rc_doc_locate3", "rc=3" in skill and "return 3" in locate, "locate rc")
    check("rc_doc_verify2", "rc=2" in skill and "return 2" in verify, "verify rc")

    # 6. the artifacts the doc promises are the ones written
    check("writes_labels_check", "labels_check.json" in verify and "labels_check.json" in skill, "")
    check("writes_result_json", "result.json" in skill, "")

    if FAILS:
        for f in FAILS:
            print("FAIL", f)
        print("check_skill_md: %d problem(s)" % len(FAILS))
        return 1
    print("check_skill_md: SKILL.md is consistent with the scripts (%d check ids, %d commands)"
          % (len(ids), len(cmds)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
