"""Self-contained SQL AST whitelist + Z3 row-selection verifier + independent concrete
row evaluator executed INSIDE the isolated Linux worker (M2-01).
"""
from __future__ import annotations

import json
import sys
from typing import Any

import sqlglot
from sqlglot import exp
import z3

SUPPORTED_DIALECTS: frozenset[str] = frozenset({"postgres", "mysql", "sqlite", "tsql"})
SUPPORTED_COL_TYPES: frozenset[str] = frozenset({"int", "string", "bool"})

ALLOWED_WHERE_NODES: tuple[type[exp.Expression], ...] = (
    exp.Paren,
    exp.And,
    exp.Or,
    exp.Not,
    exp.EQ,
    exp.NEQ,
    exp.LT,
    exp.LTE,
    exp.GT,
    exp.GTE,
    exp.In,
    exp.Column,
    exp.Identifier,
    exp.Placeholder,
    exp.Parameter,
    exp.Var,
    exp.Literal,
    exp.Boolean,
    exp.Neg,
)

# Allowlist of populated SELECT arguments. Any other populated key (CTEs, joins, grouping,
# DISTINCT, INTO, locks, ...) is rejected. Key names are version-sensitive in sqlglot
# (e.g. "with" in 25.34 vs "with_" later), so the guard never relies on a denylisted key name.
ALLOWED_SELECT_ARGS: frozenset[str] = frozenset(
    {"expressions", "from", "from_", "where", "order", "limit", "offset"}
)

# Tree-wide constructs outside the verified fragment, checked by node type.
FORBIDDEN_NODES: tuple[type[exp.Expression], ...] = (
    exp.With,
    exp.CTE,
    exp.Subquery,
    exp.Exists,
    exp.AggFunc,
    exp.Window,
    exp.Join,
    exp.Lateral,
    exp.Union,
    exp.Null,
    exp.Is,
    exp.Like,
    exp.ILike,
)


class UnsupportedSQLError(ValueError):
    """Raised when SQL query uses any construct outside the verified single-table fragment."""


class SQLSemanticError(ValueError):
    """Raised when SQL query references undeclared columns, mismatched types, or bad parameters."""


def extract_param_name(node: exp.Expression) -> str:
    if isinstance(node, exp.Placeholder):
        name = node.name
        if not name or name == "?":
            raise UnsupportedSQLError("Positional '?' placeholders are unsupported; use named parameters (:param)")
        return str(name)
    if isinstance(node, exp.Parameter):
        inner = node.this
        name = inner.name if isinstance(inner, exp.Expression) else str(inner)
        if not name:
            raise UnsupportedSQLError("Unnamed SQL parameter unsupported")
        return str(name)
    raise UnsupportedSQLError(f"Unsupported parameter node: {type(node).__name__}")


def parse_and_validate_select(sql_text: str, dialect: str, expected_table: str) -> exp.Select:
    if dialect not in SUPPORTED_DIALECTS:
        raise UnsupportedSQLError(f"Unsupported SQL dialect: {dialect!r}")
    try:
        statements = sqlglot.parse(sql_text, read=dialect)
    except Exception as exc:
        raise SQLSemanticError(f"SQL parse error ({dialect}): {exc}") from exc

    if len(statements) != 1 or statements[0] is None:
        raise UnsupportedSQLError("Exactly one SQL statement is required")

    stmt = statements[0]
    if not isinstance(stmt, exp.Select):
        raise UnsupportedSQLError(f"Only single-table SELECT is supported, got {type(stmt).__name__}")

    for clause_key, val in stmt.args.items():
        if val and clause_key not in ALLOWED_SELECT_ARGS:
            raise UnsupportedSQLError(f"Unsupported SELECT clause/modifier: {clause_key}")

    # Reject CTEs, joins, aggregates, subqueries and NULL logic anywhere in the statement
    for sub in stmt.walk():
        if isinstance(sub, FORBIDDEN_NODES):
            raise UnsupportedSQLError(f"Unsupported SQL construct: {type(sub).__name__}")

    from_clause = stmt.args.get("from_") or stmt.args.get("from")
    if from_clause is None or not isinstance(from_clause.this, exp.Table):
        raise UnsupportedSQLError("SELECT must read from a single base table")

    table_name = from_clause.this.name
    if table_name.lower() != expected_table.lower():
        raise UnsupportedSQLError(
            f"Query table {table_name!r} does not match declared schema table {expected_table!r}"
        )

    where_clause = stmt.args.get("where")
    if where_clause is not None:
        for node in where_clause.this.walk():
            if not isinstance(node, ALLOWED_WHERE_NODES):
                raise UnsupportedSQLError(f"Unsupported WHERE AST node: {type(node).__name__}")

    return stmt


