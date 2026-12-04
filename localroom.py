# -*- coding: utf-8 -*-
"""[🏠 개인서버] 방: 이 BookOasis 서버 사람들만 쓰는 방 (릴레이를 거치지 않고 이 서버 데이터 폴더에 저장)

- 같은 도메인으로 들어온 사람끼리 대화. 릴레이 하루 쓰기 수를 쓰지 않고, 릴레이가 안 되어도 된다.
- '@독서도우미'(또는 '@도우미')라고 부르면 LiteLLM(OpenAI 호환 /chat/completions)에 최근 대화를 보내
  독서도우미의 답을 이 방에 올린다 (모두가 함께 본다). 한 번에 하나씩 차례로 답한다.
"""
import json
import logging
import os
import queue
import re
import threading
import time
import urllib.error
import urllib.request

log = logging.getLogger("ym_bo_chat")

LOCAL = "@local"          # 화면·서버가 쓰는 방 id
KEEP = 500                # 이 방에 남기는 글 수 (넘으면 오래된 것부터, 그림도 함께 지움)
CONTEXT = 20              # 도우미에게 보내는 최근 글 수
LLM_TIMEOUT = 90
DEFAULT_BOT = "독서도우미"
DEFAULT_PROMPT = ("당신은 BookOasis 서재의 '독서도우미'입니다. 이 서버 사람들이 함께 쓰는 채팅방에 불려 왔습니다. "
                  "책 추천, 읽은 책 이야기, 독서 습관, 줄거리·작가·장르 질문에 친절하고 간결하게 한국어로 답하세요. "
                  "여러 사람이 함께 대화하므로 질문한 사람의 이름을 불러 주면 좋습니다. 모르는 것은 지어내지 말고 모른다고 하세요. "
                  "답은 보통 3~6문장, 길어도 600자 안쪽으로.")
_KEY_RE = re.compile(r"^i[0-9a-f]{15}$")
EMOJIS = ("👍", "❤️", "😂", "😮", "😢", "📖")


def reply_of(t):
    """답장에 붙는 원래 글 요약"""
    return {"id": t["id"], "nick": t["nick"], "server": t.get("server", ""), "text": (t.get("text") or "")[:80],
            "img": bool(t.get("img")), "bot": bool(t.get("bot"))}


def _now():
    return time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime())   # 릴레이와 같은 UTC 모양


