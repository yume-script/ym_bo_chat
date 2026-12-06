# -*- coding: utf-8 -*-
"""ym_bo_chat 본체: BO.RELAY(plugin_data_relay)를 통한 BookOasis 서버끼리 채팅

릴레이는 글을 저장·조회만 한다 (알림이 없다). 그래서
- 이 BookOasis 서버가 릴레이 사용자 하나(user_id + secret_token)로 쓰고 읽는다 (화면은 토큰을 모른다).
- 새 글은 서버의 백그라운드 스레드 하나가 POLL_SEC마다 받아 둔다 (보는 사람이 있는 방만, 아무도 안 보면 쉰다).
  화면은 몇 초마다 이 플러그인에게만 묻는다 → 사람이 몇 명이든 릴레이 호출은 서버당 한 번.
- 글쓴이 이름은 BookOasis 로그인 계정 이름으로 고정 (사칭 방지), 이 서버 안에서 사람마다 분당 횟수·길이·금칙어를 거른다.
- 관리자는 이 서버 화면에서 글을 숨기거나 다른 서버(릴레이 사용자)를 차단할 수 있다 (릴레이의 글은 그대로).

릴레이 쪽 준비 (한 번): /regi_user → /register 로 plugin_id(기본 ym_bo_chat)를 필드
room·nick·text·server (모두 TEXT)로 등록하고, 릴레이 관리자가 /admin 에서 승인.
"""
import collections
import json
import logging
import os
import re
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

try:
    from . import bookcard, localroom
except ImportError:   # 패키지 밖에서 (시험 도구)
    import bookcard
    import localroom

log = logging.getLogger("ym_bo_chat")
LOCAL = localroom.LOCAL

PLUGIN_DIR = os.path.dirname(os.path.abspath(__file__))
PLUGIN_ID = "ym_bo_chat"
FIELDS = ("room", "nick", "text", "server")
DEFAULTS = {
    "CHAT_ENABLED": "1",
    "RELAY_URL": "https://bo-plugin-relay.fly.dev",
    "RELAY_PLUGIN_ID": "ym_bo_chat",
    "RELAY_USER_ID": "",
    "RELAY_SECRET_TOKEN": "",
    "SERVER_NAME": "",
    "ROOMS": "전체",
    "POLL_SEC": "4",
    "USER_PER_MIN": "6",
    "MAX_LEN": "300",
    "BANNED_WORDS": "",
    "WRITE_ROLE": "all",
    "LOCAL_ROOM": "1",
    "PRESENCE": "1",
    "LINK_PREVIEW": "1",
    "FLOAT": "1",
    "LIVE2D": "hiyori",
    "LLM_PROVIDER": "litellm",
    "BOT_MCP": "all",
    "LOCAL_ROOM_NAME": "",
}
KEEP = 1000             # 방마다 기억하는 글 수 (이전 글 보기용, 이 서버가 본 글만)
DEEP = 200              # 이전 글을 처음 찾을 때 릴레이에서 한 번에 받는 수 (릴레이 최대)
FETCH = 50              # 한 번에 받는 글 수
ACTIVE_SEC = 90         # 이 시간 안에 누가 본 방만 받아 온다
TIMEOUT = 8
BACKOFF = 30            # 릴레이 실패 뒤 쉬는 시간
UA = "BookOasis-ym_bo_chat"
PROFILE_ROOM = "@profile"
PROFILE_TTL = 600
BIO_MAX = 150
AVATAR_MAX = 48 * 1024      # data: 주소 길이 (화면이 128px JPEG로 줄여 보낸다)
BANNER_MAX = 160 * 1024     # 900x300 JPEG
IMG_ROOM = "@img"
IMAGE_MAX = 420 * 1024      # 채팅 그림 data: 주소 길이 (화면이 1280px JPEG로 줄여 보낸다)
IMG_CACHE_MAX = 40 * 1024 * 1024
COVER_MAX = 60 * 1024       # 책 카드 표지 (화면이 160x240 JPEG로 줄여 보낸다)
_IMG_MARK = re.compile(r"\[\[img:(i[0-9a-f]{15})\]\]")
_RE_MARK = re.compile(r"\[\[re:(\d{1,12})\]\]")     # 답장: 글 앞에 '[[re:원래 글 번호]]'
REACT_ROOM = "@react"      # 공감: nick 칸 = '글번호|대화명@서버', text = 고른 그림글자들
REACT_FETCH = 300
REACT_EVERY = 10
EMOJIS = ("👍", "❤️", "😂", "😮", "😢", "📖")
PRESENCE_ROOM = "@presence"   # 지금 접속 중: 서버마다 한 줄 (nick 칸 = 서버의 릴레이 사용자)
ONLINE_SEC = 30            # 이 시간 안에 채팅을 본 사람 = 접속 중
PRESENCE_MIN = 120         # 바뀌었을 때도 이 간격보다 자주 알리지 않는다 (하루 쓰기 수 아끼기)
PRESENCE_BEAT = 360        # 접속한 사람이 있으면 이 간격마다 '아직 있음'
PRESENCE_TTL = 600         # 다른 서버 알림이 이보다 오래되면 없는 것으로
PRESENCE_EVERY = 30
_IMG_RE = re.compile(r"^data:image/(png|jpeg|webp|gif);base64,[A-Za-z0-9+/]+={0,2}$")
_CTRL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f​-‏‪-‮⁦-⁩]")


