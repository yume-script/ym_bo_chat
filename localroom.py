# -*- coding: utf-8 -*-
"""[🏠 개인서버] 방: 이 BookOasis 서버 사람들만 쓰는 방 (릴레이를 거치지 않고 이 서버 데이터 폴더에 저장)

- 같은 도메인으로 들어온 사람끼리 대화. 릴레이 하루 쓰기 수를 쓰지 않고, 릴레이가 안 되어도 된다.
- '@독서도우미'(또는 '@도우미')라고 부르면 고른 AI(LiteLLM·ChatGPT·Claude·Gemini)에 최근 대화를 보내
  독서도우미의 답을 이 방에 올린다 (모두가 함께 본다). 한 번에 하나씩 차례로 답한다.
- 도우미는 BookOasis MCP 도구(bomcp.py)로 이 서버 서재 전체를 조회한다 (AI 의 도구 호출, 한 번 답에 최대 MAX_STEPS 번).
"""
import json
import logging
import os
import queue
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from . import bomcp

log = logging.getLogger("ym_bo_chat")

LOCAL = "@local"          # 화면·서버가 쓰는 방 id
KEEP = 500                # 이 방에 남기는 글 수 (넘으면 오래된 것부터, 그림도 함께 지움)
CONTEXT = 20              # 도우미에게 보내는 최근 글 수
LLM_TIMEOUT = 90
MAX_STEPS = 8             # 한 번 답할 때 도구를 부르는 횟수 (넘으면 지금까지 알아낸 것으로 답하게)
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
    def __init__(self, data_dir, clean_text, llm_call=None, plugin_dir=""):
        self.data_dir = data_dir        # () -> 폴더
        self.plugin_dir = plugin_dir    # 코어 MCP 서버를 찾는 데 쓴다 (비우면 도구 없이)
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
    def summon(self, cfg, server, asker, admin=False):
        """차례를 기다렸다가 답한다 (스레드 하나가 하나씩). admin: 부른 사람이 관리자면 관리 도구도"""
        self.jobs.put((cfg, server, asker, bool(admin)))
        with self.lock:
            if not (self.worker and self.worker.is_alive()):
                self.worker = threading.Thread(target=self._work, name="ym_bo_chat-doumi", daemon=True)
                self.worker.start()

    def _work(self):
        while True:
            try:
                cfg, server, asker, admin = self.jobs.get(timeout=30)
            except queue.Empty:
                return
            name = bot_name(cfg)
            self.typing = name
            try:
                how = bomcp.mode(cfg) if self.plugin_dir else "off"
                tools = bomcp.tools(self.plugin_dir, admin, how) if how != "off" else []
                msgs = self._prompt(cfg, server, name, asker, admin, tools)
                if tools:
                    def run(tool, args, admin=admin, how=how):
                        return bomcp.call(self.plugin_dir, tool, args, admin, how)
                    answer = self.llm_call(cfg, msgs, tools=tools, run_tool=run)
                else:
                    answer = self.llm_call(cfg, msgs)
                answer = self.clean_text(answer, 4000) or "(답을 만들지 못했어요)"
            except Exception as e:  # noqa: BLE001 - 도우미가 실패해도 방은 그대로
                log.warning("독서도우미 답 실패: %s", e)
                answer = "(죄송해요, 지금은 답할 수 없어요: %s)" % str(e)[:160]
            finally:
                self.typing = ""
            self.add(name, server, answer, bot=True)

    def _prompt(self, cfg, server, name, asker="", admin=False, tools=()):
        system = (str(cfg.get("BOT_PROMPT") or "").strip() or DEFAULT_PROMPT).replace("독서도우미", name)
        system += "\n\n(이 채팅방: %s 서버의 개인 방, 오늘(UTC): %s)" % (server, time.strftime("%Y-%m-%d", time.gmtime()))
        if tools:
            system += "\n\n" + TOOLS_PROMPT % {"asker": asker or "누군가", "who": "관리자" if admin else "일반 사용자",
                                               "names": ", ".join(t["name"] for t in tools)}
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


