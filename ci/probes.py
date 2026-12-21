"""One read-only statement for the reviewed course SQL. No Python or Jinja evaluation.

The normal dbt Build and Test remain mandatory. These checks change inputs only
inside SELECTs. Never pass arbitrary templates through this course-specific adapter.
"""
from pathlib import Path
import re


def halt(message):
    raise SystemExit("STOP: " + message)


files = {
    "stg_customers": "models/staging/stg_customers.sql",
    "stg_orders": "models/staging/stg_orders.sql",
    "dim_customer": "models/marts/dim_customer.sql",
    "fct_order": "models/marts/fct_order.sql",
    "mart_revenue_by_region": "models/marts/mart_revenue_by_region.sql",
    "region_vs_target": "models/analysis/region_vs_target.sql",
    "pct_of_target": "macros/pct_of_target.sql",
    "assert_sales_totals": "tests/assert_sales_totals.sql",
    "assert_valid_orders": "tests/assert_valid_orders.sql",
    "non_negative": "tests/generic/non_negative.sql",
}
table_models = {"dim_customer", "fct_order", "mart_revenue_by_region"}

# Keep comments and literal contents separate. In particular a closing parenthesis
# inside a string cannot close the outer query. No trailing comments or extra SQL.
token = re.compile(r"""'(?:[^'\\]|'')*'|"[A-Za-z_][A-Za-z_0-9]*"|--[^\r\n]*|/\*.*?\*/|
                      [A-Za-z_][A-Za-z_0-9]*|\d+(?:\.\d+)?|\s+|::|<>|!=|<=|>=|\|\||[.,=+*/<>()%;-]""",
                   re.S | re.X)
functions = set("""abs cast ceil coalesce count count_if date date_trunc date_from_parts year month decimal div0
    div0null equal_null floor greatest iff ifnull least lower ltrim max min mod nullif nullifzero
    number numeric nvl nvl2 replace round rtrim sum to_date to_decimal to_number to_varchar
    trim trunc upper varchar zeroifnull row_number dense_rank rank avg booland_agg boolor_agg""".split())
syntax = set("select distinct as from join where when then else having on using or and in not over by exists except all qualify".split())
forbidden = set("""alter begin call copy create delete describe drop execute get grant insert into
    merge put remove rename revoke set show truncate unpivot update use recursive lateral""".split())


def unsupported(path, text, pos, hint=None):
    line = text.count("\n", 0, pos) + 1
    # Display an identifier or punctuation, never a literal, expression or line of SQL.
    word = re.match(r"[A-Za-z_][A-Za-z_0-9]{0,62}", text[pos:])
    item = hint or (word[0] if word else ascii(text[pos:pos+1]))
    guidance = ("SIGN is outside this course adapter. Save your attempt and try "
                "NOT ({{ column_name }} >= 0) in the negative-value test."
                if item.lower() == "sign" else
                "This check supports a limited SQL subset. Keep your draft. Check SELECT, ref/source and course templates.")
    halt(f"Unsupported SQL in {path} (line {line}, token {item}). {guidance}")


def cte_headers(words, offsets, text, path):
    """Mark only the identifier list of a WITH declaration, never an expression."""
    closing, opened = {}, []
    for i, word in enumerate(words):
        if word == "(":
            opened.append(i)
        if word == ")" and opened:
            closing[opened.pop()] = i
    columns, aliases = set(), {}
    ident = re.compile(r"[a-z_][a-z_0-9]*")
    for i, word in enumerate(words):
        if word != "with" or (i and words[i-1] != "("):
            continue
        j = i + 1
        while j < len(words):
            alias = words[j]
            if not ident.fullmatch(alias):
                unsupported(path, text, offsets[j])
            j += 1
            if j in closing:
                names = words[j + 1:closing[j]]
                if (not len(names) % 2 or any(not ident.fullmatch(w) for w in names[::2])
                        or any(w != "," for w in names[1::2])):
                    unsupported(path, text, offsets[j])
                columns.add(j)
                j = closing[j] + 1
            if words[j:j+2] != ["as", "("] or j+1 not in closing or words[j+2] not in ("select", "with"):
                unsupported(path, text, offsets[min(j,len(words)-1)])
            aliases[j+1] = alias
            j = closing[j+1] + 1
            if words[j:j+1] != [","]:
                break
            j += 1
    return columns, aliases