class LocalRoom:
    def __init__(self, data_dir, clean_text, llm_call=None):
        self.data_dir = data_dir        # () -> 폴더
        self.clean_text = clean_text
        self.lock = threading.RLock()
        self.typing = ""                # 도우미가 답을 쓰는 중이면 그 이름
        self.jobs = queue.Queue()
        self.worker = None
        self.llm_call = llm_call or call_llm
        self.gone = []

    # ── 저장 ──
    def _path(self, name):
        return os.path.join(self.data_dir(), name)

    def _load(self):
        try:
            with open(self._path("local_room.json"), encoding="utf-8") as f:
                d = json.load(f)
            if isinstance(d, dict) and isinstance(d.get("msgs"), list):
                return d
        except (OSError, ValueError):
            pass
        return {"next": 1, "msgs": [], "cleared": 0}

    def _save(self, d):
        path = self._path("local_room.json")
        tmp = "%s.%d.%d.tmp" % (path, os.getpid(), threading.get_ident())
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False)
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
        os.replace(tmp, path)

    def _img_dir(self):
        p = self._path("local_img")
        os.makedirs(p, exist_ok=True)
        return p

    def put_image(self, key, data):
        with open(os.path.join(self._img_dir(), key), "w", encoding="ascii") as f:
            f.write(data)

    def image(self, key):
        if not _KEY_RE.match(str(key or "")):
            return None
        try:
            with open(os.path.join(self._img_dir(), key), encoding="ascii") as f:
                return f.read()
        except OSError:
            return None

    def _drop_image(self, key):
        if key and _KEY_RE.match(key):
            try:
                os.remove(os.path.join(self._img_dir(), key))
            except OSError:
                pass

    # ── 글 ──
    @staticmethod
    def view(m, user):
        """화면에 보낼 모양 (누가 썼는지 계정 이름은 빼고 own으로만)"""
        return {"id": m["id"], "room": LOCAL, "nick": m["nick"], "server": m.get("server", ""), "text": m.get("text", ""),
                "img": m.get("img", ""), "at": m.get("at", ""), "src": "bot" if m.get("bot") else "local",
                "mine": not m.get("bot"), "own": bool(user) and m.get("user") == user, "bot": bool(m.get("bot")),
                "book": m.get("book")}

    def add(self, nick, server, text, user="", img="", bot=False, re=0, book=None):
        with self.lock:
            d = self._load()
            m = {"id": d["next"], "nick": nick, "server": server, "text": text, "img": img, "at": _now()}
            if re:
                m["re"] = int(re)
            if book:
                m["book"] = book
            if bot:
                m["bot"] = True
            else:
                m["user"] = user
            d["next"] += 1
            d["msgs"].append(m)
            for old in d["msgs"][:-KEEP]:
                self._drop_image(old.get("img"))
                self._drop_image((old.get("book") or {}).get("c"))
            d["msgs"] = d["msgs"][-KEEP:]
            self._save(d)
            return m

    @staticmethod
    def _react(m, user):
        d = m.get("react") or {}
        return [{"e": e, "n": len(d[e]), "me": user in d[e], "who": list(d[e].values())[:20]} for e in EMOJIS if d.get(e)]

    def _full(self, m, user, every):
        v = self.view(m, user)
        if m.get("re"):
            t = next((x for x in every if x["id"] == m["re"]), None)
            v["reply"] = reply_of(self.view(t, "")) if t else {"id": m["re"], "missing": True}
        v["react"] = self._react(m, user)
        return v

    def show(self, m, user):
        with self.lock:
            return self._full(m, user, self._load()["msgs"])

    def list(self, after, user):
        with self.lock:
            d = self._load()
            live = [m for m in d["msgs"] if m["id"] > d.get("cleared", 0)]
            msgs = [self._full(m, user, d["msgs"]) for m in live if m["id"] > after]
            return {"room": LOCAL, "messages": msgs[-50:], "error": "", "gone": list(self.gone[-100:]),
                    "cleared": d.get("cleared", 0), "typing": self.typing,
                    "reacts": {str(m["id"]): self._react(m, user) for m in live[-100:]}}

    def older(self, before, user):
        with self.lock:
            d = self._load()
            old = [m for m in d["msgs"] if m["id"] > d.get("cleared", 0) and (not before or m["id"] < before)]
            return {"room": LOCAL, "messages": [self._full(m, user, d["msgs"]) for m in old[-50:]], "more": len(old) > 50}

    def react(self, mid, user, nick, emojis):
        with self.lock:
            d = self._load()
            m = next((x for x in d["msgs"] if x["id"] == mid), None)
            if not m:
                return False
            r = m.setdefault("react", {})
            for e in EMOJIS:
                who = r.setdefault(e, {})
                if e in emojis:
                    who[user] = nick
                else:
                    who.pop(user, None)
                if not who:
                    r.pop(e)
            self._save(d)
            return True

    def react_of(self, mid, user):
        with self.lock:
            m = next((x for x in self._load()["msgs"] if x["id"] == mid), None)
            return self._react(m, user) if m else []

    def all(self, user):
        with self.lock:
            d = self._load()
            return [self.view(m, user) for m in d["msgs"] if m["id"] > d.get("cleared", 0)]

    def delete(self, mid, user, admin):
        with self.lock:
            d = self._load()
            m = next((x for x in d["msgs"] if x["id"] == mid), None)
            if not m:
                return False
            if not admin and m.get("user") != user:
                raise PermissionError("내가 쓴 글만 지울 수 있습니다.")
            d["msgs"].remove(m)
            self._drop_image(m.get("img"))
            self._drop_image((m.get("book") or {}).get("c"))
            self._save(d)
            self.gone = (self.gone + [mid])[-500:]
            return True

    def clear(self):
        """방청소: 이 방의 글과 그림을 모두 지운다 (이 서버에만 있으므로 정말로 지워진다)"""
        with self.lock:
            d = self._load()
            n = len(d["msgs"])
            for m in d["msgs"]:
                self._drop_image(m.get("img"))
                self._drop_image((m.get("book") or {}).get("c"))
            top = max([m["id"] for m in d["msgs"]] + [d.get("cleared", 0)])
            d["msgs"], d["cleared"] = [], top
            self._save(d)
            return {"cleared": top, "deleted": n}

    # ── 독서도우미 ──
    def summon(self, cfg, server, asker):
        """차례를 기다렸다가 답한다 (스레드 하나가 하나씩)"""
        self.jobs.put((cfg, server, asker))
        with self.lock:
            if not (self.worker and self.worker.is_alive()):
                self.worker = threading.Thread(target=self._work, name="ym_bo_chat-doumi", daemon=True)
                self.worker.start()

    def _work(self):
        while True:
            try:
                cfg, server, asker = self.jobs.get(timeout=30)
            except queue.Empty:
                return
            name = bot_name(cfg)
            self.typing = name
            try:
                answer = self.llm_call(cfg, self._prompt(cfg, server, name))
                answer = self.clean_text(answer, 4000) or "(답을 만들지 못했어요)"
            except Exception as e:  # noqa: BLE001 - 도우미가 실패해도 방은 그대로
                log.warning("독서도우미 답 실패: %s", e)
                answer = "(죄송해요, 지금은 답할 수 없어요: %s)" % str(e)[:160]
            finally:
                self.typing = ""
            self.add(name, server, answer, bot=True)

    def _prompt(self, cfg, server, name):
        system = (str(cfg.get("BOT_PROMPT") or "").strip() or DEFAULT_PROMPT).replace("독서도우미", name)
        system += "\n\n(이 채팅방: %s 서버의 개인 방, 오늘(UTC): %s)" % (server, time.strftime("%Y-%m-%d", time.gmtime()))
        msgs = [{"role": "system", "content": system}]
        for m in self.all("")[-CONTEXT:]:
            text = m["text"] + (" (그림 첨부)" if m["img"] else "")
            if m.get("book"):
                b = m["book"]
                text += " [책 카드: %s%s%s]" % (b.get("t", ""), " / " + b["a"] if b.get("a") else "", " (%s)" % b["y"] if b.get("y") else "")
            if m["bot"]:
                msgs.append({"role": "assistant", "content": text})
            else:
                msgs.append({"role": "user", "content": "%s: %s" % (m["nick"], text)})
        return msgs


