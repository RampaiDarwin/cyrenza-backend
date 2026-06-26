"""
Safe financial calculator tool.
Supports arithmetic, financial functions (NPV, IRR, WACC), ratios, and more.
"""

from __future__ import annotations

import ast
import math
import operator
from typing import Any

from cyrenza.tools.base import BaseTool, ToolContext, ToolResult

# Safe operators
_OPERATORS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Pow: operator.pow,
    ast.USub: operator.neg,
    ast.UAdd: operator.pos,
    ast.Mod: operator.mod,
    ast.FloorDiv: operator.floordiv,
}

# Safe math functions available in expressions
_MATH_FUNCS = {
    "abs": abs,
    "round": round,
    "min": min,
    "max": max,
    "sum": sum,
    "sqrt": math.sqrt,
    "log": math.log,
    "log10": math.log10,
    "exp": math.exp,
    "ceil": math.ceil,
    "floor": math.floor,
    "pow": pow,
}


class CalculatorTool(BaseTool):
    # Silent — internal computation. The user sees the numeric
    # result in the agent's prose; announcing "Calculating…" is
    # noise. Numbers in a senior memo should just be right.
    user_visible: bool = False

    @property
    def name(self) -> str:
        return "calculator"

    @property
    def description(self) -> str:
        return (
            "Financial calculator for complex financial functions: NPV, IRR, WACC, "
            "CAGR, loan payments, compound interest, and financial ratios. "
            "Also supports arithmetic expressions for verification. "
            "Use for financial functions and multi-step formulas. "
            "Do NOT call this for simple arithmetic (e.g. 45 * 1.35, 100 / 3) — "
            "compute those inline. Batch related calculations into single "
            "expressions where possible (e.g. '(revenue * margin - revenue * 0.035) * 0.75' "
            "instead of separate calls for each step)."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "operation": {
                    "type": "string",
                    "description": "The operation to perform",
                    "enum": [
                        "evaluate",
                        "npv",
                        "irr",
                        "wacc",
                        "cagr",
                        "ratio",
                        "percentage_change",
                        "compound_interest",
                        "loan_payment",
                    ],
                },
                "expression": {
                    "type": "string",
                    "description": "Math expression to evaluate (for 'evaluate' operation)",
                },
                "values": {
                    "type": "object",
                    "description": "Named values for financial functions",
                    "additionalProperties": True,
                },
            },
            "required": ["operation"],
        }

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        op = args["operation"]
        values = args.get("values", {})

        try:
            if op == "evaluate":
                expr = args.get("expression", "")
                if not expr:
                    return ToolResult.error("Missing 'expression' for evaluate")
                result = _safe_eval(expr)
                return ToolResult.success({"expression": expr, "result": result})

            elif op == "npv":
                rate = float(values.get("rate", values.get("discount_rate", 0)))
                cash_flows = list(map(float, values.get("cash_flows", [])))
                if not cash_flows:
                    return ToolResult.error("Missing 'cash_flows' for NPV")
                npv = sum(cf / (1 + rate) ** i for i, cf in enumerate(cash_flows))
                return ToolResult.success({"npv": round(npv, 2), "rate": rate, "periods": len(cash_flows)})

            elif op == "irr":
                cash_flows = list(map(float, values.get("cash_flows", [])))
                if not cash_flows:
                    return ToolResult.error("Missing 'cash_flows' for IRR")
                irr_val = _compute_irr(cash_flows)
                return ToolResult.success({"irr": round(irr_val, 6), "irr_percent": round(irr_val * 100, 4)})

            elif op == "wacc":
                equity = float(values.get("equity_value", 0))
                debt = float(values.get("debt_value", 0))
                cost_equity = float(values.get("cost_of_equity", 0))
                cost_debt = float(values.get("cost_of_debt", 0))
                tax_rate = float(values.get("tax_rate", 0))
                total = equity + debt
                if total == 0:
                    return ToolResult.error("Total capital (equity + debt) cannot be zero")
                wacc = (equity / total) * cost_equity + (debt / total) * cost_debt * (1 - tax_rate)
                return ToolResult.success({
                    "wacc": round(wacc, 6),
                    "wacc_percent": round(wacc * 100, 4),
                    "equity_weight": round(equity / total, 4),
                    "debt_weight": round(debt / total, 4),
                })

            elif op == "cagr":
                begin = float(values.get("beginning_value", 0))
                end = float(values.get("ending_value", 0))
                periods = int(values.get("periods", 1))
                if begin <= 0 or periods <= 0:
                    return ToolResult.error("Beginning value and periods must be positive")
                cagr = (end / begin) ** (1 / periods) - 1
                return ToolResult.success({"cagr": round(cagr, 6), "cagr_percent": round(cagr * 100, 4)})

            elif op == "ratio":
                numerator = float(values.get("numerator", 0))
                denominator = float(values.get("denominator", 0))
                name = values.get("name", "ratio")
                if denominator == 0:
                    return ToolResult.error("Denominator cannot be zero")
                ratio = numerator / denominator
                return ToolResult.success({"name": name, "ratio": round(ratio, 4), "as_x": f"{ratio:.2f}x"})

            elif op == "percentage_change":
                old = float(values.get("old_value", 0))
                new = float(values.get("new_value", 0))
                if old == 0:
                    return ToolResult.error("Old value cannot be zero")
                change = (new - old) / abs(old) * 100
                return ToolResult.success({
                    "percentage_change": round(change, 4),
                    "absolute_change": round(new - old, 4),
                })

            elif op == "compound_interest":
                principal = float(values.get("principal", 0))
                rate = float(values.get("rate", 0))
                periods = int(values.get("periods", 1))
                compounds = int(values.get("compounds_per_period", 1))
                amount = principal * (1 + rate / compounds) ** (compounds * periods)
                return ToolResult.success({
                    "future_value": round(amount, 2),
                    "total_interest": round(amount - principal, 2),
                })

            elif op == "loan_payment":
                principal = float(values.get("principal", 0))
                rate = float(values.get("annual_rate", 0))
                months = int(values.get("months", 0))
                if months <= 0:
                    return ToolResult.error("Months must be positive")
                monthly_rate = rate / 12
                if monthly_rate == 0:
                    payment = principal / months
                else:
                    payment = principal * (monthly_rate * (1 + monthly_rate) ** months) / ((1 + monthly_rate) ** months - 1)
                return ToolResult.success({
                    "monthly_payment": round(payment, 2),
                    "total_paid": round(payment * months, 2),
                    "total_interest": round(payment * months - principal, 2),
                })

            else:
                return ToolResult.error(f"Unknown operation: {op}")

        except (ValueError, TypeError, ZeroDivisionError) as e:
            return ToolResult.error(f"Calculation error: {e}")


