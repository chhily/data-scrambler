#!/usr/bin/env python3
"""Scramble a restored COPY of a SQL Server database: plan, preview, apply."""
import argparse
import json
import sys

import rules

COLUMNS_SQL = """
SELECT s.name, t.name, c.name, ty.name, c.max_length,
  CASE WHEN EXISTS (SELECT 1 FROM sys.index_columns ic JOIN sys.indexes i
         ON i.object_id = ic.object_id AND i.index_id = ic.index_id
         WHERE i.is_primary_key = 1 AND ic.object_id = c.object_id AND ic.column_id = c.column_id)
       OR EXISTS (SELECT 1 FROM sys.foreign_key_columns f
         WHERE (f.parent_object_id = c.object_id AND f.parent_column_id = c.column_id)
            OR (f.referenced_object_id = c.object_id AND f.referenced_column_id = c.column_id))
       THEN 1 ELSE 0 END
FROM sys.tables t
JOIN sys.schemas s ON s.schema_id = t.schema_id
JOIN sys.columns c ON c.object_id = t.object_id
JOIN sys.types ty ON ty.user_type_id = c.system_type_id
WHERE t.is_ms_shipped = 0 AND c.is_computed = 0 AND c.is_identity = 0 AND ty.name <> 'timestamp'
ORDER BY s.name, t.name, c.column_id"""

FK_COLUMNS_SQL = """
SELECT OBJECT_SCHEMA_NAME(parent_object_id), OBJECT_NAME(parent_object_id),
       COL_NAME(parent_object_id, parent_column_id),
       OBJECT_SCHEMA_NAME(referenced_object_id), OBJECT_NAME(referenced_object_id),
       COL_NAME(referenced_object_id, referenced_column_id)
FROM sys.foreign_key_columns"""


def q(name):
    return "[" + name.replace("]", "]]") + "]"


def table_name(c):
    return f"{q(c['schema'])}.{q(c['table'])}"


def connect(args, password=None):
    import pyodbc

    def braced(v):
        return "{" + v.replace("}", "}}") + "}"

    parts = [f"DRIVER={braced(args.driver)}", f"SERVER={braced(args.server)}",
             f"DATABASE={braced(args.database)}", "TrustServerCertificate=yes"]
    if args.user:
        if password is None:
            import getpass
            password = getpass.getpass("Password: ")
        parts += [f"UID={braced(args.user)}", f"PWD={braced(password)}"]
    else:
        parts.append("Trusted_Connection=yes")
    return pyodbc.connect(";".join(parts), autocommit=False)


def check_safe(cur):
    name = cur.execute("SELECT DB_NAME()").fetchval()
    if not name.lower().endswith("_scramble"):
        sys.exit("Refusing to run: the database name must end with _scramble. Restore your backup as a copy.")
    if cur.execute("SELECT COUNT(*) FROM sys.tables WHERE temporal_type <> 0").fetchval():
        sys.exit("Stopped: temporal tables keep old values in history. This script does not handle them.")
    if cur.execute("SELECT is_cdc_enabled FROM sys.databases WHERE database_id = DB_ID()").fetchval():
        sys.exit("Stopped: change data capture keeps old values. Disable it on the copy first.")


def read_columns(cur):
    out = []
    for schema, table, column, sql_type, length, is_key in cur.execute(COLUMNS_SQL).fetchall():
        if sql_type in ("nchar", "nvarchar") and length > 0:
            length //= 2
        out.append({"schema": schema, "table": table, "column": column, "sql_type": sql_type,
                    "max_length": length if sql_type in rules.STRING_TYPES and length > 0 else None,
                    "is_key": bool(is_key)})
    return out


def build_plan(cur):
    columns = read_columns(cur)
    for c in columns:
        samples = []
        if c["sql_type"] in rules.STRING_TYPES | rules.LOB_TYPES:
            col = q(c["column"])
            samples = [r[0] for r in cur.execute(
                f"SELECT TOP 200 {col} FROM {table_name(c)} WHERE {col} IS NOT NULL").fetchall()]
        c["kind"] = rules.detect(c["column"], c["sql_type"], samples)
        c["method"] = rules.suggest(c["kind"], c["sql_type"], c["is_key"])
    return columns


def make_plan(cur, path):
    columns = build_plan(cur)
    with open(path, "x", encoding="utf-8") as f:
        json.dump(columns, f, indent=2)
    print(f"Wrote {path} with {len(columns)} columns. Review every 'kind' and 'method' before applying.")


def load_plan(cur, path):
    with open(path, encoding="utf-8") as f:
        return merge_plan(cur, json.load(f))


def merge_plan(cur, entries):
    """Apply chosen kinds and methods to the columns that are in the database now."""
    saved = {(c["schema"], c["table"], c["column"]): c for c in entries}
    columns = read_columns(cur)
    for c in columns:
        entry = saved.get((c["schema"], c["table"], c["column"]))
        if entry is None:
            sys.exit(f"Column not in plan: {table_name(c)}.{q(c['column'])}. Make a new plan.")
        c["kind"], c["method"] = entry["kind"], entry["method"]
        if c["method"] not in rules.METHODS:
            sys.exit(f"Unknown method '{c['method']}' for {table_name(c)}.{q(c['column'])}")
    check_links(columns, cur.execute(FK_COLUMNS_SQL).fetchall())
    return columns