# ── 설정·저장 ──
def data_dir():
    path = os.environ.get("YM_BO_CHAT_DATA_DIR") or ""
    if not path:
        parent = os.path.dirname(PLUGIN_DIR)
        if os.path.basename(parent) == "metadata":   # <BookOasis>/plugins/metadata/ym_bo_chat → plugins/data/ym_bo_chat
            path = os.path.join(os.path.dirname(parent), "data", PLUGIN_ID)
        else:
            path = os.path.join(PLUGIN_DIR, "data")
    os.makedirs(path, exist_ok=True)
    return path


def _load(name, default):
    try:
        with open(os.path.join(data_dir(), name), encoding="utf-8") as f:
            v = json.load(f)
        return v if isinstance(v, type(default)) else default
    except (OSError, ValueError):
        return default


def _save(name, value):
    path = os.path.join(data_dir(), name)
    tmp = "%s.%s.tmp" % (path, secrets.token_hex(4))   # 여러 스레드가 함께 써도 안 부딪치게
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(value, f, ensure_ascii=False, indent=1)
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    os.replace(tmp, path)


class Settings(dict):
    def text(self, k):
        v = self.get(k)
        return DEFAULTS.get(k, "") if v is None or str(v).strip() == "" else str(v).strip()

    def num(self, k, lo, hi):
        try:
            return max(lo, min(hi, int(float(self.text(k)))))
        except ValueError:
            return max(lo, min(hi, int(DEFAULTS[k])))

    @property
    def enabled(self):
        return self.text("CHAT_ENABLED").lower() not in ("0", "false", "off", "no")

    @property
    def rooms(self):
        out = []
        for r in re.split(r"[,\n]+", self.text("ROOMS")):
            r = clean_text(r, 20).lstrip("@")   # '@'로 시작하는 방은 프로필 같은 내부용
            if r and r not in out:
                out.append(r)
        return out[:8] or ["전체"]

    @property
    def local_on(self):
        return self.text("LOCAL_ROOM").lower() not in ("0", "false", "off", "no")

    def on(self, k):
        return self.text(k).lower() not in ("0", "false", "off", "no")

    def room_ok(self, room):
        return room in self.rooms or (room == LOCAL and self.local_on)

    @property
    def banned(self):
        return [w.strip().lower() for w in re.split(r"[,\n]+", str(self.get("BANNED_WORDS") or "")) if w.strip()]


_ID_LOCK = threading.Lock()


def identity(cfg):
    """이 서버의 릴레이 사용자 (설정에 넣었으면 그것, 아니면 처음 한 번 만들어 데이터 폴더에 둔다)"""
    uid, tok = cfg.text("RELAY_USER_ID"), cfg.text("RELAY_SECRET_TOKEN")
    if uid and tok:
        return uid, tok
    with _ID_LOCK:   # 처음 두 요청이 함께 와도 하나만 만든다
        saved = _load("identity.json", {})
        if not (saved.get("user_id") and saved.get("secret_token")):
            saved = {"user_id": "bo-" + secrets.token_hex(5), "secret_token": secrets.token_hex(16)}
            _save("identity.json", saved)
    return uid or saved["user_id"], tok or saved["secret_token"]


def clean_text(s, limit):
    s = _CTRL.sub("", str(s or "")).replace("\r", "")
    s = re.sub(r"\n{3,}", "\n\n", s).strip()
    return s[:limit]


# ── 릴레이 ──
class RelayError(Exception):
    def __init__(self, msg, status=0):
        super().__init__(msg)
        self.status = status


def _friendly(status, msg):
    if status == 429:
        return "이 서버의 하루 쓰기 한도를 다 썼습니다 (릴레이 제한). 내일 다시 쓸 수 있어요."
    if status == 403 and msg and "권한" in msg:   # 글 지우기: 남이 쓴 글
        return "지울 권한이 없습니다 (그 글을 쓴 서버만 지울 수 있어요)."
    if status == 403:
        return "릴레이에서 아직 승인되지 않은 채팅입니다 (릴레이 관리자 승인 대기)."
    if status == 404 and msg and "레코드" in msg:
        return "이미 지워진 글입니다."
    if status == 404:
        return "릴레이에 채팅(plugin_id)이 등록되어 있지 않습니다. 설정의 안내대로 등록하세요."
    if status == 401:
        return "릴레이 인증에 실패했습니다 (이 서버의 릴레이 사용자 토큰이 다릅니다)."
    return msg or "릴레이에 연결하지 못했습니다."


