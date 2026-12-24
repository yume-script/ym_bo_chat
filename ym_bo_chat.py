# -*- coding: utf-8 -*-
"""BO 채팅 (ym_bo_chat) - BO.RELAY(plugin_data_relay)를 통해 여러 BookOasis 서버 사람들이 함께 쓰는 채팅방

- 화면: category_tab '채팅'. script.js가 몇 초마다 RPC 'list'로 새 글을 받고, 'send'로 글을 쓴다.
- 릴레이: 이 서버가 릴레이 사용자 하나로 쓰고 읽는다 (화면은 릴레이 토큰을 모른다). 자세한 것은 bochat.py.
- 글쓴이 이름 = BookOasis 로그인 이름. 관리자는 이 서버 화면에서 글 숨기기·서버 차단.
- 데이터(릴레이 사용자·숨김/차단 목록): <BookOasis>/plugins/data/ym_bo_chat/
"""
import base64
import hashlib
import json
import logging
import os
import re
import shutil
import threading

from flask import request, session

from plugins.metadata.base import BaseMetadataProvider

from . import bochat, bookcard, l2dget, linkprev, localroom

ONLINE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(bochat.PLUGIN_DIR))), "cache", "online")


def mark_online(user):
    """접속 중 표시: 사용자마다 빈 파일 하나의 시각만 바꾼다(이름은 해시). 바깥 도구가 '최근 5분 안에 바뀐 파일 수'로 접속자를 센다.
    화면이 보이는 동안 watch.js가 15초마다 부르므로 웹 프로세스가 여럿이어도 맞는다."""
    try:
        os.makedirs(ONLINE_DIR, mode=0o755, exist_ok=True)
        path = os.path.join(ONLINE_DIR, hashlib.sha256(user.encode("utf-8")).hexdigest()[:16])
        with open(path, "a"):
            pass
        os.utime(path)
    except OSError:      # 캐시 폴더에 쓸 수 없어도 채팅은 된다
        pass

log = logging.getLogger(__name__)
HUB = None


def _version():
    try:
        with open(os.path.join(bochat.PLUGIN_DIR, "VERSION"), encoding="utf-8") as f:
            return json.loads("{" + f.read().strip().strip("{}") + "}").get("plugin version", "")
    except (OSError, ValueError):
        return ""


def _mentions(m, nick):
    """글에 '@내 대화명'이 있나"""
    return bool(nick) and ("@" + nick) in (m.get("text") or "")


def _room_ids(cfg):
    """방 목록: [전체 …] (릴레이) + [🏠 개인서버] (이 서버)"""
    return list(cfg.rooms) + ([bochat.LOCAL] if cfg.local_on else [])


def _room_title(cfg, room):
    if room == bochat.LOCAL:
        return "🏠 " + (cfg.text("LOCAL_ROOM_NAME") or bochat.server_name(cfg))
    return room


_PREF_LOCK = threading.Lock()
LIVE2D_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "live2d")
_ID_RE = re.compile(r"^[a-z0-9_]{1,24}$")


