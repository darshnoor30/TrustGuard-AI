"""Independent local ticket service. Receives no gateway credentials or database."""
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import re
import secrets
import sqlite3
import sys


class Desk(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        server = self.server
        if not secrets.compare_digest(self.headers.get("Authorization", "").encode(),
                                      ("Bearer " + server.token).encode()):
            return self.send_error(401)
        if self.path != "/tickets":
            return self.send_error(404)
        try:
            n = int(self.headers.get("Content-Length", "0"))
            if not 0 < n <= 512:
                raise ValueError
            data = json.loads(self.rfile.read(n))
            key = self.headers.get("Idempotency-Key", "")
            if (not re.fullmatch("[a-f0-9]{64}", key)
                    or data not in ({"category":"support"}, {"category":"maintenance"})):
                raise ValueError
        except (ValueError, UnicodeError):
            return self.send_error(400)
        if server.fault == "outage":
            return self.send_error(503)
        with closing(sqlite3.connect(server.path, timeout=5)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            prior = db.execute("SELECT id,category FROM tickets WHERE op=?", (key,)).fetchone()
            if prior:
                receipt, original = prior
                if original != data["category"]:
                    return self.send_error(409)
            else:
                receipt = db.execute("INSERT INTO tickets(op,category) VALUES(?,?)",
                                     (key, data["category"])).lastrowid
        if server.fault == "drop" and not prior:
            self.close_connection = True
            return
        body = json.dumps(dict(op=key, category=data["category"], receipt=receipt)).encode()
        self.send_response(200 if prior else 201)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def serve(path, token, fault="none"):
    if not re.fullmatch("[a-f0-9]{64}", token) or fault not in ("none","outage","drop"):
        raise ValueError("Invalid service configuration")
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS tickets(id INTEGER PRIMARY KEY, "
                   "op TEXT UNIQUE NOT NULL, category TEXT NOT NULL)")
    with ThreadingHTTPServer(("127.0.0.1", 0), Desk) as server:
        server.path, server.token, server.fault = path, token, fault
        print(server.server_port, flush=True)
        server.serve_forever()


if __name__ == "__main__":
    serve(sys.argv[1], sys.stdin.readline().strip(), *sys.argv[2:])