class Relay:
    def __init__(self, base, plugin_id, user_id, token):
        self.base = base.rstrip("/")
        self.pid = plugin_id
        self.user_id = user_id
        self.token = token

    def _call(self, method, path, query=None, body=None):
        url = "%s/api/%s/%s" % (self.base, urllib.parse.quote(self.pid, safe=""), path)
        if query:
            url += "?" + urllib.parse.urlencode(query)
        data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
        req = urllib.request.Request(url, data=data, method=method,
                                     headers={"Content-Type": "application/json", "User-Agent": UA, "Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
                d = json.loads(r.read(2 * 1024 * 1024).decode("utf-8", "replace") or "{}")
        except urllib.error.HTTPError as e:
            try:
                d = json.loads(e.read(65536).decode("utf-8", "replace") or "{}")
            except ValueError:
                d = {}
            raise RelayError(_friendly(e.code, d.get("message")), e.code)
        except (OSError, ValueError) as e:
            raise RelayError("릴레이에 연결하지 못했습니다: %s" % str(e)[:120])
        if not isinstance(d, dict) or not d.get("success"):
            raise RelayError(_friendly(0, (d or {}).get("message") if isinstance(d, dict) else ""))
        return d

    def verify(self):
        return self._call("POST", "verify", body={"user_id": self.user_id, "secret_token": self.token})

    def records(self, room, limit=FETCH):
        d = self._call("GET", "records", query={"user_id": self.user_id, "secret_token": self.token, "filter_field": "room",
                                                "filter_value": room, "order_by": "id", "order_dir": "desc", "limit": limit})
        return d.get("records") or []

    def add(self, values, unique_by=None):
        body = {"user_id": self.user_id, "secret_token": self.token, "values": values}
        if unique_by:
            body["unique_by"] = unique_by
        return self._call("POST", "records", body=body).get("record") or {}

    def find(self, field, value, limit=20):
        d = self._call("GET", "records", query={"user_id": self.user_id, "secret_token": self.token, "filter_field": field,
                                                "filter_value": value, "order_by": "id", "order_dir": "desc", "limit": limit})
        return d.get("records") or []

    def delete(self, rid):
        return self._call("DELETE", "records/%d" % int(rid), body={"user_id": self.user_id, "secret_token": self.token})


# ── 채팅 ──
def _msg(rec, me):
    try:
        rid = int(rec.get("id"))
    except (TypeError, ValueError):
        return None
    text = clean_text(rec.get("text"), 12000)
    found = _IMG_MARK.search(text)   # 그림 첨부: 글에는 '[[img:열쇠]]'만, 그림은 room '@img' 글에
    img = found.group(1) if found else ""
    if found:
        text = _IMG_MARK.sub("", text).strip()
    book, text = bookcard.decode(text)
    rf = _RE_MARK.search(text)
    if rf:
        text = _RE_MARK.sub("", text).strip()
    return {"id": rid, "re": int(rf.group(1)) if rf else 0, "book": book, "room": str(rec.get("room") or ""), "nick": clean_text(rec.get("nick"), 40) or "?",
            "server": clean_text(rec.get("server"), 40), "text": text[:1000], "img": img,
            "at": str(rec.get("created_at") or ""), "src": str(rec.get("user_id") or ""), "mine": rec.get("user_id") == me}


class Hub:
    """방별 글 보관 + 백그라운드 받기 + 보내기 거르기"""

    def __init__(self, get_cfg, relay_factory=Relay, clock=time.time):
        self.get_cfg = get_cfg            # () -> Settings
        self.relay_factory = relay_factory
        self.clock = clock
        self.lock = threading.Lock()
        self.rooms = {}                   # 방 → {"msgs": [...], "seen": 시각, "at": 받은 시각, "error": ""}
        self.sent = {}                    # 사람 → [보낸 시각…]
        self.verified = None              # (주소, plugin_id, user_id) 확인됨
        self.images = collections.OrderedDict()   # 그림 열쇠 → (data: 주소, 올린 릴레이 사용자)
        self.profiles = {}
        self.local = localroom.LocalRoom(data_dir, clean_text, plugin_dir=PLUGIN_DIR)                # (대화명, 서버) → (받은 시각, 프로필|None)
        self.reacts = {}                  # 글 번호 → {그림글자: [누가 (대화명@서버)]}
        self.react_recs = []              # 받은 공감 글 (지우고 다시 쓰기용)
        self.react_at = 0.0
        self.online = {}                  # 이 서버 사람 → (본 시각, 대화명)
        self.remote = {}                  # 다른 서버 릴레이 사용자 → {"server", "n", "who", "t"}
        self.pres_pub = (0.0, None)       # (알린 시각, 알린 내용)
        self.pres_at = 0.0
        self.wake = threading.Event()
        self.thread = None
        self.error = ""
        self.fail_at = 0.0

    # 릴레이
    def relay(self, cfg):
        uid, tok = identity(cfg)
        r = self.relay_factory(cfg.text("RELAY_URL"), cfg.text("RELAY_PLUGIN_ID"), uid, tok)
        key = (r.base, r.pid, r.user_id)
        if self.verified != key:
            r.verify()   # 처음 한 번: 릴레이에 이 서버 사용자를 만든다 (있으면 확인만)
            self.verified = key
        return r

    def _room(self, room):
        return self.rooms.setdefault(room, {"msgs": [], "seen": 0.0, "at": 0.0, "error": "", "gone": []})

    def merge(self, room, recs, me):
        mod = moderation()
        with self.lock:
            st = self._room(room)
            have = {m["id"] for m in st["msgs"]} | set(st["gone"])   # 지운 글은 늦게 온 받기로 되살리지 않는다
            for rec in recs:
                m = _msg(rec, me)
                if m and m["id"] not in have and m["room"] == room:
                    st["msgs"].append(m)
                    have.add(m["id"])
            st["msgs"].sort(key=lambda m: m["id"])
            del st["msgs"][:-KEEP]
            cut = mod["cleared"].get(room, 0)
            return [m for m in st["msgs"] if m["id"] > cut and str(m["id"]) not in mod["hidden"] and m["src"] not in mod["blocked"]]

    def _forget(self, room, ids):
        """릴레이에서 지워진 글을 잊고, 화면이 지우게 gone에 남긴다 (lock 안에서)"""
        st = self._room(room)
        ids = set(ids)
        if not ids:
            return
        st["msgs"] = [m for m in st["msgs"] if m["id"] not in ids]
        st["gone"] = (st["gone"] + sorted(ids))[-500:]

    def fetch(self, room):
        """한 방을 지금 받아 온다 (백그라운드 스레드나 처음 볼 때)"""
        cfg = self.get_cfg()
        try:
            r = self.relay(cfg)
            with self.lock:
                known = {m["id"] for m in self._room(room)["msgs"]}
            recs = r.records(room)
            self.merge(room, recs, r.user_id)
            got = set()
            for rec in recs:
                try:
                    got.add(int(rec.get("id")))
                except (TypeError, ValueError):
                    pass
            with self.lock:   # 받은 범위 안에서 빠진 글 = 쓴 서버가 지운 글
                lo = min(got) if len(got) >= FETCH else 0
                # 받기 시작한 뒤에 들어온 글(다른 받기가 먼저 끝난 것)은 이 결과로 지우지 않는다
                self._forget(room, [m["id"] for m in self._room(room)["msgs"] if m["id"] >= lo and m["id"] not in got and m["id"] in known])
            with self.lock:
                self._room(room).update(at=self.clock(), error="")
            self.error, self.fail_at = "", 0.0
        except RelayError as e:
            if e.status in (401, 403, 404):
                self.verified = None
            with self.lock:
                self._room(room).update(at=self.clock(), error=str(e))
            self.error, self.fail_at = str(e), self.clock()

    def poll_once(self):
        now = self.clock()
        cfg = self.get_cfg()
        if not cfg.enabled or (self.fail_at and now - self.fail_at < BACKOFF):
            return 0
        with self.lock:
            active = [k for k, st in self.rooms.items() if now - st["seen"] < ACTIVE_SEC and k in cfg.rooms]
        for room in active:
            self.fetch(room)
        try:
            if active and now - self.react_at >= REACT_EVERY:
                self.fetch_reacts()
            self.publish_presence(cfg)
            if active and now - self.pres_at >= PRESENCE_EVERY:
                self.fetch_presence()
        except RelayError as e:
            log.info("ym_bo_chat 공감·접속 받기: %s", e)
        return len(active)

    def _loop(self):
        while True:
            try:
                n = self.poll_once()
                sec = self.get_cfg().num("POLL_SEC", 2, 60)
            except Exception:  # noqa: BLE001 - 스레드는 죽지 않게
                log.exception("ym_bo_chat 받기")
                n, sec = 0, 10
            self.wake.wait(sec if n else 15)   # 보는 사람이 없으면 천천히 (보기 시작하면 깨운다)
            self.wake.clear()

    def start(self):
        with self.lock:
            if self.thread and self.thread.is_alive():
                return
            self.thread = threading.Thread(target=self._loop, name="ym_bo_chat-poll", daemon=True)
            self.thread.start()

    # 화면이 부르는 것
    def list(self, room, after=0, background=True, user="", present=False):
        cfg = self.get_cfg()
        try:
            after = int(after or 0)
        except (TypeError, ValueError):
            after = 0
        if present and user:   # 채팅 화면을 보고 있는 사람 (접속 중)
            with self.lock:
                self.online[user] = (self.clock(), get_nick(user) or user)
        if room == LOCAL and cfg.local_on:   # 🏠 개인서버 방: 이 서버에만
            out = self.local.list(after, user)
            if present:
                out["online"] = self.online_view(cfg, local=True)
            return out
        if room not in cfg.rooms:
            room = cfg.rooms[0]
        with self.lock:
            st = self._room(room)
            first = not st["at"]
            idle = self.clock() - st["seen"] >= ACTIVE_SEC
            st["seen"] = self.clock()
        if first:
            self.fetch(room)
        if background:
            self.start()
            if idle:
                self.wake.set()
        every = self.merge(room, [], "")
        nick = get_nick(user) if user else ""
        me = "%s@%s" % (nick, server_name(cfg)) if nick else ""
        msgs = [self.decorate(dict(m, own=bool(nick) and m["mine"] and m["nick"] == nick), every, me)
                for m in every if m["id"] > after]
        with self.lock:
            err = self._room(room)["error"]
            gone = list(self._room(room)["gone"][-100:])
        out = {"room": room, "messages": msgs[-FETCH:], "error": err,
               "gone": gone, "cleared": moderation()["cleared"].get(room, 0)}
        if present:
            out["online"] = self.online_view(cfg)
            out["reacts"] = self.react_map([m["id"] for m in every[-FETCH * 2:]], me)   # 화면에 있는 글의 공감 바뀜
        return out

    def older(self, room, before, user=""):
        """이전 글 보기: before보다 앞선 글 50개 (처음 한 번은 릴레이에서 200개를 받아 둔다)"""
        cfg = self.get_cfg()
        try:
            before = int(before or 0)
        except (TypeError, ValueError):
            before = 0
        if room == LOCAL and cfg.local_on:
            return self.local.older(before, user)
        if room not in cfg.rooms:
            raise RelayError("없는 방입니다.")
        with self.lock:
            deep = self._room(room).get("deep")
        if not deep:
            r = self.relay(cfg)
            self.merge(room, r.records(room, DEEP), r.user_id)
            with self.lock:
                self._room(room)["deep"] = True
        every = self.merge(room, [], "")
        nick = get_nick(user) if user else ""
        me = "%s@%s" % (nick, server_name(cfg)) if nick else ""
        old = [m for m in every if not before or m["id"] < before]
        out = [self.decorate(dict(m, own=bool(nick) and m["mine"] and m["nick"] == nick), every, me) for m in old[-FETCH:]]
        return {"room": room, "messages": out, "more": len(old) > FETCH}

    # ── 답장·공감 ──
    def decorate(self, m, every, me):
        if m.get("re"):
            t = next((x for x in every if x["id"] == m["re"]), None)
            m["reply"] = localroom.reply_of(t) if t else {"id": m["re"], "missing": True}
        m["react"] = self.react_view(m["id"], me)
        return m

    def react_view(self, mid, me):
        with self.lock:
            d = self.reacts.get(mid) or {}
            return [{"e": e, "n": len(d[e]), "me": me in d[e], "who": d[e][:20]} for e in EMOJIS if d.get(e)]

    def react_map(self, ids, me):
        return {str(i): self.react_view(i, me) for i in ids}

    def fetch_reacts(self):
        cfg = self.get_cfg()
        r = self.relay(cfg)
        recs = r.records(REACT_ROOM, REACT_FETCH)
        mod = moderation()
        out = {}
        for rec in sorted(recs, key=lambda x: x.get("id") or 0):
            key = str(rec.get("nick") or "")
            mid, _, who = key.partition("|")
            if not mid.isdigit() or not who or str(rec.get("user_id") or "") in mod["blocked"]:
                continue
            for e in EMOJIS:
                if e in str(rec.get("text") or ""):
                    lst = out.setdefault(int(mid), {}).setdefault(e, [])
                    if who not in lst:
                        lst.append(who)
        with self.lock:
            self.reacts, self.react_recs, self.react_at = out, recs, self.clock()

    def react(self, room, mid, emojis, user):
        """공감 고르기: emojis = 이 글에 내가 고른 그림글자 전부 (빈 것 = 모두 지움)"""
        cfg = self.get_cfg()
        if not cfg.enabled or not cfg.room_ok(room):
            raise RelayError("없는 방입니다.")
        nick = get_nick(user)
        if not nick:
            raise RelayError("먼저 대화명을 정해 주세요.")
        mid = int(mid)
        pick = "".join(e for e in EMOJIS if e in [str(x) for x in (emojis or [])][:len(EMOJIS)])
        if room == LOCAL:
            if not self.local.react(mid, user, nick, [e for e in EMOJIS if e in pick]):
                raise RelayError("글을 찾지 못했습니다.")
            return self.local.react_of(mid, user)
        me = "%s@%s" % (nick, server_name(cfg))
        key = "%d|%s" % (mid, me)
        r = self.relay(cfg)
        if not self.react_at:
            self.fetch_reacts()
        old = [x for x in self.react_recs if x.get("nick") == key and x.get("user_id") == r.user_id]
        for x in old:   # 지우고 다시 써야 다른 서버가 새로 받는다
            try:
                r.delete(x.get("id"))
            except RelayError as e:
                if e.status != 404:
                    raise
        rec = None
        if pick:
            rec = r.add({"room": REACT_ROOM, "nick": key, "text": pick, "server": server_name(cfg)})
        with self.lock:
            self.react_recs = [x for x in self.react_recs if x not in old] + ([rec] if rec else [])
            d = self.reacts.setdefault(mid, {})
            for e in EMOJIS:
                lst = d.setdefault(e, [])
                if e in pick and me not in lst:
                    lst.append(me)
                elif e not in pick and me in lst:
                    lst.remove(me)
        return self.react_view(mid, me)

    # ── 지금 접속 중 ──
    def _here(self):
        now = self.clock()
        with self.lock:
            return sorted({nick for t, nick in self.online.values() if now - t < ONLINE_SEC})

    def online_view(self, cfg, local=False):
        here = self._here()
        servers = [{"server": server_name(cfg), "n": len(here), "who": here[:20], "me": True}]
        if not local and cfg.on("PRESENCE"):
            now = time.time()
            with self.lock:
                for v in self.remote.values():
                    if v["n"] > 0 and now - v["t"] < PRESENCE_TTL:
                        servers.append(dict(v, me=False))
        return {"total": sum(x["n"] for x in servers), "servers": servers}

    def publish_presence(self, cfg):
        """이 서버 접속 인원을 릴레이에 알린다 (바뀌었을 때·가끔만)"""
        if not cfg.on("PRESENCE"):
            return False
        here = self._here()
        sig = (len(here), tuple(here[:10]))
        now = self.clock()
        last_t, last_sig = self.pres_pub
        if last_sig is None and not here:
            return False   # 아무도 없으면 알릴 것도 없다
        changed = sig != last_sig
        if not ((changed and now - last_t >= PRESENCE_MIN) or (here and now - last_t >= PRESENCE_BEAT)):
            return False
        r = self.relay(cfg)
        r.add({"room": PRESENCE_ROOM, "nick": r.user_id, "server": server_name(cfg),
               "text": json.dumps({"n": len(here), "who": list(sig[1]), "t": int(time.time())}, ensure_ascii=False)},
              unique_by=["room", "nick"])
        self.pres_pub = (now, sig)
        return True

    def fetch_presence(self):
        cfg = self.get_cfg()
        r = self.relay(cfg)
        out = {}
        for rec in r.records(PRESENCE_ROOM, 100):
            src = str(rec.get("user_id") or "")
            if not src or src == r.user_id or src in moderation()["blocked"]:
                continue
            try:
                d = json.loads(rec.get("text") or "{}")
                out[src] = {"server": clean_text(rec.get("server"), 40), "n": max(0, min(999, int(d.get("n") or 0))),
                            "who": [clean_text(w, 20) for w in (d.get("who") or [])][:10], "t": float(d.get("t") or 0)}
            except (ValueError, TypeError, AttributeError):
                continue
        with self.lock:
            self.remote, self.pres_at = out, self.clock()

    # ── 지우기 ──
    def delete_message(self, mid, user, admin, room=None):
        """이 서버에서 쓴 글을 릴레이에서 지운다 (모든 서버에서 사라짐). 본인 글, 관리자는 이 서버의 누구 글이든."""
        mid = int(mid)
        if room == LOCAL:
            try:
                if not self.local.delete(mid, user, admin):
                    raise RelayError("지울 글을 찾지 못했습니다 (화면을 새로 고쳐 보세요).")
            except PermissionError as e:
                raise RelayError(str(e))
            return LOCAL
        with self.lock:
            found = next(((room, m) for room, st in self.rooms.items() for m in st["msgs"] if m["id"] == mid), None)
        if not found:
            raise RelayError("지울 글을 찾지 못했습니다 (화면을 새로 고쳐 보세요).")
        room, m = found
        if not m["mine"]:
            raise RelayError("다른 서버에서 쓴 글은 지울 수 없습니다 (관리자는 숨기기만 할 수 있어요).")
        if not admin and m["nick"] != get_nick(user):
            raise RelayError("내가 쓴 글만 지울 수 있습니다.")
        r = self.relay(self.get_cfg())
        try:
            r.delete(mid)
        except RelayError as e:
            if e.status not in (404,):   # 이미 지워졌으면 그대로 잊는다
                raise
        if m.get("img"):
            self._delete_image(r, m["img"])
        if (m.get("book") or {}).get("c"):
            self._delete_image(r, m["book"]["c"])
        with self.lock:
            self._forget(room, [mid])
        return room

    def clear_room(self, room, delete_own=False):
        """방청소: 이 서버 화면에서 지금까지의 글을 지운다. delete_own이면 이 서버가 쓴 글을 릴레이에서도 지운다."""
        cfg = self.get_cfg()
        if room == LOCAL and cfg.local_on:
            return self.local.clear()
        if room not in cfg.rooms:
            raise RelayError("없는 방입니다.")
        self.fetch(room)
        deleted = 0
        if delete_own:
            r = self.relay(cfg)
            for _ in range(10):   # 한 번에 200개씩, 최대 2000개
                own = [x for x in r.records(room, limit=200) if x.get("user_id") == r.user_id and x.get("room") == room]
                if not own:
                    break
                for x in own:
                    try:
                        r.delete(x["id"])
                        deleted += 1
                        found = _IMG_MARK.search(str(x.get("text") or ""))
                        if found:
                            self._delete_image(r, found.group(1))
                        card = bookcard.decode(str(x.get("text") or ""))[0]
                        if card and card.get("c"):
                            self._delete_image(r, card["c"])
                    except RelayError as e:
                        if e.status != 404:
                            raise
                with self.lock:
                    self._forget(room, [int(x["id"]) for x in own])
        with self.lock:
            top = max([m["id"] for m in self._room(room)["msgs"]] + [moderation()["cleared"].get(room, 0)])
        set_cleared(room, top)
        return {"cleared": top, "deleted": deleted}

    def send(self, room, text, user, admin, image=None, reply=0, book=None, cover=None):
        cfg = self.get_cfg()
        if not cfg.enabled:
            raise RelayError("채팅이 꺼져 있습니다.")
        if cfg.text("WRITE_ROLE") == "admin" and not admin:
            raise RelayError("이 서버에서는 관리자만 글을 쓸 수 있습니다.")
        if not cfg.room_ok(room):
            raise RelayError("없는 방입니다.")
        nick = get_nick(user)
        if not nick:
            raise RelayError("먼저 대화명을 정해 주세요.")
        text = bookcard.MARK.sub("", _RE_MARK.sub("", _IMG_MARK.sub("", clean_text(text, 100000)))).strip()   # 손으로 쓴 표시는 뺀다
        book = bookcard.clean(book) if book else None
        if book:
            book.pop("c", None)
        cover = str(cover or "").strip() if book else ""
        if cover and not clean_image(cover, COVER_MAX):
            cover = ""
        try:
            reply = max(0, int(reply or 0))
        except (TypeError, ValueError):
            reply = 0
        limit = cfg.num("MAX_LEN", 10, 1000)
        image = str(image or "").strip()
        if image and not clean_image(image, IMAGE_MAX):
            raise RelayError("그림이 너무 크거나 쓸 수 없는 형식입니다 (PNG·JPEG·WebP·GIF, %dKB까지)." % (IMAGE_MAX // 1024))
        if not text and not image and not book:
            raise RelayError("내용을 적어 주세요.")
        if len(text) > limit:
            raise RelayError("%d자까지 쓸 수 있습니다." % limit)
        low = text.lower()
        if any(w in low for w in cfg.banned):
            raise RelayError("쓸 수 없는 말이 들어 있습니다.")
        now = self.clock()
        per = cfg.num("USER_PER_MIN", 1, 60)
        with self.lock:
            times = [t for t in self.sent.get(user, []) if now - t < 60]
            if len(times) >= per:
                raise RelayError("너무 빨리 쓰고 있어요. 잠시 뒤에 다시 써 주세요 (1분에 %d번)." % per)
            times.append(now)
            self.sent[user] = times
        if room == LOCAL:   # 🏠 개인서버 방: 이 서버에 저장, 부르면 독서도우미가 답한다
            key = ""
            if image:
                key = "i" + secrets.token_hex(8)[:15]
                self.local.put_image(key, image)
            if cover:
                book["c"] = "i" + secrets.token_hex(8)[:15]
                self.local.put_image(book["c"], cover)
            m = self.local.add(nick, server_name(cfg), text, user=user, img=key, re=reply, book=book)
            if localroom.called(cfg, text) and localroom.bot_ready(cfg):
                self.local.summon(cfg, server_name(cfg), nick, admin)
            return self.local.show(m, user)
        key = ""
        try:
            r = self.relay(cfg)
            body = ("[[re:%d]] %s" % (reply, text)).strip() if reply else text
            if book:   # 책 카드: 표지는 그림처럼 따로, 글에는 카드 정보
                if cover:
                    book["c"] = "i" + secrets.token_hex(8)[:15]
                    r.add({"room": IMG_ROOM, "nick": book["c"], "text": cover, "server": server_name(cfg)})
                    self._img_put(book["c"], cover, r.user_id)
                body = (bookcard.encode(book) + " " + body).strip()
            if image:   # 그림 먼저 올리고, 글에는 열쇠만
                key = "i" + secrets.token_hex(8)[:15]
                r.add({"room": IMG_ROOM, "nick": key, "text": image, "server": server_name(cfg)})
                body = ("[[img:%s]] %s" % (key, body)).strip()
                self._img_put(key, image, r.user_id)
            try:
                rec = r.add({"room": room, "nick": nick, "text": body, "server": server_name(cfg)})
            except RelayError:
                if key:
                    self._delete_image(r, key)
                raise
        except RelayError:
            with self.lock:   # 릴레이가 못 받은 글은 1분 횟수에 세지 않는다
                if now in self.sent.get(user, []):
                    self.sent[user].remove(now)
            raise
        msgs = self.merge(room, [rec] if rec else [], r.user_id)
        m = next((m for m in reversed(msgs) if rec and m["id"] == rec.get("id")), None)
        return self.decorate(dict(m, own=True), msgs, "%s@%s" % (nick, server_name(cfg))) if m else None

    # 채팅 그림 (room '@img' 글, 열쇠 = nick 칸). 받은 것은 메모리에 기억 (최대 40MB)
    def _img_put(self, key, data, src):
        with self.lock:
            self.images.pop(key, None)
            self.images[key] = (data, src)
            total = sum(len(v[0]) for v in self.images.values())
            while total > IMG_CACHE_MAX and len(self.images) > 1:
                old = next(iter(self.images))
                total -= len(self.images.pop(old)[0])

    def image(self, key):
        key = str(key or "")
        if not re.match(r"^i[0-9a-f]{15}$", key):
            return None
        local = self.local.image(key)   # 🏠 개인서버 방 그림
        if local:
            return local
        with self.lock:
            hit = self.images.get(key)
        if hit is None:
            data, src = "", ""
            for rec in self.relay(self.get_cfg()).find("nick", key, limit=5):
                if rec.get("room") == IMG_ROOM:
                    data, src = clean_image(rec.get("text"), IMAGE_MAX), str(rec.get("user_id") or "")
                    break
            if not data:
                return None
            self._img_put(key, data, src)
            hit = (data, src)
        return None if hit[1] in moderation()["blocked"] else hit[0]

    def _delete_image(self, r, key):
        """이 서버가 올린 그림 글을 지운다 (글을 지울 때 함께)"""
        try:
            for rec in r.find("nick", key, limit=5):
                if rec.get("room") == IMG_ROOM and rec.get("user_id") == r.user_id:
                    r.delete(rec["id"])
        except RelayError:
            pass
        with self.lock:
            self.images.pop(key, None)

    # 프로필 (릴레이에 room='@profile' 글 하나로, 대화명마다)
    def publish_profile(self, user, old_nick=""):
        cfg = self.get_cfg()
        nick, prof = get_nick(user), get_profile(user)
        if not nick:
            raise RelayError("먼저 대화명을 정해 주세요.")
        r = self.relay(cfg)
        body = json.dumps({"v": 1, "bio": prof.get("bio", ""), "avatar": prof.get("avatar", ""), "banner": prof.get("banner", "")},
                          ensure_ascii=False, separators=(",", ":"))
        rec = r.add({"room": PROFILE_ROOM, "nick": nick, "text": body, "server": server_name(cfg)}, unique_by=["room", "nick"])
        if old_nick and old_nick != nick:   # 옛 대화명의 프로필은 지운다
            try:
                for old in r.find("nick", old_nick):
                    if old.get("room") == PROFILE_ROOM and old.get("user_id") == r.user_id:
                        r.delete(old["id"])
            except RelayError:
                pass
        with self.lock:
            self.profiles.pop((old_nick, server_name(cfg)), None)
            self.profiles[(nick, server_name(cfg))] = (self.clock(), _profile_from(rec))
        return rec

    def profile(self, nick, server, full=False):
        """다른 사람(다른 서버 포함)의 프로필. 10분 동안 기억한다. 없으면 None."""
        nick, server = clean_text(nick, 40), clean_text(server, 80)
        key = (nick, server)
        now = self.clock()
        with self.lock:
            hit = self.profiles.get(key)
        if not hit or now - hit[0] > PROFILE_TTL:
            found = None
            try:
                for rec in self.relay(self.get_cfg()).find("nick", nick):
                    if rec.get("room") == PROFILE_ROOM and rec.get("server") == server:
                        found = _profile_from(rec)
                        break
            except RelayError:
                if hit:
                    found = hit[1]
                else:
                    return None
            with self.lock:
                self.profiles[key] = hit = (now, found)
                if len(self.profiles) > 2000:
                    self.profiles.clear()
        p = hit[1]
        if not p or p.get("src") in moderation()["blocked"]:
            return None
        return p if full else {k: v for k, v in p.items() if k != "banner"}

    def status(self):
        cfg = self.get_cfg()
        uid, _tok = identity(cfg)
        out = {"enabled": cfg.enabled, "relay_url": cfg.text("RELAY_URL"), "plugin_id": cfg.text("RELAY_PLUGIN_ID"),
               "user_id": uid, "server": server_name(cfg), "rooms": cfg.rooms, "error": "", "ok": False}
        try:
            self.verified = None
            self.relay(cfg)
            out["ok"] = True
        except RelayError as e:
            out["error"] = str(e)
        return out


# ── 대화명·서버 이름 ──
_NICK_LOCK = threading.Lock()
_HOST_RE = re.compile(r"^[a-z0-9]([a-z0-9.-]{0,62}[a-z0-9])?$")


def get_nick(user):
    return str(_load("nicks.json", {}).get(str(user)) or "")


def set_nick(user, nick):
    """사람마다 대화명 (2~20자, '@' 없이, 이 서버 안에서 겹치지 않게)"""
    nick = re.sub(r"\s+", " ", clean_text(nick, 100)).strip()
    if not 2 <= len(nick) <= 20:
        raise RelayError("대화명은 2~20자로 정해 주세요.")
    if "@" in nick:
        raise RelayError("대화명에는 @를 쓸 수 없습니다.")
    with _NICK_LOCK:
        nicks = _load("nicks.json", {})
        if any(str(v).lower() == nick.lower() and k != str(user) for k, v in nicks.items()):
            raise RelayError("이 서버에서 이미 쓰는 대화명입니다.")
        nicks[str(user)] = nick
        _save("nicks.json", nicks)
    return nick


def remember_host(host):
    """사람들이 접속한 주소(예: books.zeeps.net)를 기억해 서버 이름으로 쓴다 (설정에 서버 이름이 없을 때)"""
    host = str(host or "").strip().lower().split(",")[0].strip()
    if host.startswith("["):
        return ""
    host = host.rsplit(":", 1)[0] if host.count(":") == 1 else host
    if not _HOST_RE.match(host) or host in ("localhost",) or re.match(r"^[0-9.]+$", host):
        return ""   # IP·localhost는 남에게 보여 줄 이름이 아니다 (설정에 이름이 있으면 그것)
    if _load("host.json", {}).get("host") != host:
        try:
            _save("host.json", {"host": host})
        except OSError:
            pass
    return host


def server_name(cfg):
    """글 옆에 붙는 서버 이름: 설정값 → 접속 주소 → 'BookOasis' (옛 기본값 'BookOasis'는 비운 것으로 본다)"""
    name = cfg.text("SERVER_NAME")
    if name and name != "BookOasis":
        return clean_text(name, 40)
    return _load("host.json", {}).get("host") or "BookOasis"


def clean_image(v, limit):
    """그림은 data:image/(png|jpeg|webp|gif);base64 만 (SVG·주소는 받지 않는다)"""
    v = str(v or "").strip()
    return v if v and len(v) <= limit and _IMG_RE.match(v) else ""


def _profile_from(rec):
    if not rec:
        return None
    try:
        d = json.loads(rec.get("text") or "{}")
    except ValueError:
        d = {}
    if not isinstance(d, dict):
        d = {}
    return {"nick": clean_text(rec.get("nick"), 40), "server": clean_text(rec.get("server"), 80),
            "bio": clean_text(d.get("bio"), BIO_MAX), "avatar": clean_image(d.get("avatar"), AVATAR_MAX),
            "banner": clean_image(d.get("banner"), BANNER_MAX), "src": str(rec.get("user_id") or "")}


def get_profile(user):
    p = _load("profiles.json", {}).get(str(user))
    return p if isinstance(p, dict) else {}


def set_profile(user, bio=None, avatar=None, banner=None):
    """None이면 그대로, ''이면 지우기"""
    with _NICK_LOCK:
        allp = _load("profiles.json", {})
        p = dict(allp.get(str(user)) or {})
        if bio is not None:
            p["bio"] = clean_text(bio, 1000)
            if len(p["bio"]) > BIO_MAX:
                raise RelayError("소개는 %d자까지 쓸 수 있습니다." % BIO_MAX)
        for k, v, lim in (("avatar", avatar, AVATAR_MAX), ("banner", banner, BANNER_MAX)):
            if v is None:
                continue
            img = clean_image(v, lim)
            if v and not img:
                raise RelayError("그림이 너무 크거나 쓸 수 없는 형식입니다 (PNG·JPEG·WebP·GIF).")
            p[k] = img
        allp[str(user)] = p
        _save("profiles.json", allp)
    return p


# ── 관리자: 이 서버 화면에서만 숨기기·차단 ──
_MOD_LOCK = threading.Lock()


def moderation():
    m = _load("moderation.json", {})
    cleared = {}
    for k, v in (m.get("cleared") or {}).items():
        try:
            cleared[str(k)] = int(v)
        except (TypeError, ValueError):
            pass
    return {"hidden": set(str(x) for x in m.get("hidden") or []), "blocked": set(str(x) for x in m.get("blocked") or []),
            "cleared": cleared}


def set_cleared(room, mid):
    """방청소한 위치: 이 번호까지는 이 서버 화면에 안 보인다"""
    with _MOD_LOCK:
        m = _load("moderation.json", {})
        c = dict(m.get("cleared") or {})
        c[str(room)] = max(int(mid), int(c.get(str(room)) or 0))
        m["cleared"] = c
        _save("moderation.json", m)


def moderate(kind, value, on=True):
    if kind not in ("hidden", "blocked"):
        raise ValueError(kind)
    with _MOD_LOCK:
        m = _load("moderation.json", {})
        cur = [str(x) for x in m.get(kind) or []]
        value = str(value)
        if on and value not in cur:
            cur.append(value)
        elif not on and value in cur:
            cur.remove(value)
        m[kind] = cur[-2000:]
        _save("moderation.json", m)
    return moderation()
