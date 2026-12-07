#!/usr/bin/env python3
"""Bring an installed project up to the current base (template/) without losing local edits.

Usage: upgrade.py <base-dir> <project-dir> [--apply]

Base files are brought to the current base version. Project state (STATE below) and secrets are never
touched. A base file the project edited is replaced too, and its edited version is kept next to it as
<file>.upgrade-bak so the edit can be merged back; a TEST_COMMAND line of the hook survives the replacement.
Without --apply nothing is written (dry run).

A project installed from the old layout (everything under .claude/, a CLAUDE.md that imports AGENTS.md,
docs/architecture.md) is first moved to the current one: content goes to .agents/, .claude/ keeps only
settings and links, CLAUDE.md goes away, the architecture file moves to the root (UPGRADE_MIGRATED lines).

A project installed by profile (.agents/profile.json, see wizard/apply.py) gets only the files of its core and
chosen modules: files of other modules are not added. Its .claude/settings.json and .agents/skills/INDEX.md are
generated from the profile; the generated version replaces the project's one when the project did not edit it
(its hash is the one recorded at install), otherwise it is REPLACED with a backup like any edited base file.

Markers (one per line): UPGRADE_ADDED, UPGRADE_UPDATED (was an older base version), UPGRADE_REPLACED (edited
locally, backup written), UPGRADE_KEPT (project state or secrets), UPGRADE_SUMMARY.
"""
import hashlib, os, re, shutil, subprocess, sys, tempfile
from pathlib import Path

# Project state: filled in by the project, so a difference from the template is expected and not a conflict.
STATE = (
    "AGENTS.md", "NOTES.md", "VISION.md", "MISSION.md", "PRIOR_ART.md", "README.md", "DESIGN.md", "ARCHITECTURE.md",
    ".gitignore", "docs/", "harness/harness.config.json", "harness/floor.json", "harness/mutations/", "qa/", "traces/",
    ".agents/protected-paths.json", ".agents/refinements.md", ".agents/skill-audits/ledger.jsonl",
    ".claude/settings.local.json", ".env",
)
# Old layout -> current one: folders that moved from .claude/ to .agents/, and single files that moved.
MOVED_DIRS = ("agents", "hooks", "rules", "scripts", "templates", "skill-audits", "skills")
MOVED_FILES = {".claude/refinements.md": ".agents/refinements.md",
               ".claude/protected-paths.json": ".agents/protected-paths.json",
               ".claude/protected-paths.example.json": ".agents/protected-paths.example.json",
               "docs/architecture.md": "ARCHITECTURE.md"}


# The project's own files keep their content, but the paths they name moved with the layout.
REFS = ((re.compile(r"\.claude/commands/([a-z-]+)\.md"), r".agents/skills/\1/SKILL.md"),
        (re.compile(r"\.claude/(%s|protected-paths|refinements\.md)" % "|".join(MOVED_DIRS)), r".agents/\1"),
        (re.compile(r"\.claude/commands"), ".agents/commands"),
        (re.compile(r"docs/architecture\.md"), "ARCHITECTURE.md"))
REF_FILES = ("AGENTS.md", "NOTES.md", "MISSION.md", "README.md", "ARCHITECTURE.md", "harness/harness.config.json",
             ".agents/protected-paths.json", ".agents/refinements.md")


def rewrite_refs(proj):
    """Point the project's own documents at the new paths. Returns the files changed."""
    files = [proj / rel for rel in REF_FILES] + sorted((proj / "docs").glob("*.md"))
    changed = []
    for f in files:
        if not f.is_file() or f.is_symlink():
            continue
        try:
            text = f.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        new = text
        for rx, to in REFS:
            new = rx.sub(to, new)
        if new != text:
            f.write_text(new, encoding="utf-8")
            changed.append(f.relative_to(proj).as_posix())
    return changed


def current_path(rel):
    """Where a file of an older base lives now."""
    if rel in MOVED_FILES:
        return MOVED_FILES[rel]
    m = re.match(r"\.claude/(%s)/(.+)$" % "|".join(MOVED_DIRS), rel)
    if m:
        return ".agents/%s/%s" % (m.group(1), m.group(2))
    m = re.match(r"\.claude/commands/([\w-]+)\.md$", rel)
    return ".agents/skills/%s/SKILL.md" % m.group(1) if m else rel


