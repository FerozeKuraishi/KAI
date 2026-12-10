"""Inner Z3 expression-model experiment executed INSIDE the isolated Linux worker (M0-02).

IMPORTANT SCOPE NOTICE:
All results produced by this script apply strictly to the mathematical-integer expression
model of Authorization.approve with Java 32-bit int domain bounds — NOT to actual Java source.
"""
from __future__ import annotations

import json
import sys
import z3

INT32_MIN = -2_147_483_648
INT32_MAX = 2_147_483_647


def eval_defective(limit: int, reserved: int, amount: int) -> bool:
    return amount <= limit


def eval_corrected(limit: int, reserved: int, amount: int) -> bool:
    return amount <= limit - reserved


def eval_expected(limit: int, reserved: int, amount: int) -> bool:
    return amount <= limit - reserved


def extract_witness(model: z3.ModelRef, vars_map: dict[str, z3.ArithRef]) -> dict[str, int]:
    out: dict[str, int] = {}
    for name, sym in vars_map.items():
        val = model.eval(sym, model_completion=True)
        out[name] = int(val.as_long())
    return out


def main() -> int:
    limit, reserved, amount = z3.Ints("limit reserved amount")
    vars_map = {"limit": limit, "reserved": reserved, "amount": amount}

    # Admissible domain A(x) from brief §8:
    # 0 <= reserved <= limit <= 2147483647 and 0 < amount <= 2147483647.
    # Note: lower bounds >= 0 also imply all three inputs >= INT32_MIN (-2147483648).
    admissible = z3.And(
        0 <= reserved,
        reserved <= limit,
        0 < amount,
        limit <= INT32_MAX,
        amount <= INT32_MAX,
    )

    # 1. Domain feasibility (non-vacuity) check: A(x) must be SAT.
    s_dom = z3.Solver()
    s_dom.add(admissible)
    dom_res = str(s_dom.check())
    dom_sample = extract_witness(s_dom.model(), vars_map) if dom_res == "sat" else None

    # 2. Intermediate Java 32-bit int range proof for `limit - reserved`:
    # Since 0 <= reserved <= limit <= 2147483647:
    #   minimum of (limit - reserved) is 0 >= -2147483648
    #   maximum of (limit - reserved) is limit - 0 <= 2147483647
    # Hence mathematical-integer subtraction equals 32-bit signed two's-complement subtraction.
    s_range = z3.Solver()
    diff = limit - reserved
    s_range.add(admissible, z3.Or(diff < INT32_MIN, diff > INT32_MAX))
    overflow_res = str(s_range.check())

    expected_prop = amount <= (limit - reserved)
    defective_impl = amount <= limit
    corrected_impl = amount <= (limit - reserved)

    # 3. Defective expression check: A(x) AND (defective_impl != expected_prop)
    s_bad = z3.Solver()
    s_bad.add(admissible, defective_impl != expected_prop)
    bad_res = str(s_bad.check())
    bad_witness = None
    bad_witness_audit = None
    if bad_res == "sat":
        bad_witness = extract_witness(s_bad.model(), vars_map)
        w_lim = bad_witness["limit"]
        w_res = bad_witness["reserved"]
        w_amt = bad_witness["amount"]
        in_domain = (0 <= w_res <= w_lim <= INT32_MAX) and (0 < w_amt <= INT32_MAX)
        defective_val = eval_defective(w_lim, w_res, w_amt)
        corrected_val = eval_corrected(w_lim, w_res, w_amt)
        expected_val = eval_expected(w_lim, w_res, w_amt)
        bad_witness_audit = {
            "admissible_satisfied": in_domain,
            "expected_spec_value": expected_val,
            "defective_expr_value": defective_val,
            "corrected_expr_value": corrected_val,
            "defective_mismatches_expected": defective_val != expected_val,
            "corrected_matches_expected": corrected_val == expected_val,
        }

    # 4. Corrected expression check: A(x) AND (corrected_impl != expected_prop)
    s_ok = z3.Solver()
    s_ok.add(admissible, corrected_impl != expected_prop)
    ok_res = str(s_ok.check())

    # 5. Vacuity negative control: contradictory precondition (0 < amount AND amount <= 0)
    contradictory_domain = z3.And(admissible, amount <= 0)
    s_vac_dom = z3.Solver()
    s_vac_dom.add(contradictory_domain)
    vac_dom_res = str(s_vac_dom.check())

    # Notice: without the feasibility check, checking V = A_contradictory AND (defective != expected)
    # returns UNSAT even on the defective expression! KAI fails closed to INCONCLUSIVE because vac_dom_res != 'sat'.
    s_vac_violation = z3.Solver()
    s_vac_violation.add(contradictory_domain, defective_impl != expected_prop)
    vac_raw_violation_res = str(s_vac_violation.check())
    vac_classified_verdict = "INCONCLUSIVE" if vac_dom_res != "sat" else ("VIOLATED" if vac_raw_violation_res == "sat" else "PROVEN")

    report = {
        "verified_artifact_kind": "z3_expression_model",
        "scope_notice": "Proves or refutes the mathematical-integer expression model with int32 bounds only; does NOT verify Java source code.",
        "python_version": sys.version.split()[0],
        "z3_version": z3.get_version_string(),
        "domain_feasibility": {
            "solver_result": dom_res,
            "sample_point": dom_sample,
        },
        "int32_subtraction_range_proof": {
            "overflow_query_result": overflow_res,
            "in_int32_range_proven": overflow_res == "unsat",
            "explanation": "0 <= reserved <= limit <= 2147483647 implies 0 <= limit - reserved <= 2147483647, within [-2147483648, 2147483647].",
        },
        "cases": {
            "defective_expression": {
                "expression": "amount <= limit",
                "property": "result == (amount <= limit - reserved)",
                "domain_feasible": dom_res == "sat",
                "violation_solver_result": bad_res,
                "verdict": "VIOLATED" if (dom_res == "sat" and bad_res == "sat" and bad_witness_audit and bad_witness_audit["defective_mismatches_expected"]) else "INCONCLUSIVE",
                "witness": bad_witness,
                "witness_evaluation": bad_witness_audit,
            },
            "corrected_expression": {
                "expression": "amount <= limit - reserved",
                "property": "result == (amount <= limit - reserved)",
                "domain_feasible": dom_res == "sat",
                "violation_solver_result": ok_res,
                "verdict": "PROVEN" if (dom_res == "sat" and ok_res == "unsat" and overflow_res == "unsat") else "INCONCLUSIVE",
            },
            "contradictory_precondition_control": {
                "domain": "0 <= reserved <= limit <= 2147483647 AND 0 < amount <= 2147483647 AND amount <= 0",
                "expression": "amount <= limit",
                "domain_feasibility_result": vac_dom_res,
                "raw_violation_query_result": vac_raw_violation_res,
                "verdict": vac_classified_verdict,
                "reason": "Admissible domain is unsatisfiable (vacuous precondition); universal proof claim blocked.",
            },
        },
    }
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
