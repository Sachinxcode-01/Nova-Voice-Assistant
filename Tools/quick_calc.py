"""Safe Quick Calc (AST math, no eval), Unit Converter & Cached Currency Converter."""

from __future__ import annotations

import ast
import asyncio
import contextlib
import json
import math
import operator
import time
from typing import Any

import httpx
from livekit.agents import function_tool

from Tools.nova_store import _LOCK, connect

_SAFE_BINOPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
_SAFE_UNARYOPS = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}
_SAFE_FUNCS = {
    "sqrt": math.sqrt,
    "abs": abs,
    "round": round,
    "min": min,
    "max": max,
    "floor": math.floor,
    "ceil": math.ceil,
}
_SAFE_CONSTS = {"pi": math.pi, "e": math.e}

_UNIT_GROUPS: dict[str, dict[str, float]] = {
    "length": {
        "m": 1.0,
        "meter": 1.0,
        "meters": 1.0,
        "km": 1000.0,
        "cm": 0.01,
        "mm": 0.001,
        "mi": 1609.344,
        "mile": 1609.344,
        "miles": 1609.344,
        "ft": 0.3048,
        "feet": 0.3048,
        "in": 0.0254,
        "inch": 0.0254,
        "inches": 0.0254,
    },
    "mass": {
        "g": 1.0,
        "kg": 1000.0,
        "mg": 0.001,
        "lb": 453.59237,
        "lbs": 453.59237,
        "oz": 28.349523125,
    },
    "data": {
        "b": 1.0,
        "kb": 1024.0,
        "mb": 1024.0**2,
        "gb": 1024.0**3,
        "tb": 1024.0**4,
    },
    "time": {
        "s": 1.0,
        "sec": 1.0,
        "min": 60.0,
        "m_time": 60.0,
        "h": 3600.0,
        "hr": 3600.0,
        "d": 86400.0,
        "day": 86400.0,
    },
}

_TEMP_ALIASES = {"c": "c", "celsius": "c", "f": "f", "fahrenheit": "f", "k": "k", "kelvin": "k"}

# Offline approximate USD-based fallback rates when the FX endpoint is unreachable.
_FALLBACK_USD_RATES: dict[str, float] = {
    "USD": 1.0,
    "INR": 84.0,
    "EUR": 0.92,
    "GBP": 0.79,
    "JPY": 154.0,
    "AUD": 1.53,
    "CAD": 1.40,
    "SGD": 1.34,
    "AED": 3.67,
}

_FX_CACHE_SCHEMA = """
CREATE TABLE IF NOT EXISTS fx_cache (
    base TEXT PRIMARY KEY,
    rates_json TEXT NOT NULL,
    fetched_at REAL NOT NULL
);
"""


