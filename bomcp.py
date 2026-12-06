# -*- coding: utf-8 -*-
"""독서도우미 ↔ BookOasis MCP: 코어의 MCP 서버(tools/mcp_server.py)에 있는 도구를 AI 에게 그대로 준다.

- 코어 MCP 서버는 원래 Claude Code 같은 바깥 도구가 stdio 로 붙는 별도 프로세스다. 여기서는 프로세스를
  띄우지 않고(플러그인은 subprocess 금지) 같은 파일을 이 웹 프로세스에서 불러와, 그 MCPServer 에 등록된
  도구 목록(list_tools)과 실행(call_tool)을 그대로 쓴다. 코어가 도구를 늘리면 도우미도 함께 쓴다.
- 코어 MCP 와 같은 서비스 코드를 같은 DB 로 부르므로 범위는 이 서버 서재 전체다.
- 누가 부르느냐에 따라 (BOT_MCP 설정):
  - "all"(기본): 서재 조회 도구(PUBLIC)는 누구나, 그 밖의 도구(진단·로그·SQL·API·쓰기 등)는 관리자가 부를 때만
  - "books": 서재 조회 도구만 (관리자도)
  - "off": 쓰지 않음
  - 관리자가 아니면 성인 서재(db_type=adult)는 조회하지 않는다
  - 쓰기 도구는 코어 설정 "MCP 쓰기 도구 허용"이 켜져 있어야 동작한다 (코어가 막는다)
- 코어 MCP 서버의 _quiet(print 를 stderr 로 돌림)는 stdio 프로토콜용이라, 여러 스레드가 도는 웹 프로세스에서는
  sys.stdout 을 잠깐씩 바꾸지 않도록 그냥 부르는 것으로 바꿔 둔다.
"""
import asyncio
import importlib.util
import json
import logging
import os
import threading

log = logging.getLogger("ym_bo_chat")

PUBLIC = ("search_books", "get_random_book", "get_library_stats")   # 누구나 (서재 책 찾기·추천·통계)
MODES = ("all", "books", "off")
RESULT_MAX = 12000       # AI 에게 돌려주는 도구 결과 글자 수
DESC_MAX = 1000

_LOCK = threading.Lock()
_STATE = {"mod": None, "error": "", "path": ""}


def core_dir(plugin_dir):
    """<BookOasis>/plugins/metadata/ym_bo_chat → <BookOasis>"""
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(plugin_dir))))


def server_path(plugin_dir):
    return os.environ.get("YM_BO_CHAT_MCP_SERVER") or os.path.join(core_dir(plugin_dir), "tools", "mcp_server.py")


def _passthrough(fn, *args, **kwargs):
    return fn(*args, **kwargs)


def load(plugin_dir):
    """코어 MCP 서버 모듈 (한 번만 불러 둔다). 못 부르면 None (error()에 까닭)"""
    path = server_path(plugin_dir)
    with _LOCK:
        if _STATE["mod"] is not None and _STATE["path"] == path:
            return _STATE["mod"]
        _STATE.update(mod=None, error="", path=path)
        if not os.path.isfile(path):
            _STATE["error"] = "코어에 MCP 서버(tools/mcp_server.py)가 없습니다 (BookOasis 버전 확인)"
            return None
        try:
            spec = importlib.util.spec_from_file_location("ym_bo_chat_core_mcp", path)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            if not hasattr(mod, "mcp"):
                raise RuntimeError("MCP 서버 객체(mcp)가 없습니다")
            mod._quiet = _passthrough
        except Exception as e:  # noqa: BLE001 - mcp 패키지가 없거나 코어가 달라도 도우미는 도구 없이 답한다
            _STATE["error"] = "코어 MCP 를 불러오지 못했습니다: %s" % str(e)[:200]
            log.warning("[ym_bo_chat] %s", _STATE["error"])
            return None
        _STATE["mod"] = mod
        return mod


def error():
    return _STATE["error"]


def mode(cfg):
    m = str(cfg.get("BOT_MCP") or "all").strip().lower()
    return m if m in MODES else "all"


def allowed(name, admin, how):
    if how == "off":
        return False
    if name in PUBLIC:
        return True
    return how == "all" and bool(admin)


def _run(coro):
    return asyncio.run(coro)   # 도우미 스레드에서만 부른다 (돌고 있는 이벤트 루프 없음)


def _schema(t):
    s = getattr(t, "input_schema", None) or getattr(t, "inputSchema", None) or {"type": "object", "properties": {}}
    return json.loads(json.dumps(s))


def tools(plugin_dir, admin, how):
    """AI 에게 줄 도구 [{name, description, schema}] (이 사람이 쓸 수 있는 것만)"""
    if how == "off":
        return []
    mod = load(plugin_dir)
    if not mod:
        return []
    try:
        listed = _run(mod.mcp.list_tools())
    except Exception as e:  # noqa: BLE001
        log.warning("[ym_bo_chat] MCP 도구 목록을 읽지 못함: %s", e)
        return []
    out = []
    for t in listed:
        if allowed(t.name, admin, how):
            out.append({"name": t.name, "description": str(t.description or "")[:DESC_MAX], "schema": _schema(t)})
    return out


def call(plugin_dir, name, args, admin, how):
    """도구 하나 실행 → AI 에게 돌려줄 글 (실패도 글로 돌려줘 AI 가 사람에게 설명하게)"""
    name = str(name or "")
    if not allowed(name, admin, how):
        return "오류: '%s' 도구는 관리자만 쓸 수 있거나 꺼져 있습니다." % name
    if not isinstance(args, dict):
        return "오류: 도구 인자를 읽지 못했습니다."
    if not admin and str(args.get("db_type") or "").lower() == "adult":
        return "오류: 성인 서재는 관리자가 부를 때만 조회합니다."
    mod = load(plugin_dir)
    if not mod:
        return "오류: " + (error() or "MCP 를 쓸 수 없습니다.")
    try:
        r = _run(mod.mcp.call_tool(name, args))
    except Exception as e:  # noqa: BLE001 - 인자 검증 실패·서비스 오류도 AI 에게 알린다
        return "오류: %s" % str(e)[:500]
    parts = []
    for c in getattr(r, "content", None) or []:
        text = getattr(c, "text", None)
        if text:
            parts.append(text)
    if not parts and getattr(r, "structured_content", None) is not None:
        parts.append(json.dumps(r.structured_content, ensure_ascii=False, default=str))
    text = "\n".join(parts) or "(결과 없음)"
    if getattr(r, "is_error", False):
        text = "오류: " + text
    if len(text) > RESULT_MAX:
        text = text[:RESULT_MAX] + "\n…(결과가 길어 %d자에서 잘랐습니다. 범위를 좁혀 다시 조회하세요)" % RESULT_MAX
    log.info("[ym_bo_chat] 독서도우미 MCP 도구: %s %s", name, json.dumps(args, ensure_ascii=False)[:200])
    return text
