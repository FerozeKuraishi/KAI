```python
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
```

```diff
diff --git a/src/kai_verifier/adapters/sql/worker_sql_runner.py b/src/kai_verifier/adapters/sql/worker_sql_runner.py
index 1234567..89abcdef 100644
--- a/src/kai_verifier/adapters/sql/worker_sql_runner.py
+++ b/src/kai_verifier/adapters/sql/worker_sql_runner.py
@@ -100,6 +100,7 @@ class UnsupportedSQLError(ValueError):
 class SQLSemanticError(ValueError):
     """Raised when SQL query references undeclared columns, mismatched types, or bad parameters."""
 
+FORBIDDEN_CLAUSES = ("with", "order")
 
 def extract_param_name(node: exp.Expression) -> str:
     if isinstance(node, exp.Placeholder):
@@ -160,6 +161,10 @@ def parse_and_validate_select(sql_text: str, dialect: str, expected_table: str) -> e
         raise UnsupportedSQLError("Exactly one SQL statement is required")
 
     stmt = statements[0]
+    if isinstance(stmt, exp.With):
+        raise UnsupportedSQLError("CTEs (WITH) are unsupported in M2-01 fragment")
+
+    for clause_key in FORBIDDEN_CLAUSES:
     if not isinstance(stmt, exp.Select):
         raise UnsupportedSQLError(f"Only single-table SELECT is supported, got {type(stmt).__name__}")
 
@@ -170,6 +175,10 @@ def parse_and_validate_select(sql_text: str, dialect: str, expected_table: str) -> e
         raise UnsupportedSQLError("CTEs (WITH) are unsupported in M2-01 fragment")
 
     for clause_key in FORBIDDEN_CLAUSES:
+        val = stmt.args.get(clause_key)
+        if val:
+            raise UnsupportedSQLError(f"Unsupported SELECT clause/modifier: {clause_key}")
+
     # Reject aggregates or subqueries anywhere in projections or predicates
     for sub in stmt.walk():
         if isinstance(sub, (exp.Subquery, exp.Exists, exp.AggFunc, exp.Window, exp.Null, exp.Is, exp.Like, exp.ILike)):
```