def select_only(text, path, inputs):
    words, offsets, pieces = [], [], []
    if len(text) > 16000:
        unsupported(path, text, 16000, "length limit")
    pos = 0
    while pos < len(text):
        match = token.match(text, pos)
        if not match:
            unsupported(path, text, pos)
        value = match.group()
        if value.startswith(("--", "/*")):
            pieces.append(" ")
        else:
            pieces.append(value)
            if not value.isspace():
                words.append(value.lower())
                offsets.append(pos)
        pos = match.end()
    # Check CLI substitution markers after removing ordinary SQL comments.
    sql = "".join(pieces)
    if any(x in sql for x in ("<%", "%>", "&", "$", "\\", "\x00")):
        for i, word in enumerate(words):
            if word in ("<", "%") or any(c in word for c in ("&", "$", "\\", "\x00", "<%", "%>")):
                unsupported(path, text, offsets[i])
        unsupported(path, text, 0, "CLI substitution")
    if words and words[-1] == ";":
        words.pop()
    if not words or words[0] not in ("select", "with"):
        unsupported(path, text, offsets[0] if offsets else 0)

    # Admit injected inputs and completed, local CTEs. A comparison's FROM is
    # not a table reference. Check comma joins and nested SELECTs separately.
    columns, aliases = cte_headers(words, offsets, text, path)
    local, in_from, stack = set(inputs), False, []
    for i, word in enumerate(words):
        if word in forbidden or word in (";", "___"):
            unsupported(path, text, offsets[i])
        if word in ("where", "group", "having", "qualify", "order", "union", "except", "intersect", "limit"):
            in_from = False
        comparison = word == "from" and (words[i-2:i] == ["is", "distinct"] or
                                          words[i-3:i] == ["is", "not", "distinct"])
        if (word in ("from", "join") and not comparison) or (in_from and word == ","):
            in_from = True
            if i+1 == len(words):
                unsupported(path, text, offsets[i])
            if words[i+1] == "(":
                if i+2 == len(words) or words[i+2] not in ("select", "with"):
                    unsupported(path, text, offsets[min(i+2, len(words)-1)])
            elif words[i+1] not in local or words[i+2:i+3] == ["."]:
                unsupported(path, text, offsets[i+1])
        if word == "(":
            prev = words[i-1]
            if prev.startswith('"') or i not in columns and (prev[0].isalpha() or prev.startswith("_")) and (
                    prev not in functions | syntax or i > 1 and words[i-2] == "."):
                unsupported(path, text, offsets[i-1])
            alias = aliases.get(i)
            stack.append((local, in_from, alias, offsets[i]))
            local, in_from = local.copy(), False
        if word == ")":
            if not stack:
                unsupported(path, text, offsets[i])
            local, in_from, alias, _ = stack.pop()
            if alias:
                local.add(alias)
    if stack:
        unsupported(path, text, stack[-1][-1])
    return sql.strip().removesuffix(";").strip()


def blank(match):
    """Preserve line numbers for diagnostics in the original course file."""
    return re.sub(r"[^\n]", " ", match[0])


def skip_comments(text, start, path):
    seen = start
    while m := re.compile(r"\s+|--[^\r\n]*|/\*.*?\*/", re.S).match(text, seen):
        if "{{" in m[0] or "{%" in m[0]:
            unsupported(path, text, seen, "template inside SQL comment")
        seen = m.end()
    return seen


