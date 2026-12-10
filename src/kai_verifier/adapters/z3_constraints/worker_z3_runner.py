"""Self-contained Z3 worker script executed INSIDE the isolated Linux worker (M1-03).

Reads `/work/in/job.json`, constructs Z3 expressions for `math_int`, `int32`
(both `checked` intermediate-range and `wrap32` 32-bit BitVec modes), and `bool`,
checks admissibility feasibility, assertion guard reachability, intermediate
overflow obligations, and property violations, and prints JSON to stdout.
"""
from __future__ import annotations

import json
import sys
import z3

INT32_MIN = -2_147_483_648
INT32_MAX = 2_147_483_647


def bv32_to_signed(val: int) -> int:
    return val - (1 << 32) if val >= (1 << 31) else val


class Z3Compiler:
    def __init__(self, var_types: dict[str, str], overflow_mode: str) -> None:
        self.var_types = var_types
        self.overflow_mode = overflow_mode
        self.use_bv = overflow_mode == "wrap32"
        self.syms: dict[str, Any] = {}
        self.domain_bounds: list[Any] = []
        self.overflow_conds: list[Any] = []

        for vname, vtype in var_types.items():
            if vtype == "bool":
                self.syms[vname] = z3.Bool(vname)
            elif vtype == "math_int":
                self.syms[vname] = z3.Int(vname)
            elif vtype == "int32":
                if self.use_bv:
                    self.syms[vname] = z3.BitVec(vname, 32)
                else:
                    s = z3.Int(vname)
                    self.syms[vname] = s
                    self.domain_bounds.append(z3.And(s >= INT32_MIN, s <= INT32_MAX))
            else:
                raise ValueError(f"Unsupported variable type: {vtype}")

    def infer_sort(self, node: dict, def_types: dict[str, str]) -> str:
        if "var" in node:
            v = node["var"]
            return self.var_types[v] if v in self.var_types else def_types[v]
        if "const" in node:
            if isinstance(node["const"], bool):
                return "bool"
            return node.get("type") or "math_int"
        op = node["op"]
        if op in ("lt", "le", "gt", "ge", "eq", "ne", "and", "or", "not", "implies", "iff"):
            return "bool"
        if op == "ite":
            return self.infer_sort(node["args"][1], def_types)
        return self.infer_sort(node["args"][0], def_types)

    def compile(self, node: dict, env: dict[str, Any], def_types: dict[str, str], record_overflow: bool) -> Any:
        if "var" in node:
            return env[node["var"]]
        if "const" in node:
            val = node["const"]
            if isinstance(val, bool):
                return z3.BoolVal(val)
            t = node.get("type") or "math_int"
            if t == "int32" and self.use_bv:
                return z3.BitVecVal(val, 32)
            return z3.IntVal(int(val))

        op = node["op"]
        args = node["args"]
        sort = self.infer_sort(node, def_types)

        if op == "not":
            return z3.Not(self.compile(args[0], env, def_types, record_overflow))
        if op == "and":
            return z3.And(*[self.compile(a, env, def_types, record_overflow) for a in args])
        if op == "or":
            return z3.Or(*[self.compile(a, env, def_types, record_overflow) for a in args])
        if op == "implies":
            return z3.Implies(
                self.compile(args[0], env, def_types, record_overflow),
                self.compile(args[1], env, def_types, record_overflow),
            )
        if op == "iff":
            return self.compile(args[0], env, def_types, record_overflow) == self.compile(
                args[1], env, def_types, record_overflow
            )
        if op == "ite":
            return z3.If(
                self.compile(args[0], env, def_types, record_overflow),
                self.compile(args[1], env, def_types, record_overflow),
                self.compile(args[2], env, def_types, record_overflow),
            )

        if op == "neg":
            a0 = self.compile(args[0], env, def_types, record_overflow)
            expr = -a0
            if sort == "int32" and not self.use_bv and record_overflow:
                self.overflow_conds.append(z3.Or(expr < INT32_MIN, expr > INT32_MAX))
            return expr

        a0 = self.compile(args[0], env, def_types, record_overflow)
        a1 = self.compile(args[1], env, def_types, record_overflow)

        if op in ("add", "sub", "mul"):
            expr = (a0 + a1) if op == "add" else ((a0 - a1) if op == "sub" else (a0 * a1))
            if sort == "int32" and not self.use_bv and record_overflow:
                self.overflow_conds.append(z3.Or(expr < INT32_MIN, expr > INT32_MAX))
            return expr

        if op == "lt":
            return a0 < a1
        if op == "le":
            return a0 <= a1
        if op == "gt":
            return a0 > a1
        if op == "ge":
            return a0 >= a1
        if op == "eq":
            return a0 == a1
        if op == "ne":
            return a0 != a1

        raise ValueError(f"Unsupported op in worker compiler: {op}")

    def extract_model(self, model: z3.ModelRef) -> dict[str, int | bool]:
        out: dict[str, int | bool] = {}
        for vname, vtype in self.var_types.items():
            sym = self.syms[vname]
            ev = model.eval(sym, model_completion=True)
            if vtype == "bool":
                out[vname] = bool(z3.is_true(ev))
            elif vtype == "int32" and self.use_bv:
                out[vname] = bv32_to_signed(int(ev.as_long()))
            else:
                out[vname] = int(ev.as_long())
        return out


