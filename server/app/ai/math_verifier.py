"""Deterministic math & objective-answer equivalence verifier to prevent LLM arithmetic misgrades (False-Green guard)."""
from __future__ import annotations

import ast
import math
import operator
import re
from fractions import Fraction
from typing import Any

try:
    import sympy as _sympy
    from sympy.parsing.sympy_parser import (
        convert_xor,
        implicit_multiplication_application,
        parse_expr,
        standard_transformations,
    )

    _SYMPY_TRANSFORMS = (*standard_transformations, implicit_multiplication_application, convert_xor)
    _HAS_SYMPY = True
except ImportError:
    _sympy = None
    convert_xor = None
    implicit_multiplication_application = None
    parse_expr = None
    standard_transformations = ()
    _SYMPY_TRANSFORMS = ()
    _HAS_SYMPY = False

_OPTION_RE = re.compile(r"^[\s(（【\[]*([A-Fa-f])[\s)）】\].。]*$")
_UNIT_SUFFIX_RE = re.compile(r"(米|厘米|毫米|千米|公里|克|千克|吨|元|角|分|小时|分钟|秒|度|°|人|个|本|天|页|平方厘米|平方米|cm|mm|km|m|kg|g)$")
_PREFIX_RE = re.compile(r"^(?:答|解|答案|所以|得|则|结果)\s*[:：=]?\s*")
_VAR_ASSIGN_RE = re.compile(r"(?:^|[,，;；\s])([a-zA-Z])\s*=\s*([^\s,，;；]+)\s*$")

_SAFE_BIN_OPS: dict[type[ast.operator], Any] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Pow: operator.pow,
}
_SAFE_UNARY_OPS: dict[type[ast.unaryop], Any] = {
    ast.USub: operator.neg,
    ast.UAdd: operator.pos,
}