class Z3SQLCompiler:
    def __init__(
        self,
        columns: dict[str, str],
        param_types: dict[str, str],
        bound_params: dict[str, Any],
        caller_tenant_type: str,
        caller_tenant_value: Any | None,
        caller_tenant_param: str | None,
    ) -> None:
        self.columns = {k.lower(): v for k, v in columns.items()}
        self.orig_col_names = {k.lower(): k for k in columns.keys()}
        self.param_types = dict(param_types)
        self.bound_params = dict(bound_params)

        self.row_syms: dict[str, Any] = {}
        for col_lc, ctype in self.columns.items():
            orig = self.orig_col_names[col_lc]
            self.row_syms[col_lc] = self._mk_sym(f"row_{orig}", ctype)

        self.caller_sym = self._mk_sym("caller_tenant", caller_tenant_type)
        # The declared domain is every non-null value of each sort. Strings include ''; adding
        # length or range restrictions here would hide bypasses outside the restricted domain.
        self.constraints: list[Any] = []

        if caller_tenant_value is not None:
            self.constraints.append(self.caller_sym == self._mk_val(caller_tenant_value, caller_tenant_type))

        self.param_syms: dict[str, Any] = {}
        for pname, ptype in self.param_types.items():
            ps = self._mk_sym(f"param_{pname}", ptype)
            self.param_syms[pname] = ps
            if pname in self.bound_params:
                self.constraints.append(ps == self._mk_val(self.bound_params[pname], ptype))
            elif caller_tenant_param and pname == caller_tenant_param:
                self.constraints.append(ps == self.caller_sym)

    def _mk_sym(self, name: str, t: str) -> Any:
        if t == "int":
            return z3.Int(name)
        if t == "string":
            return z3.String(name)
        if t == "bool":
            return z3.Bool(name)
        raise UnsupportedSQLError(f"Unsupported column/param sort: {t!r}")

    def _mk_val(self, val: Any, t: str) -> Any:
        if t == "bool":
            if not isinstance(val, bool):
                raise SQLSemanticError(f"Expected bool value, got {val!r}")
            return z3.BoolVal(val)
        if t == "int":
            if isinstance(val, bool) or not isinstance(val, int):
                raise SQLSemanticError(f"Expected int value, got {val!r}")
            return z3.IntVal(val)
        if t == "string":
            if not isinstance(val, str):
                raise SQLSemanticError(f"Expected string value, got {val!r}")
            return z3.StringVal(val)
        raise UnsupportedSQLError(f"Unsupported sort {t!r}")

    def compile_expr(self, node: exp.Expression) -> tuple[Any, str]:
        if isinstance(node, exp.Paren):
            return self.compile_expr(node.this)
        if isinstance(node, exp.Boolean):
            return z3.BoolVal(bool(node.this)), "bool"
        if isinstance(node, exp.Neg):
            inner, t = self.compile_expr(node.this)
            if t != "int":
                raise SQLSemanticError("Unary minus requires int operand")
            return -inner, "int"
        if isinstance(node, exp.Literal):
            if node.is_string:
                return z3.StringVal(str(node.this)), "string"
            return z3.IntVal(int(node.this)), "int"
        if isinstance(node, exp.Column):
            cname = node.name.lower()
            if cname not in self.columns:
                raise SQLSemanticError(f"Undeclared column in WHERE predicate: {node.name!r}")
            return self.row_syms[cname], self.columns[cname]
        if isinstance(node, (exp.Placeholder, exp.Parameter)):
            pname = extract_param_name(node)
            if pname not in self.param_syms:
                raise SQLSemanticError(f"Undeclared query parameter :{pname}")
            return self.param_syms[pname], self.param_types[pname]

        if isinstance(node, exp.Not):
            sub, t = self.compile_expr(node.this)
            if t != "bool":
                raise SQLSemanticError("NOT requires boolean operand")
            return z3.Not(sub), "bool"
        if isinstance(node, exp.And):
            l_z3, lt = self.compile_expr(node.this)
            r_z3, rt = self.compile_expr(node.expression)
            if lt != "bool" or rt != "bool":
                raise SQLSemanticError("AND requires boolean operands")
            return z3.And(l_z3, r_z3), "bool"
        if isinstance(node, exp.Or):
            l_z3, lt = self.compile_expr(node.this)
            r_z3, rt = self.compile_expr(node.expression)
            if lt != "bool" or rt != "bool":
                raise SQLSemanticError("OR requires boolean operands")
            return z3.Or(l_z3, r_z3), "bool"

        if isinstance(node, (exp.EQ, exp.NEQ, exp.LT, exp.LTE, exp.GT, exp.GTE)):
            l_z3, lt = self.compile_expr(node.this)
            r_z3, rt = self.compile_expr(node.expression)
            if lt != rt:
                raise SQLSemanticError(f"Type mismatch in SQL comparison: {lt} vs {rt}")
            if isinstance(node, exp.EQ):
                return l_z3 == r_z3, "bool"
            if isinstance(node, exp.NEQ):
                return l_z3 != r_z3, "bool"
            if lt != "int":
                raise UnsupportedSQLError(f"Ordering comparison {type(node).__name__} supported only on int, got {lt}")
            if isinstance(node, exp.LT):
                return l_z3 < r_z3, "bool"
            if isinstance(node, exp.LTE):
                return l_z3 <= r_z3, "bool"
            if isinstance(node, exp.GT):
                return l_z3 > r_z3, "bool"
            return l_z3 >= r_z3, "bool"

        if isinstance(node, exp.In):
            lhs_z3, lt = self.compile_expr(node.this)
            opts = node.expressions or []
            if not opts:
                return z3.BoolVal(False), "bool"
            disj = []
            for item in opts:
                iz3, it = self.compile_expr(item)
                if it != lt:
                    raise SQLSemanticError(f"Type mismatch inside IN list: {lt} vs {it}")
                disj.append(lhs_z3 == iz3)
            return z3.Or(*disj), "bool"

        raise UnsupportedSQLError(f"Unsupported SQL expression node: {type(node).__name__}")

    def extract_witness(self, model: z3.ModelRef) -> dict[str, Any]:
        row_out: dict[str, Any] = {}
        for col_lc, ctype in self.columns.items():
            orig = self.orig_col_names[col_lc]
            row_out[orig] = self._eval_sym(model, self.row_syms[col_lc], ctype)
        params_out: dict[str, Any] = {}
        for pname, ptype in self.param_types.items():
            params_out[pname] = self._eval_sym(model, self.param_syms[pname], ptype)
        caller_type = self.columns[next(iter(self.columns))]  # overwritten below accurately
        return {"row": row_out, "params": params_out}

    def _eval_sym(self, model: z3.ModelRef, sym: Any, t: str) -> Any:
        ev = model.eval(sym, model_completion=True)
        if t == "bool":
            return bool(z3.is_true(ev))
        if t == "int":
            return int(ev.as_long())
        if t == "string":
            return str(ev.as_string())
        raise ValueError(t)