_ALLOWED_NAMES = {"sqrt", "abs", "round", "min", "max", "pow"}


def _normalise_expr(expr: str) -> str:
    """Turn the annotated, spreadsheet-style arithmetic models actually send
    into clean Python arithmetic.

    Models routinely write ``// 12 x 2BR @ $829 + 13 x 3BR @ $949`` or
    ``$1,545,365 - $92,964`` — currency symbols, thousands commas, an 'x' for
    multiply, unit labels, en/em dashes, and ``//``/``#`` comments. Pure
    ``ast.parse`` chokes on every one of those, which silently breaks every
    NOI / DSCR / variance computation in the product. Strip the annotations and
    recover the intended math.
    """
    import re

    # 1. models prefix BOTH labels and (carelessly) the math itself with '//'
    #    or '#', so treat those as annotation noise, not Python comments. Keep
    #    only the lines that actually carry arithmetic (a digit); drop prose.
    decommented = expr.replace("//", " ").replace("#", " ")
    lines = decommented.splitlines() or [decommented]
    math_lines = [ln for ln in lines if re.search(r"\d", ln)]
    s = " ".join(math_lines) if math_lines else " ".join(lines)
    # 2. unicode operators + caret-power
    s = (s.replace("×", "*").replace("·", "*").replace("÷", "/")
          .replace("^", "**"))
    # 3. dashes -> minus; 'x' between numbers -> multiply
    s = s.replace("—", "-").replace("–", "-").replace("−", "-")
    s = re.sub(r"(?<=\d)\s*[xX]\s*(?=\d)", " * ", s)
    # 4. drop currency symbols + thousands separators (1,545,365 -> 1545365)
    s = re.sub(r"[\$£€]", "", s)
    s = re.sub(r"\bR(?=\d)", "", s)  # ZAR prefix, e.g. R4,200
    s = re.sub(r"(?<=\d),(?=\d{3}(\D|$))", "", s)
    # 5. '@' / unit annotations aren't arithmetic
    s = s.replace("@", " ")
    # 6. strip residual alpha-labels (2BR, units, NOI, sqm...) keeping math fns
    s = re.sub(
        r"\b\w*[A-Za-z]\w*\b",
        lambda m: m.group(0) if m.group(0).lower() in _ALLOWED_NAMES else " ",
        s,
    )
    return re.sub(r"\s+", " ", s).strip()