TOOLS_PROMPT = (
    "이 서버 BookOasis 서재 전체를 조회하는 도구(BookOasis MCP)를 쓸 수 있습니다: %(names)s. "
    "서재에 있는 책·시리즈·통계·추천·서재 상태 질문은 짐작하지 말고 먼저 도구로 확인한 뒤, 도구 결과에 있는 것만 "
    "'서재에 있다'고 말하세요. 도구 결과의 id·경로 같은 내부 값은 꼭 필요할 때만 쓰고, 결과를 그대로 옮기지 말고 사람에게 "
    "읽기 좋게 간추려 답하세요. 서재 밖 일반 책 이야기는 도구 없이 답해도 됩니다. "
    "데이터를 바꾸는 [쓰기 도구]는 관리자가 분명히 요청했을 때만 쓰고, 무엇을 바꿨는지 알려 주세요. "
    "지금 부른 사람: %(asker)s (%(who)s).")


def bot_name(cfg):
    return str(cfg.get("BOT_NAME") or "").strip()[:20] or DEFAULT_BOT


# 연결 방식: LLM_PROVIDER → (이름, 기본 주소, 기본 모델, 키 꼭 필요)
PROVIDERS = {
    "litellm": ("LiteLLM", "", "", False),                                               # OpenAI 호환 서버 (주소·모델 필수)
    "openai": ("ChatGPT (OpenAI)", "https://api.openai.com/v1", "", True),
    "anthropic": ("Claude (Anthropic)", "https://api.anthropic.com/v1", "claude-opus-5-5", True),
    "gemini": ("Gemini (Google)", "https://generativelanguage.googleapis.com/v1beta", "", True),
}
ANTHROPIC_VERSION = "2026-10-21"
MAX_OUT = 16000          # 답 길이는 성격 지시(600자 안쪽)로 정한다. 생각(thinking)에도 토큰이 들어 넉넉히


def provider(cfg):
    p = str(cfg.get("LLM_PROVIDER") or "litellm").strip().lower()
    return p if p in PROVIDERS else "litellm"


def llm_conf(cfg):
    """(방식, 주소, 모델, 키) - 비운 주소·모델은 방식의 기본값"""
    p = provider(cfg)
    _, base, model, _ = PROVIDERS[p]
    return (p, str(cfg.get("LLM_BASE_URL") or "").strip().rstrip("/") or base,
            str(cfg.get("LLM_MODEL") or "").strip() or model, str(cfg.get("LLM_API_KEY") or "").strip())


def bot_ready(cfg):
    """도우미를 부를 수 있나 (켜져 있고, 고른 방식에 주소·모델·키가 갖춰졌으면)"""
    on = str(cfg.get("BOT_ENABLED", "1")).strip().lower() not in ("0", "false", "off", "no", "")
    p, base, model, key = llm_conf(cfg)
    return on and bool(base) and bool(model) and (bool(key) or not PROVIDERS[p][3])


def called(cfg, text):
    """글에 '@독서도우미'(설정한 이름) 또는 '@도우미'가 있으면 부른 것"""
    low = str(text or "")
    return ("@" + bot_name(cfg)) in low or "@도우미" in low


