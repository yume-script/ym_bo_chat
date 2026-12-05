# -*- coding: utf-8 -*-
"""환경설정 > 플러그인 화면 (settings.html) 을 config_schema 에서 만든다.

BookOasis 는 플러그인 폴더에 settings.html 이 있으면 config_schema 대신 그 HTML 을 폼 안에 넣고,
저장할 때 폼 안의 input·select 를 name 그대로 모은다. 그래서 여기서는 같은 name 의 칸을
묶음별 표로 그리기만 한다. 칸 목록·기본값은 config_schema 하나만 고치면 되고,
tests/test_chat.py 가 settings.html 이 이 함수의 결과와 같은지 확인한다
(고친 뒤: WRITE_SETTINGS=1 python -m pytest tests -k settings_html).
"""
import html

GROUPS = [
    ("기본", "💬", "채팅을 켜고, 다른 서버에 보일 이름과 함께 쓸 방을 정합니다.",
     ["CHAT_ENABLED", "SERVER_NAME", "ROOMS"]),
    ("개인서버 방", "🏠", "이 서버로 들어온 사람끼리만 쓰는 방입니다.",
     ["LOCAL_ROOM", "LOCAL_ROOM_NAME"]),
    ("독서도우미 AI", "🤖", "개인서버 방에서 '@독서도우미'로 부르는 AI 입니다.",
     ["BOT_ENABLED", "LLM_PROVIDER", "LLM_BASE_URL", "LLM_API_KEY", "LLM_MODEL", "BOT_NAME", "BOT_PROMPT"]),
    ("화면", "📚", "접속 중 알림, 링크 미리 보기, 떠 있는 창과 캐릭터.",
     ["PRESENCE", "LINK_PREVIEW", "FLOAT", "LIVE2D"]),
    ("글쓰기 제한", "✍️", "누가, 얼마나, 어떤 글을 쓸 수 있는지.",
     ["WRITE_ROLE", "USER_PER_MIN", "MAX_LEN", "BANNED_WORDS"]),
    ("릴레이 연결", "🔗", "다른 서버와 글을 주고받는 릴레이 설정. 보통은 그대로 둡니다.",
     ["POLL_SEC", "RELAY_URL", "RELAY_PLUGIN_ID", "RELAY_USER_ID", "RELAY_SECRET_TOKEN"]),
]


def _e(s):
    return html.escape(str(s if s is not None else ""), quote=True)


def _input(f):
    key, typ, default = f["key"], (f.get("type") or "text").lower(), f.get("default")
    if typ == "checkbox":
        return ('<label class="ybs-check"><input type="checkbox" name="%s"%s> <span>사용</span></label>'
                % (_e(key), " checked" if default is True else ""))
    if typ == "select":
        opts = []
        for o in f.get("options") or []:
            v, t = (o.get("value"), o.get("label") or o.get("value")) if isinstance(o, dict) else (o, o)
            opts.append('<option value="%s"%s>%s</option>' % (_e(v), " selected" if str(v) == str(default) else "", _e(t)))
        return '<select name="%s">%s</select>' % (_e(key), "".join(opts))
    t = typ if typ in ("password", "number") else "text"
    extra = ' autocomplete="new-password"' if t == "password" else ""
    return '<input type="%s" name="%s" value="%s"%s>' % (t, _e(key), _e(default), extra)


def render(schema):
    by = {f["key"]: f for f in schema}
    used = set()
    out = ['<div class="ybs">']
    groups = list(GROUPS)
    rest = [f["key"] for f in schema if not any(f["key"] in g[3] for g in GROUPS)]
    if rest:
        groups.append(("기타", "⚙️", "", rest))
    for title, icon, note, keys in groups:
        rows = []
        for k in keys:
            f = by.get(k)
            if not f or k in used:
                continue
            used.add(k)
            desc = f.get("description")
            rows.append('<tr data-key="%s"><th scope="row">%s</th><td>%s%s</td></tr>' % (
                _e(k), _e(f.get("label") or k), _input(f),
                '<p class="ybs-desc">%s</p>' % _e(desc) if desc else ""))
        if not rows:
            continue
        out.append('<section class="ybs-group">')
        out.append('<h5 class="ybs-title"><span>%s</span> %s%s</h5>' % (
            icon, _e(title), ' <small>%s</small>' % _e(note) if note else ""))
        out.append('<table class="ybs-table"><tbody>')
        out.extend(rows)
        out.append('</tbody></table></section>')
    out.append('</div>')
    return "\n".join(out) + "\n"
