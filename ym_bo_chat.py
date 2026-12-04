# -*- coding: utf-8 -*-
"""BO 채팅 (ym_bo_chat) - BO.RELAY(plugin_data_relay)를 통해 여러 BookOasis 서버 사람들이 함께 쓰는 채팅방

- 화면: category_tab '채팅'. script.js가 몇 초마다 RPC 'list'로 새 글을 받고, 'send'로 글을 쓴다.
- 릴레이: 이 서버가 릴레이 사용자 하나로 쓰고 읽는다 (화면은 릴레이 토큰을 모른다). 자세한 것은 bochat.py.
- 글쓴이 이름 = BookOasis 로그인 이름. 관리자는 이 서버 화면에서 글 숨기기·서버 차단.
- 데이터(릴레이 사용자·숨김/차단 목록): <BookOasis>/plugins/data/ym_bo_chat/
"""
import json
import logging
import os

from flask import request, session

from plugins.metadata.base import BaseMetadataProvider

from . import bochat

log = logging.getLogger(__name__)
HUB = None


def _version():
    try:
        with open(os.path.join(bochat.PLUGIN_DIR, "VERSION"), encoding="utf-8") as f:
            return json.loads("{" + f.read().strip().strip("{}") + "}").get("plugin version", "")
    except (OSError, ValueError):
        return ""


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
        try:   # 서버 이름(설정이 비었을 때) = 사람들이 접속한 주소
            bochat.remember_host(request.headers.get("X-Forwarded-Host") or request.host)
        except Exception:  # noqa: BLE001 - 요청 밖이거나 주소를 몰라도 채팅은 된다
            pass
        try:
            # 코어는 success가 아니면 400으로 돌려주므로, 안쪽 결과는 r에 싸서 언제나 success로 보낸다
            return {"success": True, "r": self._handle(action_id, ctx, user, admin)}
        except bochat.RelayError as e:
            return {"success": True, "r": {"ok": False, "error": str(e)}}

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

    def _handle(self, action_id, ctx, user, admin):
        cfg = self._cfg()
        hub = self.hub()
        if action_id == "state":
            return {"ok": True, "enabled": cfg.enabled, "rooms": cfg.rooms, "admin": admin, "me": user,
                    "nick": bochat.get_nick(user), "avatar": bochat.get_profile(user).get("avatar", ""), "server": bochat.server_name(cfg), "can_write": cfg.enabled and (cfg.text("WRITE_ROLE") != "admin" or admin),
                    "max_len": cfg.num("MAX_LEN", 10, 1000), "poll": max(2, cfg.num("POLL_SEC", 2, 60) - 1), "version": _version()}
        if action_id in ("nick", "profile_save"):   # 내 대화명·프로필 저장 (그림은 화면이 줄여서 data: 주소로)
            return self._save_profile(hub, user, ctx)
        if action_id == "me":   # 내 프로필 (고치기 화면)
            p = bochat.get_profile(user)
            return {"ok": True, "nick": bochat.get_nick(user), "avatar": bochat.get_profile(user).get("avatar", ""), "server": bochat.server_name(cfg), "bio": p.get("bio", ""),
                    "avatar": p.get("avatar", ""), "banner": p.get("banner", ""), "bio_max": bochat.BIO_MAX}
        if not cfg.enabled:
            return {"ok": False, "error": "관리자가 채팅을 꺼 두었습니다."}
        if action_id == "list":
            out = hub.list(str(ctx.get("room") or ""), ctx.get("after") or 0)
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
        if action_id == "send":
            msg = hub.send(str(ctx.get("room") or ""), ctx.get("text"), user, admin)
            return {"ok": True, "message": msg}
        if not admin:
            return {"ok": False, "error": "관리자만 할 수 있습니다."}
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