def body(name):
    path = files[name]
    source = Path(path)
    if any(p.is_symlink() for p in (source, *source.parents)) or not source.is_file():
        halt("Missing or linked SQL: " + path)
    if source.stat().st_size > 64000:
        halt("SQL input too large: " + path)
    try:
        text = source.read_text(encoding="utf-8-sig")
    except UnicodeError:
        halt("Expected UTF-8 SQL: " + path)
    if len(text) > 16000:
        unsupported(path, text, 16000, "length limit")
    text = re.sub(r"{#.*?#}", blank, text, flags=re.S)
    # Strip only leading whitespace/comments, outside SQL strings, before
    # matching config or a macro/test signature. Preserve diagnostic lines.
    start = skip_comments(text, 0, path)
    text = re.sub(r"[^\n]", " ", text[:start]) + text[start:]
    if path.startswith("models/"):
        # Only the existing model's materialization may be repeated literally.
        # Do not silently drop hooks, aliases, expressions or arbitrary config.
        kind = "table" if name in table_models else "view"
        header = r"""^\s*{{\s*config\s*\(\s*materialized\s*=\s*(['"])""" + kind + r"""\1\s*\)\s*}}"""
        text = re.sub(header, blank, text, count=1)
    if name in ("pct_of_target", "non_negative"):
        kind, arguments = (("macro", "actual,target") if name == "pct_of_target"
                           else ("test", "model,column_name"))
        args = r"\s*,\s*".join(arguments.split(","))
        head = r"{%-?\s*" + kind + r"\s+" + name + r"\s*\(\s*" + args + r"\s*\)\s*-?%}"
        tail = r"{%-?\s*end" + kind + r"\s*-?%}"
        match = re.match(r"\s*" + head + r"(.*?)" + tail, text, re.S)
        if not match or skip_comments(text, match.end(), path) != len(text):
            halt("Use the course " + kind + " signature in " + path)
        text = "\n" * text.count("\n", 0, match.start(1)) + match[1]
    command = re.search(r"{%-?\s*", text)
    if command:
        unsupported(path, text, command.end())
    return text


def render(name, inputs):
    used = set()
    source = body(name)

    def expand(match):
        expr = match[1].strip()
        breaks = "\n" * match[0].count("\n")
        if name == "non_negative" and expr in ("column_name", "model"):
            used.add(expr)
            return inputs[expr] + breaks
        call = re.fullmatch(r"""(source|ref|pct_of_target)\s*\(\s*(['"])([\w.]+)\2\s*(?:,\s*(['"])([\w.]+)\4\s*)?\)""", expr)
        if call:
            func, a, b = call[1], call[3], call[5]
            if func == "pct_of_target" and name == "region_vs_target" and b:
                template = body("pct_of_target")
                for arg, value in (("actual", a), ("target", b)):
                    template = re.sub(r"{{-?\s*" + arg + r"\s*-?}}", value, template)
                used.add(func)
                select_only("SELECT " + template, files[func], ())
                return "(" + template + ")" + breaks
            if (func == "ref" and b is None and not a.startswith("raw_")) or (
                    func == "source" and a == "sales_raw" and b and b.startswith("raw_")):
                key = b or a
                if key in inputs:
                    used.add(key)
                    return inputs[key] + breaks
        unsupported(files[name], source, match.start(1))

    text = re.sub(r"{{-?\s*(.*?)\s*-?}}", expand, source, flags=re.S)
    sql = select_only(text, files[name], (v for k, v in inputs.items() if k != "column_name"))
    if name == "region_vs_target" and "pct_of_target" not in used:
        halt("Expected a call to pct_of_target in " + files[name])
    if not inputs.keys() <= used:
        halt("Missing input in " + files[name] + ": " + ", ".join(sorted(inputs.keys() - used)))
    return sql