def _post(who, url, body, headers):
    if not re.match(r"^https?://", url):
        raise ValueError("%s 주소가 올바르지 않습니다" % who)
    headers = dict(headers, **{"Content-Type": "application/json", "User-Agent": "BookOasis-ym_bo_chat"})
    req = urllib.request.Request(url, data=json.dumps(body, ensure_ascii=False).encode("utf-8"), headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=LLM_TIMEOUT) as r:
            return json.loads(r.read(4 * 1024 * 1024).decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        detail = e.read(2000).decode("utf-8", "replace")
        raise RuntimeError("%s 오류 %d %s" % (who, e.code, detail[:200]))
    except (OSError, ValueError) as e:
        raise RuntimeError("%s에 연결하지 못했습니다 (%s)" % (who, str(e)[:120]))


def _split(messages):
    """[system, user/assistant...] → (system 글, 대화). 대화는 user로 시작·끝나게 (앞뒤의 도우미 글은 뺀다)"""
    system = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
    conv = [m for m in messages if m["role"] in ("user", "assistant")]
    while conv and conv[0]["role"] != "user":
        conv.pop(0)
    while conv and conv[-1]["role"] != "user":
        conv.pop()
    return system, conv


def _merge(conv):
    """같은 쪽이 이어진 글은 하나로 (Gemini는 user·model이 번갈아야 한다)"""
    out = []
    for m in conv:
        if out and out[-1]["role"] == m["role"]:
            out[-1] = {"role": m["role"], "content": out[-1]["content"] + "\n" + m["content"]}
        else:
            out.append(dict(m))
    return out


# Claude: 생각(thinking)이 늘 켜진 모델 - 노력(effort)을 낮게, 거절되면 다른 모델로 이어 받기(fallbacks)
_CLAUDE_EFFORT = re.compile(r"^claude-(opus-5|sonnet-5|haiku-5|fable-5|mythos-5|opus-4-[678])")
_CLAUDE_FALLBACK = ("claude-fable-5-2", "claude-fable-5-1", "claude-opus-5-5", "claude-opus-5", "claude-sonnet-5-5")


def _args(raw):
    """도구 인자 (JSON 글 또는 dict) → dict | None"""
    if isinstance(raw, dict):
        return raw
    try:
        v = json.loads(raw or "{}")
    except (TypeError, ValueError):
        return None
    return v if isinstance(v, dict) else None


def _call_openai(who, base, model, key, messages, compat, tools=None, run_tool=None):
    url = base if base.endswith("/chat/completions") else base + "/chat/completions"
    msgs = list(messages)
    for step in range(MAX_STEPS + 1):
        if compat:   # LiteLLM: 예전 그대로 (OpenAI 호환 서버마다 받는 값이 달라 흔한 것만)
            body = {"model": model, "messages": msgs, "max_tokens": 800 if not tools else 2000, "temperature": 0.7}
        else:        # OpenAI 공식: 새 모델은 max_tokens·temperature 대신 max_completion_tokens
            body = {"model": model, "messages": msgs, "max_completion_tokens": MAX_OUT}
        if tools and run_tool:
            body["tools"] = [{"type": "function", "function": {"name": t["name"], "description": t["description"],
                                                               "parameters": t["schema"]}} for t in tools]
            if step == MAX_STEPS:   # 더 부르지 말고 지금까지로 답하게
                body["tool_choice"] = "none"
        d = _post(who, url, body, {"Authorization": "Bearer " + key} if key else {})
        try:
            msg = d["choices"][0]["message"]
        except (KeyError, IndexError, TypeError):
            raise RuntimeError("%s 응답을 읽지 못했습니다" % who)
        calls = (msg.get("tool_calls") or []) if isinstance(msg, dict) else []
        if not calls or not run_tool or step == MAX_STEPS:
            return (msg.get("content") if isinstance(msg, dict) else "") or ""
        msgs.append({"role": "assistant", "content": msg.get("content") or None, "tool_calls": calls})
        for c in calls:
            f = c.get("function") or {}
            args = _args(f.get("arguments"))
            out = run_tool(f.get("name"), args) if args is not None else "오류: 도구 인자를 읽지 못했습니다."
            msgs.append({"role": "tool", "tool_call_id": c.get("id"), "content": out})
    return ""


def _call_anthropic(who, base, model, key, messages, tools=None, run_tool=None):
    system, conv = _split(messages)
    if not conv:
        raise RuntimeError("보낼 대화가 없습니다")
    conv = [dict(m) for m in conv]
    headers = {"x-api-key": key, "anthropic-version": ANTHROPIC_VERSION}
    if model in _CLAUDE_FALLBACK:
        headers["anthropic-beta"] = "server-side-fallback-2026-07-01"
    url = base if base.endswith("/messages") else base + "/messages"
    for step in range(MAX_STEPS + 1):
        body = {"model": model, "max_tokens": MAX_OUT, "messages": conv}
        if system:
            body["system"] = system
        if _CLAUDE_EFFORT.match(model):
            body["output_config"] = {"effort": "low"}   # 채팅 답: 낮은 노력이면 충분하고 빠르다
        if model in _CLAUDE_FALLBACK:
            body["fallbacks"] = "default"
        if tools and run_tool:
            body["tools"] = [{"name": t["name"], "description": t["description"], "input_schema": t["schema"]} for t in tools]
            if step == MAX_STEPS:
                body["tool_choice"] = {"type": "none"}
        d = _post(who, url, body, headers)
        if not isinstance(d, dict) or not isinstance(d.get("content"), list):
            raise RuntimeError("%s 응답을 읽지 못했습니다" % who)
        if d.get("stop_reason") == "refusal":
            raise RuntimeError("이 요청에는 답할 수 없다고 합니다")
        uses = [b for b in d["content"] if isinstance(b, dict) and b.get("type") == "tool_use"]
        if d.get("stop_reason") != "tool_use" or not uses or not run_tool or step == MAX_STEPS:
            return "".join(b.get("text") or "" for b in d["content"] if isinstance(b, dict) and b.get("type") == "text").strip()
        conv.append({"role": "assistant", "content": d["content"]})   # 생각(thinking) 블록까지 그대로 돌려준다
        conv.append({"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": b.get("id"),
             "content": run_tool(b.get("name"), b.get("input") if isinstance(b.get("input"), dict) else {})} for b in uses]})
    return ""


