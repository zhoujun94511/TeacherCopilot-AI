#!/usr/bin/env python3
"""Cross-platform i18n static checker for TeacherCopilot-AI (Web / Android / iOS / Backend).

Checks i18n coverage across the full monorepo:
  1. Web (.vue / .ts): flags hardcoded CJK strings not wrapped in L(...) / t(...) / isEnglish branches.
  2. Android (.kt): flags hardcoded CJK UI strings not wrapped in tr(...) / isEnglish branches.
  3. iOS (.swift): flags hardcoded CJK UI strings not wrapped in L(...) / isEnglish branches.
  4. Backend (server/app): AST-verifies every `AppError(code, ...)` and `ok_response(..., message)`
     has a matching English translation in `server/app/core/i18n.py`.

Usage:
  python scripts/check_i18n.py           # full report (exit 1 if any violations)
  python scripts/check_i18n.py --summary # compact per-file counts
"""

from __future__ import annotations

import argparse
import ast
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CJK_RE = re.compile(r"[\u4e00-\u9fff]")

SAFE_LINE_PATTERNS = [
    re.compile(r"^\s*(//|/\*|\*|<!--|#)"),
    re.compile(r"\b[Lt]\s*\("),
    re.compile(r"\btr\s*\("),
    re.compile(r"locale(\.value)?\s*(===|==|!==|!=)\s*['\"](en-US|zh-CN)['\"]"),
    re.compile(r"appLocale\s*==\s*AppLocale\.(EN|ZH)"),
    re.compile(r"\bisEnglish\b|\bisEN\b"),
    re.compile(r"aria-label=\"切换界面语言"),
    re.compile(r"['\"]简中['\"]|['\"]简体中文|['\"]中文['\"]"),
    re.compile(r"DEFAULT_SUBJECTS|GRADE_LEVELS|RESOURCE_CATEGORIES"),
    re.compile(r"^\s*\[\s*['\"][^'\"]*[\u4e00-\u9fff][^'\"]*['\"]\s*,\s*['\"][A-Za-z0-9 ]+['\"]"),
    re.compile(r"^\s*(SYSTEM|LIGHT|DARK|PRESENT|ABSENT|LATE|LEAVE|EARLY_LEAVE)\(\""),
    re.compile(r"console\.(log|warn|error)|logger\.|Log\."),
    re.compile(r"raw\.includes\('通义'\)"),
]

CONTEXT_GUARD_RE = re.compile(
    r"(\b[Lt]\s*\(|\btr\s*\(|\bisEnglish\b|\bisEN\b|locale(\.value)?\s*===|localeRaw\s*==|appLocale\s*==\s*AppLocale\.EN|public var labelZh)"
)


def _is_safe_line(lines: list[str], idx: int) -> bool:
    line = lines[idx]
    if any(p.search(line) for p in SAFE_LINE_PATTERNS):
        return True
    # Allow multi-line L(...) / tr(...) / isEnglish ? ... : ... / v-if="isEnglish" / v-else blocks
    window = "\n".join(lines[max(0, idx - 12) : idx + 1])
    if CONTEXT_GUARD_RE.search(window):
        return True
    return False


def scan_web() -> list[tuple[Path, int, str]]:
    findings: list[tuple[Path, int, str]] = []
    web_src = ROOT / "apps/web/src"
    for path in sorted(web_src.rglob("*")):
        if path.suffix not in (".vue", ".ts"):
            continue
        if "i18n/locales" in path.as_posix() or "__tests__" in path.as_posix():
            continue
        lines = path.read_text(encoding="utf-8").splitlines()
        in_style = False
        for idx, line in enumerate(lines):
            stripped = line.strip()
            if stripped.startswith("<style"):
                in_style = True
            if in_style:
                if stripped.startswith("</style"):
                    in_style = False
                continue
            if not CJK_RE.search(line):
                continue
            if _is_safe_line(lines, idx):
                continue
            if re.search(r"(subject|category):\s*['\"]", line):
                continue
            findings.append((path.relative_to(ROOT), idx + 1, stripped[:120]))
    return findings


def scan_android() -> list[tuple[Path, int, str]]:
    findings: list[tuple[Path, int, str]] = []
    android_root = ROOT / "apps/android"
    for path in sorted(android_root.rglob("*.kt")):
        if "/test/" in path.as_posix() or "/androidTest/" in path.as_posix() or path.name == "AppI18n.kt":
            continue
        lines = path.read_text(encoding="utf-8").splitlines()
        for idx, line in enumerate(lines):
            stripped = line.strip()
            if not CJK_RE.search(line):
                continue
            if _is_safe_line(lines, idx):
                continue
            findings.append((path.relative_to(ROOT), idx + 1, stripped[:120]))
    return findings


