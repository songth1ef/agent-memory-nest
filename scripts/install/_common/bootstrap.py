#!/usr/bin/env python3
# -----------------------------------------------------------------------------
# agent-nest bootstrap injector (shared by every scripts/install/<tool>/install.*)
#
# Idempotently writes an agent-nest startup protocol block into a tool-specific
# markdown (e.g. ~/.claude/CLAUDE.md, ~/.gemini/GEMINI.md). Uses HTML-comment
# markers so the user's own content in the same file is preserved across
# re-installs and upstream protocol bumps.
#
# Behaviour:
#   - File does not exist          -> create with just the agent-nest block
#   - File exists, no markers      -> append block after existing content
#   - File exists, markers present -> replace content between markers only
#
# Usage:
#   install/_common/bootstrap.py <output_md> <agent_nest_path> <host> <agent_id> [--tool=<tool>]
#
# --tool=kimi produces a Kimi Code-specific bootstrap that does not assume
# additionalContext injection (Kimi Code currently only runs SessionStart hooks).
# -----------------------------------------------------------------------------

import os
import re
import subprocess
import sys

BEGIN = "<!-- agent-nest:begin -->"
END   = "<!-- agent-nest:end -->"
# Blocks written by earlier installers (hivequeen, then Nestwork) are upgraded
# in place on reinstall.
LEGACY_NAMES = ("hive" + "queen", "nest" + "work")
LEGACY_MARKERS = [(f"<!-- {n}:begin -->", f"<!-- {n}:end -->") for n in LEGACY_NAMES]

LEGACY_CODEX_BOOTSTRAP_RE = re.compile(
    r"^\s*# Global Startup Protocol\b.*?(?:\.codex[\\/]+repos[\\/]+codex[\\/]+bootstrap\.md|/root/github/agents/bootstrap\.md).*$",
    re.DOTALL,
)

BLOCK_TEMPLATE = """\
{begin}
# agent-memory-nest Startup Protocol — resident and on-demand context

At session start, pull `{hp}` with `git pull --rebase` unless a startup
hook already refreshed it. If unavailable, report the limitation and use local context.
At startup, read only these resident files (skip a missing optional file):
- `{hp}/queen/agent-rules.md`
- `{hp}/shared/resident.md`
- `{hp}/agents/{host}/{aid}/resident.md`
- `{hp}/local/recent.md` (generated recent-activity digest;
  orientation only — verify dated state, past work is not an assignment)

A hook may provide a READ-ON-START manifest; read those paths unless their
contents are already supplied. Missing resident files do not make historical
memory mandatory. Do not recursively load links from resident files.

On demand: when the current task needs background, search the entire `{hp}/`
repository, including memory and handoffs from other agents and machines under
`{hp}/agents/`. Search filenames, headings, and task keywords first, then read
only the relevant sections. Treat past notes as context, verify dated and
machine-specific facts, and follow the user's current task and authorization.
Read `{hp}/queen/strategy.md` when prioritizing work or discussing direction.
Check recent git activity only when resuming work, coordinating agents, or
maintaining agent-memory-nest.

Within the agent-memory-nest repository, ordinary memory writes belong only in
`{hp}/agents/{host}/{aid}/`. This restriction does not govern files in other
projects or user-requested artifacts. Protocol/shared changes need task-specific
authorization. Read `{hp}/AGENTS.md` when maintaining agent-memory-nest or changing shared
context. Never push the nest, or any of its history, to the public template
repository or any other public remote.

If memory changed and no sync hooks handle it, sync only your agent directory:
```bash
git -C {hp} add agents/{host}/{aid}/
git -C {hp} diff --cached --quiet -- agents/{host}/{aid}/ || \
  git -C {hp} commit -m "memory: update {host}/{aid}" -- agents/{host}/{aid}/
git -C {hp} push
```
{end}
"""

# Kimi runs SessionStart but does not inject additionalContext; the explicit
# file reads in the common bootstrap work with and without injected context.
KIMI_BLOCK_TEMPLATE = BLOCK_TEMPLATE


def strip_legacy_codex_bootstrap(content: str) -> str:
    if not LEGACY_CODEX_BOOTSTRAP_RE.search(content):
        return content
    if BEGIN in content:
        return content[content.index(BEGIN):].lstrip()
    for legacy_begin, _ in LEGACY_MARKERS:
        if legacy_begin in content:
            return content[content.index(legacy_begin):].lstrip()
    return ""


def enable_push_guard(agent_nest_path: str) -> None:
    """Point the nest's git hooks at scripts/git-hooks so pre-push refuses public remotes."""
    if not os.path.isfile(os.path.join(agent_nest_path, "scripts", "git-hooks", "pre-push")):
        return
    try:
        subprocess.run(
            ["git", "-C", agent_nest_path, "config", "core.hooksPath", "scripts/git-hooks"],
            check=False, capture_output=True,
        )
    except OSError:
        pass


def main() -> int:
    if len(sys.argv) < 5:
        print(
            "usage: install/_common/bootstrap.py <output_md> <agent_nest_path> <host> <agent_id> [--tool=<tool>]",
            file=sys.stderr,
        )
        return 2

    out_path       = sys.argv[1]
    agent_nest_path = sys.argv[2].replace("\\", "/").rstrip("/")
    host           = sys.argv[3]
    agent_id       = sys.argv[4]

    tool = ""
    if len(sys.argv) >= 6 and sys.argv[5].startswith("--tool="):
        tool = sys.argv[5][len("--tool="):].strip().lower()

    template = KIMI_BLOCK_TEMPLATE if tool == "kimi" else BLOCK_TEMPLATE
    block = template.format(
        begin=BEGIN, end=END, hp=agent_nest_path, host=host, aid=agent_id
    )

    out_dir = os.path.dirname(out_path)
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)

    existing = ""
    if os.path.exists(out_path):
        with open(out_path, encoding="utf-8") as f:
            existing = f.read()
    existing = strip_legacy_codex_bootstrap(existing)

    marker_pattern = re.compile(
        re.escape(BEGIN) + r".*?" + re.escape(END), re.DOTALL
    )
    legacy_marker_pattern = re.compile(
        "|".join(re.escape(b) + r".*?" + re.escape(e) for b, e in LEGACY_MARKERS),
        re.DOTALL,
    )

    if marker_pattern.search(existing):
        # Replace only the marker block; keep user content outside intact.
        new_content = marker_pattern.sub(block.strip(), existing)
    elif legacy_marker_pattern.search(existing):
        # Upgrade older installed blocks to the new marker name.
        new_content = legacy_marker_pattern.sub(block.strip(), existing)
    elif existing.strip():
        # User already has unrelated content -- append the block after it.
        new_content = existing.rstrip() + "\n\n" + block
    else:
        new_content = block

    with open(out_path, "w", encoding="utf-8") as f:
        f.write(new_content)

    mode = (
        "updated block" if marker_pattern.search(existing)
        else "updated legacy block" if legacy_marker_pattern.search(existing)
        else "appended block" if existing.strip()
        else "created"
    )
    print(f"agent-nest bootstrap ({mode}) in {out_path}")
    enable_push_guard(agent_nest_path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