def bot_name(cfg):
    return str(cfg.get("BOT_NAME") or "").strip()[:20] or DEFAULT_BOT


def bot_ready(cfg):
    """도우미를 부를 수 있나 (켜져 있고 LiteLLM 주소·모델이 있으면)"""
    on = str(cfg.get("BOT_ENABLED", "1")).strip().lower() not in ("0", "false", "off", "no", "")
    return on and bool(str(cfg.get("LLM_BASE_URL") or "").strip()) and bool(str(cfg.get("LLM_MODEL") or "").strip())


def called(cfg, text):
    """글에 '@독서도우미'(설정한 이름) 또는 '@도우미'가 있으면 부른 것"""
    low = str(text or "")
    return ("@" + bot_name(cfg)) in low or "@도우미" in low


def call_llm(cfg, messages):
    """LiteLLM 등 OpenAI 호환 서버의 /chat/completions"""
    base = str(cfg.get("LLM_BASE_URL") or "").strip().rstrip("/")
    if not re.match(r"^https?://", base):
        raise ValueError("LiteLLM 주소가 올바르지 않습니다")
    url = base if base.endswith("/chat/completions") else base + "/chat/completions"
    body = {"model": str(cfg.get("LLM_MODEL") or "").strip(), "messages": messages, "max_tokens": 800, "temperature": 0.7}
    headers = {"Content-Type": "application/json", "User-Agent": "BookOasis-ym_bo_chat"}
    key = str(cfg.get("LLM_API_KEY") or "").strip()
    if key:
        headers["Authorization"] = "Bearer " + key
    req = urllib.request.Request(url, data=json.dumps(body, ensure_ascii=False).encode("utf-8"), headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=LLM_TIMEOUT) as r:
            d = json.loads(r.read(4 * 1024 * 1024).decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        detail = e.read(2000).decode("utf-8", "replace")
        raise RuntimeError("LiteLLM 오류 %d %s" % (e.code, detail[:200]))
    except (OSError, ValueError) as e:
        raise RuntimeError("LiteLLM에 연결하지 못했습니다 (%s)" % str(e)[:120])
    try:
        return d["choices"][0]["message"]["content"] or ""
    except (KeyError, IndexError, TypeError):
        raise RuntimeError("LiteLLM 응답을 읽지 못했습니다")
