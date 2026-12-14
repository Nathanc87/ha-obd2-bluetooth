"""Safe decoding helpers for user-defined OBD-II PIDs."""

from __future__ import annotations

import ast
import math
import operator
import re
from typing import Any

_ALLOWED_BINARY = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
_ALLOWED_UNARY = {ast.UAdd: operator.pos, ast.USub: operator.neg}
_ALLOWED_FUNCTIONS = {"abs": abs, "round": round, "min": min, "max": max}
_BYTE_NAMES = set("ABCDEFGH")


class FormulaError(ValueError):
    """Invalid or unsafe custom PID formula."""


def evaluate_formula(formula: str, payload: bytes) -> float | int:
    """Evaluate a restricted arithmetic formula against response bytes A-H."""
    try:
        tree = ast.parse(formula, mode="eval")
    except SyntaxError as err:
        raise FormulaError("Invalid formula syntax") from err

    values = {name: payload[i] if i < len(payload) else 0 for i, name in enumerate("ABCDEFGH")}

    def visit(node: ast.AST) -> Any:
        if isinstance(node, ast.Expression):
            return visit(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return node.value
        if isinstance(node, ast.Name) and node.id in _BYTE_NAMES:
            return values[node.id]
        if isinstance(node, ast.BinOp) and type(node.op) in _ALLOWED_BINARY:
            left, right = visit(node.left), visit(node.right)
            if isinstance(node.op, ast.Pow) and abs(right) > 8:
                raise FormulaError("Exponent must be between -8 and 8")
            return _ALLOWED_BINARY[type(node.op)](left, right)
        if isinstance(node, ast.UnaryOp) and type(node.op) in _ALLOWED_UNARY:
            return _ALLOWED_UNARY[type(node.op)](visit(node.operand))
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            func = _ALLOWED_FUNCTIONS.get(node.func.id)
            if func is None or node.keywords:
                raise FormulaError("Only abs, round, min and max functions are allowed")
            return func(*(visit(arg) for arg in node.args))
        raise FormulaError("Formula contains an unsupported operation")

    try:
        result = visit(tree)
    except (ArithmeticError, OverflowError, TypeError) as err:
        raise FormulaError(str(err)) from err
    if isinstance(result, bool) or not isinstance(result, (int, float)):
        raise FormulaError("Formula must return a number")
    try:
        finite = math.isfinite(float(result))
    except OverflowError as err:
        raise FormulaError("Formula result is too large") from err
    if not finite:
        raise FormulaError("Formula result must be finite")
    return round(result, 3) if isinstance(result, float) else result


def validate_custom_pid(item: dict[str, Any]) -> dict[str, Any]:
    """Validate and normalise a custom PID definition."""
    name = str(item.get("name", "")).strip()
    mode = str(item.get("mode", "22")).strip().upper()
    pid = str(item.get("pid", "")).strip().upper().replace("0X", "")
    header = str(item.get("header", "")).strip().upper().replace("0X", "")
    formula = str(item.get("formula", "A")).strip()
    unit = str(item.get("unit", "")).strip()
    interval = int(item.get("interval", 5))
    response_bytes = int(item.get("response_bytes", 1))

    if not name:
        raise FormulaError("A sensor name is required")
    if mode not in {"01", "06", "09", "22"}:
        raise FormulaError("Only read-only OBD modes 01, 06, 09 and 22 are supported")
    if not re.fullmatch(r"(?:[0-9A-F]{2}|[0-9A-F]{4})", pid):
        raise FormulaError("PID must be two or four hexadecimal characters")
    if header and not re.fullmatch(r"(?:[0-9A-F]{3}|[0-9A-F]{8})", header):
        raise FormulaError("CAN header must be three or eight hexadecimal characters, e.g. 7E1")
    if not 1 <= response_bytes <= 32:
        raise FormulaError("Response byte count must be between 1 and 32")
    if not 1 <= interval <= 300:
        raise FormulaError("Update interval must be between 1 and 300 seconds")
    if len(formula) > 100:
        raise FormulaError("Formula is too long")
    evaluate_formula(formula, bytes(range(1, 9)))

    slug = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
    if not slug:
        raise FormulaError("Sensor name must contain letters or numbers")
    return {
        "id": slug,
        "name": name,
        "mode": mode,
        "pid": pid,
        "header": header,
        "response_bytes": response_bytes,
        "formula": formula,
        "unit": unit,
        "interval": interval,
        "enabled": bool(item.get("enabled", True)),
    }
