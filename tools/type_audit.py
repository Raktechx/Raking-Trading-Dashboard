"""Report missing public API annotations/docstrings; informational during migration."""
from __future__ import annotations

import argparse
import ast
from pathlib import Path


def public_gaps(path: Path) -> tuple[int, list[str]]:
    """Inspect module functions and public class methods without importing the module."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    entries = [(n.name, n) for n in tree.body
               if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and not n.name.startswith("_")]
    for cls in (n for n in tree.body if isinstance(n, ast.ClassDef) and not n.name.startswith("_")):
        entries.extend((f"{cls.name}.{n.name}", n) for n in cls.body
                       if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and not n.name.startswith("_"))
    missing = []
    for name, fn in entries:
        args = [*fn.args.posonlyargs, *fn.args.args, *fn.args.kwonlyargs]
        args.extend(arg for arg in (fn.args.vararg, fn.args.kwarg) if arg is not None)
        gaps = [a.arg for a in args if a.arg not in {"self", "cls"} and a.annotation is None]
        if fn.returns is None:
            gaps.append("return")
        if ast.get_docstring(fn) is None:
            gaps.append("docstring")
        if gaps:
            missing.append(f"{name}: {', '.join(gaps)}")
    return len(entries), missing


def main() -> None:
    """Print a deterministic inventory of remaining public API gaps."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, nargs="?", default=Path("raking"))
    args = parser.parse_args()
    paths = sorted(args.directory.glob("*.py"))
    if not paths:
        parser.error("no Python modules found")
    total = missing = 0
    for path in paths:
        count, gaps = public_gaps(path)
        total += count
        missing += len(gaps)
        if gaps:
            print(path.name)
            for gap in gaps:
                print(f"  {gap}")
    print(f"Documented and annotated public callable signatures: {total - missing}/{total}; remaining: {missing}")


if __name__ == "__main__":
    main()