def check_links(columns, links):
    """Linked columns must be scrambled the same way, or the links break."""
    by_key = {(c["schema"], c["table"], c["column"]): c for c in columns}
    for link in links:
        child, parent = by_key.get(tuple(link[:3])), by_key.get(tuple(link[3:]))
        if child is None or parent is None:
            continue  # identity or computed columns are never changed
        same = (child["method"], child["kind"]) == (parent["method"], parent["kind"])
        if child["method"] != parent["method"] or (child["method"] != "keep" and not same):
            sys.exit(f"Linked columns need the same kind and method: {'.'.join(link[:3])} and {'.'.join(link[3:])}")
        if child["method"] in ("redact", "mask"):
            sys.exit(f"Use 'fake' or 'keep' for linked column {'.'.join(link[:3])}")


def preview(cur, columns, scrambler):
    print("This prints REAL values. Do not share the output.")
    for c in columns:
        if c["method"] == "keep":
            continue
        col = q(c["column"])
        rows = cur.execute(f"SELECT TOP 3 {col} FROM {table_name(c)} WHERE {col} IS NOT NULL").fetchall()
        print(f"\n{table_name(c)}.{col} ({c['kind']}, {c['method']})")
        for (v,) in rows:
            new = scrambler.value(v, c["kind"], c["method"], c["sql_type"], c["max_length"])
            print(f"  {v!s:.40} -> {new!s:.40}")


def scramble_column(cur, c, scrambler):
    table, col, method = table_name(c), q(c["column"]), c["method"]
    if method == "null":
        cur.execute(f"UPDATE {table} SET {col} = NULL")
        return
    if method == "redact":
        new = scrambler.value("", c["kind"], method, c["sql_type"], c["max_length"])
        cur.execute(f"UPDATE {table} SET {col} = ? WHERE {col} IS NOT NULL", new)
        return
    if c["sql_type"] in rules.LOB_TYPES:
        sys.exit(f"{table}.{col}: text/ntext columns support only redact, null or keep")
    # Put old and new values in a temp table, then update once, so a new value is never changed twice.
    cur.execute(f"SELECT TOP 0 {col} AS old, {col} AS new INTO #map FROM {table}")
    values = [r[0] for r in cur.execute(f"SELECT DISTINCT {col} FROM {table} WHERE {col} IS NOT NULL").fetchall()]
    pairs = [(v, scrambler.value(v, c["kind"], method, c["sql_type"], c["max_length"])) for v in values]
    if pairs:
        cur.executemany("INSERT INTO #map (old, new) VALUES (?, ?)", pairs)
        cur.execute(f"UPDATE t SET t.{col} = m.new FROM {table} AS t JOIN #map AS m ON t.{col} = m.old")
    cur.execute("DROP TABLE #map")


def apply(conn, cur, columns, scrambler):
    """One transaction: any error rolls everything back."""
    changed = [c for c in columns if c["method"] != "keep"]
    # Only switch off what is on now, so nothing is wrongly switched on afterwards.
    triggers = cur.execute(
        "SELECT OBJECT_SCHEMA_NAME(parent_id), OBJECT_NAME(parent_id), name FROM sys.triggers "
        "WHERE parent_class = 1 AND is_disabled = 0 AND OBJECTPROPERTY(parent_id, 'IsTable') = 1").fetchall()
    keys = cur.execute(
        "SELECT OBJECT_SCHEMA_NAME(parent_object_id), OBJECT_NAME(parent_object_id), name, is_not_trusted "
        "FROM sys.foreign_keys WHERE is_disabled = 0").fetchall()
    try:
        for s, t, name in triggers:
            cur.execute(f"DISABLE TRIGGER {q(s)}.{q(name)} ON {q(s)}.{q(t)}")
        for s, t, name, _ in keys:
            cur.execute(f"ALTER TABLE {q(s)}.{q(t)} NOCHECK CONSTRAINT {q(name)}")
        for c in changed:
            print(f"Scrambling {table_name(c)}.{q(c['column'])} ({c['method']})", flush=True)
            scramble_column(cur, c, scrambler)
        for s, t, name, untrusted in keys:
            check = "" if untrusted else "WITH CHECK "
            cur.execute(f"ALTER TABLE {q(s)}.{q(t)} {check}CHECK CONSTRAINT {q(name)}")
        for s, t, name in triggers:
            cur.execute(f"ENABLE TRIGGER {q(s)}.{q(name)} ON {q(s)}.{q(t)}")
        conn.commit()
    except BaseException:
        conn.rollback()
        print("Nothing was changed: all updates were rolled back.", file=sys.stderr)
        raise
    print(f"Done. Scrambled {len(changed)} columns. See README.md before sharing the copy.")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("command", choices=["plan", "preview", "apply"])
    p.add_argument("--server", default="localhost")
    p.add_argument("--database", required=True, help="restored copy; name must end with _scramble")
    p.add_argument("--user", help="SQL login; leave out for Windows authentication")
    p.add_argument("--driver", default="ODBC Driver 18 for SQL Server")
    p.add_argument("--plan", default="plan.json")
    args = p.parse_args()
    conn = connect(args)
    cur = conn.cursor()
    check_safe(cur)
    if args.command == "plan":
        make_plan(cur, args.plan)
        return
    columns = load_plan(cur, args.plan)
    if args.command == "preview":
        preview(cur, columns, rules.Scrambler())
    else:
        if input(f"This permanently changes {args.database}. Type the database name to continue: ") != args.database:
            sys.exit("Cancelled.")
        apply(conn, cur, columns, rules.Scrambler())


if __name__ == "__main__":
    main()