def scan_ios() -> list[tuple[Path, int, str]]:
    findings: list[tuple[Path, int, str]] = []
    ios_root = ROOT / "apps/ios"
    for path in sorted(ios_root.rglob("*.swift")):
        if "/Tests/" in path.as_posix() or "DerivedData" in path.as_posix():
            continue
        lines = path.read_text(encoding="utf-8").splitlines()
        for idx, line in enumerate(lines):
            stripped = line.strip()
            if not CJK_RE.search(line):
                continue
            if _is_safe_line(lines, idx):
                continue
            findings.append((path.relative_to(ROOT), idx + 1, stripped[:120]))
    return findings


def check_backend_i18n() -> list[str]:
    issues: list[str] = []
    i18n_file = ROOT / "server/app/core/i18n.py"
    if not i18n_file.exists():
        return ["Missing server/app/core/i18n.py (Accept-Language backend message translator)"]

    main_file = (ROOT / "server/app/main.py").read_text(encoding="utf-8")
    if "Accept-Language" not in main_file and "set_request_locale" not in main_file:
        issues.append("server/app/main.py does not bind Accept-Language middleware")

    exc_file = (ROOT / "server/app/core/exceptions.py").read_text(encoding="utf-8")
    if "translate_message" not in exc_file:
        issues.append("server/app/core/exceptions.py does not localize AppError/ok_response")

    # Import i18n module dictionaries via AST literal_eval to verify 100% coverage
    i18n_tree = ast.parse(i18n_file.read_text(encoding="utf-8"))
    en_codes: set[str] = set()
    en_msgs: set[str] = set()
    for node in i18n_tree.body:
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            value_node = node.value
            if value_node is None:
                continue
            if node.target.id == "_EN_ERROR_CODES":
                en_codes = set(ast.literal_eval(value_node).keys())
            elif node.target.id == "_EN_MESSAGE_MAP":
                en_msgs = set(ast.literal_eval(value_node).keys())

    used_codes: set[str] = set()
    used_cjk_msgs: set[str] = set()
    for py_path in sorted((ROOT / "server/app").rglob("*.py")):
        tree = ast.parse(py_path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Name):
                continue
            if node.func.id == "AppError" and node.args:
                first_arg = node.args[0]
                if isinstance(first_arg, ast.Constant) and isinstance(first_arg.value, str):
                    used_codes.add(first_arg.value)
            elif node.func.id == "ok_response":
                msg_val: str | None = None
                if len(node.args) >= 2:
                    second_arg = node.args[1]
                    if isinstance(second_arg, ast.Constant) and isinstance(second_arg.value, str):
                        msg_val = second_arg.value
                for kw in node.keywords:
                    kw_val = kw.value
                    if kw.arg == "message" and isinstance(kw_val, ast.Constant) and isinstance(kw_val.value, str):
                        msg_val = kw_val.value
                if msg_val and CJK_RE.search(msg_val):
                    used_cjk_msgs.add(msg_val)

    for code in sorted(used_codes - en_codes):
        issues.append(f"AppError code missing from _EN_ERROR_CODES: {code}")
    for msg in sorted(used_cjk_msgs - en_msgs):
        issues.append(f"ok_response message missing from _EN_MESSAGE_MAP: {msg}")
    return issues


