"""Comprehensive static code audit scanner for TeacherCopilot-AI.

Checks:
1. Monorepo source file line-count guard (AGENTS.md: warn >= 800, violation > 1000)
   across Web / Android / iOS / Backend / Services / Scripts.
2. Python AST checks on server/app, services, scripts, run.py (and optionally server/tests):
   - SYNTAX: syntax errors
   - PROTECTED_IMPORT: cross-module `from x import _private`
   - UNREACHABLE: dead statements after return/raise/break/continue
   - UNUSED_LOCAL: dead local variable assignments
   - REDUNDANT_PAREN: redundant parentheses in `if (...)` / `elif (...)` / `while (...)`
   - SHADOW_OUTER: nested function variables shadowing outer scope (ignoring `nonlocal`/`global`)
   - BROAD_EXCEPT: informational count of `except Exception:` blocks

Usage:
  python scripts/static_audit.py
  python scripts/static_audit.py --strict
  python scripts/static_audit.py --include-tests --show-broad-except
"""

from __future__ import annotations

import argparse
import ast
import re
import sys
from collections import defaultdict
from pathlib import Path

DEFAULT_ROOT = Path(__file__).resolve().parents[1]
SKIP_PARTS = {".venv", "__pycache__", "node_modules", ".git", "build", "dist", ".gradle", "DerivedData", "pic"}
SOURCE_EXTS = {".py", ".ts", ".tsx", ".vue", ".kt", ".swift"}
LINE_WARN_THRESHOLD = 800
LINE_VIOLATION_THRESHOLD = 1000

_REDUNDANT_PAREN_RE = re.compile(r"^\s*(?:if|elif|while)\s+\([^()]*\)\s*:\s*$")
_STRICT_FAIL_CATEGORIES = frozenset(
    {"SYNTAX", "UNREACHABLE", "UNUSED_LOCAL", "PROTECTED_IMPORT", "LINE_LIMIT_VIOLATION"}
)


def iter_py_files(root: Path, skip_tests: bool = False) -> list[Path]:
    files: list[Path] = []
    for path in sorted(root.rglob("*.py")):
        if set(path.parts) & SKIP_PARTS:
            continue
        rel = str(path.relative_to(root)).replace("\\", "/")
        if skip_tests and rel.startswith("server/tests/"):
            continue
        files.append(path)
    return files


def scan_line_limits(root: Path) -> list[tuple[str, int, str]]:
    findings: list[tuple[str, int, str]] = []
    roots = [
        root / "server" / "app",
        root / "services",
        root / "scripts",
        root / "apps" / "web" / "src",
        root / "apps" / "android",
        root / "apps" / "ios",
    ]
    for base in roots:
        if not base.exists():
            continue
        for path in sorted(base.rglob("*")):
            if not path.is_file() or path.suffix not in SOURCE_EXTS or (set(path.parts) & SKIP_PARTS):
                continue
            line_count = len(path.read_text(encoding="utf-8", errors="ignore").splitlines())
            rel = str(path.relative_to(root)).replace("\\", "/")
            if line_count > LINE_VIOLATION_THRESHOLD:
                findings.append(("LINE_LIMIT_VIOLATION", line_count, f"{rel}: {line_count} lines (> {LINE_VIOLATION_THRESHOLD})"))
            elif line_count >= LINE_WARN_THRESHOLD:
                findings.append(("LINE_LIMIT_WARN", line_count, f"{rel}: {line_count} lines (>= {LINE_WARN_THRESHOLD})"))
    return findings