def query(refunds=False, *, _extend=None):
    if refunds:
        halt("This workflow only checks sales")
    parts, checks, labels = [], [], []

    def add(alias, sql):
        parts.append("a45_" + alias + " AS (\n" + sql + "\n)")
        return "a45_" + alias

    def model(name, alias=None, **inputs):
        return add(alias or name, render(name, inputs))

    def observe(label, statement):
        labels.append(label)
        checks.append("SELECT '" + label + "' AS probe_id, " + statement)

    def same(label, actual, columns, expected):
        # Multiset comparison detects duplicates, missing rows, extra rows and NULLs.
        observe(label, f"""COUNT(*) AS mismatches FROM (
          SELECT {columns} FROM (
            SELECT {columns}, 1 AS delta_n FROM {actual}
            UNION ALL SELECT {columns}, -1 FROM ({expected}) wanted
          ) signed_rows GROUP BY {columns} HAVING SUM(delta_n) <> 0
        ) differences""")

    def catches(label, test, input_name, bad):
        relation = add(label + "_input", bad)
        failures = model(test, label + "_result", **{input_name: relation})
        observe(label, f"CASE WHEN COUNT(*) > 0 THEN 0 ELSE 1 END AS mismatches FROM {failures}")

    rc = add("customers", """SELECT customer_id,
          CASE WHEN customer_id=102 THEN ' Birch ' ELSE customer_name END AS customer_name,
          CASE WHEN customer_id=102 THEN ' south ' ELSE region END AS region
          FROM A45_P47_DB.RAW.RAW_CUSTOMERS""")
    ro = add("orders", """SELECT order_id, customer_id, order_date,
          CASE WHEN order_id=1005 THEN ' complete ' ELSE status END AS status, order_amount
          FROM A45_P47_DB.RAW.RAW_ORDERS UNION ALL SELECT 1008,101,DATE '2026-10-06','COMPLETE',0""")
    sc = model("stg_customers", raw_customers=rc)
    so = model("stg_orders", raw_orders=ro)
    dim = model("dim_customer", stg_customers=sc)
    fact = model("fct_order", stg_orders=so, dim_customer=dim)
    sales = model("mart_revenue_by_region", fct_order=fact)
    for name in (sc, dim):
        same(name, name, "customer_id,customer_name,region", "SELECT * FROM A45_P47_DB.RAW.RAW_CUSTOMERS")
    same("status", so, "order_id,customer_id,order_date,order_status,order_amount",
         """SELECT order_id,customer_id,order_date,status AS order_status,order_amount
            FROM A45_P47_DB.RAW.RAW_ORDERS UNION ALL SELECT 1008,101,DATE '2026-10-06','COMPLETE',0""")
    # The reviewed CI fact itself must agree with the base sources, including the dimension.
    baseline = """SELECT o.order_id,o.customer_id,o.order_date,c.region,o.order_amount
        FROM A45_P47_DB.RAW.RAW_ORDERS o JOIN A45_P47_DB.RAW.RAW_CUSTOMERS c ON c.customer_id=o.customer_id
        WHERE o.order_id IN (1001,1002,1004,1005)"""
    cols = "order_id,customer_id,order_date,region,order_amount"
    same("fact_raw", "fct_order", cols, baseline)
    same("dim_raw", "dim_customer", "customer_id,customer_name,region", "SELECT * FROM A45_P47_DB.RAW.RAW_CUSTOMERS")
    same("zero", fact, cols, baseline + " UNION ALL SELECT 1008,101,DATE '2026-10-06','NORTH',0")
    same("sales_zero", sales, "region,order_count,total_revenue",
         "SELECT 'NORTH' AS region,4 AS order_count,230 AS total_revenue UNION ALL SELECT 'SOUTH',1,50")
    equal_facts = add("equal_facts", """SELECT order_id, customer_id, order_date, region,
        CASE WHEN order_id = 1001 THEN 80 ELSE order_amount END AS order_amount FROM fct_order""")
    equal_sales = model("mart_revenue_by_region", "equal_sales", fct_order=equal_facts)
    same("equal_sales", equal_sales, "region,order_count,total_revenue",
         "SELECT 'NORTH' AS region,3 AS order_count,190 AS total_revenue UNION ALL SELECT 'SOUTH',1,50")

    # Keep the original integer probes. Isolate small negative input, precision
    # in the regional mart and violations introduced only in the published fact.
    # Offsetting changes to two accepted orders leave 4/280 unchanged.
    # Compare both rows to catch lost precision even if totals still match.
    raw_cents = add("raw_cents", """SELECT order_id,customer_id,order_date,status,
        CASE order_id WHEN 1007 THEN -0.01 WHEN 1001 THEN 120.25 WHEN 1002 THEN 79.75
        ELSE order_amount END AS order_amount
        FROM A45_P47_DB.RAW.RAW_ORDERS""")
    staged_cents = model("stg_orders", "staged_cents", raw_orders=raw_cents)
    eligible = model("fct_order", "eligible_cents", stg_orders=staged_cents, dim_customer=dim)
    same("negative_cent", eligible, cols, """SELECT order_id,customer_id,order_date,region,
        CASE order_id WHEN 1001 THEN order_amount + 0.25 WHEN 1002 THEN order_amount - 0.25
        ELSE order_amount END AS order_amount FROM fct_order""")
    with_cents = add("with_cents", """SELECT order_id,customer_id,order_date,region,
        CASE WHEN order_id = 1001 THEN 120.25 ELSE order_amount END AS order_amount FROM fct_order""")
    cents_sales = model("mart_revenue_by_region", "cents_sales", fct_order=with_cents)
    same("sales_cents", cents_sales, "region,order_count,total_revenue",
         "SELECT 'NORTH' AS region,3 AS order_count,230.25 AS total_revenue UNION ALL SELECT 'SOUTH',1,50")
    negative_only = add("negative_only", """SELECT order_id,customer_id,order_date,region,
        CASE WHEN order_id = 1001 THEN -0.01 ELSE order_amount END AS order_amount FROM fct_order""")
    flagged = model("assert_valid_orders", "fact_negative_result", fct_order=negative_only,
                    stg_orders=so, dim_customer=dim)
    same("fact_negative_only", flagged, "order_id", "SELECT 1001 AS order_id")
    examples = add("examples", """SELECT 'third' AS region,1.00 AS total_revenue
        UNION ALL SELECT 'missing',NULL UNION ALL SELECT 'empty',230 UNION ALL SELECT 'zero',230""")
    targets = add("targets", """SELECT 'third' AS region,3.00 AS target_revenue
        UNION ALL SELECT 'missing',200 UNION ALL SELECT 'empty',NULL UNION ALL SELECT 'zero',0""")
    pct = model("region_vs_target", mart_revenue_by_region=examples, region_targets=targets)
    same("macro", pct, "region,total_revenue,target_revenue,pct_of_target",
         """SELECT 'third' AS region,1 AS total_revenue,3 AS target_revenue,33.33 AS pct_of_target
            UNION ALL SELECT 'missing',NULL,200,0 UNION ALL SELECT 'empty',230,NULL,NULL
            UNION ALL SELECT 'zero',230,0,NULL""")
    same("seed", "region_vs_target", "region,total_revenue,target_revenue,pct_of_target",
         """SELECT 'NORTH' AS region,230 AS total_revenue,200 AS target_revenue,115 AS pct_of_target
            UNION ALL SELECT 'SOUTH',50,100,50""")

    values = add("numbers", "SELECT -5 AS example_amount UNION ALL SELECT -0.01 UNION ALL SELECT 0 UNION ALL SELECT 0.01 UNION ALL SELECT 1 UNION ALL SELECT NULL")
    rejected = model("non_negative", model=values, column_name="example_amount")
    same("generic", rejected, "example_amount", "SELECT -5 AS example_amount UNION ALL SELECT -0.01")
    # Keep one otherwise valid order per missing staging value. A single absent
    # order has both fields NULL and cannot prove that each predicate works alone.
    staged = add("orders_with_nulls", f"""SELECT order_id,customer_id,order_date,order_status,order_amount FROM {so}
        UNION ALL SELECT 1010,101,DATE '2026-10-08',NULL,10
        UNION ALL SELECT 1011,NULL,DATE '2026-10-09','COMPLETE',11""")
    invalid = add("bad_facts", """SELECT 1001 AS order_id,103 AS customer_id,DATE '2026-10-01' AS order_date,
        'NORTH' AS region,120 AS order_amount
        UNION ALL SELECT 1002,101,DATE '2026-10-02','NORTH',NULL
        UNION ALL SELECT 1003,102,DATE '2026-10-02','SOUTH',40
        UNION ALL SELECT 1006,999,DATE '2026-10-04','NORTH',20
        UNION ALL SELECT 1007,103,DATE '2026-10-04','NORTH',-10
        UNION ALL SELECT 1099,101,DATE '2026-10-05','NORTH',1
        UNION ALL SELECT 1004,102,DATE '2026-10-03','SOUTH',50
        UNION ALL SELECT 1008,101,DATE '2026-10-06','NORTH',0
        UNION ALL SELECT 1010,101,DATE '2026-10-08','NORTH',10
        UNION ALL SELECT 1011,101,DATE '2026-10-09','NORTH',11""")
    diagnostic = model("assert_valid_orders", fct_order=invalid, stg_orders=staged, dim_customer=dim)
    same("orders_test", diagnostic, "order_id", """SELECT 1001 AS order_id UNION ALL SELECT 1002
        UNION ALL SELECT 1003 UNION ALL SELECT 1006 UNION ALL SELECT 1007 UNION ALL SELECT 1099
        UNION ALL SELECT 1010 UNION ALL SELECT 1011""")
    for label, bad in [
        ("empty_fact", "SELECT * FROM fct_order WHERE 1=0"),
        ("wrong_sum", """SELECT order_id,customer_id,order_date,region,
            order_amount + CASE WHEN order_id=1001 THEN 1 ELSE 0 END AS order_amount FROM fct_order"""),
        ("low_sum", """SELECT order_id,customer_id,order_date,region,
            order_amount - CASE WHEN order_id=1001 THEN 1 ELSE 0 END AS order_amount FROM fct_order"""),
        ("cent_above", """SELECT order_id,customer_id,order_date,region,
            CASE WHEN order_id=1001 THEN 120.01 ELSE order_amount END AS order_amount FROM fct_order"""),
        ("cent_below", """SELECT order_id,customer_id,order_date,region,
            CASE WHEN order_id=1001 THEN 119.99 ELSE order_amount END AS order_amount FROM fct_order"""),
        ("wrong_count", "SELECT * FROM " + fact),
        ("low_count", """SELECT order_id,customer_id,order_date,region,
            order_amount + CASE WHEN order_id=1001 THEN 30 ELSE 0 END AS order_amount
            FROM fct_order WHERE order_id<>1005"""),
    ]:
        catches(label, "assert_sales_totals", "fct_order", bad)

    if _extend is not None:
        _extend(add, model, same, catches)
    sql = "WITH " + ",\n".join(parts) + "\n" + "\nUNION ALL\n".join(checks)
    if len(sql.encode()) > 110000:
        halt("Probe SQL too large. Keep the course queries concise.")
    return sql, labels


def preflight(refunds=False):
    """Assemble only. No account, dbt, SQL execution or evaluation of templates."""
    sql, labels = query(refunds)
    if len(labels) != 22 or len(set(labels)) != len(labels):
        halt("Incomplete or repeated probe labels")
    print("SQL preflight only:", len(labels), "cases prepared")


def check(refunds, result):
    sql, labels = query(refunds)
    verify_rows(sql, labels, result)


def verify_rows(sql, labels, result):
    rows = result("-q", sql)
    if len(rows) != len(labels) or {r.get("PROBE_ID") for r in rows} != set(labels):
        halt("Missing, duplicate or unexpected SQL probe result")
    failed = [r["PROBE_ID"] for r in rows if str(r.get("MISMATCHES")) != "0"]
    if failed:
        halt("Check isolated SQL cases: " + ", ".join(sorted(failed)))
    print("Isolated SQL cases verified:", len(labels))


if __name__ == "__main__":
    import sys
    if sys.argv[1:] != ["pr1"]:
        halt("From the project directory run python3 -I -B /trusted/ci/probes.py pr1")
    preflight(False)