def _eval_node(node: ast.AST) -> float:
    if isinstance(node, ast.Expression):
        return _eval_node(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        return float(node.value)
    if isinstance(node, ast.Name) and node.id in _SAFE_CONSTS:
        return _SAFE_CONSTS[node.id]
    if isinstance(node, ast.UnaryOp) and type(node.op) in _SAFE_UNARYOPS:
        return float(_SAFE_UNARYOPS[type(node.op)](_eval_node(node.operand)))
    if isinstance(node, ast.BinOp) and type(node.op) in _SAFE_BINOPS:
        left = _eval_node(node.left)
        right = _eval_node(node.right)
        if isinstance(node.op, ast.Pow) and abs(right) > 1000:
            raise ValueError("Exponent too large (max magnitude 1000).")
        return float(_SAFE_BINOPS[type(node.op)](left, right))
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _SAFE_FUNCS:
        if node.keywords:
            raise ValueError("Keyword arguments are not supported.")
        args = [_eval_node(a) for a in node.args]
        return float(_SAFE_FUNCS[node.func.id](*args))
    raise ValueError("Unsupported math expression.")


def safe_eval_math(expression: str) -> float:
    clean = (expression or "").strip().replace("^", "**").replace(",", "")
    if not clean or len(clean) > 200:
        raise ValueError("Expression must be 1–200 characters.")
    tree = ast.parse(clean, mode="eval")
    result = _eval_node(tree)
    if not math.isfinite(result):
        raise ValueError("Result is not finite.")
    return result


def _convert_temp(value: float, src: str, dst: str) -> float:
    c = value if src == "c" else ((value - 32.0) * 5.0 / 9.0 if src == "f" else value - 273.15)
    return c if dst == "c" else (c * 9.0 / 5.0 + 32.0 if dst == "f" else c + 273.15)


def _get_fx_rates(base: str) -> tuple[dict[str, float], str]:
    with _LOCK, contextlib.closing(connect()) as con, con:
        con.executescript(_FX_CACHE_SCHEMA)
        row = con.execute(
            "SELECT rates_json, fetched_at FROM fx_cache WHERE base = ?", (base,)
        ).fetchone()
    if row and (time.time() - float(row[1])) < 21600.0:
        try:
            data = json.loads(row[0])
            if isinstance(data, dict):
                return {str(k).upper(): float(v) for k, v in data.items()}, "cached"
        except Exception:
            pass
    try:
        resp = httpx.get(f"https://open.er-api.com/v6/latest/{base}", timeout=6.0)
        if resp.status_code == 200:
            rates = (resp.json() or {}).get("rates")
            if isinstance(rates, dict) and rates:
                clean = {str(k).upper(): float(v) for k, v in rates.items() if isinstance(v, (int, float))}
                with _LOCK, contextlib.closing(connect()) as con, con:
                    con.execute(
                        "INSERT OR REPLACE INTO fx_cache (base, rates_json, fetched_at) VALUES (?, ?, ?)",
                        (base, json.dumps(clean), time.time()),
                    )
                return clean, "live"
    except Exception:
        pass
    if base in _FALLBACK_USD_RATES:
        usd_per_base = 1.0 / _FALLBACK_USD_RATES[base]
        return {k: v * usd_per_base for k, v in _FALLBACK_USD_RATES.items()}, "offline approx"
    return {}, "unavailable"


@function_tool()
async def calculate_expression(expression: str) -> str:
    """Safely evaluate arithmetic expressions (AST-based, no eval)."""
    try:
        val = safe_eval_math(expression)
        formatted = str(int(val)) if val.is_integer() and abs(val) < 1e15 else f"{val:.6g}"
        return f"{expression.strip()} = {formatted}"
    except Exception as exc:
        return f"Could not calculate '{expression}': {exc}"


@function_tool()
async def convert_unit(value: float, from_unit: str, to_unit: str) -> str:
    """Convert common units (length, mass, data size, time, and temperature)."""
    src = (from_unit or "").strip().lower()
    dst = (to_unit or "").strip().lower()
    try:
        num = float(value)
    except (TypeError, ValueError):
        return "Value must be a valid number."
    if src in _TEMP_ALIASES and dst in _TEMP_ALIASES:
        out = _convert_temp(num, _TEMP_ALIASES[src], _TEMP_ALIASES[dst])
        return f"{num:g} {from_unit} = {out:.4g} {to_unit}"
    for group in _UNIT_GROUPS.values():
        if src in group and dst in group:
            out = num * group[src] / group[dst]
            return f"{num:g} {from_unit} = {out:.6g} {to_unit}"
    return f"Unsupported unit conversion: {from_unit} -> {to_unit}."


@function_tool()
async def convert_currency(amount: float, from_currency: str, to_currency: str) -> str:
    """Convert currency using live/cached FX rates with offline approximate fallback."""
    src = (from_currency or "").strip().upper()
    dst = (to_currency or "").strip().upper()
    try:
        num = float(amount)
    except (TypeError, ValueError):
        return "Amount must be a valid number."
    if not math.isfinite(num) or len(src) != 3 or len(dst) != 3:
        return "Provide a finite amount and 3-letter currency codes (e.g. USD, INR)."
    rates, source = await asyncio.to_thread(_get_fx_rates, src)
    if dst not in rates:
        return f"Currency rate unavailable for {src} -> {dst}."
    converted = num * float(rates[dst])
    return f"{num:,.2f} {src} = {converted:,.2f} {dst} (rate source: {source})"