def _call_gemini(who, base, model, key, messages, tools=None, run_tool=None):
    system, conv = _split(messages)
    if not conv:
        raise RuntimeError("보낼 대화가 없습니다")
    contents = [{"role": "model" if m["role"] == "assistant" else "user", "parts": [{"text": m["content"]}]} for m in _merge(conv)]
    name = model if model.startswith("models/") else "models/" + model
    url = "%s/%s:generateContent" % (base, urllib.parse.quote(name, safe="/.-_"))
    for step in range(MAX_STEPS + 1):
        body = {"contents": contents, "generationConfig": {"maxOutputTokens": MAX_OUT}}
        if system:
            body["systemInstruction"] = {"parts": [{"text": system}]}
        if tools and run_tool:   # parametersJsonSchema: MCP 도구의 JSON Schema 를 그대로
            body["tools"] = [{"functionDeclarations": [{"name": t["name"], "description": t["description"],
                                                        "parametersJsonSchema": t["schema"]} for t in tools]}]
            if step == MAX_STEPS:
                body["toolConfig"] = {"functionCallingConfig": {"mode": "NONE"}}
        d = _post(who, url, body, {"x-goog-api-key": key})
        try:
            cand = d["candidates"][0]
        except (KeyError, IndexError, TypeError):
            reason = ((d or {}).get("promptFeedback") or {}).get("blockReason") if isinstance(d, dict) else ""
            raise RuntimeError("이 요청에는 답할 수 없다고 합니다 (%s)" % reason if reason else "%s 응답을 읽지 못했습니다" % who)
        content = cand.get("content") or {}
        parts = [p for p in (content.get("parts") or []) if isinstance(p, dict)]
        fcalls = [p["functionCall"] for p in parts if isinstance(p.get("functionCall"), dict)]
        if not fcalls or not run_tool or step == MAX_STEPS:
            text = "".join(p.get("text") or "" for p in parts if not p.get("thought")).strip()
            if not text and cand.get("finishReason") not in (None, "STOP", "MAX_TOKENS"):
                raise RuntimeError("이 요청에는 답할 수 없다고 합니다 (%s)" % cand.get("finishReason"))
            return text
        contents.append({"role": "model", "parts": parts})   # 생각 서명(thoughtSignature)까지 그대로 돌려준다
        out = []
        for fc in fcalls:
            args = fc.get("args") if isinstance(fc.get("args"), dict) else {}
            r = {"name": fc.get("name"), "response": {"result": run_tool(fc.get("name"), args)}}
            if fc.get("id"):
                r["id"] = fc["id"]
            out.append({"functionResponse": r})
        contents.append({"role": "user", "parts": out})
    return ""


def call_llm(cfg, messages, tools=None, run_tool=None):
    """고른 방식으로 부른다: LiteLLM·ChatGPT(OpenAI 호환 /chat/completions), Claude(/messages), Gemini(:generateContent).
    tools·run_tool 을 주면 AI 가 도구를 부를 수 있다 (run_tool(이름, 인자) → 결과 글)"""
    p, base, model, key = llm_conf(cfg)
    who = PROVIDERS[p][0]
    if not model:
        raise ValueError("%s 모델 이름을 넣어 주세요" % who)
    if PROVIDERS[p][3] and not key:
        raise ValueError("%s API 키를 넣어 주세요" % who)
    if p == "anthropic":
        return _call_anthropic(who, base, model, key, messages, tools, run_tool)
    if p == "gemini":
        return _call_gemini(who, base, model, key, messages, tools, run_tool)
    return _call_openai(who, base, model, key, messages, compat=(p == "litellm"), tools=tools, run_tool=run_tool)
