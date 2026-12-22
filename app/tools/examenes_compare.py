"""Comparación determinista de respuestas — portada de src/lib/compare.ts."""

from __future__ import annotations

import json
import math
import random
import re
from typing import Any


def parse_number(s: str) -> float | None:
    if not s:
        return None
    m = re.search(r"-?\d+(?:[.,]\d+)?(?:[eE][+-]?\d+)?", s)
    if not m:
        return None
    try:
        return float(m.group(0).replace(",", "."))
    except ValueError:
        return None


def parse_number_array(s: str) -> list[float] | None:
    t = s.strip()
    try:
        j = json.loads(t.replace("'", '"'))
        if isinstance(j, list):
            nums = [float(str(x).replace(",", ".")) for x in j]
            if all(math.isfinite(n) for n in nums):
                return nums
    except Exception:
        pass
    parts = re.split(r"[,;\s]+", re.sub(r"[\[\]()]", "", t))
    parts = [p for p in parts if p]
    nums = [parse_number(p) for p in parts]
    if nums and all(n is not None for n in nums):
        return nums
    return None


def parse_matrix(s: str) -> list[list[float]] | None:
    t = s.strip()
    try:
        j = json.loads(t.replace("'", '"'))
        if isinstance(j, list):
            m = [[float(str(x).replace(",", ".")) for x in r] if isinstance(r, list) else None for r in j]
            if all(r is not None and all(math.isfinite(n) for n in r) for r in m):
                return m
    except Exception:
        pass
    rows = [r.strip() for r in re.split(r"[;\n]", t) if r.strip()]
    parsed: list[list[float]] = []
    for r in rows:
        cols = [parse_number(c) for c in re.split(r"[, \t]+", re.sub(r"[\[\]]", "", r)) if c]
        if any(c is None for c in cols):
            return None
        parsed.append(cols)
    if parsed and all(len(r) == len(parsed[0]) for r in parsed):
        return parsed
    return None


def within_tol(actual: float, expected: float, mode: str, tol: float) -> bool:
    diff = abs(actual - expected)
    if mode == "absolute":
        return diff <= tol
    denom = abs(expected) if expected != 0 else 1
    return diff / denom <= tol


def _safe_eval(expr: str, variables: dict[str, float]) -> float | None:
    try:
        e = expr.strip()
        if not re.fullmatch(r"[0-9a-zA-Z_+\-*/().,\s^]+", e):
            return None
        e = e.replace("^", "**")
        # Sustitución segura de variables y constantes
        env: dict[str, Any] = {"__builtins__": {}, "sin": math.sin, "cos": math.cos,
                               "tan": math.tan, "log": math.log, "ln": math.log,
                               "exp": math.exp, "sqrt": math.sqrt, "abs": abs,
                               "pi": math.pi, "e": math.e, "PI": math.pi, "E": math.e}
        env.update(variables)
        for name in re.findall(r"[a-zA-Z_][a-zA-Z0-9_]*", e):
            if name not in env:
                env[name] = 1.0
        r = eval(e, env)
        return float(r) if isinstance(r, (int, float)) and math.isfinite(r) else None
    except Exception:
        return None


def _extract_vars(s: str) -> list[str]:
    keywords = {"sin", "cos", "tan", "log", "ln", "exp", "sqrt", "abs", "pi", "e", "PI", "E"}
    found = re.findall(r"[a-zA-Z_][a-zA-Z0-9_]*", s)
    return list(dict.fromkeys(v for v in found if v not in keywords))


def compare_symbolic(expected: str, variables: list[str], user_expr: str, tol: float) -> bool:
    norm = lambda s: s.strip().lower().replace(" ", "")
    if norm(expected) == norm(user_expr):
        return True
    vars_ = variables or _extract_vars(expected + " " + user_expr)
    for _ in range(8):
        vals = {}
        for v in vars_:
            val = (random.random() * 4 + 0.5) * (1 if random.random() < 0.5 else -1)
            vals[v] = 1.5 if abs(val) < 0.5 else val
        e1 = _safe_eval(expected, vals)
        e2 = _safe_eval(user_expr, vals)
        if e1 is None or e2 is None:
            return norm(expected) == norm(user_expr)
        denom = abs(e1) if e1 != 0 else 1
        if abs(e1 - e2) / denom > tol:
            return False
    return True


def compare_answer(answer: dict[str, Any], raw: str) -> dict[str, Any]:
    """Devuelve {ok, detail}."""
    inp = (raw or "").strip()
    if not inp:
        return {"ok": False, "detail": "Sin respuesta."}

    kind = answer.get("kind")
    if kind == "numeric":
        v = parse_number(inp)
        if v is None:
            return {"ok": False, "detail": "No se pudo interpretar como número."}
        tol = answer.get("tolerance", {})
        ok = within_tol(v, answer["value"], tol.get("mode", "absolute"), tol.get("value", 0))
        u = f" {answer['units']}" if answer.get("units") else ""
        return {"ok": ok, "detail": "Correcto." if ok else f"Esperado {answer['value']}{u}, obtenido {v}."}

    if kind == "vector":
        v = parse_number_array(inp)
        if v is None:
            return {"ok": False, "detail": "No se pudo interpretar como vector."}
        if len(v) != len(answer["value"]):
            return {"ok": False, "detail": f"Dimensión incorrecta: esperado {len(answer['value'])}, obtenido {len(v)}."}
        tol = answer.get("tolerance", {})
        ok = all(within_tol(v[i], answer["value"][i], tol.get("mode", "absolute"), tol.get("value", 0)) for i in range(len(v)))
        return {"ok": ok, "detail": "Correcto." if ok else f"Esperado [{', '.join(map(str, answer['value']))}], obtenido [{', '.join(map(str, v))}]."}

    if kind == "matrix":
        m = parse_matrix(inp)
        if m is None:
            return {"ok": False, "detail": "No se pudo interpretar como matriz."}
        exp = answer["value"]
        if len(m) != len(exp) or any(len(r) != len(exp[i]) for i, r in enumerate(m)):
            return {"ok": False, "detail": "Dimensiones de matriz incorrectas."}
        tol = answer.get("tolerance", {})
        ok = all(within_tol(m[i][j], exp[i][j], tol.get("mode", "absolute"), tol.get("value", 0))
                 for i in range(len(m)) for j in range(len(m[i])))
        return {"ok": ok, "detail": "Correcto." if ok else "Matriz incorrecta."}

    if kind == "symbolic":
        tol = answer.get("tolerance", {}).get("value", 0.01)
        ok = compare_symbolic(answer["expression"], answer.get("variables", []), inp, tol)
        return {"ok": ok, "detail": "Correcto." if ok else f"Expresión incorrecta. Esperada: {answer['expression']}."}

    if kind == "text":
        norm = lambda s: re.sub(r"\s+", " ", s.strip().lower())
        ok = any(norm(a) == norm(inp) for a in answer.get("acceptedAnswers", []))
        return {"ok": ok, "detail": "Correcto." if ok else "Respuesta no aceptada."}

    return {"ok": False, "detail": "Tipo no soportado."}