def _live2d_json(model, name):
    try:
        with open(os.path.join(LIVE2D_DIR, model, name), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def live2d_data():
    """받은 모델이 들어가는 곳 (데이터 폴더라 플러그인을 업데이트해도 남는다)"""
    return os.path.join(bochat.data_dir(), "live2d")


def _model_dir(model):
    """모델 파일이 있는 폴더: 플러그인에 든 것(히요리)이면 live2d/<모델>, 받은 것이면 데이터 폴더. 다 없으면 None"""
    files = _live2d_files(_live2d_json(model, "model3.json"))
    if not files:
        return None
    for d in (os.path.join(LIVE2D_DIR, model), os.path.join(live2d_data(), model)):
        if all(os.path.isfile(os.path.join(d, f)) for f in files):
            return d
    return None


def live2d_ready(model):
    return bool(_ID_RE.match(str(model or ""))) and _model_dir(model) is not None


def live2d_models(ready=False):
    """live2d/<모델>/ 에 meta.json·model3.json이 있는 것 → [(id, 이름)] (이름 순서는 아래 ORDER 먼저).
    ready=True 면 파일까지 있는 것 (플러그인에 든 기본 모델 + 관리자가 받은 것)만"""
    out = []
    try:
        names = sorted(os.listdir(LIVE2D_DIR))
    except OSError:
        return out
    for m in names:
        meta = _live2d_json(m, "meta.json") if _ID_RE.match(m) else None
        if meta and not meta.get("hidden") and os.path.exists(os.path.join(LIVE2D_DIR, m, "model3.json")):
            if not ready or live2d_ready(m):
                out.append((m, str(meta.get("name") or m)))
    order = ["hiyori", "akari", "haru", "mao", "rice", "mark", "hijiki", "wanko",
             "haru_greeter", "miara", "shizuku", "izumi", "epsilon", "chitose", "hibiki", "kei",
             "koharu", "haruto", "tororo", "nito", "ni_j", "nico", "nietzsche", "nipsilon", "gantzert", "simple"]
    return sorted(out, key=lambda x: (order.index(x[0]) if x[0] in order else 99, x[0]))


def _live2d_files(m3):
    fr = (m3 or {}).get("FileReferences") or {}
    files = [fr.get("Moc")] + list(fr.get("Textures") or []) + [fr.get("Physics"), fr.get("Pose")]
    files += [x.get("File") for lst in (fr.get("Motions") or {}).values() for x in lst]
    files += [e.get("File") for e in (fr.get("Expressions") or [])]
    return [f for f in files if isinstance(f, str) and f and ".." not in f.replace("\\", "/").split("/")]


PREF_FILE = "live2d_pref.json"   # 사람마다 고른 캐릭터 {계정: 모델 | "off"}


def live2d_pref(user):
    return str(bochat._load(PREF_FILE, {}).get(user) or "") if user else ""


def set_live2d_pref(user, model):
    """'' = 관리자 기본값 따르기, 'off' = 📚 단추만, 그 밖에는 목록에 있는 모델만"""
    model = str(model or "")
    if model == IMG and not char_image_path(user):
        raise ValueError("먼저 그림을 올려 주세요.")
    if model not in ("", "off", IMG) and model not in [m for m, _ in live2d_models(ready=True)]:
        raise ValueError("없는 캐릭터입니다.")
    with _PREF_LOCK:
        d = bochat._load(PREF_FILE, {})
        if model:
            d[user] = model
        else:
            d.pop(user, None)
        bochat._save(PREF_FILE, d)
    return model


def live2d_choice(cfg, user):
    """이 사람이 볼 캐릭터: 고른 것이 있으면 그것, 없으면 관리자 기본값"""
    mine = live2d_pref(user)
    if mine == "off" or (mine and mine not in ("off", IMG) and live2d_ready(mine)) or (mine == IMG and char_image_path(user)):
        return mine
    default = cfg.text("LIVE2D")
    if default in ("off", "") or live2d_ready(default):
        return default
    return DEFAULT_MODEL if live2d_ready(DEFAULT_MODEL) else "off"   # 아직 받지 않은 모델이면 기본 히요리


DEFAULT_MODEL = "hiyori"   # 플러그인에 들어 있는 유일한 모델


# 그림 캐릭터: 사람마다 올린 그림 한 장 (PNG·JPEG·GIF·WebP) → 📚 창에서 통통 움직인다
IMG = "img"                     # live2d_pref 값 (모델 폴더 이름과 겹치지 않게 live2d/에 img 폴더를 두지 않는다)
IMG_DIR = "char_img"            # data_dir() 아래
IMG_MAX = 2 * 1024 * 1024
_IMG_KINDS = ((b"\x89PNG\r\n\x1a\n", "png", "image/png"), (b"\xff\xd8\xff", "jpg", "image/jpeg"),
              (b"GIF87a", "gif", "image/gif"), (b"GIF89a", "gif", "image/gif"))


def _img_kind(data):
    for magic, ext, mime in _IMG_KINDS:
        if data.startswith(magic):
            return ext, mime
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp", "image/webp"
    return None


def _img_base(user):
    return os.path.join(bochat.data_dir(), IMG_DIR, hashlib.sha256(("ybc|" + user).encode("utf-8")).hexdigest()[:32])


def char_image_path(user):
    if not user:
        return ""
    for _, ext, _ in _IMG_KINDS + ((b"", "webp", ""),):
        p = _img_base(user) + "." + ext
        if os.path.isfile(p):
            return p
    return ""


def set_char_image(user, b64):
    """그림 올리기 (예전 그림은 바꾼다) → 그림 캐릭터로 고름"""
    try:
        data = base64.b64decode(str(b64 or "").split(",", 1)[-1], validate=True)
    except (ValueError, TypeError):
        raise ValueError("그림을 읽지 못했습니다.")
    if not data:
        raise ValueError("그림이 비어 있습니다.")
    if len(data) > IMG_MAX:
        raise ValueError("그림이 너무 큽니다 (2MB까지).")
    kind = _img_kind(data)
    if not kind:
        raise ValueError("PNG·JPEG·GIF·WebP 그림만 올릴 수 있습니다.")
    with _PREF_LOCK:
        os.makedirs(os.path.join(bochat.data_dir(), IMG_DIR), exist_ok=True)
        del_char_image(user, keep_pref=True)
        tmp = _img_base(user) + ".tmp"
        with open(tmp, "wb") as f:
            f.write(data)
        os.replace(tmp, _img_base(user) + "." + kind[0])
    set_live2d_pref(user, IMG)


def del_char_image(user, keep_pref=False):
    p = char_image_path(user)
    while p:
        os.remove(p)
        p = char_image_path(user)
    if not keep_pref and live2d_pref(user) == IMG:
        set_live2d_pref(user, "")


def char_image(user):
    """{b64, mime, ver} 또는 None"""
    p = char_image_path(user)
    if not p:
        return None
    with open(p, "rb") as f:
        data = f.read()
    kind = _img_kind(data) or ("", "application/octet-stream")
    return {"b64": base64.b64encode(data).decode("ascii"), "mime": kind[1], "ver": hashlib.md5(data).hexdigest()[:12]}


def live2d_info(cfg, user=""):
    """떠 있는 창의 캐릭터 (끄면 None). ver는 파일이 바뀌면 바뀌어 브라우저 캐시를 새로 받게 한다"""
    model = live2d_choice(cfg, user)
    if model == IMG:
        return None
    if not _ID_RE.match(model):
        return None
    meta, m3 = _live2d_json(model, "meta.json"), _live2d_json(model, "model3.json")
    if not meta or not m3:
        return None
    files, sig, d = _live2d_files(m3), [], _model_dir(model)
    if not d:
        return None
    for f in files:
        try:
            sig.append("%s:%d" % (f, os.stat(os.path.join(d, f)).st_size))
        except OSError:
            return None
    ver = hashlib.md5(("%s|%s|%s" % (_version(), model, ",".join(sig))).encode("utf-8")).hexdigest()[:12]
    return {"model": model, "ver": ver, "files": files, "model3": m3, "meta": meta, "libs": list(LIVE2D_LIBS),
            "credit": LIVE2D_CREDIT if meta.get("credit") == "live2d" else ""}


LIVE2D_LIBS = ("live2dcubismcore.min.js", "pixi.min.js", "cubism4.min.js")   # 그리는 순서대로 (live2d/lib/)


def live2d_lib(name):
    """그리는 라이브러리 (플러그인에 내장, 화면이 CDN 대신 이것을 먼저 쓴다)"""
    if name not in LIVE2D_LIBS:
        return {"ok": False, "error": "없는 파일입니다."}
    try:
        with open(os.path.join(LIVE2D_DIR, "lib", name), encoding="utf-8") as f:
            return {"ok": True, "js": f.read()}
    except OSError:
        return {"ok": False, "error": "라이브러리가 없습니다."}


LIVE2D_CREDIT = "This content uses sample data owned and copyrighted by Live2D Inc."


def live2d_file(model, path):
    model = str(model or "")
    m3 = _live2d_json(model, "model3.json") if _ID_RE.match(model) else None
    d = _model_dir(model) if m3 and path in _live2d_files(m3) else None
    if not d:
        return {"ok": False, "error": "없는 파일입니다."}
    with open(os.path.join(d, path), "rb") as f:
        return {"ok": True, "b64": base64.b64encode(f.read()).decode("ascii")}


def _get_plan(model):
    """l2dget 이 받을 것: (meta.json source, model3.json 에 적힌 파일들) | None"""
    ok = _ID_RE.match(str(model or ""))
    meta, m3 = (_live2d_json(model, "meta.json"), _live2d_json(model, "model3.json")) if ok else (None, None)
    src = (meta or {}).get("source")
    if not isinstance(src, dict) or not m3 or not (src.get("raw") or (src.get("zip") and isinstance(src.get("dir"), str))):
        return None
    return src, _live2d_files(m3)


def live2d_catalog():
    """환경설정 '캐릭터 받기' 표: 모델마다 이름·크기·받았는지·받는 중"""
    jobs = l2dget.status()
    out = []
    for m, name in live2d_models():
        meta = _live2d_json(m, "meta.json") or {}
        d = _model_dir(m)
        j = jobs.get(m) or {}
        out.append({"id": m, "name": name, "size": int(meta.get("size") or 0),
                    "ready": bool(d), "bundled": bool(d) and os.path.dirname(d) == LIVE2D_DIR,
                    "can_get": _get_plan(m) is not None, "state": j.get("state", ""), "error": j.get("error", ""),
                    "done": int(j.get("done") or 0), "src": "BO 채팅 GitHub"})
    return out


def live2d_get(models):
    """관리자: 모델 받기 (뒤에서). models = [모델...] 또는 "all" (아직 받지 않은 것 모두)"""
    names = [m for m, _ in live2d_models()]
    if models == "all":
        want = [m for m in names if not live2d_ready(m) and _get_plan(m)]
    else:
        want = [m for m in (models if isinstance(models, list) else [models]) if m in names and _get_plan(m)]
    if not want:
        raise ValueError("받을 캐릭터가 없습니다.")
    return l2dget.request(want, _get_plan, live2d_data())


def live2d_del(model):
    """관리자: 받은 모델 지우기 (플러그인에 든 기본 모델은 못 지운다)"""
    model = str(model or "")
    if not _ID_RE.match(model) or model not in [m for m, _ in live2d_models()]:
        raise ValueError("없는 캐릭터입니다.")
    d = os.path.join(live2d_data(), model)
    if not os.path.isdir(d):
        raise ValueError("받은 파일이 없습니다 (플러그인에 든 기본 모델은 지울 수 없습니다).")
    shutil.rmtree(d)


class YmBoChatMetadataProvider(BaseMetadataProvider):
    id = "ym_bo_chat"
    name = "BO 채팅 (서버끼리 채팅)"
    is_searchable = False
    config_schema = [
        {"key": "CHAT_ENABLED", "label": "채팅 켜기", "type": "checkbox", "default": True},
        {"key": "SERVER_NAME", "label": "이 서버 이름 (비우면 접속 주소)", "type": "text", "default": "",
         "description": "다른 서버 사람들에게 '대화명@서버 이름'으로 보입니다. 비워 두면 사람들이 접속한 주소(예: books.zeeps.net)를 씁니다."},
        {"key": "ROOMS", "label": "채팅방 (쉼표로 구분, 최대 8개)", "type": "text", "default": "전체",
         "description": "방 이름이 같은 다른 서버와 같은 방이 됩니다. 예: 전체, 만화, 소설"},
        {"key": "LOCAL_ROOM", "label": "🏠 개인서버 방 켜기", "type": "checkbox", "default": True,
         "description": "이 서버(같은 도메인)로 들어온 사람끼리만 쓰는 방. 이 서버에만 저장되고 릴레이를 쓰지 않습니다."},
        {"key": "LOCAL_ROOM_NAME", "label": "개인서버 방 이름 (비우면 사용 중인 도메인)", "type": "text", "default": ""},
        {"key": "BOT_ENABLED", "label": "독서도우미 켜기 (개인서버 방에서 '@독서도우미'로 부름)", "type": "checkbox", "default": True},
        {"key": "LLM_PROVIDER", "label": "독서도우미 AI 연결 방식", "type": "select", "default": "litellm",
         "options": [{"value": "litellm", "label": "LiteLLM (OpenAI 호환 서버)"},
                     {"value": "openai", "label": "ChatGPT (OpenAI API)"},
                     {"value": "anthropic", "label": "Claude (Anthropic API)"},
                     {"value": "gemini", "label": "Gemini (Google AI API)"}],
         "description": "LiteLLM은 주소·모델이 필요합니다. ChatGPT·Claude·Gemini는 API 키를 넣으면 공식 주소로 바로 부릅니다."},
        {"key": "LLM_BASE_URL", "label": "AI 주소 (LiteLLM은 필수, 나머지는 비우면 공식 주소)", "type": "text", "default": "",
         "description": "LiteLLM 예: http://litellm:4000/v1 (뒤에 /chat/completions 를 붙여 부름). "
                        "ChatGPT·Claude·Gemini는 프록시를 거칠 때만 넣습니다."},
        {"key": "LLM_API_KEY", "label": "AI API 키 (LiteLLM은 없으면 비움)", "type": "password", "default": "",
         "description": "ChatGPT: platform.openai.com, Claude: platform.claude.com, Gemini: aistudio.google.com 에서 만든 키"},
        {"key": "LLM_MODEL", "label": "AI 모델 이름", "type": "text", "default": "",
         "description": "LiteLLM: 등록한 model_name / ChatGPT: 예 gpt-5-mini / Claude: 비우면 claude-opus-5-5 "
                        "(예 claude-sonnet-5-5, claude-haiku-5-5) / Gemini: 예 gemini-2.5-flash"},
        {"key": "BOT_MCP", "label": "도우미 서재 조회 (BookOasis MCP)", "type": "select", "default": "all",
         "options": [{"value": "all", "label": "모든 MCP 도구 (서재 조회는 누구나, 관리 도구는 관리자가 부를 때만)"},
                     {"value": "books", "label": "서재 조회 도구만 (책 찾기·무작위 추천·통계)"},
                     {"value": "off", "label": "쓰지 않음"}],
         "description": "도우미가 BookOasis 내장 MCP 서버의 도구로 이 서버 서재 전체를 조회합니다 (코어 tools/mcp_server.py, mcp 패키지 필요). "
                        "관리 도구(진단·로그·SQL 조회·API 조회·쓰기)는 관리자가 불렀을 때만, 성인 서재는 관리자만. "
                        "쓰기 도구는 코어 설정 'MCP 쓰기 도구 허용'도 켜야 동작합니다. 답은 방 사람 모두가 봅니다."},
        {"key": "BOT_NAME", "label": "도우미 이름", "type": "text", "default": "독서도우미"},
        {"key": "BOT_PROMPT", "label": "도우미 성격·지시 (비우면 기본 독서도우미)", "type": "text", "default": ""},
        {"key": "PRESENCE", "label": "지금 접속 중 알리기", "type": "checkbox", "default": True,
         "description": "이 서버 접속 인원·대화명을 다른 서버에 알리고 다른 서버 인원도 봅니다 (바뀔 때만, 2분에 한 번까지)."},
        {"key": "LINK_PREVIEW", "label": "링크 미리 보기", "type": "checkbox", "default": True,
         "description": "글 속 주소의 제목·설명을 이 서버가 읽어 와 보여 줍니다 (공개 인터넷 주소만, 그림 제외)."},
        {"key": "FLOAT", "label": "떠 있는 📚 독서도우미·채팅 창", "type": "checkbox", "default": True,
         "description": "오른쪽 아래 📚 단추로 어느 메뉴에서든 🏠 방(독서도우미)·전체 방에서 바로 대화합니다. 채팅 탭을 볼 때는 숨습니다."},
        {"key": "LIVE2D", "label": "📚 도우미 캐릭터 (Live2D)", "type": "select", "default": "hiyori",
         "options": [{"value": m, "label": n} for m, n in live2d_models()] + [{"value": "off", "label": "끄기 (📚 단추만)"}],
         "description": "떠 있는 창의 📚 단추 대신 움직이는 캐릭터를 띄웁니다. 히요리 말고는 아래 '캐릭터 받기'에서 받아야 나옵니다 (받기 전에는 히요리). "
                        "아카리 말고는 Live2D Inc. 샘플 (Live2D 무상 제공 머티리얼 사용 허락 계약 · 샘플 데이터 이용 약관) - 플러그인 live2d/README.md"},
        {"key": "WRITE_ROLE", "label": "글 쓰기", "type": "select", "default": "all",
         "options": [{"value": "all", "label": "로그인한 모두"}, {"value": "admin", "label": "관리자만 (나머지는 읽기만)"}]},
        {"key": "USER_PER_MIN", "label": "사람마다 1분에 쓸 수 있는 글 수", "type": "text", "default": "6"},
        {"key": "MAX_LEN", "label": "글 한 개 최대 글자 수 (10~1000)", "type": "text", "default": "300"},
        {"key": "BANNED_WORDS", "label": "금칙어 (쉼표로 구분)", "type": "text", "default": ""},
        {"key": "POLL_SEC", "label": "새 글 확인 간격 (초, 2~60)", "type": "text", "default": "4",
         "description": "보는 사람이 있을 때만 이 서버가 릴레이에 묻습니다 (보는 사람 수와 상관없이 한 번)."},
        {"key": "RELAY_URL", "label": "릴레이 주소", "type": "text", "default": "https://bo-plugin-relay.fly.dev"},
        {"key": "RELAY_PLUGIN_ID", "label": "릴레이에 등록된 채팅 plugin_id", "type": "text", "default": "ym_bo_chat",
         "description": "릴레이에 필드 room, nick, text, server (모두 TEXT)로 등록·승인된 plugin_id. 함께 채팅할 서버끼리 같아야 합니다."},
        {"key": "RELAY_USER_ID", "label": "이 서버의 릴레이 사용자 ID (비우면 자동)", "type": "text", "default": "",
         "description": "비워 두면 처음 쓸 때 만들어 데이터 폴더에 저장합니다."},
        {"key": "RELAY_SECRET_TOKEN", "label": "이 서버의 릴레이 비밀 토큰 (비우면 자동)", "type": "password", "default": ""},
    ]
    category_tab = {"title": "채팅", "icon": "fa-solid fa-comments", "order": 70, "sessions": "all"}
    # 홈 위젯: 지금 접속 중 + 채팅에서 나눈 책 (표지). 왼쪽 메뉴 '채팅' 새 글 배지 감시와 떠 있는 📚 창도 켠다
    home_widget = {"title": "BO 채팅", "subtitle": "지금 접속 중 · 채팅에서 나눈 책", "icon": "fa-solid fa-comments",
                   "order": 96, "limit": 1, "sessions": "all", "layout": "grid", "size": 2}

    def get_dashboard_data(self, db_type, limit=10):
        return {"success": True, "items": [{"widget_type": "ym_bo_chat"}]}

    def search(self, db_type, query):
        return []

    def apply(self, db_type, book_id, item_data):
        return False

    def _cfg(self):
        return bochat.Settings(self.get_plugin_config("general", default={}) or {})

    def hub(self):
        global HUB
        if HUB is None:
            HUB = bochat.Hub(self._cfg)
        else:
            HUB.get_cfg = self._cfg
        return HUB

    def run_context_menu_action(self, db_type, action_id, context):
        ctx = context if isinstance(context, dict) else {}
        user = str(session.get("username") or "")
        admin = session.get("role") == "admin"
        if not user:
            return {"success": False, "error": "로그인이 필요합니다."}
        mark_online(user)
        try:   # 서버 이름(설정이 비었을 때) = 사람들이 접속한 주소
            bochat.remember_host(request.headers.get("X-Forwarded-Host") or request.host)
        except Exception:  # noqa: BLE001 - 요청 밖이거나 주소를 몰라도 채팅은 된다
            pass
        try:
            # 코어는 success가 아니면 400으로 돌려주므로, 안쪽 결과는 r에 싸서 언제나 success로 보낸다
            return {"success": True, "r": self._handle(action_id, ctx, user, admin)}
        except bochat.RelayError as e:
            return {"success": True, "r": {"ok": False, "error": str(e)}}

    def _gw(self):
        return self.get_db_gateway("general")

    @staticmethod
    def _who():
        return session.get("user_id"), session.get("role")

    def _book_card(self, book_id):
        """내 서재 책 → 카드 (내가 볼 수 있는 책만)"""
        try:
            b = bookcard.get(self._gw(), int(book_id), *self._who())
        except (TypeError, ValueError):
            b = None
        if not b:
            raise bochat.RelayError("그 책을 찾지 못했습니다.")
        return bookcard.card_from(b)

    def _save_profile(self, hub, user, ctx):
        old = bochat.get_nick(user)
        nick = bochat.set_nick(user, ctx.get("nick")) if ctx.get("nick") is not None or not old else old
        p = bochat.set_profile(user, bio=ctx.get("bio"), avatar=ctx.get("avatar"), banner=ctx.get("banner"))
        warn = ""
        if self._cfg().enabled:
            try:   # 다른 서버도 보게 릴레이에 올린다 (실패해도 이 서버에는 저장됨)
                hub.publish_profile(user, old_nick=old)
            except bochat.RelayError as e:
                warn = "이 서버에는 저장했지만 다른 서버에 알리지 못했습니다: %s" % e
        return {"ok": True, "nick": nick, "bio": p.get("bio", ""), "avatar": p.get("avatar", ""),
                "banner": p.get("banner", ""), "warning": warn}

    def _unread(self, hub, cfg, user, ctx):
        if not cfg.enabled:
            return {"ok": True, "enabled": False, "latest": 0, "count": 0, "rooms": {}, "preview": [], "me": user, "float": False}
        seen = ctx.get("seen") if isinstance(ctx.get("seen"), dict) else {}   # {방: 읽은 마지막 번호}
        count, rooms, latest, preview, mention = 0, {}, {}, [], []
        nick = bochat.get_nick(user)
        for room in _room_ids(cfg):
            msgs = hub.list(room, 0, user=user)["messages"]
            top = max([0] + [m["id"] for m in msgs])
            latest[room] = top
            try:
                base = int(seen[room]) if room in seen else top   # 처음 보는 방은 지금까지를 읽은 것으로
            except (TypeError, ValueError):
                base = top
            n = sum(1 for m in msgs if not m.get("own") and m["id"] > base)
            mention += [m for m in msgs if not m.get("own") and m["id"] > base and _mentions(m, nick)]
            rooms[room] = n
            count += n
            preview += [dict(m, _k=(m.get("at") or "", m["id"])) for m in msgs[-3:]]
        preview = sorted(preview, key=lambda m: m["_k"])[-3:]
        mention = sorted(mention, key=lambda m: (m.get("at") or "", m["id"]))[-3:]
        return {"ok": True, "enabled": True, "latest": latest, "count": count, "rooms": rooms, "me": user,
                "preview": [{"id": m["id"], "nick": m["nick"], "server": m["server"], "text": (("📚 " + m["book"]["t"] + (" " + m["text"] if m["text"] else "")) if m.get("book") else ("📷 " + (m["text"] or "사진")) if m.get("img") else m["text"])[:80], "room": m["room"],
                            "room_title": _room_title(cfg, m["room"]), "bot": bool(m.get("bot")), "own": bool(m.get("own")),
                            "mention": _mentions(m, nick)} for m in preview + [x for x in mention if x not in preview]],
                "nick": nick, "float": cfg.on("FLOAT")}

    def _characters(self, cfg, user):
        """캐릭터 고르기 목록: 기본값(관리자) + 모델들 + 끄기, 지금 고른 것"""
        names = dict(live2d_models(ready=True))
        default = live2d_choice(cfg, "")   # 받지 않은 모델이면 실제로 보이는 히요리
        return {"mine": live2d_pref(user), "default": default, "default_name": names.get(default, "끄기"),
                "list": [{"id": m, "name": n} for m, n in live2d_models(ready=True)],
                "has_image": bool(char_image_path(user)), "image": live2d_choice(cfg, user) == IMG}

    def _home(self, hub, cfg, user):
        """홈 위젯: 지금 접속 중 (모든 서버) + 최근 채팅에서 나눈 책 6권 (같은 책은 한 번, 내 서재에 있으면 표시)"""
        if not cfg.enabled:
            return {"ok": True, "enabled": False}
        books, have = [], set()
        for room in _room_ids(cfg):
            for m in hub.list(room, 0, user=user)["messages"]:
                if m.get("book"):
                    books.append(dict(m, _k=(m.get("at") or "", m["id"])))
        books.sort(key=lambda m: m["_k"], reverse=True)
        out = []
        gw, who = self._gw(), self._who()
        for m in books:
            b = m["book"]
            k = b.get("i") or (b.get("t", "") + "|" + b.get("a", ""))
            if k in have:
                continue
            have.add(k)
            try:
                mine = bookcard.find(gw, b, *who)
            except Exception:   # 서재를 못 읽어도 위젯은 보인다
                mine = None
            out.append({"book": b, "aladin": bookcard.aladin(b), "have": mine, "nick": m["nick"], "server": m["server"],
                        "bot": bool(m.get("bot")), "room": m["room"], "room_title": _room_title(cfg, m["room"]), "at": m.get("at") or ""})
            if len(out) >= 6:
                break
        online = hub.online_view(cfg) if cfg.on("PRESENCE") else hub.online_view(cfg, local=True)
        return {"ok": True, "enabled": True, "online": online, "books": out, "float": cfg.on("FLOAT"),
                "bot": localroom.bot_name(cfg), "bot_ready": cfg.local_on and localroom.bot_ready(cfg)}

    def _handle(self, action_id, ctx, user, admin):
        cfg = self._cfg()
        hub = self.hub()
        if action_id == "state":
            return {"ok": True, "enabled": cfg.enabled, "rooms": [{"id": r, "title": _room_title(cfg, r), "local": r == bochat.LOCAL} for r in _room_ids(cfg)],
                    "emojis": list(bochat.EMOJIS), "link_preview": cfg.on("LINK_PREVIEW"), "presence": cfg.on("PRESENCE"),
                    "bot": localroom.bot_name(cfg), "bot_ready": cfg.local_on and localroom.bot_ready(cfg), "admin": admin, "me": user,
                    "nick": bochat.get_nick(user), "avatar": bochat.get_profile(user).get("avatar", ""), "server": bochat.server_name(cfg), "can_write": cfg.enabled and (cfg.text("WRITE_ROLE") != "admin" or admin),
                    "max_len": cfg.num("MAX_LEN", 10, 1000), "poll": max(2, cfg.num("POLL_SEC", 2, 60) - 1), "version": _version()}
        if action_id == "watch_js":   # 새 글 배지 감시 (홈 위젯·채팅 탭이 한 번 켠다)
            with open(os.path.join(bochat.PLUGIN_DIR, "watch.js"), encoding="utf-8") as f:
                return {"ok": True, "js": f.read()}
        if action_id == "float_js":   # 떠 있는 📚 창 (watch.js가 한 번 불러 실행)
            out = {"ok": True}
            for k, name in (("js", "float.js"), ("html", "float.html"), ("css", "float.css")):
                with open(os.path.join(bochat.PLUGIN_DIR, name), encoding="utf-8") as f:
                    out[k] = f.read()
            try:
                out["live2d"] = live2d_info(cfg, user)
            except Exception as e:   # 캐릭터를 못 읽어도 창은 뜬다 (📚 단추)
                log.warning("[ym_bo_chat] Live2D 정보를 읽지 못함: %s", e)
                out["live2d"] = None
            out["float"] = cfg.on("FLOAT")
            out["characters"] = self._characters(cfg, user)
            return out
        if action_id == "characters":   # 캐릭터 고르기 목록
            return {"ok": True, "characters": self._characters(cfg, user)}
        if action_id == "live2d_set":   # 내 캐릭터 고르기 ('' = 기본값, 'off' = 📚 단추만)
            if not user:
                return {"ok": False, "error": "로그인해야 고를 수 있습니다."}
            try:
                set_live2d_pref(user, ctx.get("model"))
            except ValueError as e:
                return {"ok": False, "error": str(e)}
            return {"ok": True, "live2d": live2d_info(cfg, user), "characters": self._characters(cfg, user)}
        if action_id in ("char_image_put", "char_image_del"):   # 내 그림 캐릭터 올리기·지우기
            if not user:
                return {"ok": False, "error": "로그인해야 그림을 올릴 수 있습니다."}
            try:
                if action_id == "char_image_put":
                    set_char_image(user, ctx.get("b64"))
                else:
                    del_char_image(user)
            except (ValueError, OSError) as e:
                return {"ok": False, "error": str(e)}
            return {"ok": True, "live2d": live2d_info(cfg, user), "characters": self._characters(cfg, user)}
        if action_id == "char_image":   # 내 그림 (그림 캐릭터일 때 창이 받아 띄움)
            img = char_image(user)
            return {"ok": bool(img), **(img or {"error": "그림이 없습니다."})}
        if action_id in ("live2d_catalog", "live2d_get", "live2d_del"):   # 환경설정 '캐릭터 받기' (관리자)
            if not admin:
                return {"ok": False, "error": "관리자만 캐릭터를 받을 수 있습니다."}
            try:
                if action_id == "live2d_get":
                    live2d_get(ctx.get("models"))
                elif action_id == "live2d_del":
                    live2d_del(ctx.get("model"))
            except (ValueError, OSError) as e:
                return {"ok": False, "error": str(e)}
            return {"ok": True, "models": live2d_catalog()}
        if action_id == "live2d_lib":   # 그리는 라이브러리 (Cubism Core·pixi.js·pixi-live2d-display)
            return live2d_lib(ctx.get("name"))
        if action_id == "live2d_file":   # 📚 도우미 캐릭터 파일 (model.json에 적힌 것만)
            return live2d_file(ctx.get("model"), ctx.get("path"))
        if action_id == "home":   # 홈 위젯: 지금 접속 중 + 채팅에서 나눈 책
            return self._home(hub, cfg, user)
        if action_id == "unread":   # 방마다 새 글 수 (seen 뒤로, 내가 쓴 것 빼고) + 미리 보기
            return self._unread(hub, cfg, user, ctx)
        if action_id in ("nick", "profile_save"):   # 내 대화명·프로필 저장 (그림은 화면이 줄여서 data: 주소로)
            return self._save_profile(hub, user, ctx)
        if action_id == "me":   # 내 프로필 (고치기 화면)
            p = bochat.get_profile(user)
            return {"ok": True, "nick": bochat.get_nick(user), "avatar": bochat.get_profile(user).get("avatar", ""), "server": bochat.server_name(cfg), "bio": p.get("bio", ""),
                    "avatar": p.get("avatar", ""), "banner": p.get("banner", ""), "bio_max": bochat.BIO_MAX}
        if not cfg.enabled:
            return {"ok": False, "error": "관리자가 채팅을 꺼 두었습니다."}
        if action_id == "list":
            out = hub.list(str(ctx.get("room") or ""), ctx.get("after") or 0, user=user, present=True)
            out["ok"] = True
            return out
        if action_id == "profiles":   # 글쓴이들의 작은 프로필 (사진·소개), 한 번에 6명까지
            out = {}
            for who in (ctx.get("who") or [])[:6]:
                if isinstance(who, (list, tuple)) and len(who) == 2:
                    out["%s@%s" % (who[0], who[1])] = hub.profile(who[0], who[1])
            return {"ok": True, "profiles": out}
        if action_id == "profile":   # 프로필 카드 (배경 그림 포함)
            return {"ok": True, "profile": hub.profile(ctx.get("nick"), ctx.get("server"), full=True)}
        if action_id == "image":   # 채팅 그림 (열쇠로)
            return {"ok": True, "image": hub.image(ctx.get("key")) or ""}
        if action_id == "send":
            msg = hub.send(str(ctx.get("room") or ""), ctx.get("text"), user, admin, image=ctx.get("image"), reply=ctx.get("reply") or 0,
                           book=self._book_card(ctx.get("book_id")) if ctx.get("book_id") else None, cover=ctx.get("cover"))
            return {"ok": True, "message": msg}
        if action_id == "book_search":   # 내 서재에서 책 찾기 (카드로 올릴 책)
            return {"ok": True, "books": bookcard.search(self._gw(), ctx.get("q"), *self._who())}
        if action_id == "book_find":   # 받은 카드의 책이 내 서재에 있나 (한 번에 10개까지)
            cards = ctx.get("cards") if isinstance(ctx.get("cards"), list) else []
            gw, who = self._gw(), self._who()
            return {"ok": True, "found": [bookcard.find(gw, c, *who) for c in cards[:10]]}
        if action_id == "older":   # 이전 글 보기
            return dict(hub.older(str(ctx.get("room") or ""), ctx.get("before") or 0, user), ok=True)
        if action_id == "react":   # 공감 (이 글에 내가 고른 것 전부)
            em = ctx.get("emojis") if isinstance(ctx.get("emojis"), list) else []
            return {"ok": True, "id": int(ctx.get("id") or 0),
                    "react": hub.react(str(ctx.get("room") or ""), ctx.get("id") or 0, em, user)}
        if action_id == "preview":   # 링크 미리 보기
            if not cfg.on("LINK_PREVIEW"):
                return {"ok": True, "preview": None}
            return {"ok": True, "preview": linkprev.preview(ctx.get("url"))}
        if action_id == "delete":   # 글 지우기 (내 글 / 관리자는 이 서버 사람 글) - 릴레이에서 지워 모든 서버에서 사라짐
            room = hub.delete_message(ctx.get("id") or 0, user, admin, room=str(ctx.get("room") or ""))
            return {"ok": True, "id": int(ctx.get("id") or 0), "room": room}
        if not admin:
            return {"ok": False, "error": "관리자만 할 수 있습니다."}
        if action_id == "clear":   # 방청소 (관리자)
            out = hub.clear_room(str(ctx.get("room") or ""), bool(ctx.get("delete_own")))
            return dict(out, ok=True)
        if action_id == "status":   # 관리자: 릴레이 연결 확인
            m = bochat.moderation()
            return dict(hub.status(), ok=True, version=_version(), blocked=sorted(m["blocked"]), hidden=len(m["hidden"]))
        if action_id in ("hide", "unhide"):
            m = bochat.moderate("hidden", int(ctx.get("id") or 0), action_id == "hide")
            return {"ok": True, "hidden": sorted(m["hidden"])}
        if action_id in ("block", "unblock"):
            src = str(ctx.get("src") or "").strip()
            if not src:
                return {"ok": False, "error": "차단할 서버를 고르세요."}
            if action_id == "block" and src == bochat.identity(cfg)[0]:
                return {"ok": False, "error": "이 서버 자신은 차단할 수 없습니다."}
            m = bochat.moderate("blocked", src, action_id == "block")
            return {"ok": True, "blocked": sorted(m["blocked"])}
        return {"ok": False, "error": "알 수 없는 동작입니다: %s" % action_id}
