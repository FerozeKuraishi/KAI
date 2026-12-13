```python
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

        allowed_clauses = {"expressions", "from", "where", "order", "limit", "offset"}
        for clause_key in stmt.args:
            if clause_key not in allowed_clauses:
                raise UnsupportedSQLError(f"Unsupported SELECT clause/modifier: {clause_key}")

        for node in stmt.walk():
            if isinstance(node, (exp.With, exp.CTE)):
                raise UnsupportedSQLError("CTEs (WITH) are unsupported in M2-01 fragment")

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
```