def git(base, *args):
    p = subprocess.run(["git", "-C", str(base), *args], capture_output=True, text=True)
    if p.returncode:
        sys.exit("UPGRADE_ERROR: git %s: %s" % (" ".join(args[:2]), p.stderr.strip()[:200]))
    return p.stdout


def history(base):
    """{path under template/: set of every blob id that file ever had in the base}"""
    out = git(base, "log", "--raw", "--no-abbrev", "--no-renames", "--format=", "--", "template")
    seen = {}
    for m in re.finditer(r"^:\d+ \d+ [0-9a-f]+ ([0-9a-f]{40}) [AMT]\ttemplate/(.+)$", out, re.M):
        seen.setdefault(m.group(2), set()).add(m.group(1))
        seen.setdefault(current_path(m.group(2)), set()).add(m.group(1))
    return seen


def tree(base):
    """{path under template/: blob id} of the committed base"""
    out = git(base, "ls-tree", "-r", "-z", "HEAD", "template")
    return {path[len("template/"):]: meta.split()[2] for meta, path in (r.split("\t", 1) for r in out.split("\0") if r)}


def blob_id(path):
    """The id git would give this file (a symlink counts as its target text)."""
    if path.is_dir() and not path.is_symlink():
        return ""  # a folder where the base has a file or a link: never "the same"
    data = os.readlink(path).encode() if path.is_symlink() else path.read_bytes()
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def put(src, dst):
    if dst.is_symlink() or dst.exists():
        dst.unlink()
    if src.is_symlink():
        os.symlink(os.readlink(src), dst)
    else:
        shutil.copy2(src, dst)


def migrate(base, proj, seen):
    """Move an old-layout project to the current layout. Returns the lines to report."""
    done = []
    for name in MOVED_DIRS:
        old = proj / ".claude" / name
        if old.is_symlink() or not old.is_dir():
            continue
        new = proj / ".agents" / name
        new.mkdir(parents=True, exist_ok=True)
        for child in sorted(old.iterdir()):
            if child.is_symlink():
                child.unlink()  # the old lavish link pointed into .agents/skills
            elif not (new / child.name).exists():
                shutil.move(str(child), str(new / child.name))
        if any(old.iterdir()):
            old.rename(old.with_name(name + ".upgrade-bak"))
            done.append(".claude/%s -> .agents/%s (what was already there is kept in .claude/%s.upgrade-bak)" % (name, name, name))
        else:
            old.rmdir()
            done.append(".claude/%s -> .agents/%s" % (name, name))
    for old_rel, new_rel in MOVED_FILES.items():
        old, new = proj / old_rel, proj / new_rel
        if old.is_file() and not new.exists():
            new.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(old), str(new))
            done.append("%s -> %s" % (old_rel, new_rel))
    commands = proj / ".claude" / "commands"
    if commands.is_dir():
        for f in sorted(commands.glob("*.md")):
            if (base / "template/.agents/commands" / f.name).exists():
                f.unlink()
                done.append(".claude/commands/%s removed (now .agents/commands/%s)" % (f.name, f.name))
        if not any(commands.iterdir()):
            commands.rmdir()
    claude_md = proj / "CLAUDE.md"
    if claude_md.is_file() and (proj / "AGENTS.md").is_file():
        if blob_id(claude_md) in seen.get("CLAUDE.md", ()):
            claude_md.unlink()
            done.append("CLAUDE.md removed (rules live in AGENTS.md only)")
        else:
            claude_md.rename(proj / "CLAUDE.md.upgrade-bak")
            done.append("CLAUDE.md -> CLAUDE.md.upgrade-bak (it had your own text: move it into AGENTS.md, then delete the backup)")
    for rel in rewrite_refs(proj):
        done.append("%s: paths inside now name .agents/ and ARCHITECTURE.md" % rel)
    return done


def needs_migration(proj):
    return any((proj / ".claude" / n).is_dir() and not (proj / ".claude" / n).is_symlink() for n in MOVED_DIRS) \
        or (proj / "CLAUDE.md").is_file() or (proj / ".claude" / "commands").is_dir()


def is_state(rel):
    return any(rel == s or (s.endswith("/") and rel.startswith(s)) for s in STATE)


