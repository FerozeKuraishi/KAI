"""Restricted typed expression grammar (`z3_typed_v1`), static type checker,
and pure-Python independent concrete witness evaluator (M1-03).

Separates `math_int` (unbounded mathematical integers) from `int32` (32-bit signed
two's-complement machine integers under either `checked` or `wrap32` overflow semantics)
and `bool`.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

INT32_MIN = -2_147_483_648
INT32_MAX = 2_147_483_647

SUPPORTED_VAR_TYPES: frozenset[str] = frozenset({"math_int", "int32", "bool"})
SUPPORTED_OVERFLOW_MODES: frozenset[str] = frozenset({"checked", "wrap32"})

ARITH_OPS: frozenset[str] = frozenset({"add", "sub", "mul", "neg"})
CMP_OPS: frozenset[str] = frozenset({"lt", "le", "gt", "ge", "eq", "ne"})
BOOL_OPS: frozenset[str] = frozenset({"and", "or", "not", "implies", "iff", "ite"})
ALL_OPS: frozenset[str] = ARITH_OPS | CMP_OPS | BOOL_OPS


class UnsupportedExpressionError(ValueError):
    """Raised when an expression uses an unsupported sort, operator, or construct."""


class ExpressionTypeError(ValueError):
    """Raised when an expression is ill-typed under z3_typed_v1 rules."""


class Int32OverflowTrap(Exception):
    """Raised by the concrete evaluator when a checked int32 subexpression overflows."""

    def __init__(self, op: str, exact_value: int) -> None:
        super().__init__(f"int32 overflow in {op}: {exact_value}")
        self.op = op
        self.exact_value = exact_value


def wrap_int32(val: int) -> int:
    return ((val + (1 << 31)) % (1 << 32)) - (1 << 31)


def check_or_wrap_int32(op: str, val: int, overflow_mode: str) -> int:
    if overflow_mode == "wrap32":
        return wrap_int32(val)
    if val < INT32_MIN or val > INT32_MAX:
        raise Int32OverflowTrap(op, val)
    return val


def typecheck_ast(
    node: Any,
    var_types: dict[str, str],
    def_types: dict[str, str] | None = None,
) -> str:
    """Validate allowed operators and return inferred static type ('math_int' | 'int32' | 'bool')."""
    if not isinstance(node, dict):
        raise ExpressionTypeError(f"AST node must be an object, got {type(node).__name__}")

    defs = def_types or {}

    if "var" in node:
        if len(node) != 1 or not isinstance(node["var"], str):
            raise ExpressionTypeError(f"Malformed var node: {node!r}")
        vname = node["var"]
        if vname in var_types:
            return var_types[vname]
        if vname in defs:
            return defs[vname]
        raise ExpressionTypeError(f"Undeclared variable or definition: {vname!r}")

    if "const" in node:
        val = node["const"]
        explicit_type = node.get("type")
        if isinstance(val, bool):
            if explicit_type not in (None, "bool"):
                raise ExpressionTypeError(f"Boolean constant cannot have type {explicit_type!r}")
            return "bool"
        if isinstance(val, int):
            t = explicit_type or "math_int"
            if t not in SUPPORTED_VAR_TYPES or t == "bool":
                raise UnsupportedExpressionError(f"Unsupported numeric constant type: {t!r}")
            if t == "int32" and (val < INT32_MIN or val > INT32_MAX):
                raise ExpressionTypeError(f"int32 constant out of 32-bit signed range: {val}")
            return t
        raise UnsupportedExpressionError(f"Unsupported constant literal type: {type(val).__name__}")

    op = node.get("op")
    if not isinstance(op, str):
        raise ExpressionTypeError(f"AST node missing 'op', 'var', or 'const': {node!r}")
    if op not in ALL_OPS:
        raise UnsupportedExpressionError(f"Unsupported operator {op!r}")

    args = node.get("args")
    if not isinstance(args, list):
        raise ExpressionTypeError(f"Operator {op!r} requires 'args' list")

    if op == "neg":
        if len(args) != 1:
            raise ExpressionTypeError("'neg' requires exactly 1 argument")
        t0 = typecheck_ast(args[0], var_types, defs)
        if t0 not in ("math_int", "int32"):
            raise ExpressionTypeError(f"'neg' requires numeric operand, got {t0}")
        return t0

    if op in ("add", "sub", "mul"):
        if len(args) != 2:
            raise ExpressionTypeError(f"{op!r} requires exactly 2 arguments")
        t0 = typecheck_ast(args[0], var_types, defs)
        t1 = typecheck_ast(args[1], var_types, defs)
        if t0 != t1 or t0 not in ("math_int", "int32"):
            raise ExpressionTypeError(
                f"{op!r} requires matching numeric sorts (no implicit math_int/int32 coercion), got ({t0}, {t1})"
            )
        return t0

    if op in ("lt", "le", "gt", "ge"):
        if len(args) != 2:
            raise ExpressionTypeError(f"{op!r} requires exactly 2 arguments")
        t0 = typecheck_ast(args[0], var_types, defs)
        t1 = typecheck_ast(args[1], var_types, defs)
        if t0 != t1 or t0 not in ("math_int", "int32"):
            raise ExpressionTypeError(f"{op!r} requires matching numeric sorts, got ({t0}, {t1})")
        return "bool"

    if op in ("eq", "ne"):
        if len(args) != 2:
            raise ExpressionTypeError(f"{op!r} requires exactly 2 arguments")
        t0 = typecheck_ast(args[0], var_types, defs)
        t1 = typecheck_ast(args[1], var_types, defs)
        if t0 != t1:
            raise ExpressionTypeError(f"{op!r} requires matching operand sorts, got ({t0}, {t1})")
        return "bool"

    if op == "not":
        if len(args) != 1:
            raise ExpressionTypeError("'not' requires 1 argument")
        if typecheck_ast(args[0], var_types, defs) != "bool":
            raise ExpressionTypeError("'not' requires bool operand")
        return "bool"

    if op in ("and", "or"):
        if len(args) < 1:
            raise ExpressionTypeError(f"{op!r} requires at least 1 argument")
        for a in args:
            if typecheck_ast(a, var_types, defs) != "bool":
                raise ExpressionTypeError(f"{op!r} requires all bool operands")
        return "bool"

    if op in ("implies", "iff"):
        if len(args) != 2:
            raise ExpressionTypeError(f"{op!r} requires 2 arguments")
        if typecheck_ast(args[0], var_types, defs) != "bool" or typecheck_ast(args[1], var_types, defs) != "bool":
            raise ExpressionTypeError(f"{op!r} requires bool operands")
        return "bool"

    if op == "ite":
        if len(args) != 3:
            raise ExpressionTypeError("'ite' requires 3 arguments")
        tc = typecheck_ast(args[0], var_types, defs)
        tt = typecheck_ast(args[1], var_types, defs)
        te = typecheck_ast(args[2], var_types, defs)
        if tc != "bool" or tt != te:
            raise ExpressionTypeError(f"'ite' requires (bool, T, T), got ({tc}, {tt}, {te})")
        return tt

    raise UnsupportedExpressionError(f"Unhandled operator {op!r}")


def evaluate_ast_concrete(
    node: dict[str, Any],
    env: dict[str, int | bool],
    var_types: dict[str, str],
    def_types: dict[str, str],
    overflow_mode: str = "checked",
) -> int | bool:
    """Pure-Python concrete evaluator independent of Z3 for witness auditing."""
    if "var" in node:
        v = node["var"]
        if v not in env:
            raise KeyError(f"Missing variable/definition {v!r} in witness environment")
        return env[v]

    if "const" in node:
        return node["const"]

    op = node["op"]
    args = node["args"]

    if op == "not":
        return not bool(evaluate_ast_concrete(args[0], env, var_types, def_types, overflow_mode))
    if op == "and":
        for a in args:
            if not bool(evaluate_ast_concrete(a, env, var_types, def_types, overflow_mode)):
                return False
        return True
    if op == "or":
        for a in args:
            if bool(evaluate_ast_concrete(a, env, var_types, def_types, overflow_mode)):
                return True
        return False
    if op == "implies":
        lhs = bool(evaluate_ast_concrete(args[0], env, var_types, def_types, overflow_mode))
        return True if not lhs else bool(evaluate_ast_concrete(args[1], env, var_types, def_types, overflow_mode))
    if op == "iff":
        return bool(evaluate_ast_concrete(args[0], env, var_types, def_types, overflow_mode)) == bool(
            evaluate_ast_concrete(args[1], env, var_types, def_types, overflow_mode)
        )
    if op == "ite":
        cond = bool(evaluate_ast_concrete(args[0], env, var_types, def_types, overflow_mode))
        branch = args[1] if cond else args[2]
        return evaluate_ast_concrete(branch, env, var_types, def_types, overflow_mode)

    node_type = typecheck_ast(node, var_types, def_types)
    if op == "neg":
        v0 = int(evaluate_ast_concrete(args[0], env, var_types, def_types, overflow_mode))
        res = -v0
        return check_or_wrap_int32("neg", res, overflow_mode) if node_type == "int32" else res

    v0 = evaluate_ast_concrete(args[0], env, var_types, def_types, overflow_mode)
    v1 = evaluate_ast_concrete(args[1], env, var_types, def_types, overflow_mode)

    if op in ("add", "sub", "mul"):
        i0, i1 = int(v0), int(v1)
        raw = (i0 + i1) if op == "add" else ((i0 - i1) if op == "sub" else (i0 * i1))
        return check_or_wrap_int32(op, raw, overflow_mode) if node_type == "int32" else raw

    if op == "lt":
        return int(v0) < int(v1)
    if op == "le":
        return int(v0) <= int(v1)
    if op == "gt":
        return int(v0) > int(v1)
    if op == "ge":
        return int(v0) >= int(v1)
    if op == "eq":
        return v0 == v1
    if op == "ne":
        return v0 != v1

    raise UnsupportedExpressionError(f"Cannot concretely evaluate {op!r}")


@dataclass(frozen=True)
class WitnessAuditOutcome:
    valid_violation: bool
    admissible_ok: bool
    guard_ok: bool
    overflow_triggered: bool
    property_violated: bool
    computed_definitions: dict[str, int | bool]
    detail: str


def audit_witness_independently(
    witness: dict[str, Any],
    var_types: dict[str, str],
    definitions: dict[str, dict[str, Any]],
    def_types: dict[str, str],
    preconditions: list[dict[str, Any]],
    guard: dict[str, Any] | None,
    prop: dict[str, Any],
    overflow_mode: str,
) -> WitnessAuditOutcome:
    """Independently check A(w) AND guard(w) AND (overflow_in_T(w) OR NOT P(w, T(w)))."""
    env: dict[str, int | bool] = {}
    for vname, vtype in var_types.items():
        if vname not in witness:
            return WitnessAuditOutcome(False, False, False, False, False, {}, f"Missing witness var {vname!r}")
        val = witness[vname]
        if vtype == "bool":
            if not isinstance(val, bool):
                return WitnessAuditOutcome(False, False, False, False, False, {}, f"Var {vname!r} not bool")
            env[vname] = val
        else:
            if isinstance(val, bool) or not isinstance(val, int):
                return WitnessAuditOutcome(False, False, False, False, False, {}, f"Var {vname!r} not int")
            if vtype == "int32" and (val < INT32_MIN or val > INT32_MAX):
                return WitnessAuditOutcome(False, False, False, False, False, {}, f"int32 var {vname!r}={val} out of range")
            env[vname] = val

    # Evaluate A(w)
    try:
        for pre in preconditions:
            if not bool(evaluate_ast_concrete(pre, env, var_types, def_types, overflow_mode)):
                return WitnessAuditOutcome(False, False, False, False, False, {}, "Admissibility A(w) evaluated to False")
        if guard is not None:
            if not bool(evaluate_ast_concrete(guard, env, var_types, def_types, overflow_mode)):
                return WitnessAuditOutcome(False, True, False, False, False, {}, "Assertion guard(w) evaluated to False")
    except Int32OverflowTrap as trap:
        return WitnessAuditOutcome(False, False, False, True, False, {}, f"Precondition/guard overflowed: {trap}")

    # Evaluate T(w) (definitions in order)
    computed_defs: dict[str, int | bool] = {}
    try:
        for dname, dast in definitions.items():
            dval = evaluate_ast_concrete(dast, env, var_types, def_types, overflow_mode)
            env[dname] = dval
            computed_defs[dname] = dval
    except Int32OverflowTrap as trap:
        # Under checked int32 semantics, an intermediate overflow in T(w) on an admissible input IS a confirmed violation!
        return WitnessAuditOutcome(
            valid_violation=True,
            admissible_ok=True,
            guard_ok=True,
            overflow_triggered=True,
            property_violated=True,
            computed_definitions=computed_defs,
            detail=f"Confirmed checked-int32 intermediate overflow in implementation T(w): {trap}",
        )

    # Evaluate P(w, T(w))
    try:
        p_val = bool(evaluate_ast_concrete(prop, env, var_types, def_types, overflow_mode))
    except Int32OverflowTrap as trap:
        return WitnessAuditOutcome(
            valid_violation=True,
            admissible_ok=True,
            guard_ok=True,
            overflow_triggered=True,
            property_violated=True,
            computed_definitions=computed_defs,
            detail=f"Confirmed checked-int32 overflow during property evaluation: {trap}",
        )

    if not p_val:
        return WitnessAuditOutcome(
            valid_violation=True,
            admissible_ok=True,
            guard_ok=True,
            overflow_triggered=False,
            property_violated=True,
            computed_definitions=computed_defs,
            detail="Concrete evaluation confirmed A(w)=True, guard(w)=True, and P(w, T(w))=False",
        )

    return WitnessAuditOutcome(
        valid_violation=False,
        admissible_ok=True,
        guard_ok=True,
        overflow_triggered=False,
        property_violated=False,
        computed_definitions=computed_defs,
        detail="Disagreement: solver claimed SAT violation, but concrete P(w, T(w)) evaluated to True",
    )
