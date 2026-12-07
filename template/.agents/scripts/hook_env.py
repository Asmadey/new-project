"""Environment for running a project command from a hook (used by hooks authored with `hooks-create`).

A hook runs under `uv run` in an ephemeral venv. This returns os.environ with that venv removed
and the PROJECT's own venv (.venv or venv) first on PATH."""
import os
from pathlib import Path


def project_env(project_root: Path) -> dict:
    env = os.environ.copy()
    ephemeral = env.pop("VIRTUAL_ENV", None)
    parts = env.get("PATH", "").split(os.pathsep)
    if ephemeral:
        drop = {os.path.join(ephemeral, "Scripts"), os.path.join(ephemeral, "bin")}
        parts = [p for p in parts if p not in drop]
    for candidate in (".venv", "venv"):
        for bindir in ("Scripts", "bin"):
            venv_bin = project_root / candidate / bindir
            if venv_bin.is_dir():
                env["VIRTUAL_ENV"] = str(project_root / candidate)
                parts.insert(0, str(venv_bin))
                env["PATH"] = os.pathsep.join(parts)
                return env
    env["PATH"] = os.pathsep.join(parts)
    return env
