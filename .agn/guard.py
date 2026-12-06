"""Track immutable specs/runner and independently reviewed acceptance gates."""
import hashlib
import json
import sys
from pathlib import Path

root = Path.cwd()
BASE = ["AGENTS.md", "PRODUCT_PLAN.md", "ACCEPTANCE_CRITERIA.md",
        "README_START_HERE.md", "START_PROMPT.md", "run-codex.sh", ".gitignore",
        ".agn/guard.py", ".agn/route.py", ".agn/publish.py", ".agn/review-schema.json",
        "research/guarantee_network_sim.py", ".agn/prompts"]
GATE = ["scripts/verify.sh", "tests/acceptance"]


def inventory(kind):
    paths = BASE if kind == "base" else GATE
    result = {}
    for entry in paths:
        folder = root / entry
        if not folder.exists() or folder.is_symlink():
            raise ValueError(f"Missing or symlinked protected path: {entry}")
        files = sorted(p for p in folder.rglob("*") if p.is_file() or p.is_symlink()) if folder.is_dir() else [folder]
        if not files:
            raise ValueError(f"No protected files in {entry}")
        for path in files:
            if path.is_symlink() or not path.is_file():
                raise ValueError(f"Invalid protected path: {path}")
            if "__pycache__" in path.parts or path.suffix == ".pyc":
                continue
            result[path.relative_to(root).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    return result


def main():
    operation, kind, filename = sys.argv[1:]
    manifest = Path(filename)
    current = inventory(kind)
    if operation == "freeze":
        if manifest.exists():
            raise ValueError("Refusing to overwrite an existing manifest")
        manifest.write_text(json.dumps(current, sort_keys=True, indent=2) + "\n")
    elif operation == "check":
        original = json.loads(manifest.read_text())
        changed = sorted(k for k in set(current) | set(original) if current.get(k) != original.get(k))
        if changed:
            raise ValueError("Protected files changed: " + ", ".join(changed))
    else:
        raise ValueError("Unknown operation")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"GUARD FAILED: {exc}", file=sys.stderr)
        sys.exit(1)