def _safe_eval_arithmetic(expr: str) -> float | None:
    """Safely evaluate basic arithmetic/fraction expressions without eval()."""
    cleaned = (
        expr.strip()
        .replace("×", "*")
        .replace("÷", "/")
        .replace("−", "-")
        .replace("（", "(")
        .replace("）", ")")
        .replace(" ", "")
    )
    if not cleaned or len(cleaned) > 64:
        return None
    # Convert percentage like 35% -> (35/100)
    cleaned = re.sub(r"(\d+(?:\.\d+)?)%", r"(\1/100)", cleaned)
    if not re.fullmatch(r"[0-9.+\-*/()]+", cleaned):
        return None
    try:
        tree = ast.parse(cleaned, mode="eval")
    except SyntaxError:
        return None

    def _walk(node: ast.AST) -> float:
        if isinstance(node, ast.Expression):
            return _walk(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return float(node.value)
        if isinstance(node, ast.UnaryOp):
            unary_fn = _SAFE_UNARY_OPS.get(type(node.op))
            if unary_fn is not None:
                return float(unary_fn(_walk(node.operand)))
        if isinstance(node, ast.BinOp):
            bin_fn = _SAFE_BIN_OPS.get(type(node.op))
            if bin_fn is not None:
                left = _walk(node.left)
                right = _walk(node.right)
                if isinstance(node.op, ast.Pow) and abs(right) > 12:
                    raise ValueError("exponent too large")
                return float(bin_fn(left, right))
        raise ValueError("unsupported node")

    try:
        val = _walk(tree)
        return val if math.isfinite(val) else None
    except (ValueError, TypeError, ZeroDivisionError, OverflowError):
        return None


def _extract_canonical_numeric(text: str) -> float | None:
    s = _PREFIX_RE.sub("", text.strip())
    if not s:
        return None
    # Handle "2x = 12, 所以 x = 6" -> take final "= value"
    m_var = _VAR_ASSIGN_RE.search(s)
    if m_var:
        s = m_var.group(2)
    elif "=" in s:
        s = s.rsplit("=", 1)[-1].strip()
    s = _UNIT_SUFFIX_RE.sub("", s).strip()
    # Direct fraction like "3/4"
    if re.fullmatch(r"-?\d+/\d+", s):
        try:
            return float(Fraction(s))
        except ZeroDivisionError:
            return None
    return _safe_eval_arithmetic(s)


def _normalize_symbolic_expr(text: str) -> str | None:
    s = _PREFIX_RE.sub("", text.strip())
    if not s or len(s) > 80:
        return None
    m_var = _VAR_ASSIGN_RE.search(s)
    if m_var:
        s = m_var.group(2)
    elif "=" in s:
        s = s.rsplit("=", 1)[-1].strip()
    s = _UNIT_SUFFIX_RE.sub("", s).strip()
    # Reject Chinese prose (subjective answers)
    if re.search(r"[\u4e00-\u9fff]", s):
        return None
    s = (
        s.replace("×", "*")
        .replace("·", "*")
        .replace("÷", "/")
        .replace("−", "-")
        .replace("（", "(")
        .replace("）", ")")
        .replace("π", "pi")
        .replace("√", "sqrt")
    )
    # Only allow safe mathematical characters
    if not re.fullmatch(r"[0-9a-zA-Z_+\-*/^().\s]+", s):
        return None
    return s


_ALLOWED_SYMPY_NAMES = frozenset({"sqrt", "sin", "cos", "tan", "abs", "pi", "e", "ln", "log"})
_IDENT_RE = re.compile(r"[a-zA-Z_][a-zA-Z0-9_]*")
_POW_OP_RE = re.compile(r"\*\*|\^")
_CHAINED_POW_RE = re.compile(r"(?:\*\*|\^)\s*[^+\-*/,]*?(?:\*\*|\^)")
_NUM_EXP_RE = re.compile(r"(?:\*\*|\^)\s*\(?\s*[+-]?\s*(\d+(?:\.\d+)?)")
_MAX_SYMPY_EXPONENT = 12
_MAX_VERIFY_EXPR_LEN = 200


def _has_balanced_parens(expr: str) -> bool:
    depth = 0
    for ch in expr:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth < 0:
                return False
    return depth == 0


def _is_safe_symbolic_expr(expr: str) -> bool:
    if not _has_balanced_parens(expr):
        return False
    for ident in _IDENT_RE.findall(expr):
        if len(ident) == 1 and ident.isalpha():
            continue
        if ident.lower() not in _ALLOWED_SYMPY_NAMES:
            return False
    if len(_POW_OP_RE.findall(expr)) > 3 or _CHAINED_POW_RE.search(expr):
        return False
    for m in _NUM_EXP_RE.finditer(expr):
        try:
            if float(m.group(1)) > _MAX_SYMPY_EXPONENT:
                return False
        except ValueError:
            return False
    return True


def _has_safe_sympy_powers(expr: Any) -> bool:
    for pow_node in expr.atoms(_sympy.Pow):
        exp = pow_node.exp
        if getattr(exp, "is_number", False):
            try:
                val = abs(float(exp.evalf()))
                if not math.isfinite(val) or val > _MAX_SYMPY_EXPONENT:
                    return False
            except Exception:
                return False
    return True


def _verify_symbolic_sympy(sa: str, ta: str) -> str:
    if not _HAS_SYMPY or len(sa) > _MAX_VERIFY_EXPR_LEN or len(ta) > _MAX_VERIFY_EXPR_LEN:
        return "unknown"
    es = _normalize_symbolic_expr(sa)
    et = _normalize_symbolic_expr(ta)
    if not es or not et or not _is_safe_symbolic_expr(es) or not _is_safe_symbolic_expr(et):
        return "unknown"
    try:
        local_dict: dict[str, Any] = {
            "sqrt": _sympy.sqrt,
            "sin": _sympy.sin,
            "cos": _sympy.cos,
            "tan": _sympy.tan,
            "abs": _sympy.Abs,
            "pi": _sympy.pi,
            "e": _sympy.E,
            "E": _sympy.E,
            "ln": _sympy.log,
            "log": _sympy.log,
        }
        expr_s = parse_expr(es, local_dict=local_dict, transformations=_SYMPY_TRANSFORMS, evaluate=False)
        expr_t = parse_expr(et, local_dict=local_dict, transformations=_SYMPY_TRANSFORMS, evaluate=False)
        if not _has_safe_sympy_powers(expr_s) or not _has_safe_sympy_powers(expr_t):
            return "unknown"
        diff = _sympy.simplify(expr_s.doit() - expr_t.doit())
        if diff == 0:
            return "equivalent"
        if getattr(diff, "is_number", False) and hasattr(diff, "evalf"):
            num_val = complex(str(diff.evalf()).replace("I", "j").replace("*", ""))
            return "equivalent" if abs(num_val) <= 1e-4 else "mismatch"
        return "mismatch"
    except Exception:
        return "unknown"


def verify_answer_equivalence(student_answer: str, standard_answer: str) -> str:
    """
    Deterministic check returning:
    - 'equivalent': provably equal (option letter, numeric/fraction, or SymPy algebraic equivalence)
    - 'mismatch': provably different numeric, algebraic, or objective option
    - 'unknown': open-ended / subjective text, defer to LLM + teacher
    """
    sa = (student_answer or "").strip()
    ta = (standard_answer or "").strip()
    if not sa or not ta or len(sa) > _MAX_VERIFY_EXPR_LEN or len(ta) > _MAX_VERIFY_EXPR_LEN:
        return "unknown"

    # 1. Objective single-choice option (A-F)
    m_s = _OPTION_RE.match(sa)
    m_t = _OPTION_RE.match(ta)
    if m_s and m_t:
        return "equivalent" if m_s.group(1).upper() == m_t.group(1).upper() else "mismatch"

    # 2. Numeric / fraction / percentage / equation-root equivalence
    num_s = _extract_canonical_numeric(sa)
    num_t = _extract_canonical_numeric(ta)
    if num_s is not None and num_t is not None:
        return "equivalent" if abs(num_s - num_t) <= 1e-4 else "mismatch"

    # 3. SymPy symbolic algebra equivalence (polynomials, radicals, trig, fractions)
    return _verify_symbolic_sympy(sa, ta)


def cross_verify_questions(questions: list[dict[str, Any]]) -> int:
    """
    Cross-check LLM per-question results against deterministic math/objective verifier.
    Returns count of conflicts detected; forces confidence <= 45 on any conflict so it never becomes a False-Green.
    """
    conflicts = 0
    for q in questions:
        verdict = verify_answer_equivalence(str(q.get("student_answer") or ""), str(q.get("standard_answer") or ""))
        res = str(q.get("result") or "").lower()
        if verdict == "unknown":
            q["math_verify"] = "na"
            continue

        is_conflict = (verdict == "equivalent" and res == "wrong") or (verdict == "mismatch" and res == "correct")
        if is_conflict:
            conflicts += 1
            q["math_verify"] = "conflict"
            cur_conf = q.get("confidence")
            q["confidence"] = min(int(cur_conf), 45) if isinstance(cur_conf, (int, float)) else 45
            existing_comment = str(q.get("comment") or "").strip()
            note = "【数学核验分歧】程序校验与模型结论不一致，请教师重点核对"
            if note not in existing_comment:
                q["comment"] = f"{existing_comment} {note}".strip()
        else:
            q["math_verify"] = "consistent"
    return conflicts
