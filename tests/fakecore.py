# -*- coding: utf-8 -*-
"""테스트용 가짜 BookOasis 코어(flask.session, plugins.metadata.base)와 가짜 릴레이(http.server)"""
import importlib
import json
import os
import sys
import tempfile
import threading
import types
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SESSION = {"username": "admin", "role": "admin"}
PLUGIN_CONFIG = {}
REQUEST = types.SimpleNamespace(host="books.example.net:5000", headers={})


class FakeRelay:
    """plugin_data_relay의 verify / records(GET·POST) 흉내"""

    def __init__(self, plugin_id="ym_bo_chat", status="approved", daily_limit=None):
        self.pid, self.status, self.daily_limit = plugin_id, status, daily_limit
        self.users, self.rows, self.calls = {}, [], []
        relay = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, code, d):
                b = json.dumps(d).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)

            def _route(self, method):
                u = urllib.parse.urlparse(self.path)
                q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
                body = {}
                if method == "POST":
                    body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
                relay.calls.append((method, u.path, q, body))
                parts = u.path.strip("/").split("/")
                if len(parts) != 3 or parts[0] != "api":
                    return self._send(404, {"success": False, "message": "not found"})
                if parts[1] != relay.pid:
                    return self._send(404, {"success": False, "message": "등록되지 않은 plugin_id입니다."})
                if relay.status != "approved":
                    return self._send(403, {"success": False, "message": "관리자 승인 대기 중인 플러그인입니다."})
                src = body if method == "POST" else q
                uid, tok = src.get("user_id"), src.get("secret_token")
                if parts[2] == "verify":
                    if relay.users.setdefault(uid, tok) != tok:
                        return self._send(401, {"success": False, "message": "인증 실패"})
                    return self._send(200, {"success": True, "message": "ok"})
                if relay.users.get(uid) != tok:
                    return self._send(401, {"success": False, "message": "인증 실패"})
                if method == "POST":
                    vals = body.get("values") or {}
                    if set(vals) - {"room", "nick", "text", "server"}:
                        return self._send(400, {"success": False, "message": "등록되지 않은 필드입니다"})
                    if relay.daily_limit is not None and sum(r["user_id"] == uid for r in relay.rows) >= relay.daily_limit:
                        return self._send(429, {"success": False, "message": "일일 쓰기 한도(%d건)를 초과했습니다." % relay.daily_limit})
                    for row in relay.rows:   # unique_by: 같은 사용자 + 같은 값이면 고친다
                        ub = body.get("unique_by") or []
                        if ub and row["user_id"] == uid and all(row.get(k) == vals.get(k) for k in ub):
                            row.update(vals)
                            return self._send(200, {"success": True, "record": dict(row), "updated": True})
                    return self._send(200, {"success": True, "record": relay.add(uid, vals), "updated": False})
                rows = [r for r in relay.rows if not q.get("filter_field") or str(r.get(q["filter_field"])) == q.get("filter_value")]
                rows.sort(key=lambda r: r["id"], reverse=q.get("order_dir") == "desc")
                return self._send(200, {"success": True, "records": rows[:int(q.get("limit") or 50)]})

            def do_DELETE(self):
                u = urllib.parse.urlparse(self.path)
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
                relay.calls.append(("DELETE", u.path, {}, body))
                rid = int(u.path.rsplit("/", 1)[-1])
                row = next((r for r in relay.rows if r["id"] == rid), None)
                if not row or relay.users.get(body.get("user_id")) != body.get("secret_token") or row["user_id"] != body.get("user_id"):
                    return self._send(403, {"success": False, "message": "삭제 권한이 없습니다."})
                relay.rows.remove(row)
                return self._send(200, {"success": True})

            def do_GET(self):
                self._route("GET")

            def do_POST(self):
                self._route("POST")

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = "http://127.0.0.1:%d" % self.server.server_port
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def add(self, uid, vals):
        row = dict({"room": "", "nick": "", "text": "", "server": ""}, **vals)
        self.next_id = getattr(self, "next_id", 0) + 1   # 릴레이처럼 AUTOINCREMENT (지운 번호를 다시 쓰지 않음)
        row.update(id=self.next_id, user_id=uid, created_at="2026-12-04 01:02:03")
        self.rows.append(row)
        return dict(row)

    def stop(self):
        self.server.shutdown()
        self.server.server_close()


class FakeGateway:
    """BookOasis 플러그인 DB 게이트웨이 흉내 (sqlite, ? 자리표시자)"""
    def __init__(self):
        import sqlite3
        self.db = sqlite3.connect(":memory:", check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            CREATE TABLE books (id INTEGER PRIMARY KEY, library_id INTEGER, title TEXT, series_name TEXT, author TEXT,
              isbn TEXT, publisher TEXT, release_date TEXT, summary TEXT, cover_image TEXT, is_deleted INTEGER DEFAULT 0,
              title_alias TEXT, series_alias TEXT);
            CREATE TABLE user_category_permissions (user_id INTEGER, library_id INTEGER, has_access INTEGER);
        """)

    def add(self, **kw):
        cols = ",".join(kw)
        cur = self.db.execute("INSERT INTO books (%s) VALUES (%s)" % (cols, ",".join("?" * len(kw))), list(kw.values()))
        return cur.lastrowid

    def fetch_all(self, q, params=()):
        return [dict(r) for r in self.db.execute(q, tuple(params)).fetchall()]

    def fetch_one(self, q, params=()):
        r = self.db.execute(q, tuple(params)).fetchone()
        return dict(r) if r else None


GATEWAY = FakeGateway()


def install_stubs():
    flask = types.ModuleType("flask")
    flask.session = SESSION
    flask.request = REQUEST
    sys.modules["flask"] = flask
    base = types.ModuleType("plugins.metadata.base")

    class BaseMetadataProvider:
        id = "base"

        def get_plugin_config(self, db_type, default=None):
            return dict(PLUGIN_CONFIG.get(self.id) or (default or {}))

        def get_db_gateway(self, db_type):
            return GATEWAY

    base.BaseMetadataProvider = BaseMetadataProvider
    pkgs = {"plugins": types.ModuleType("plugins"), "plugins.metadata": types.ModuleType("plugins.metadata")}
    pkgs["plugins"].__path__ = []
    pkgs["plugins.metadata"].__path__ = [os.path.dirname(ROOT)]
    sys.modules.update(pkgs)
    sys.modules["plugins.metadata.base"] = base


def setup(relay_url, nick="관리자", **cfg):
    tmp = tempfile.mkdtemp(prefix="ybc_")
    os.environ["YM_BO_CHAT_DATA_DIR"] = tmp
    SESSION.clear()
    global GATEWAY
    GATEWAY = FakeGateway()
    SESSION.update(username="admin", role="admin", user_id=1)
    REQUEST.headers = {}
    PLUGIN_CONFIG.clear()
    PLUGIN_CONFIG["ym_bo_chat"] = dict({"RELAY_URL": relay_url, "SERVER_NAME": "테스트서버"}, **cfg)
    install_stubs()
    name = "plugins.metadata." + os.path.basename(ROOT)
    for k in list(sys.modules):
        if k.startswith(name):
            del sys.modules[k]
    mod = importlib.import_module(name)
    mod.ym_bo_chat.HUB = None
    if nick:
        mod.bochat.set_nick("admin", nick)
    return mod.YmBoChatMetadataProvider(), mod


def act(provider, action, ctx=None):
    res = provider.run_context_menu_action("general", action, ctx or {})
    assert res["success"], res
    return res["r"]