def eval_sql_concrete(node: exp.Expression | None, row_lc: dict[str, Any], params: dict[str, Any]) -> Any:
    """Independent pure-Python SQL WHERE evaluator (no Z3) to audit candidate violating rows."""
    if node is None:
        return True
    if isinstance(node, exp.Paren):
        return eval_sql_concrete(node.this, row_lc, params)
    if isinstance(node, exp.Boolean):
        return bool(node.this)
    if isinstance(node, exp.Neg):
        return -int(eval_sql_concrete(node.this, row_lc, params))
    if isinstance(node, exp.Literal):
        return str(node.this) if node.is_string else int(node.this)
    if isinstance(node, exp.Column):
        return row_lc[node.name.lower()]
    if isinstance(node, (exp.Placeholder, exp.Parameter)):
        return params[extract_param_name(node)]
    if isinstance(node, exp.Not):
        return not bool(eval_sql_concrete(node.this, row_lc, params))
    if isinstance(node, exp.And):
        return bool(eval_sql_concrete(node.this, row_lc, params)) and bool(
            eval_sql_concrete(node.expression, row_lc, params)
        )
    if isinstance(node, exp.Or):
        return bool(eval_sql_concrete(node.this, row_lc, params)) or bool(
            eval_sql_concrete(node.expression, row_lc, params)
        )
    if isinstance(node, exp.EQ):
        return eval_sql_concrete(node.this, row_lc, params) == eval_sql_concrete(node.expression, row_lc, params)
    if isinstance(node, exp.NEQ):
        return eval_sql_concrete(node.this, row_lc, params) != eval_sql_concrete(node.expression, row_lc, params)
    if isinstance(node, exp.LT):
        return int(eval_sql_concrete(node.this, row_lc, params)) < int(
            eval_sql_concrete(node.expression, row_lc, params)
        )
    if isinstance(node, exp.LTE):
        return int(eval_sql_concrete(node.this, row_lc, params)) <= int(
            eval_sql_concrete(node.expression, row_lc, params)
        )
    if isinstance(node, exp.GT):
        return int(eval_sql_concrete(node.this, row_lc, params)) > int(
            eval_sql_concrete(node.expression, row_lc, params)
        )
    if isinstance(node, exp.GTE):
        return int(eval_sql_concrete(node.this, row_lc, params)) >= int(
            eval_sql_concrete(node.expression, row_lc, params)
        )
    if isinstance(node, exp.In):
        lhs = eval_sql_concrete(node.this, row_lc, params)
        return any(lhs == eval_sql_concrete(o, row_lc, params) for o in (node.expressions or []))
    raise UnsupportedSQLError(f"Cannot concretely evaluate {type(node).__name__}")