def profile_view(base, proj):
    """(paths not to add, {generated path: bytes}, {path: hash generated at install}) or None without a profile"""
    if not (proj / ".agents" / "profile.json").is_file():
        return None
    sys.path.insert(0, str(base / "wizard"))
    import apply as wizard
    return wizard.upgrade_view(proj, wizard.load_catalog(base / "wizard" / "catalog.json"))


def plan(base, proj, seen, view=None):
    excluded, rendered, generated = view or (set(), {}, {})
    rows = []
    for rel, want in sorted(tree(base).items()):
        if rel in excluded:
            continue
        mine = proj / rel
        if not (mine.exists() or mine.is_symlink()):
            rows.append(("ADDED", rel))
            continue
        have = blob_id(mine)
        if rel in rendered:
            data = rendered[rel]
            want = hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()
        if have == want:
            rows.append(("SAME", rel))
        elif rel in rendered:
            rows.append(("UPDATED" if have == generated.get(rel) else "REPLACED", rel))
        elif have in seen.get(rel, ()):
            rows.append(("UPDATED", rel))
        elif is_state(rel):
            rows.append(("KEPT", rel))
        else:
            rows.append(("REPLACED", rel))
    return rows


def main(argv):
    apply = "--apply" in argv
    args = [a for a in argv if a != "--apply"]
    if len(args) != 2:
        sys.exit(__doc__)
    base, proj = Path(args[0]).resolve(), Path(args[1]).resolve()
    if not (base / ".git").exists():
        sys.exit("UPGRADE_ERROR: the base at %s is not a git clone, so older file versions cannot be recognised" % base)
    if not (proj / "AGENTS.md").is_file() and not (proj / ".claude").is_dir():
        sys.exit("UPGRADE_ERROR: %s does not look like an installed project (no AGENTS.md, no .claude)" % proj)
    seen = history(base)
    target = proj
    if needs_migration(proj):
        if not apply:  # a dry run never writes: the move is rehearsed on a copy
            target = Path(tempfile.mkdtemp()) / "proj"
            shutil.copytree(proj, target, symlinks=True,
                            ignore=shutil.ignore_patterns(".git", "node_modules", ".venv", "dist", "target", "graft"))
        for line in migrate(base, target, seen):
            print("UPGRADE_MIGRATED " + line)
    view = profile_view(base, proj)
    rendered = view[1] if view else {}
    rows = plan(base, target, seen, view)
    for kind, rel in rows:
        if kind == "SAME":
            continue
        src = base / "template" / rel
        if apply and rel in rendered:
            mine = proj / rel
            if kind == "REPLACED":
                put(mine, Path(str(mine) + ".upgrade-bak"))
            mine.parent.mkdir(parents=True, exist_ok=True)
            if mine.is_symlink():
                mine.unlink()
            mine.write_bytes(rendered[rel])
            sys.modules["apply"].remember_generated(proj, rel, rendered[rel])
        elif apply and kind in ("ADDED", "UPDATED"):
            (proj / rel).parent.mkdir(parents=True, exist_ok=True)
            put(src, proj / rel)
        elif apply and kind == "REPLACED":
            mine = proj / rel
            local = mine.read_text(errors="ignore") if not mine.is_symlink() else ""
            put(mine, Path(str(mine) + ".upgrade-bak"))
            put(src, mine)
            keep = re.search(r'^TEST_COMMAND = ".*"$', local, re.M)
            if keep and re.search(r'^TEST_COMMAND = ".*"$', mine.read_text(), re.M):
                mine.write_text(re.sub(r'^TEST_COMMAND = ".*"$', lambda _: keep.group(0), mine.read_text(), count=1, flags=re.M))
        print("UPGRADE_%s %s" % (kind, rel))
    count = {k: sum(1 for kind, _ in rows if kind == k) for k in ("ADDED", "UPDATED", "REPLACED", "KEPT", "SAME")}
    print("UPGRADE_SUMMARY " + " ".join("%s=%d" % (k.lower(), v) for k, v in count.items()))
    if not apply:
        print("UPGRADE_DRY_RUN nothing written; repeat with --apply")
    elif count["REPLACED"]:
        print("UPGRADE_NEXT each replaced file has your version in <file>.upgrade-bak: merge back what you still need, "
              "then delete the backups (do not commit them)")


if __name__ == "__main__":
    main(sys.argv[1:])