def _safe_eval(expr: str) -> float:
    """Safely evaluate a math expression using AST parsing, after normalising
    the annotated arithmetic models actually emit (see _normalise_expr)."""
    cleaned = _normalise_expr(expr)
    if not cleaned:
        raise ValueError(
            "No arithmetic left after stripping labels/comments. Send PURE "
            "arithmetic only: digits and + - * / ( ) . — e.g. 12*829+13*949."
        )
    try:
        tree = ast.parse(cleaned, mode="eval")
    except SyntaxError as e:
        raise ValueError(
            f"Could not parse '{cleaned}'. Send PURE arithmetic only — digits "
            f"and + - * / ( ) . with no $, commas, units, labels, 'x', or "
            f"comments. Example: 12*829+13*949. ({e.msg})"
        ) from e
    return _eval_node(tree.body)


def _eval_node(node: ast.expr) -> float:
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return float(node.value)
    elif isinstance(node, ast.BinOp):
        op = _OPERATORS.get(type(node.op))
        if not op:
            raise ValueError(f"Unsupported operator: {type(node.op).__name__}")
        return op(_eval_node(node.left), _eval_node(node.right))
    elif isinstance(node, ast.UnaryOp):
        op = _OPERATORS.get(type(node.op))
        if not op:
            raise ValueError(f"Unsupported unary operator: {type(node.op).__name__}")
        return op(_eval_node(node.operand))
    elif isinstance(node, ast.Call):
        if isinstance(node.func, ast.Name) and node.func.id in _MATH_FUNCS:
            func = _MATH_FUNCS[node.func.id]
            args = [_eval_node(a) for a in node.args]
            return float(func(*args))
        raise ValueError(f"Unsupported function: {ast.dump(node.func)}")
    elif isinstance(node, ast.Name):
        # Constants
        if node.id == "pi":
            return math.pi
        if node.id == "e":
            return math.e
        raise ValueError(f"Unknown variable: {node.id}")
    else:
        raise ValueError(f"Unsupported expression: {ast.dump(node)}")


def _compute_irr(cash_flows: list[float], max_iterations: int = 1000, tolerance: float = 1e-8) -> float:
    """Compute IRR using Newton's method."""
    rate = 0.1  # initial guess

    for _ in range(max_iterations):
        npv = sum(cf / (1 + rate) ** i for i, cf in enumerate(cash_flows))
        d_npv = sum(-i * cf / (1 + rate) ** (i + 1) for i, cf in enumerate(cash_flows))

        if abs(d_npv) < 1e-14:
            break

        new_rate = rate - npv / d_npv

        if abs(new_rate - rate) < tolerance:
            return new_rate

        rate = new_rate

    return rate