def main() -> int:
    with open("/work/in/job.json", "r", encoding="utf-8") as f:
        job = json.load(f)

    sql_text: str = job["sql"]
    spec: dict[str, Any] = job["spec"]
    dialect: str = str(spec.get("dialect", "postgres")).lower()
    table: str = str(spec["table"])
    columns: dict[str, str] = spec["columns"]
    tenant_col: str = str(spec["tenant_column"])
    param_types: dict[str, str] = spec.get("parameters") or {}
    bound_params: dict[str, Any] = spec.get("bound_params") or {}
    caller_tenant_param: str | None = spec.get("caller_tenant_param")
    caller_tenant_value: Any | None = spec.get("caller_tenant_value")
    timeout_ms: int = max(200, int(job.get("query_timeout_ms", 10_000)))

    try:
        if not spec.get("non_null_columns", True):
            raise UnsupportedSQLError("Three-valued NULL column semantics are outside M2-01 non-null fragment")
        for ctype in list(columns.values()) + list(param_types.values()):
            if ctype not in SUPPORTED_COL_TYPES:
                raise UnsupportedSQLError(f"Unsupported column/parameter type {ctype!r}")
        if tenant_col.lower() not in {c.lower() for c in columns}:
            raise SQLSemanticError(f"tenant_column {tenant_col!r} missing from declared columns")

        stmt = parse_and_validate_select(sql_text, dialect=dialect, expected_table=table)
        t_sort = {k.lower(): v for k, v in columns.items()}[tenant_col.lower()]

        comp = Z3SQLCompiler(
            columns=columns,
            param_types=param_types,
            bound_params=bound_params,
            caller_tenant_type=t_sort,
            caller_tenant_value=caller_tenant_value,
            caller_tenant_param=caller_tenant_param,
        )

        where_node = stmt.args.get("where")
        pred_ast = where_node.this if where_node is not None else None
        if pred_ast is not None:
            pred_z3, pt = comp.compile_expr(pred_ast)
            if pt != "bool":
                raise SQLSemanticError("WHERE predicate must evaluate to bool")
        else:
            pred_z3 = z3.BoolVal(True)

    except UnsupportedSQLError as exc:
        print(json.dumps({"status": "UNSUPPORTED", "reason": str(exc), "sqlglot_version": sqlglot.__version__}))
        return 0
    except SQLSemanticError as exc:
        print(json.dumps({"status": "ERROR", "reason": str(exc), "sqlglot_version": sqlglot.__version__}))
        return 0

    # 1. Selection feasibility check (non-vacuous query)
    s_feas = z3.Solver()
    s_feas.set("timeout", timeout_ms)
    s_feas.add(*comp.constraints, pred_z3)
    feas_res = str(s_feas.check())
    if feas_res == "unsat":
        print(
            json.dumps(
                {
                    "status": "INCONCLUSIVE",
                    "reason": "Vacuous SQL predicate: query cannot select any row under declared domain",
                    "sqlglot_version": sqlglot.__version__,
                    "z3_version": z3.get_version_string(),
                }
            )
        )
        return 0
    if feas_res != "sat":
        print(
            json.dumps(
                {
                    "status": "INCONCLUSIVE",
                    "reason": f"Feasibility check returned {feas_res}",
                    "sqlglot_version": sqlglot.__version__,
                }
            )
        )
        return 0

    # 2. Tenant isolation violation query: selected(r) AND r[tenant_col] != caller_tenant
    s_viol = z3.Solver()
    s_viol.set("timeout", timeout_ms)
    s_viol.add(*comp.constraints, pred_z3, comp.row_syms[tenant_col.lower()] != comp.caller_sym)
    v_res = str(s_viol.check())

    if v_res == "unsat":
        print(
            json.dumps(
                {
                    "status": "PROVEN",
                    "reason": f"Every selected row from {table!r} has {tenant_col} == caller_tenant under non-null predicate semantics",
                    "sqlglot_version": sqlglot.__version__,
                    "z3_version": z3.get_version_string(),
                    "dialect": dialect,
                }
            )
        )
        return 0

    if v_res == "sat":
        model = s_viol.model()
        extracted = comp.extract_witness(model)
        caller_val = comp._eval_sym(model, comp.caller_sym, t_sort)
        row_lc = {k.lower(): v for k, v in extracted["row"].items()}
        params_val = extracted["params"]

        # Independent concrete AST evaluation audit!
        selected_concretely = bool(eval_sql_concrete(pred_ast, row_lc, params_val))
        row_tenant_val = row_lc[tenant_col.lower()]
        bindings_ok = all(params_val.get(k) == v for k, v in bound_params.items()) and (
            True if not caller_tenant_param or caller_tenant_param in bound_params else params_val.get(caller_tenant_param) == caller_val
        )
        valid_audit = selected_concretely and (row_tenant_val != caller_val) and bindings_ok

        print(
            json.dumps(
                {
                    "status": "VIOLATED" if valid_audit else "ERROR",
                    "witness_validated": valid_audit,
                    "witness": {
                        "caller_tenant": caller_val,
                        "bound_parameters": params_val,
                        "selected_row": extracted["row"],
                    },
                    "expected_tenant": caller_val,
                    "actual_row_tenant": row_tenant_val,
                    "reason": (
                        f"Query selects row belonging to tenant {row_tenant_val!r} when caller tenant is {caller_val!r}"
                        if valid_audit
                        else "Adapter error: concrete SQL row evaluator disagreed with Z3 witness"
                    ),
                    "sqlglot_version": sqlglot.__version__,
                    "z3_version": z3.get_version_string(),
                    "dialect": dialect,
                }
            )
        )
        return 0

    print(
        json.dumps(
            {
                "status": "INCONCLUSIVE",
                "reason": f"Solver returned {v_res} ({s_viol.reason_unknown()})",
                "sqlglot_version": sqlglot.__version__,
            }
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