def main() -> int:
    with open("/work/in/job.json", "r", encoding="utf-8") as f:
        job = json.load(f)

    var_types: dict[str, str] = job["var_types"]
    def_types: dict[str, str] = job["def_types"]
    definitions: dict[str, dict] = job["definitions"]
    preconditions: list[dict] = job["preconditions"]
    assertions: dict[str, dict] = job["assertions"]
    requested_ids: list[str] = job["requested_ids"]
    overflow_mode: str = job["overflow_mode"]
    query_timeout_ms: int = max(100, int(job["query_timeout_ms"]))
    force_unknown: bool = bool(job.get("simulate_solver_unknown", False))

    comp = Z3Compiler(var_types, overflow_mode)
    env = dict(comp.syms)

    # Compile preconditions (without adding them to T's overflow violations; precondition overflow constraints domain)
    pre_exprs = list(comp.domain_bounds)
    for pre in preconditions:
        pre_Comp_prev = len(comp.overflow_conds)
        p_z3 = comp.compile(pre, env, def_types, record_overflow=True)
        # If precondition itself uses checked int32 arithmetic, require precondition subexpressions in range
        for ov in comp.overflow_conds[pre_Comp_prev:]:
            pre_exprs.append(z3.Not(ov))
        del comp.overflow_conds[pre_Comp_prev:]
        pre_exprs.append(p_z3)

    # Compile implementation definitions T(x)
    for dname, dast in definitions.items():
        env[dname] = comp.compile(dast, env, def_types, record_overflow=True)
    impl_overflow_conds = list(comp.overflow_conds)

    def make_solver() -> z3.Solver:
        s = z3.Solver()
        s.set("timeout", query_timeout_ms)
        return s

    # Check global admissibility A(x)
    s_dom = make_solver()
    if pre_exprs:
        s_dom.add(*pre_exprs)
    dom_check = "unknown" if force_unknown else str(s_dom.check())
    dom_unknown_reason = "forced_unknown_control" if force_unknown else (s_dom.reason_unknown() if dom_check == "unknown" else None)

    per_obligation: dict[str, dict] = {}
    for oid in requested_ids:
        if oid not in assertions:
            per_obligation[oid] = {"solver_outcome": "unmapped"}
            continue

        if dom_check == "unsat":
            per_obligation[oid] = {
                "solver_outcome": "vacuous_domain",
                "domain_check": "unsat",
            }
            continue
        if dom_check != "sat":
            per_obligation[oid] = {
                "solver_outcome": "unknown",
                "reason": f"Domain feasibility check returned {dom_check} ({dom_unknown_reason})",
            }
            continue

        ob_spec = assertions[oid]
        guard_ast = ob_spec.get("guard")
        prop_ast = ob_spec["property"]

        comp.overflow_conds.clear()
        guard_exprs = list(pre_exprs)
        if guard_ast is not None:
            g_z3 = comp.compile(guard_ast, env, def_types, record_overflow=False)
            guard_exprs.append(g_z3)
            s_reach = make_solver()
            s_reach.add(*guard_exprs)
            reach_res = str(s_reach.check())
            if reach_res == "unsat":
                per_obligation[oid] = {
                    "solver_outcome": "unreachable_guard",
                    "reachability_check": "unsat",
                }
                continue
            if reach_res != "sat":
                per_obligation[oid] = {
                    "solver_outcome": "unknown",
                    "reason": f"Guard reachability returned {reach_res} ({s_reach.reason_unknown()})",
                }
                continue

        prop_z3 = comp.compile(prop_ast, env, def_types, record_overflow=True)
        all_overflow = impl_overflow_conds + list(comp.overflow_conds)

        # Violation formula: A(x) AND guard(x) AND (overflow_in_checked_int32 OR NOT P(x, T(x)))
        violation_disjuncts = [z3.Not(prop_z3)]
        if all_overflow:
            violation_disjuncts.append(z3.Or(*all_overflow))

        s_viol = make_solver()
        s_viol.add(*guard_exprs)
        s_viol.add(z3.Or(*violation_disjuncts))
        v_res = str(s_viol.check())

        if v_res == "unsat":
            per_obligation[oid] = {
                "solver_outcome": "unsat",
                "domain_check": "sat",
                "overflow_checks_count": len(all_overflow),
            }
        elif v_res == "sat":
            witness = comp.extract_model(s_viol.model())
            per_obligation[oid] = {
                "solver_outcome": "sat",
                "domain_check": "sat",
                "witness": witness,
                "overflow_checks_count": len(all_overflow),
            }
        else:
            per_obligation[oid] = {
                "solver_outcome": "unknown",
                "reason": s_viol.reason_unknown(),
            }

    print(
        json.dumps(
            {
                "z3_version": z3.get_version_string(),
                "python_version": sys.version.split()[0],
                "overflow_mode": overflow_mode,
                "domain_check": dom_check,
                "results": per_obligation,
            }
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
