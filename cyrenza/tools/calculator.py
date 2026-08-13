"""
Safe financial calculator tool.
Supports arithmetic, financial functions (NPV, IRR, WACC), ratios, and more.
"""

from __future__ import annotations

import ast
import math
import operator
from collections.abc import Callable
from typing import Any

from cyrenza.tools.base import BaseTool, ToolContext, ToolResult

# Safe operators
_OPERATORS: dict[type[ast.operator] | type[ast.unaryop], Callable[..., Any]] = {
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
_MATH_FUNCS: dict[str, Callable[..., Any]] = {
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
            "instead of separate calls for each step). "
            "CRE UNDERWRITING: for commercial-real-estate deal math you MUST use the "
            "deterministic cre_* operations instead of computing in prose or via "
            "'evaluate' — cre_noi (EGI/NOI/expense-ratio), cre_tax_reassessment "
            "(post-sale basis), cre_loan_sizing (LTV+DSCR+debt-yield tests, names the "
            "binding constraint), cre_walt, cre_loss_to_lease, cre_value (cap<->value, "
            "exit check), cre_returns (cash-on-cash/equity-multiple/IRR), cre_waterfall "
            "(LP pref + GP promote), cre_rent_roll_rollup — pass the WHOLE unit list "
            "([{unit, monthly_rent, occupied, sqft?, market_monthly?}]) and get the "
            "entire roll-up in ONE call (occupancy phys+econ, actual + GPR monthly/"
            "annual, avg rent, per-sqft, aggregate loss-to-lease) — NEVER sum unit "
            "rents via 'evaluate' — and cre_variance_register — THE tie-out: pass "
            "every figure that appears in 2+ sources (rent_roll/lease/t12/om/memo) "
            "and it returns the structured variance register (severity, the-lease-"
            "wins authoritative value, dollar + value-at-cap impact) — and "
            "cre_hidden_risk_scan: run it on EVERY deal package (pass the deal dict: "
            "seller/t12/rent_roll/docs_provided/cap_rate) — it deterministically runs "
            "the what-documents-hide gates (post-sale tax basis, missing mgmt fee/"
            "reserves, one-time spikes, roll-vs-T12 gap, occupancy gap, concentration, "
            "expiry clustering, unverified inputs). Pass inputs via 'values'."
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
                        "cre_noi",
                        "cre_tax_reassessment",
                        "cre_loan_sizing",
                        "cre_walt",
                        "cre_loss_to_lease",
                        "cre_value",
                        "cre_returns",
                        "cre_waterfall",
                        "cre_variance_register",
                        "cre_rent_roll_rollup",
                        "cre_hidden_risk_scan",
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

            elif op.startswith("cre_"):
                # Deterministic CRE underwriting math — thin adapters over
                # cyrenza.cre.financial_engine
                # fix: DSCR / NOI / WALT / loan sizing computed by tested
                # functions, never by the model in prose).
                return ToolResult.success({"operation": op, **_execute_cre(op, values)})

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


def _execute_cre(op: str, values: dict[str, Any]) -> dict[str, Any]:
    """CRE underwriting operations — thin adapters over the deterministic
    library in :mod:`cyrenza.cre.financial_engine`.

    Raises ValueError on missing/invalid inputs; the caller's except turns
    that into a guiding ToolResult.error so the model self-corrects.
    """
    from cyrenza.cre import financial_engine as cre

    def need(*keys: str) -> None:
        missing = [k for k in keys if values.get(k) is None]
        if missing:
            raise ValueError(f"Missing {missing} for {op}")

    if op == "cre_noi":
        need("gross_potential_rent", "operating_expenses")
        egi = cre.effective_gross_income(
            float(values["gross_potential_rent"]),
            float(values.get("other_income", 0.0)),
            float(values.get("vacancy_credit_loss", 0.0)),
        )
        opex = float(values["operating_expenses"])
        out: dict[str, Any] = {
            "egi": round(egi, 2),
            "noi": round(cre.net_operating_income(egi, opex), 2),
            "note": "NOI excludes debt service, CapEx, and depreciation.",
        }
        if egi:
            ratio = cre.expense_ratio(opex, egi)
            out["expense_ratio"] = round(ratio, 4)
            flag = cre.expense_ratio_flag(ratio)
            if flag:
                out["warning"] = flag
        if values.get("asset_type"):
            out["reserves_treatment"] = cre.reserves_treatment(str(values["asset_type"]))
        return out

    if op == "cre_tax_reassessment":
        need("purchase_price", "effective_tax_rate")
        fwd = cre.reassessed_property_tax(
            float(values["purchase_price"]), float(values["effective_tax_rate"])
        )
        out = {
            "post_sale_tax": round(fwd, 2),
            "note": "Underwrite the buyer's forward tax, never the seller's stale basis.",
        }
        if values.get("seller_stated_tax") is not None:
            seller = float(values["seller_stated_tax"])
            out["seller_stated_tax"] = seller
            out["annual_noi_impact"] = round(seller - fwd, 2)
        return out

    if op == "cre_loan_sizing":
        need("value", "noi", "max_ltv", "min_dscr", "min_debt_yield",
             "annual_rate", "amort_years")
        noi = float(values["noi"])
        rate = float(values["annual_rate"])
        amort = int(values["amort_years"])
        io = bool(values.get("interest_only", False))
        s = cre.size_loan(
            value=float(values["value"]), noi=noi,
            max_ltv=float(values["max_ltv"]), min_dscr=float(values["min_dscr"]),
            min_debt_yield=float(values["min_debt_yield"]),
            annual_rate=rate, amort_years=amort, interest_only=io,
        )
        ads = cre.annual_debt_service(s.max_loan, rate, amort, io)
        return {
            "ltv_test_loan": round(s.ltv_loan, 2),
            "dscr_test_loan": round(s.dscr_loan, 2),
            "debt_yield_test_loan": round(s.debt_yield_loan, 2),
            "max_loan": round(s.max_loan, 2),
            "binding_constraint": s.binding_constraint,
            "annual_debt_service_at_max": round(ads, 2),
            "dscr_at_max": round(cre.dscr(noi, ads), 3),
            "debt_yield_at_max": round(cre.debt_yield(noi, s.max_loan), 4),
        }

    if op == "cre_walt":
        need("leases")
        rows = values["leases"]
        if not isinstance(rows, list) or not rows:
            raise ValueError("'leases' must be a non-empty list of objects")
        leases = []
        for i, row in enumerate(rows):
            if not isinstance(row, dict):
                raise ValueError("each lease must be an object with annual_rent + remaining_years")
            leases.append(cre.LeaseLine(
                unit=str(row.get("unit", i)),
                annual_rent=float(row.get("annual_rent", 0.0)),
                remaining_years=float(row.get("remaining_years", 0.0)),
                rsf=float(row.get("rsf", 0.0)),
            ))
        by = str(values.get("by", "rent"))
        return {"walt_years": round(cre.walt(leases, by=by), 2), "weighting": by}

    if op == "cre_loss_to_lease":
        need("in_place_monthly", "market_monthly")
        ltl = cre.loss_to_lease(
            float(values["in_place_monthly"]), float(values["market_monthly"]),
            int(values.get("units", 1)),
        )
        return {
            "annual_loss_to_lease": round(ltl, 2),
            "note": "negative = gain-to-lease (in-place above market).",
        }

    if op == "cre_value":
        need("noi")
        noi = float(values["noi"])
        out = {}
        if values.get("cap_rate") is not None:
            out["value"] = round(cre.value_from_cap(noi, float(values["cap_rate"])), 2)
        if values.get("price") is not None:
            out["cap_rate"] = round(cre.cap_rate(noi, float(values["price"])), 4)
        if values.get("exit_cap") is not None:
            going_in = (
                float(values["going_in_cap"])
                if values.get("going_in_cap") is not None else None
            )
            v, warn = cre.exit_value(
                float(values.get("exit_noi", noi)), float(values["exit_cap"]), going_in
            )
            out["exit_value"] = round(v, 2)
            if warn:
                out["warning"] = warn
        if not out:
            raise ValueError(
                "cre_value needs 'cap_rate' (-> value), 'price' (-> cap rate), "
                "or 'exit_cap' (-> exit value)"
            )
        return out

    if op == "cre_returns":
        out = {}
        if all(values.get(k) is not None for k in ("noi", "annual_debt_service", "equity")):
            out["cash_on_cash"] = round(cre.cash_on_cash(
                float(values["noi"]), float(values["annual_debt_service"]),
                float(values["equity"]),
            ), 4)
        if all(values.get(k) is not None for k in ("total_distributions", "equity_invested")):
            out["equity_multiple"] = round(cre.equity_multiple(
                float(values["total_distributions"]), float(values["equity_invested"]),
            ), 2)
        if values.get("cash_flows"):
            out["irr"] = round(cre.irr([float(c) for c in values["cash_flows"]]), 4)
        if not out:
            raise ValueError(
                "cre_returns needs (noi + annual_debt_service + equity) and/or "
                "(total_distributions + equity_invested) and/or cash_flows "
                "(t0 negative equity outflow first)"
            )
        return out

    if op == "cre_hidden_risk_scan":
        need("deal")
        from cyrenza.cre.hidden_risks import scan_hidden_risks

        scan = scan_hidden_risks(values["deal"])
        return {"summary": scan.summary(), "findings": scan.to_rows()}

    if op == "cre_rent_roll_rollup":
        need("units")
        rows = values["units"]
        if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
            raise ValueError(
                "'units' must be a list of objects like {unit, monthly_rent, "
                "occupied, sqft?, market_monthly?}"
            )
        return cre.rent_roll_rollup(rows)

    if op == "cre_variance_register":
        need("figures")
        from cyrenza.cre.variance_register import build_register

        cap = values.get("cap_rate")
        reg = build_register(
            values["figures"],
            cap_rate=float(cap) if cap is not None else None,
        )
        return {"summary": reg.summary(), "register": reg.to_rows()}

    if op == "cre_waterfall":
        need("lp_equity", "total_profit_distributable")
        r = cre.waterfall_single_hurdle(
            lp_equity=float(values["lp_equity"]),
            total_profit_distributable=float(values["total_profit_distributable"]),
            pref_rate=float(values.get("pref_rate", 0.08)),
            promote=float(values.get("promote", 0.20)),
            years=float(values.get("years", 1.0)),
        )
        return {k: round(v, 2) for k, v in r.items()}

    raise ValueError(f"Unknown CRE operation: {op}")