def check_official_resource_standards() -> list[str]:
    """Enforce official platform localization files (no inline tr()/L() helpers) and ZH/EN key parity."""
    from xml.etree import ElementTree

    issues: list[str] = []

    # 1. Ban inline tr() in Android Kotlin
    for kt in sorted((ROOT / "apps/android/app/src/main/kotlin").rglob("*.kt")):
        txt = kt.read_text(encoding="utf-8", errors="ignore")
        if re.search(r"(?<![A-Za-z0-9_])(?:AppI18n\.)?tr\s*\(", txt):
            issues.append(f"Android inline tr() forbidden (use res/values/strings.xml): {kt.relative_to(ROOT)}")

    # 2. Ban inline L() in iOS Swift
    for sw in sorted((ROOT / "apps/ios/TeacherCopilot").rglob("*.swift")):
        txt = sw.read_text(encoding="utf-8", errors="ignore")
        if re.search(r"(?<![A-Za-z0-9_])L\s*\(", txt):
            issues.append(f"iOS inline L() forbidden (use Localizable.strings + L10n): {sw.relative_to(ROOT)}")

    # 3. Ban inline L() in Web Vue/TS
    for wf in sorted((ROOT / "apps/web/src").rglob("*")):
        if wf.suffix not in (".vue", ".ts") or "/i18n/" in str(wf).replace("\\", "/"):
            continue
        txt = wf.read_text(encoding="utf-8", errors="ignore")
        if re.search(r"(?<![A-Za-z0-9_$.])L\s*\(", txt):
            issues.append(f"Web inline L() forbidden (use zh-CN.ts/en-US.ts + t()): {wf.relative_to(ROOT)}")

    # 4. Android strings.xml ZH/EN parity
    zh_xml = {el.attrib["name"] for el in ElementTree.parse(ROOT / "apps/android/app/src/main/res/values/strings.xml").getroot().findall("string")}
    en_xml = {el.attrib["name"] for el in ElementTree.parse(ROOT / "apps/android/app/src/main/res/values-en/strings.xml").getroot().findall("string")}
    for k in sorted(zh_xml - en_xml):
        issues.append(f"Android values-en/strings.xml missing key: {k}")
    for k in sorted(en_xml - zh_xml):
        issues.append(f"Android values/strings.xml missing key: {k}")

    # 5. iOS Localizable.strings ZH/EN parity
    def parse_ios_strings(p: Path) -> set[str]:
        keys: set[str] = set()
        for line in p.read_text(encoding="utf-8").splitlines():
            m = re.match(r'^\s*"([^"]+)"\s*=', line)
            if m:
                keys.add(m.group(1))
        return keys

    zh_ios = parse_ios_strings(ROOT / "apps/ios/TeacherCopilot/Resources/zh-Hans.lproj/Localizable.strings")
    en_ios = parse_ios_strings(ROOT / "apps/ios/TeacherCopilot/Resources/en.lproj/Localizable.strings")
    for k in sorted(zh_ios - en_ios):
        issues.append(f"iOS en.lproj/Localizable.strings missing key: {k}")
    for k in sorted(en_ios - zh_ios):
        issues.append(f"iOS zh-Hans.lproj/Localizable.strings missing key: {k}")

    # 6. Web zh-CN-pages.ts / en-US-pages.ts parity
    def parse_ts_keys(p: Path) -> set[str]:
        return set(re.findall(r"^\s+([A-Za-z0-9_]+):", p.read_text(encoding="utf-8"), flags=re.M))

    zh_web = parse_ts_keys(ROOT / "apps/web/src/i18n/locales/zh-CN-pages.ts")
    en_web = parse_ts_keys(ROOT / "apps/web/src/i18n/locales/en-US-pages.ts")
    for k in sorted(zh_web - en_web):
        issues.append(f"Web en-US-pages.ts missing key: {k}")
    for k in sorted(en_web - zh_web):
        issues.append(f"Web zh-CN-pages.ts missing key: {k}")

    return issues


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--summary", action="store_true", help="Show per-file counts only")
    args = parser.parse_args()

    web_f = scan_web()
    android_f = scan_android()
    ios_f = scan_ios()
    backend_issues = check_backend_i18n()
    standard_issues = check_official_resource_standards()

    def report(label: str, items: list[tuple[Path, int, str]]) -> None:
        print(f"\n[{label}] {len(items)} untranslated CJK line(s)")
        if args.summary:
            counts: dict[str, int] = {}
            for p, _, _ in items:
                counts[str(p)] = counts.get(str(p), 0) + 1
            for k, v in sorted(counts.items(), key=lambda x: -x[1]):
                print(f"  {v:4d}  {k}")
        else:
            for p, ln, txt in items[:60]:
                print(f"  {p}:{ln}  {txt}")
            if len(items) > 60:
                print(f"  ... ({len(items) - 60} more; run with --summary for file breakdown)")

    report("WEB", web_f)
    report("ANDROID", android_f)
    report("IOS", ios_f)

    print(f"\n[BACKEND] {len(backend_issues)} i18n gap(s)")
    for iss in backend_issues:
        print(f"  - {iss}")

    print(f"\n[STANDARDS] {len(standard_issues)} official resource standard issue(s)")
    for iss in standard_issues:
        print(f"  - {iss}")

    total = len(web_f) + len(android_f) + len(ios_f) + len(backend_issues) + len(standard_issues)
    print(f"\nTOTAL i18n issues: {total}")
    return 1 if total > 0 else 0


if __name__ == "__main__":
    sys.exit(main())