def scan_py_file(path: Path, root: Path) -> list[tuple[str, int, str]]:
    rel = str(path.relative_to(root)).replace("\\", "/")
    is_test_file = rel.startswith("server/tests/")
    src = path.read_text(encoding="utf-8", errors="ignore")
    lines = src.splitlines()
    findings: list[tuple[str, int, str]] = []

    try:
        tree = ast.parse(src, filename=rel)
    except SyntaxError as exc:
        return [("SYNTAX", exc.lineno or 1, f"{rel}:{exc.lineno or 1} {exc.msg}")]

    # 1. Protected member imports
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            for alias in node.names:
                if alias.name.startswith("_") and not alias.name.startswith("__"):
                    cat = "TEST_PROTECTED_IMPORT" if is_test_file else "PROTECTED_IMPORT"
                    findings.append(
                        (cat, node.lineno, f"{rel}:{node.lineno} imports protected '{alias.name}' from '{node.module}'")
                    )

    # 2. Unreachable code after return/raise/break/continue
    def check_stmts(stmts: list[ast.stmt]) -> None:
        terminated = False
        for stmt in stmts:
            if terminated:
                findings.append(("UNREACHABLE", stmt.lineno, f"{rel}:{stmt.lineno} unreachable {type(stmt).__name__}"))
                break
            if isinstance(stmt, (ast.Return, ast.Raise, ast.Break, ast.Continue)):
                terminated = True
        for stmt in stmts:
            for field in ("body", "orelse", "finalbody"):
                sub = getattr(stmt, field, None)
                if isinstance(sub, list) and sub and isinstance(sub[0], ast.stmt):
                    check_stmts(sub)
            if isinstance(stmt, ast.Try):
                for handler in stmt.handlers:
                    check_stmts(handler.body)

    check_stmts(tree.body)

    # 3. Redundant parentheses in if/elif/while statements
    for lineno, line in enumerate(lines, 1):
        if _REDUNDANT_PAREN_RE.match(line) and " and " not in line and " or " not in line:
            findings.append(("REDUNDANT_PAREN", lineno, f"{rel}:{lineno} {line.strip()}"))

    # 4. Unused locals & outer-scope shadowing in nested functions
    def check_function(fn: ast.FunctionDef | ast.AsyncFunctionDef, outer_names: set[str]) -> None:
        local_stores: dict[str, int] = {}
        declared_nonlocal_or_global: set[str] = set()
        param_names: set[str] = {a.arg for a in fn.args.args + fn.args.kwonlyargs + fn.args.posonlyargs}
        if fn.args.vararg:
            param_names.add(fn.args.vararg.arg)
        if fn.args.kwarg:
            param_names.add(fn.args.kwarg.arg)

        def collect_direct_nodes(stmt_list: list[ast.stmt]) -> None:
            for stmt in stmt_list:
                if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    check_function(stmt, outer_names | param_names | set(local_stores.keys()))
                    continue
                if isinstance(stmt, ast.ClassDef):
                    continue
                if isinstance(stmt, (ast.Nonlocal, ast.Global)):
                    declared_nonlocal_or_global.update(stmt.names)
                    continue

                stack: list[ast.AST] = [stmt]
                while stack:
                    cur = stack.pop()
                    if isinstance(cur, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and cur is not stmt:
                        if isinstance(cur, (ast.FunctionDef, ast.AsyncFunctionDef)):
                            check_function(cur, outer_names | param_names | set(local_stores.keys()))
                        continue
                    if isinstance(cur, (ast.Nonlocal, ast.Global)):
                        declared_nonlocal_or_global.update(cur.names)
                    elif isinstance(cur, ast.Name) and isinstance(cur.ctx, ast.Store):
                        if not cur.id.startswith("_"):
                            local_stores.setdefault(cur.id, cur.lineno)
                    elif isinstance(cur, ast.ExceptHandler) and cur.name:
                        if cur.name in outer_names:
                            findings.append(
                                ("SHADOW_OUTER", cur.lineno, f"{rel}:{cur.lineno} except '{cur.name}' shadows outer name")
                            )
                        local_stores.setdefault(cur.name, cur.lineno)
                    stack.extend(ast.iter_child_nodes(cur))

        collect_direct_nodes(fn.body)

        all_loads_in_subtree = {
            sub.id for sub in ast.walk(fn) if isinstance(sub, ast.Name) and isinstance(sub.ctx, ast.Load)
        }
        for name, var_line in local_stores.items():
            if name in declared_nonlocal_or_global:
                continue
            if name not in all_loads_in_subtree and name not in param_names:
                findings.append(("UNUSED_LOCAL", var_line, f"{rel}:{var_line} unused local '{name}' in {fn.name}()"))

        if outer_names:
            for name, var_line in local_stores.items():
                if name in outer_names and name not in param_names and name not in declared_nonlocal_or_global:
                    findings.append(
                        ("SHADOW_OUTER", var_line, f"{rel}:{var_line} '{name}' in {fn.name}() shadows outer scope")
                    )

    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            check_function(node, set())
        elif isinstance(node, ast.ClassDef):
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    check_function(item, set())

    # 5. Broad except Exception (informational)
    for node in ast.walk(tree):
        if isinstance(node, ast.ExceptHandler):
            if node.type is None or (isinstance(node.type, ast.Name) and node.type.id == "Exception"):
                findings.append(("BROAD_EXCEPT", node.lineno, f"{rel}:{node.lineno} broad except"))

    return findings


def main() -> int:
    parser = argparse.ArgumentParser(description="TeacherCopilot-AI static code audit scanner")
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT, help="Repository root directory")
    parser.add_argument("--no-tests", action="store_true", help="Exclude server/tests from Python AST scan")
    parser.add_argument("--show-broad-except", action="store_true", help="Print individual broad except locations")
    parser.add_argument("--strict", action="store_true", help="Exit 1 if any high-severity issue is found")
    args = parser.parse_args()

    root = args.root.resolve()
    by_cat: dict[str, list[str]] = defaultdict(list)

    for cat, _line, msg in scan_line_limits(root):
        by_cat[cat].append(msg)

    py_files = iter_py_files(root, skip_tests=args.no_tests)
    for py_file in py_files:
        for cat, _line, msg in scan_py_file(py_file, root):
            by_cat[cat].append(msg)

    for cat in sorted(by_cat.keys()):
        items = by_cat[cat]
        if cat == "BROAD_EXCEPT" and not args.show_broad_except:
            print(f"\n=== {cat} ({len(items)}, pass --show-broad-except to list) ===")
            continue
        print(f"\n=== {cat} ({len(items)}) ===")
        for item in items[:50]:
            print(" ", item)
        if len(items) > 50:
            print(f"  ... and {len(items) - 50} more")

    strict_hits = sum(len(by_cat.get(c, [])) for c in _STRICT_FAIL_CATEGORIES)
    print(f"\nScanned {len(py_files)} Python files | STRICT issues: {strict_hits} | TOTAL findings: {sum(len(v) for v in by_cat.values())}")
    return 1 if (args.strict and strict_hits > 0) else 0


if __name__ == "__main__":
    sys.exit(main())
