#!/usr/bin/env python3
"""Local web screen for the SQL Server scrambler. Only this computer can open it."""
import argparse
import json
import secrets
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import rules
import scramble_db

PAGE = Path(__file__).with_name("ui.html")
TOKEN = secrets.token_urlsafe(24)
session = {}


def allowed_methods(sql_type):
    if sql_type in rules.STRING_TYPES:
        return ["fake", "mask", "redact", "null", "keep"]
    if sql_type in rules.LOB_TYPES:
        return ["redact", "null", "keep"]
    if sql_type in rules.DATE_TYPES | rules.NUMBER_TYPES:
        return ["jitter", "null", "keep"]
    return ["null", "keep"]


def connect(body):
    disconnect()
    args = argparse.Namespace(server=body["server"], database=body["database"], user=body.get("user") or None,
                              driver="ODBC Driver 18 for SQL Server")
    conn = scramble_db.connect(args, body.get("password", ""))
    try:
        cur = conn.cursor()
        scramble_db.check_safe(cur)
        columns = scramble_db.build_plan(cur)
    except BaseException:
        conn.close()
        raise
    session.update(conn=conn, database=body["database"])
    for c in columns:
        c["methods"] = allowed_methods(c["sql_type"])
    return {"columns": columns}


def disconnect():
    if "conn" in session:
        session["conn"].close()
    session.clear()


def chosen(body):
    if "conn" not in session:
        raise ValueError("Connect to a database first.")
    cur = session["conn"].cursor()
    scramble_db.check_safe(cur)
    return cur, scramble_db.merge_plan(cur, body["columns"])


def preview(body):
    cur, columns = chosen(body)
    scrambler = rules.Scrambler()
    out = []
    for c in columns:
        if c["method"] == "keep":
            continue
        col = scramble_db.q(c["column"])
        rows = cur.execute(f"SELECT TOP 3 {col} FROM {scramble_db.table_name(c)} WHERE {col} IS NOT NULL").fetchall()
        for (v,) in rows:
            new = scrambler.value(v, c["kind"], c["method"], c["sql_type"], c["max_length"])
            out.append([f"{c['schema']}.{c['table']}.{c['column']}", str(v)[:60],
                        "(empty)" if new is None else str(new)[:60]])
    return {"rows": out}


def apply(body):
    cur, columns = chosen(body)
    if body.get("confirm") != session["database"]:
        raise ValueError("The typed name does not match the database name.")
    scramble_db.apply(session["conn"], cur, columns, rules.Scrambler())
    return {"changed": sum(c["method"] != "keep" for c in columns)}


ACTIONS = {"/connect": connect, "/preview": preview, "/apply": apply}


class Handler(BaseHTTPRequestHandler):
    def local(self):
        # Blocks other web sites that try to reach this server through a made-up host name.
        return self.headers.get("Host") == f"127.0.0.1:{self.server.server_port}"

    def reply(self, status, body, content_type="application/json"):
        data = body.encode()
        self.send_response(status)
        self.send_header("Content-Type", content_type + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if not self.local() or self.path != "/":
            return self.reply(404, "Not found", "text/plain")
        self.reply(200, PAGE.read_text(encoding="utf-8").replace("__TOKEN__", TOKEN), "text/html")

    def do_POST(self):
        if not self.local() or self.headers.get("X-Token") != TOKEN or self.path not in ACTIONS:
            return self.reply(403, json.dumps({"error": "Not allowed. Reload the page."}))
        try:
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            self.reply(200, json.dumps(ACTIONS[self.path](body)))
        except (Exception, SystemExit) as e:  # the scripts report problems with sys.exit
            self.reply(400, json.dumps({"error": str(e)}))

    def log_message(self, *args):
        pass


def main():
    # One request at a time, so two actions never share the database connection.
    server = HTTPServer(("127.0.0.1", 0), Handler)
    url = f"http://127.0.0.1:{server.server_port}/"
    print(f"Open {url}\nKeep this window open. Press Ctrl+C to stop.")
    webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        disconnect()


if __name__ == "__main__":
    main()
