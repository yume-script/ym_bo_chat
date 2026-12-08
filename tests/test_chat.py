# -*- coding: utf-8 -*-
import ast
import json
import base64
import os
import re
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fakecore  # noqa: E402

ROOT = fakecore.ROOT


@pytest.fixture()
def relay():
    r = fakecore.FakeRelay()
    yield r
    r.stop()


def make(relay, **cfg):
    p, mod = fakecore.setup(relay.url, **cfg)
    return p, mod


def test_send_and_list_roundtrip(relay):
    p, mod = make(relay, ROOMS="전체, 만화")
    st = fakecore.act(p, "state")
    assert st["ok"] and [r["id"] for r in st["rooms"]] == ["전체", "만화", "@local"]
    assert st["rooms"][2] == {"id": "@local", "title": "🏠 테스트서버", "local": True} and not st["bot_ready"]
    assert st["ok"] and st["admin"] and st["can_write"]
    first = fakecore.act(p, "list", {"room": "전체"})
    assert first["ok"] and first["messages"] == [] and first["error"] == ""
    sent = fakecore.act(p, "send", {"room": "전체", "text": "  안녕하세요\x00 "})
    assert sent["ok"] and sent["message"]["text"] == "안녕하세요" and sent["message"]["mine"]
    assert sent["message"]["nick"] == "관리자" and sent["message"]["server"] == "테스트서버"
    # 다른 서버가 쓴 글
    relay.users["other"] = "tok"
    relay.add("other", {"room": "전체", "nick": "철수", "text": "반가워요", "server": "남의서버"})
    relay.add("other", {"room": "만화", "nick": "철수", "text": "다른 방", "server": "남의서버"})
    mod.ym_bo_chat.HUB.fetch("전체")   # 백그라운드 스레드가 할 일
    got = fakecore.act(p, "list", {"room": "전체", "after": sent["message"]["id"]})
    assert [m["text"] for m in got["messages"]] == ["반가워요"] and not got["messages"][0]["mine"]
    assert got["messages"][0]["src"] == "other"
    # 없는 방 → 첫 방
    assert fakecore.act(p, "list", {"room": "없는방"})["room"] == "전체"
    # 릴레이 사용자는 자동으로 만들어져 데이터 폴더에 남는다 (토큰은 화면에 안 나감)
    ident = json.load(open(os.path.join(os.environ["YM_BO_CHAT_DATA_DIR"], "identity.json")))
    assert ident["user_id"].startswith("bo-") and len(ident["secret_token"]) == 32
    assert ident["secret_token"] not in json.dumps(got) + json.dumps(st)
    verifies = [c for c in relay.calls if c[1].endswith("/verify")]
    assert len(verifies) == 1   # 확인은 한 번만


def test_send_checks(relay):
    p, _ = make(relay, USER_PER_MIN="2", MAX_LEN="10", BANNED_WORDS="나쁜말, spam")
    assert "적어" in fakecore.act(p, "send", {"room": "전체", "text": "   "})["error"]
    assert "10자" in fakecore.act(p, "send", {"room": "전체", "text": "x" * 11})["error"]
    assert "쓸 수 없는" in fakecore.act(p, "send", {"room": "전체", "text": "이건 SPAM"})["error"]
    assert fakecore.act(p, "send", {"room": "전체", "text": "하나"})["ok"]
    assert fakecore.act(p, "send", {"room": "전체", "text": "둘"})["ok"]
    assert "너무 빨리" in fakecore.act(p, "send", {"room": "전체", "text": "셋"})["error"]
    assert "없는 방" in fakecore.act(p, "send", {"room": "비밀방", "text": "x"})["error"]


def test_write_role_and_viewer(relay):
    p, _ = make(relay, WRITE_ROLE="admin")
    fakecore.SESSION.update(username="kim", role="user")
    st = fakecore.act(p, "state")
    assert not st["admin"] and not st["can_write"]
    assert "관리자만" in fakecore.act(p, "send", {"room": "전체", "text": "hi"})["error"]
    assert "관리자만" in fakecore.act(p, "status")["error"]
    assert "관리자만" in fakecore.act(p, "hide", {"id": 1})["error"]
    fakecore.SESSION.clear()
    res = p.run_context_menu_action("general", "state", {})
    assert not res["success"] and "로그인" in res["error"]


def test_disabled(relay):
    p, _ = make(relay, CHAT_ENABLED=False)
    st = fakecore.act(p, "state")
    assert not st["enabled"] and not st["can_write"]
    assert "꺼" in fakecore.act(p, "list", {"room": "전체"})["error"]
    assert not relay.calls


def test_relay_errors_are_friendly(relay):
    relay.status = "pending"
    p, mod = make(relay)
    r = fakecore.act(p, "list", {"room": "전체"})
    assert r["ok"] and "승인" in r["error"]
    assert "승인" in fakecore.act(p, "send", {"room": "전체", "text": "x"})["error"]
    st = fakecore.act(p, "status")
    assert st["ok"] and "승인" in st["error"] and st["user_id"].startswith("bo-")
    relay.status = "approved"
    relay.pid = "something_else"
    assert "등록되어 있지 않" in fakecore.act(p, "status")["error"]
    relay.pid = "ym_bo_chat"
    relay.daily_limit = 0
    assert "하루 쓰기 한도" in fakecore.act(p, "send", {"room": "전체", "text": "x"})["error"]
    # 꺼진 릴레이
    p2, _ = fakecore.setup("http://127.0.0.1:9")
    r2 = fakecore.act(p2, "list", {"room": "전체"})
    assert r2["ok"] and "연결하지 못했" in r2["error"]


def test_moderation(relay):
    p, mod = make(relay)
    relay.users["bad"] = "t"
    relay.add("bad", {"room": "전체", "nick": "광고", "text": "사세요", "server": "스팸서버"})
    relay.add("bad", {"room": "전체", "nick": "광고", "text": "또", "server": "스팸서버"})
    mine = fakecore.act(p, "send", {"room": "전체", "text": "내 글"})["message"]
    assert len(fakecore.act(p, "list", {"room": "전체"})["messages"]) == 3
    assert fakecore.act(p, "hide", {"id": mine["id"]})["ok"]
    assert [m["text"] for m in fakecore.act(p, "list", {"room": "전체"})["messages"]] == ["사세요", "또"]
    assert "자신" in fakecore.act(p, "block", {"src": mine["src"]})["error"]
    assert fakecore.act(p, "block", {"src": "bad"})["blocked"] == ["bad"]
    assert fakecore.act(p, "list", {"room": "전체"})["messages"] == []
    st = fakecore.act(p, "status")
    assert st["blocked"] == ["bad"] and st["hidden"] == 1 and st["error"] == ""
    fakecore.act(p, "unblock", {"src": "bad"})
    fakecore.act(p, "unhide", {"id": mine["id"]})
    assert len(fakecore.act(p, "list", {"room": "전체"})["messages"]) == 3


def test_background_poll_only_watched_rooms(relay):
    p, mod = make(relay, ROOMS="전체,만화")
    hub = p.hub()
    now = [1000.0]
    hub.clock = lambda: now[0]
    assert hub.poll_once() == 0          # 아무도 안 봄 → 릴레이에 안 묻는다
    assert not relay.calls
    hub.list("전체", background=False)    # 누가 봄 → 처음 한 번 바로 받기
    n = len(relay.calls)
    assert hub.poll_once() == 1          # 보는 방만
    got = [c[2].get("filter_value") for c in relay.calls[n:]]
    assert got.count("전체") == 1 and "만화" not in got and set(got) <= {"전체", "@react", "@presence"}   # 보는 방 + 공감·접속
    now[0] += 200                         # 아무도 안 본 지 오래 → 쉰다
    assert hub.poll_once() == 0
    relay.status = "pending"              # 실패하면 잠시 쉰다
    hub.list("만화", background=False)
    n = len(relay.calls)
    assert hub.poll_once() == 0 and len(relay.calls) == n


def test_explicit_identity(relay):
    p, _ = make(relay, RELAY_USER_ID="myserver", RELAY_SECRET_TOKEN="s3cret")
    m = fakecore.act(p, "send", {"room": "전체", "text": "x"})["message"]
    assert m["src"] == "myserver" and relay.users["myserver"] == "s3cret"
    assert not os.path.exists(os.path.join(os.environ["YM_BO_CHAT_DATA_DIR"], "identity.json"))


def test_no_forbidden_calls_and_class_name():
    for name in os.listdir(ROOT):
        if name.endswith(".py"):
            tree = ast.parse(open(os.path.join(ROOT, name), encoding="utf-8").read())
            for node in ast.walk(tree):
                if isinstance(node, (ast.Import, ast.ImportFrom)):
                    mods = [a.name for a in node.names] + [getattr(node, "module", "") or ""]
                    assert not any(m and m.split(".")[0] == "subprocess" for m in mods), name
                if isinstance(node, ast.Attribute) and node.attr in ("system", "popen"):
                    assert False, name
    src = open(os.path.join(ROOT, "ym_bo_chat.py"), encoding="utf-8").read()
    assert "class YmBoChatMetadataProvider(" in src and 'id = "ym_bo_chat"' in src
    for f in ("index.html", "style.css", "script.js", "VERSION"):
        assert os.path.exists(os.path.join(ROOT, f))


def test_failed_send_does_not_count(relay):
    relay.status = "pending"
    p, _ = make(relay, USER_PER_MIN="1")
    assert "승인" in fakecore.act(p, "send", {"room": "전체", "text": "x"})["error"]
    relay.status = "approved"
    assert fakecore.act(p, "send", {"room": "전체", "text": "x"})["ok"]


def test_nick_and_server_name(relay):
    p, mod = fakecore.setup(relay.url, nick="", SERVER_NAME="")
    st = fakecore.act(p, "state")
    assert st["nick"] == "" and st["server"] == "books.example.net"   # 접속 주소 (포트 빼고)
    assert "대화명" in fakecore.act(p, "send", {"room": "전체", "text": "x"})["error"]
    assert "2~20" in fakecore.act(p, "nick", {"nick": "a"})["error"]
    assert "@" in fakecore.act(p, "nick", {"nick": "me@evil"})["error"]
    assert fakecore.act(p, "nick", {"nick": "  유메  미루 "})["nick"] == "유메 미루"
    m = fakecore.act(p, "send", {"room": "전체", "text": "안녕"})["message"]
    assert m["nick"] == "유메 미루" and m["server"] == "books.example.net"
    # 같은 서버의 다른 사람은 같은 대화명을 못 쓴다 (대소문자 무시)
    fakecore.SESSION.update(username="kim", role="user")
    assert "이미" in fakecore.act(p, "nick", {"nick": "유메 미루"})["error"]
    assert fakecore.act(p, "nick", {"nick": "김씨"})["ok"]
    assert fakecore.act(p, "state")["nick"] == "김씨"
    # 프록시 뒤: X-Forwarded-Host가 먼저 / IP는 이름으로 안 씀 / 설정값이 있으면 그것, 옛 기본값 BookOasis는 빈 것으로
    fakecore.REQUEST.headers = {"X-Forwarded-Host": "books.zeeps.net"}
    assert fakecore.act(p, "state")["server"] == "books.zeeps.net"
    fakecore.REQUEST.headers = {"X-Forwarded-Host": "192.168.0.5:5000"}
    assert fakecore.act(p, "state")["server"] == "books.zeeps.net"
    fakecore.PLUGIN_CONFIG["ym_bo_chat"]["SERVER_NAME"] = "BookOasis"
    assert fakecore.act(p, "state")["server"] == "books.zeeps.net"
    fakecore.PLUGIN_CONFIG["ym_bo_chat"]["SERVER_NAME"] = "우리집 서재"
    assert fakecore.act(p, "state")["server"] == "우리집 서재"


AV = "data:image/jpeg;base64," + "A" * 400
BN = "data:image/png;base64," + "B" * 4000


def test_profile_publish_and_read_from_other_server(relay):
    p, mod = fakecore.setup(relay.url, nick="", SERVER_NAME="books.zeeps.net")
    r = fakecore.act(p, "profile_save", {"nick": "유메미루", "bio": "책 좋아해요", "avatar": AV, "banner": BN})
    assert r["ok"] and r["warning"] == "" and r["nick"] == "유메미루" and r["avatar"] == AV
    me = fakecore.act(p, "me")
    assert me["bio"] == "책 좋아해요" and me["banner"] == BN and me["server"] == "books.zeeps.net"
    assert fakecore.act(p, "state")["avatar"] == AV
    # 릴레이에는 room '@profile' 글 하나 (다시 저장해도 하나)
    fakecore.act(p, "profile_save", {"nick": "유메미루", "bio": "고침"})
    profs = [x for x in relay.rows if x["room"] == "@profile"]
    assert len(profs) == 1 and json.loads(profs[0]["text"])["bio"] == "고침" and json.loads(profs[0]["text"])["avatar"] == AV
    # 프로필 글은 채팅방에 안 나온다, '@'로 시작하는 방 이름은 못 만든다
    assert fakecore.act(p, "list", {"room": "전체"})["messages"] == []
    fakecore.PLUGIN_CONFIG["ym_bo_chat"]["ROOMS"] = "@profile"
    assert [r["id"] for r in fakecore.act(p, "state")["rooms"]] == ["profile", "@local"]
    fakecore.PLUGIN_CONFIG["ym_bo_chat"]["ROOMS"] = "전체"
    # 다른 서버(B)에서 본다: 작은 프로필은 배경 없이, 카드는 배경까지
    pb, modb = fakecore.setup(relay.url, nick="비서버", SERVER_NAME="b.example.org")
    small = fakecore.act(pb, "profiles", {"who": [["유메미루", "books.zeeps.net"], ["없는사람", "x.net"]]})["profiles"]
    assert small["유메미루@books.zeeps.net"]["avatar"] == AV and "banner" not in small["유메미루@books.zeeps.net"]
    assert small["없는사람@x.net"] is None
    card = fakecore.act(pb, "profile", {"nick": "유메미루", "server": "books.zeeps.net"})["profile"]
    assert card["bio"] == "고침" and card["banner"] == BN
    n = len(relay.calls)
    fakecore.act(pb, "profiles", {"who": [["유메미루", "books.zeeps.net"]]})
    assert len(relay.calls) == n   # 10분 동안 기억
    # 차단한 서버의 프로필은 안 보인다
    src = card["src"]
    fakecore.act(pb, "block", {"src": src})
    assert fakecore.act(pb, "profile", {"nick": "유메미루", "server": "books.zeeps.net"})["profile"] is None


def test_profile_nick_change_removes_old_and_rejects_bad_images(relay):
    p, mod = fakecore.setup(relay.url, nick="", SERVER_NAME="a.net")
    fakecore.act(p, "profile_save", {"nick": "옛이름", "avatar": AV})
    fakecore.act(p, "profile_save", {"nick": "새이름"})
    names = [x["nick"] for x in relay.rows if x["room"] == "@profile"]
    assert names == ["새이름"]
    assert fakecore.act(p, "me")["avatar"] == AV   # 사진은 그대로
    for bad in ("data:image/svg+xml;base64,PHN2Zz4=", "https://evil/x.png", "data:image/png;base64,<script>",
                "data:image/jpeg;base64," + "A" * 60000):
        assert "그림" in fakecore.act(p, "profile_save", {"avatar": bad})["error"]
    assert "150자" in fakecore.act(p, "profile_save", {"bio": "가" * 151})["error"]
    assert fakecore.act(p, "profile_save", {"avatar": ""})["avatar"] == ""   # 지우기
    # 다른 서버가 릴레이에 이상한 그림을 넣어도 걸러진다
    relay.users["evil"] = "t"
    relay.add("evil", {"room": "@profile", "nick": "나쁜", "server": "evil.net",
                       "text": json.dumps({"avatar": "javascript:alert(1)", "banner": "data:image/svg+xml;base64,AA", "bio": "x"})})
    card = fakecore.act(p, "profile", {"nick": "나쁜", "server": "evil.net"})["profile"]
    assert card["avatar"] == "" and card["banner"] == "" and card["bio"] == "x"


def test_profile_saved_locally_when_relay_down(relay):
    p, _ = fakecore.setup("http://127.0.0.1:9", nick="")
    r = fakecore.act(p, "profile_save", {"nick": "혼자", "bio": "hi"})
    assert r["ok"] and "다른 서버에 알리지 못했" in r["warning"]
    assert fakecore.act(p, "me")["bio"] == "hi"


def test_unread_counts_others_and_widget(relay):
    p, mod = make(relay, ROOMS="전체,만화")
    assert p.get_dashboard_data("general")["items"][0]["widget_type"] == "ym_bo_chat"
    js = fakecore.act(p, "watch_js")
    assert js["ok"] and "__ybcWatch" in js["js"]
    mine = fakecore.act(p, "send", {"room": "전체", "text": "내 글"})["message"]
    relay.users["o"] = "t"
    relay.add("o", {"room": "전체", "nick": "철수", "text": "안녕", "server": "b.net"})
    relay.add("o", {"room": "만화", "nick": "철수", "text": "만화 얘기 " * 20, "server": "b.net"})
    hub = p.hub()
    hub.fetch("전체"); hub.fetch("만화")
    z = {"전체": 0, "만화": 0, "@local": 0}
    u = fakecore.act(p, "unread", {"seen": z})
    assert u["count"] == 2 and u["rooms"] == {"전체": 1, "만화": 1, "@local": 0} and u["me"] == "admin"
    assert u["latest"] == {"전체": 2, "만화": 3, "@local": 0}
    assert [m["nick"] for m in u["preview"]] == ["관리자", "철수", "철수"] and len(u["preview"][-1]["text"]) == 80
    assert fakecore.act(p, "unread", {"seen": dict(z, 전체=2)})["count"] == 1
    assert fakecore.act(p, "unread", {"seen": {"전체": 2, "만화": 3}})["count"] == 0
    assert fakecore.act(p, "unread", {})["count"] == 0   # 처음 보는 방은 읽은 것으로
    # 같은 서버의 다른 사람이 쓴 글은 새 글로 센다
    fakecore.SESSION.update(username="kim", role="user")
    fakecore.act(p, "nick", {"nick": "김씨"})
    assert fakecore.act(p, "unread", {"seen": z})["count"] == 3
    fakecore.PLUGIN_CONFIG["ym_bo_chat"]["CHAT_ENABLED"] = False
    assert fakecore.act(p, "unread", {})["enabled"] is False
    assert mine["id"] == 1


def test_delete_own_message(relay):
    p, mod = make(relay)
    a = fakecore.act(p, "send", {"room": "전체", "text": "지울 글"})["message"]
    relay.users["o"] = "t"
    relay.add("o", {"room": "전체", "nick": "철수", "text": "남의 글", "server": "b.net"})
    p.hub().fetch("전체")
    other = fakecore.act(p, "list", {"room": "전체"})["messages"][-1]
    assert "다른 서버" in fakecore.act(p, "delete", {"id": other["id"]})["error"]
    # 같은 서버의 다른 사람(관리자 아님)은 남의 글을 못 지운다
    fakecore.SESSION.update(username="kim", role="user")
    fakecore.act(p, "nick", {"nick": "김씨"})
    assert "내가 쓴 글만" in fakecore.act(p, "delete", {"id": a["id"]})["error"]
    fakecore.SESSION.update(username="admin", role="admin")
    assert fakecore.act(p, "delete", {"id": a["id"]})["ok"]
    assert [x["text"] for x in relay.rows if x["room"] == "전체"] == ["남의 글"]
    r = fakecore.act(p, "list", {"room": "전체"})
    assert [m["text"] for m in r["messages"]] == ["남의 글"] and a["id"] in r["gone"]


def test_other_server_sees_deletion(relay):
    pa, _ = make(relay)
    a = fakecore.act(pa, "send", {"room": "전체", "text": "곧 지움"})["message"]
    fakecore.act(pa, "send", {"room": "전체", "text": "남김"})
    pb, _ = fakecore.setup(relay.url, nick="비서버", RELAY_USER_ID="sb", RELAY_SECRET_TOKEN="x")
    assert len(fakecore.act(pb, "list", {"room": "전체"})["messages"]) == 2
    relay.rows[:] = [x for x in relay.rows if x["id"] != a["id"]]   # A가 지움
    pb.hub().fetch("전체")
    r = fakecore.act(pb, "list", {"room": "전체"})
    assert [m["text"] for m in r["messages"]] == ["남김"] and a["id"] in r["gone"]


def test_clear_room(relay):
    p, mod = make(relay, ROOMS="전체,만화")
    fakecore.act(p, "send", {"room": "전체", "text": "내 글1"})
    relay.users["o"] = "t"
    relay.add("o", {"room": "전체", "nick": "철수", "text": "남의 글", "server": "b.net"})
    fakecore.act(p, "send", {"room": "만화", "text": "다른 방"})
    fakecore.act(p, "profile_save", {"bio": "프로필"})
    # 화면만 청소
    r = fakecore.act(p, "clear", {"room": "전체"})
    assert r["ok"] and r["deleted"] == 0 and r["cleared"] == 2
    lst = fakecore.act(p, "list", {"room": "전체"})
    assert lst["messages"] == [] and lst["cleared"] == 2
    assert len(relay.rows) == 4
    assert fakecore.act(p, "unread", {"seen": {"전체": 0}})["rooms"]["전체"] == 0
    # 청소 뒤 새 글은 보인다
    relay.add("o", {"room": "전체", "nick": "철수", "text": "청소 뒤", "server": "b.net"})
    p.hub().fetch("전체")
    assert [m["text"] for m in fakecore.act(p, "list", {"room": "전체"})["messages"]] == ["청소 뒤"]
    # 내 서버 글은 릴레이에서도 (다른 방·프로필·남의 글은 그대로)
    fakecore.act(p, "send", {"room": "전체", "text": "내 글2"})
    r = fakecore.act(p, "clear", {"room": "전체", "delete_own": True})
    assert r["deleted"] == 2
    assert sorted(x["text"] for x in relay.rows if x["room"] not in ("@profile", "@presence")) == ["남의 글", "다른 방", "청소 뒤"]
    assert any(x["room"] == "@profile" for x in relay.rows)
    # 관리자만
    fakecore.SESSION.update(username="kim", role="user")
    assert "관리자만" in fakecore.act(p, "clear", {"room": "전체"})["error"]


PIC = "data:image/jpeg;base64," + "C" * 3000


def test_image_attach_roundtrip(relay):
    pa, _ = make(relay)
    cfg_a, dir_a = dict(fakecore.PLUGIN_CONFIG["ym_bo_chat"]), os.environ["YM_BO_CHAT_DATA_DIR"]
    m = fakecore.act(pa, "send", {"room": "전체", "text": "사진이에요", "image": PIC})["message"]
    assert m["img"].startswith("i") and len(m["img"]) == 16 and m["text"] == "사진이에요"
    only = fakecore.act(pa, "send", {"room": "전체", "text": "", "image": PIC})["message"]
    assert only["img"] and only["text"] == ""
    # 릴레이: 그림은 room '@img' 따로, 글에는 표시만
    imgs = [x for x in relay.rows if x["room"] == "@img"]
    assert len(imgs) == 2 and imgs[0]["text"] == PIC
    assert "[[img:%s]]" % m["img"] in next(x for x in relay.rows if x["id"] == m["id"])["text"]
    # 다른 서버에서 보기 (목록에는 그림이 안 들어감, 따로 받음)
    pb, _ = fakecore.setup(relay.url, nick="비서버", RELAY_USER_ID="sb", RELAY_SECRET_TOKEN="x")
    lst = fakecore.act(pb, "list", {"room": "전체"})
    assert [x["img"] for x in lst["messages"]] == [m["img"], only["img"]] and PIC not in json.dumps(lst)
    assert fakecore.act(pb, "image", {"key": m["img"]})["image"] == PIC
    finds = lambda: sum(1 for c in relay.calls if c[2].get("filter_field") == "nick")
    n = finds()
    fakecore.act(pb, "image", {"key": m["img"]})
    assert finds() == n   # 기억
    assert fakecore.act(pb, "image", {"key": "../etc"})["image"] == ""
    assert fakecore.act(pb, "unread", {})["preview"][-1]["text"].startswith("📷")
    # 지우면 그림도 지움 (다시 A 서버로)
    fakecore.PLUGIN_CONFIG["ym_bo_chat"] = cfg_a
    os.environ["YM_BO_CHAT_DATA_DIR"] = dir_a
    fakecore.SESSION.update(username="admin", role="admin")
    r = fakecore.act(pa, "delete", {"id": m["id"]}); assert r["ok"], r
    assert len([x for x in relay.rows if x["room"] == "@img"]) == 1
    # 방청소(릴레이까지)도 그림을 지움
    fakecore.act(pa, "clear", {"room": "전체", "delete_own": True})
    assert not [x for x in relay.rows if x["room"] in ("@img", "전체")]


def test_image_checks(relay):
    p, _ = make(relay)
    for bad in ("data:image/svg+xml;base64,PHN2Zz4=", "https://x/y.png", "data:image/jpeg;base64," + "A" * 500000):
        assert "그림" in fakecore.act(p, "send", {"room": "전체", "text": "x", "image": bad})["error"]
    assert not relay.rows
    # 글에 손으로 넣은 표시는 지운다
    m = fakecore.act(p, "send", {"room": "전체", "text": "[[img:i0123456789abcde]] 장난"})["message"]
    assert m["img"] == "" and m["text"] == "장난"
    # 글이 실패하면 그림도 지운다
    relay.daily_limit = len(relay.rows) + 1   # 그림 하나만 들어가고 글은 막힘
    assert "한도" in fakecore.act(p, "send", {"room": "전체", "text": "x", "image": PIC})["error"]
    assert not [x for x in relay.rows if x["room"] == "@img"]
    # 다른 서버가 이상한 그림을 넣어도 안 보낸다
    relay.users["evil"] = "t"
    relay.add("evil", {"room": "@img", "nick": "iaaaaaaaaaaaaaaa", "text": "javascript:alert(1)", "server": "e"})
    assert fakecore.act(p, "image", {"key": "iaaaaaaaaaaaaaaa"})["image"] == ""


# ── 🏠 개인서버 방 · 독서도우미 ──
import http.server  # noqa: E402
import threading  # noqa: E402
import time  # noqa: E402


class FakeLLM:
    """LiteLLM·OpenAI(/chat/completions)·Claude(/messages)·Gemini(:generateContent) 흉내"""
    def __init__(self, answer="안녕하세요, 독서도우미예요!", status=200, delay=0, tool_calls=None):
        self.bodies, self.headers = [], []
        self.tool_calls = list(tool_calls or [])   # 도구가 오면 차례로 부를 [(이름, 인자)]
        me = self

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                me.bodies.append(body)
                me.headers.append(dict(self.headers))
                me.path = self.path
                time.sleep(delay)
                call = me.tool_calls.pop(0) if (me.tool_calls and body.get("tools") and not body.get("tool_choice")
                                                 and not body.get("toolConfig")) else None
                if status != 200:
                    d = {"error": "bad model"}
                elif call and self.path.endswith("/messages"):
                    d = {"type": "message", "role": "assistant", "stop_reason": "tool_use",
                         "content": [{"type": "thinking", "thinking": "", "signature": "sig"},
                                     {"type": "tool_use", "id": "tu%d" % len(me.bodies), "name": call[0], "input": call[1]}]}
                elif call and ":generateContent" in self.path:
                    d = {"candidates": [{"content": {"role": "model", "parts": [
                        {"functionCall": {"name": call[0], "args": call[1]}, "thoughtSignature": "sig"}]}, "finishReason": "STOP"}]}
                elif call:
                    d = {"choices": [{"message": {"role": "assistant", "content": None, "tool_calls": [
                        {"id": "c%d" % len(me.bodies), "type": "function",
                         "function": {"name": call[0], "arguments": json.dumps(call[1], ensure_ascii=False)}}]}}]}
                elif self.path.endswith("/messages"):        # Claude (Anthropic Messages API)
                    d = {"type": "message", "role": "assistant", "stop_reason": "refusal" if answer == "REFUSE" else "end_turn",
                         "content": [] if answer == "REFUSE" else
                         [{"type": "thinking", "thinking": ""}, {"type": "text", "text": answer}]}
                elif ":generateContent" in self.path:        # Gemini
                    d = {"candidates": [{"content": {"role": "model", "parts": [{"text": answer}]}, "finishReason": "STOP"}]}
                else:                                        # LiteLLM·OpenAI
                    d = {"choices": [{"message": {"role": "assistant", "content": answer}}]}
                out = json.dumps(d).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(out)

        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.url = "http://127.0.0.1:%d/v1" % self.srv.server_port

    def stop(self):
        self.srv.shutdown()


def wait_for(fn, sec=5):
    end = time.time() + sec
    while time.time() < end:
        v = fn()
        if v:
            return v
        time.sleep(0.05)
    return fn()


def test_local_room_is_only_on_this_server(relay):
    p, mod = make(relay)
    a = fakecore.act(p, "send", {"room": "@local", "text": "우리끼리 이야기"})
    assert a["ok"] and a["message"]["room"] == "@local" and a["message"]["own"] and a["message"]["src"] == "local"
    # 같은 도메인으로 들어온 다른 사람도 함께 본다 (내 글이 아니라 왼쪽에)
    fakecore.SESSION.update(username="kim", role="user")
    fakecore.act(p, "nick", {"nick": "김씨"})
    calls = len(relay.calls)   # (대화명은 릴레이에 알림)
    b = fakecore.act(p, "send", {"room": "@local", "text": "네 반가워요"})
    lst = fakecore.act(p, "list", {"room": "@local"})
    assert [(m["nick"], m["own"]) for m in lst["messages"]] == [("관리자", False), ("김씨", True)]
    assert fakecore.act(p, "list", {"room": "@local", "after": a["message"]["id"]})["messages"][0]["text"] == "네 반가워요"
    assert len(relay.calls) == calls and not any("@local" in json.dumps(r, ensure_ascii=False) for r in relay.rows)
    assert not any("우리끼리" in json.dumps(c) for c in relay.calls)   # 릴레이에는 안 간다
    # 남의 글은 못 지우고, 관리자는 지운다
    assert "내가 쓴 글만" in fakecore.act(p, "delete", {"id": a["message"]["id"], "room": "@local"})["error"]
    assert fakecore.act(p, "delete", {"id": b["message"]["id"], "room": "@local"})["ok"]
    fakecore.SESSION.update(username="admin", role="admin")
    lst = fakecore.act(p, "list", {"room": "@local"})
    assert b["message"]["id"] in lst["gone"] and len(lst["messages"]) == 1
    # 새 글 수: 방마다 따로
    u = fakecore.act(p, "unread", {"seen": {"@local": 0, "전체": 0}})
    assert u["rooms"]["@local"] == 0   # 내 글뿐
    fakecore.SESSION.update(username="kim", role="user")
    assert fakecore.act(p, "unread", {"seen": {"@local": 0}})["rooms"]["@local"] == 1
    assert fakecore.act(p, "unread", {"seen": {"@local": 0}})["preview"][-1]["room_title"] == "🏠 테스트서버"
    # 그림도 이 서버에
    pic = "data:image/png;base64," + "A" * 400
    c = fakecore.act(p, "send", {"room": "@local", "text": "", "image": pic})["message"]
    assert c["img"] and fakecore.act(p, "image", {"key": c["img"]})["image"] == pic
    # 방청소 (관리자): 정말로 지운다, 그림도
    assert "관리자만" in fakecore.act(p, "clear", {"room": "@local"})["error"]
    fakecore.SESSION.update(username="admin", role="admin")
    r = fakecore.act(p, "clear", {"room": "@local"})
    assert r["ok"] and r["deleted"] == 2 and fakecore.act(p, "list", {"room": "@local"})["messages"] == []
    assert fakecore.act(p, "image", {"key": c["img"]})["image"] == ""
    # 끄면 방도 없다
    fakecore.PLUGIN_CONFIG["ym_bo_chat"]["LOCAL_ROOM"] = False
    assert [x["id"] for x in fakecore.act(p, "state")["rooms"]] == ["전체"]
    assert "없는 방" in fakecore.act(p, "send", {"room": "@local", "text": "x"})["error"]


def test_local_room_works_without_relay():
    p, _ = fakecore.setup("http://127.0.0.1:9", LOCAL_ROOM_NAME="우리 서재")
    assert fakecore.act(p, "state")["rooms"][-1]["title"] == "🏠 우리 서재"
    assert fakecore.act(p, "send", {"room": "@local", "text": "릴레이 없어도"})["ok"]
    assert fakecore.act(p, "list", {"room": "@local"})["messages"][0]["text"] == "릴레이 없어도"


def test_doumi_answers_in_local_room(relay):
    llm = FakeLLM(answer="관리자님, '어린 왕자'를 추천해요.")
    try:
        p, mod = make(relay, LLM_BASE_URL=llm.url, LLM_MODEL="gpt-test", LLM_API_KEY="sk-test")
        st = fakecore.act(p, "state")
        assert st["bot_ready"] and st["bot"] == "독서도우미"
        fakecore.act(p, "send", {"room": "@local", "text": "그냥 수다"})
        time.sleep(0.2)
        assert llm.bodies == []   # 부르지 않으면 조용
        fakecore.act(p, "send", {"room": "@local", "text": "@독서도우미 짧은 책 추천해 줘"})
        lst = wait_for(lambda: [m for m in fakecore.act(p, "list", {"room": "@local"})["messages"] if m["bot"]])
        assert lst and lst[0]["text"] == "관리자님, '어린 왕자'를 추천해요." and lst[0]["nick"] == "독서도우미"
        assert lst[0]["src"] == "bot" and not lst[0]["own"]
        body = llm.bodies[0]
        assert llm.path == "/v1/chat/completions" and body["model"] == "gpt-test"
        assert llm.headers[0]["Authorization"] == "Bearer sk-test"
        assert body["messages"][0]["role"] == "system" and "독서도우미" in body["messages"][0]["content"]
        assert body["messages"][1:] == [{"role": "user", "content": "관리자: 그냥 수다"},
                                        {"role": "user", "content": "관리자: @독서도우미 짧은 책 추천해 줘"}]
        # 같은 서버 다른 사람이 '@도우미'로 불러도, 이전 답이 assistant로 간다
        fakecore.SESSION.update(username="kim", role="user")
        fakecore.act(p, "nick", {"nick": "김씨"})
        fakecore.act(p, "send", {"room": "@local", "text": "@도우미 그 책 줄거리는?"})
        wait_for(lambda: len(llm.bodies) == 2)
        wait_for(lambda: len([m for m in fakecore.act(p, "list", {"room": "@local"})["messages"] if m["bot"]]) == 2)
        assert llm.bodies[1]["messages"][-2]["role"] == "assistant" and llm.bodies[1]["messages"][-1]["content"].startswith("김씨:")
        # 전체 방에서는 부르지 않는다
        fakecore.act(p, "send", {"room": "전체", "text": "@독서도우미 여기서도?"})
        time.sleep(0.2)
        assert len(llm.bodies) == 2
        # 도우미 끄기
        fakecore.PLUGIN_CONFIG["ym_bo_chat"]["BOT_ENABLED"] = False
        assert not fakecore.act(p, "state")["bot_ready"]
        fakecore.act(p, "send", {"room": "@local", "text": "@독서도우미 있어요?"})
        time.sleep(0.2)
        assert len(llm.bodies) == 2
    finally:
        llm.stop()


def test_doumi_typing_and_errors(relay):
    llm = FakeLLM(status=400, delay=0.5)
    try:
        p, _ = make(relay, LLM_BASE_URL=llm.url, LLM_MODEL="없는모델", BOT_NAME="책벌레")
        fakecore.act(p, "send", {"room": "@local", "text": "@책벌레 안녕"})
        assert wait_for(lambda: fakecore.act(p, "list", {"room": "@local"})["typing"] == "책벌레", 2)
        got = wait_for(lambda: [m for m in fakecore.act(p, "list", {"room": "@local"})["messages"] if m["bot"]])
        assert got[0]["nick"] == "책벌레" and "LiteLLM 오류 400" in got[0]["text"]
        assert fakecore.act(p, "list", {"room": "@local"})["typing"] == ""
        assert "책벌레" in llm.bodies[0]["messages"][0]["content"]   # 기본 성격 속 이름도 바뀜
    finally:
        llm.stop()


# ── 답장·공감·접속 중·링크·부르기 알림 ──
def test_reply_in_relay_and_local(relay):
    p, _ = make(relay)
    a = fakecore.act(p, "send", {"room": "전체", "text": "원래 글"})["message"]
    b = fakecore.act(p, "send", {"room": "전체", "text": "답이에요 [[re:999]]", "reply": a["id"]})["message"]
    assert b["re"] == a["id"] and b["text"] == "답이에요" and b["reply"]["text"] == "원래 글" and b["reply"]["nick"] == "관리자"
    row = next(x for x in relay.rows if x["id"] == b["id"])
    assert row["text"] == "[[re:%d]] 답이에요" % a["id"]   # 손으로 쓴 표시는 빼고 하나만
    lst = fakecore.act(p, "list", {"room": "전체"})["messages"]
    assert lst[1]["reply"]["id"] == a["id"]
    c = fakecore.act(p, "send", {"room": "전체", "text": "없는 글에", "reply": 12345})["message"]
    assert c["reply"] == {"id": 12345, "missing": True}
    pic = fakecore.act(p, "send", {"room": "전체", "text": "", "image": PIC, "reply": a["id"]})["message"]
    assert pic["img"] and pic["re"] == a["id"]
    # 🏠 방
    x = fakecore.act(p, "send", {"room": "@local", "text": "여기 글"})["message"]
    y = fakecore.act(p, "send", {"room": "@local", "text": "답", "reply": x["id"]})["message"]
    assert y["reply"]["text"] == "여기 글"
    assert fakecore.act(p, "list", {"room": "@local"})["messages"][1]["reply"]["id"] == x["id"]


def test_reactions_relay_and_local(relay):
    p, _ = make(relay)
    m = fakecore.act(p, "send", {"room": "전체", "text": "공감해 주세요"})["message"]
    r = fakecore.act(p, "react", {"room": "전체", "id": m["id"], "emojis": ["👍", "❤️", "💩"]})
    assert [(x["e"], x["n"], x["me"]) for x in r["react"]] == [("👍", 1, True), ("❤️", 1, True)]
    rows = [x for x in relay.rows if x["room"] == "@react"]
    assert len(rows) == 1 and rows[0]["nick"] == "%d|관리자@테스트서버" % m["id"] and rows[0]["text"] == "👍❤️"
    # 바꾸면 지우고 새로 쓴다 (다른 서버가 새 글로 받게)
    old = rows[0]["id"]
    fakecore.act(p, "react", {"room": "전체", "id": m["id"], "emojis": ["😂"]})
    rows = [x for x in relay.rows if x["room"] == "@react"]
    assert len(rows) == 1 and rows[0]["id"] > old and rows[0]["text"] == "😂"
    # 다른 서버 사람 공감
    relay.users["o"] = "t"
    relay.add("o", {"room": "@react", "nick": "%d|철수@b.net" % m["id"], "text": "😂", "server": "b.net"})
    p.hub().fetch_reacts()
    lst = fakecore.act(p, "list", {"room": "전체"})
    got = lst["messages"][0]["react"]
    assert got == [{"e": "😂", "n": 2, "me": True, "who": ["관리자@테스트서버", "철수@b.net"]}]
    assert lst["reacts"][str(m["id"])] == got
    # 모두 끄기
    assert fakecore.act(p, "react", {"room": "전체", "id": m["id"], "emojis": []})["react"][0]["n"] == 1
    assert not [x for x in relay.rows if x["room"] == "@react" and x["user_id"] != "o"]
    # 🏠 방
    x = fakecore.act(p, "send", {"room": "@local", "text": "여기"})["message"]
    assert fakecore.act(p, "react", {"room": "@local", "id": x["id"], "emojis": ["📖"]})["react"][0]["me"]
    fakecore.SESSION.update(username="kim", role="user")
    fakecore.act(p, "nick", {"nick": "김씨"})
    fakecore.act(p, "react", {"room": "@local", "id": x["id"], "emojis": ["📖", "👍"]})
    lm = fakecore.act(p, "list", {"room": "@local"})["messages"][0]["react"]
    assert [(r["e"], r["n"], r["me"]) for r in lm] == [("👍", 1, True), ("📖", 2, True)] and lm[1]["who"] == ["관리자", "김씨"]
    assert "찾지" in fakecore.act(p, "react", {"room": "@local", "id": 999, "emojis": ["👍"]})["error"]


def test_presence(relay):
    p, mod = make(relay)
    hub = p.hub()
    now = [5000.0]
    hub.clock = lambda: now[0]
    hub.start = lambda: None   # 백그라운드 스레드 없이 (알리는 때를 시험이 정한다)
    fakecore.act(p, "list", {"room": "전체"})
    fakecore.act(p, "unread", {})   # 홈 위젯만 본 사람은 접속 중이 아니다
    fakecore.SESSION.update(username="kim", role="user")
    fakecore.act(p, "nick", {"nick": "김씨"})
    o = fakecore.act(p, "list", {"room": "전체"})["online"]
    assert o["total"] == 2 and o["servers"][0] == {"server": "테스트서버", "n": 2, "who": ["관리자", "김씨"], "me": True}
    # 릴레이에 알림 (바뀔 때, 2분에 한 번까지)
    assert hub.publish_presence(hub.get_cfg())
    rows = [x for x in relay.rows if x["room"] == "@presence"]
    assert len(rows) == 1 and json.loads(rows[0]["text"])["n"] == 2
    assert not hub.publish_presence(hub.get_cfg())   # 그대로면 안 알림
    now[0] += 40                                      # 관리자는 떠남 (김씨만 다시 봄)
    fakecore.act(p, "list", {"room": "전체"})
    assert not hub.publish_presence(hub.get_cfg())   # 바뀌었지만 2분 안 됨
    now[0] += 100
    fakecore.act(p, "list", {"room": "전체"})
    assert hub.publish_presence(hub.get_cfg())
    rows = [x for x in relay.rows if x["room"] == "@presence"]
    assert len(rows) == 1 and json.loads(rows[0]["text"])["who"] == ["김씨"]   # 한 줄을 고쳐 쓴다
    # 다른 서버
    relay.users["o"] = "t"
    relay.add("o", {"room": "@presence", "nick": "o", "server": "b.net", "text": json.dumps({"n": 3, "who": ["가", "나", "다"], "t": time.time()})})
    relay.add("o", {"room": "@presence", "nick": "o2", "server": "old.net", "text": json.dumps({"n": 5, "who": [], "t": time.time() - 3600})})
    hub.fetch_presence()
    o = fakecore.act(p, "list", {"room": "전체"})["online"]
    assert o["total"] == 4 and [x["server"] for x in o["servers"]] == ["테스트서버", "b.net"]   # 오래된 알림은 뺌
    assert fakecore.act(p, "list", {"room": "@local"})["online"]["total"] == 1   # 🏠 방은 이 서버만
    # 끄면 알리지도 보이지도 않음
    fakecore.PLUGIN_CONFIG["ym_bo_chat"]["PRESENCE"] = False
    now[0] += 1000
    assert not hub.publish_presence(hub.get_cfg())
    assert fakecore.act(p, "list", {"room": "전체"})["online"]["total"] == 1


def test_mention_in_unread(relay):
    p, _ = make(relay)
    relay.users["o"] = "t"
    fakecore.act(p, "unread", {})
    relay.add("o", {"room": "전체", "nick": "철수", "text": "@관리자 이거 보세요", "server": "b.net"})
    p.hub().fetch("전체")
    u = fakecore.act(p, "unread", {"seen": {"전체": 0}})
    assert u["nick"] == "관리자" and u["preview"][-1]["mention"] and not u["preview"][-1]["own"]


def test_link_preview_guard_and_parse(relay, monkeypatch):
    import importlib
    lp = importlib.import_module("plugins.metadata.%s.linkprev" % os.path.basename(ROOT))
    for bad in ("http://127.0.0.1/", "http://localhost:5000/", "http://10.0.0.5/", "http://169.254.169.254/latest",
                "file:///etc/passwd", "ftp://x.org/", "http://user:pw@example.com/", "http://example.com:22/"):
        with pytest.raises(lp.Blocked):
            lp.check_url(bad)
    assert lp.preview("http://127.0.0.1:%d/" % relay.port if hasattr(relay, "port") else "http://127.0.0.1/") is None
    page = ('<html><head><meta charset="utf-8"><title>예비 제목</title><meta property="og:title" content="어린 왕자 &amp; 친구들">'
            '<meta name="description" content="별에서 온 이야기"><meta property="og:site_name" content="책방"></head></html>')
    assert lp.parse(page, "https://x.example/b") == {"url": "https://x.example/b", "title": "어린 왕자 & 친구들", "desc": "별에서 온 이야기", "site": "책방"}
    assert lp.parse("<title> 그냥\n 제목 </title>", "https://x.example/")["site"] == "x.example"
    # 끄면 안 읽는다
    p, _ = make(relay, LINK_PREVIEW=False)
    assert fakecore.act(p, "preview", {"url": "https://example.com/"})["preview"] is None
    st = fakecore.act(p, "state")
    assert st["emojis"][0] == "👍" and st["link_preview"] is False and st["presence"] is True


# ── 책 카드 ──
COVER = "data:image/jpeg;base64," + "B" * 2000


def test_book_card_share_and_find(relay):
    p, mod = make(relay)
    gw = fakecore.GATEWAY
    bid = gw.add(library_id=1, title="어린 왕자 1권", series_name="어린 왕자", author="생텍쥐페리", isbn="978-89-1234-567-8",
                 publisher="책방", release_date="2015-03-01", summary="사막에 불시착한 비행사와\n어린 왕자", cover_image="lib1/abc.jpg")
    gw.add(library_id=1, title="어린 왕자 2권", series_name="어린 왕자", author="생텍쥐페리")
    gw.add(library_id=2, title="비밀 서재 책", author="누군가")
    gw.add(library_id=1, title="지운 책", is_deleted=1)
    # 찾기 (시리즈는 한 권만, 지운 책 빼고)
    found = fakecore.act(p, "book_search", {"q": "어린"})["books"]
    assert [b["series"] for b in found] == ["어린 왕자"] and found[0]["covers"][-1] == "/covers/lib1/abc.jpg"
    assert fakecore.act(p, "book_search", {"q": "9788912345678"})["books"][0]["id"] == bid
    assert fakecore.act(p, "book_search", {"q": "지운"})["books"] == []
    # 권한 없는 서재는 안 보인다
    fakecore.SESSION.update(username="kim", role="user", user_id=2)
    gw.db.execute("INSERT INTO user_category_permissions VALUES (2, 1, 1)")
    assert fakecore.act(p, "book_search", {"q": "비밀"})["books"] == []
    assert "찾지 못" in fakecore.act(p, "send", {"room": "전체", "text": "", "book_id": 3})["error"]
    fakecore.SESSION.update(username="admin", role="admin", user_id=1)
    # 카드 보내기 (표지는 그림처럼 따로)
    m = fakecore.act(p, "send", {"room": "전체", "text": "강추 [[book:eyJ0IjoiZmFrZSJ9]]", "book_id": bid, "cover": COVER})["message"]
    assert m["text"] == "강추" and m["book"]["t"] == "어린 왕자" and m["book"]["i"] == "9788912345678" and m["book"]["y"] == "2015"
    assert m["book"]["s"] == "사막에 불시착한 비행사와 어린 왕자" and m["book"]["c"].startswith("i")
    assert fakecore.act(p, "image", {"key": m["book"]["c"]})["image"] == COVER
    row = next(x for x in relay.rows if x["id"] == m["id"])
    assert row["text"].startswith("[[book:") and row["text"].count("[[book:") == 1 and "file" not in row["text"]
    assert fakecore.act(p, "unread", {})["preview"][-1]["text"] == "📚 어린 왕자 강추"
    # 다른 서버 (서재에 같은 책 있음 / 없음)
    relay.users["o"] = "t"
    other = mod.bookcard.encode({"t": "데미안", "a": "헤르만 헤세", "i": "9780000000001"})
    relay.add("o", {"room": "전체", "nick": "철수", "text": other + " 이 책 아세요?", "server": "b.net"})
    relay.add("o", {"room": "전체", "nick": "영희", "text": "[[book:!!깨진것]] 깨진 카드", "server": "b.net"})
    p.hub().fetch("전체")
    lst = fakecore.act(p, "list", {"room": "전체"})["messages"]
    assert lst[1]["book"] == {"t": "데미안", "a": "헤르만 헤세", "i": "9780000000001"} and lst[1]["text"] == "이 책 아세요?"
    assert lst[2]["book"] is None
    res = fakecore.act(p, "book_find", {"cards": [lst[1]["book"], m["book"], {"t": "어린 왕자", "a": "생텍쥐페리"}, {"x": 1}]})["found"]
    assert res[0] is None and res[1]["id"] == bid and res[1]["series"] == "어린 왕자" and res[2]["id"] == bid and res[3] is None
    # 지우면 표지도 지움
    assert fakecore.act(p, "delete", {"id": m["id"]})["ok"]
    assert not [x for x in relay.rows if x["room"] == "@img" and x["nick"] == m["book"]["c"]]


def test_book_card_local_room(relay):
    p, _ = make(relay)
    bid = fakecore.GATEWAY.add(library_id=1, title="코스모스", author="칼 세이건")
    m = fakecore.act(p, "send", {"room": "@local", "text": "", "book_id": bid, "cover": COVER})["message"]
    assert m["book"]["t"] == "코스모스" and fakecore.act(p, "image", {"key": m["book"]["c"]})["image"] == COVER
    assert fakecore.act(p, "list", {"room": "@local"})["messages"][0]["book"]["a"] == "칼 세이건"
    assert fakecore.act(p, "clear", {"room": "@local"})["deleted"] == 1
    assert fakecore.act(p, "image", {"key": m["book"]["c"]})["image"] == ""


def test_older_messages(relay):
    p, mod = make(relay)
    relay.users["o"] = "t"
    for i in range(130):
        relay.add("o", {"room": "전체", "nick": "철수", "text": "글 %d" % i, "server": "b.net"})
    first = fakecore.act(p, "list", {"room": "전체"})["messages"]
    assert len(first) == 50 and first[0]["text"] == "글 80"
    o = fakecore.act(p, "older", {"room": "전체", "before": first[0]["id"]})
    assert o["ok"] and [m["text"] for m in o["messages"]][:1] == ["글 30"] and len(o["messages"]) == 50 and o["more"]
    o2 = fakecore.act(p, "older", {"room": "전체", "before": o["messages"][0]["id"]})
    assert [m["text"] for m in o2["messages"]][0] == "글 0" and len(o2["messages"]) == 30 and not o2["more"]
    deep = [c for c in relay.calls if c[2].get("filter_value") == "전체" and c[2].get("limit") == "200"]
    assert len(deep) == 1   # 릴레이에서 깊게 받기는 한 번만
    assert "없는 방" in fakecore.act(p, "older", {"room": "없는방", "before": 1})["error"]
    # 🏠 방
    for i in range(60):
        fakecore.act(p, "send", {"room": "@local", "text": "여기 %d" % i}) if i % 6 else None
    mod.ym_bo_chat.HUB.sent.clear()
    for i in range(55):
        mod.ym_bo_chat.HUB.local.add("관리자", "테스트서버", "로컬 %d" % i, user="admin")
    lst = fakecore.act(p, "list", {"room": "@local"})["messages"]
    lo = fakecore.act(p, "older", {"room": "@local", "before": lst[0]["id"]})
    assert lo["ok"] and lo["messages"] and lo["messages"][-1]["id"] < lst[0]["id"] and lo["messages"][-1]["own"]


def test_home_widget_files():
    html = open(os.path.join(ROOT, "dashboard.html"), encoding="utf-8").read()
    js = open(os.path.join(ROOT, "dashboard.js"), encoding="utf-8").read()
    assert "ybw-books" in html and "ybw-online" in html and "ybw-float" in html
    assert "'home'" in js and "openBookDetail" in js and "innerHTML" not in js
    assert "ensureFloat" in js and "__ybcHomeCard" in js and "ybw-fstat" in html   # 홈 위젯이 바로 📚 창을 띄우고, 못 띄우면 까닭을 보인다
    fl = open(os.path.join(ROOT, "float.js"), encoding="utf-8").read()
    fh = open(os.path.join(ROOT, "float.html"), encoding="utf-8").read()
    assert "ybf-fab" in fh and "ybw-input" in fh and "ybw-bot" in fh
    assert "'send'" in fl and "'list'" in fl and "__ybcFloat" in fl and "shadowRoot" not in fl
    assert "#ym_reading-mate-mascot" in fl and "z-index:1000000" in fl   # 3D 서재 도우미 마스코트(z 999999)에 가리지 않게
    assert "ybc-float-pos" in fl and "setPointerCapture" in fl and "ybf-pick-pos" in fh   # 끌어서 옮기기 (자리 기억, 처음 자리로)
    assert "ybf-mini" in fh and "ybf-say" in fh and "function wait(" in fl and "'@' + S.bot + ' '" in fl   # 닫아 두면 말풍선 + 작은 입력창 (도우미 답을 기다려 말풍선으로)
    assert "max-width: 600px" in fl and "function phone()" in fl and "isPhone()" in js   # 폰 크기 화면에서는 안 나옴 (홈 위젯 단추는 채팅 탭으로)


def test_stale_fetch_keeps_newer_messages(relay):
    """늦게 끝난 받기가, 그 사이 다른 받기로 들어온 새 글을 '지운 글'로 여기지 않는다"""
    pb, _ = fakecore.setup(relay.url, nick="비서버", RELAY_USER_ID="sb", RELAY_SECRET_TOKEN="x")
    hub = pb.hub()
    hub.start = lambda: None
    relay.users["o"] = "t"
    relay.add("o", {"room": "전체", "nick": "철수", "text": "먼저", "server": "b.net"})
    hub.fetch("전체")
    real = hub.relay
    def slow(cfg):
        r = real(cfg)
        def records(room, limit=None):
            old = type(r).records(r, room)            # 이 받기가 본 것 (새 글 전)
            relay.add("o", {"room": "전체", "nick": "영희", "text": "새 글", "server": "b.net"})
            hub.relay = real
            hub.fetch("전체")                         # 그 사이 다른 받기가 먼저 끝나 새 글을 넣음
            return old
        r.records = records
        return r
    hub.relay = slow
    hub.fetch("전체")
    hub.relay = real
    msgs = fakecore.act(pb, "list", {"room": "전체"})["messages"]
    assert [m["text"] for m in msgs] == ["먼저", "새 글"]


def test_home_and_float(relay):
    p, mod = make(relay)
    # 떠 있는 창: 기본으로 켜짐, 감시(unread)가 알려 주면 float_js로 받는다
    assert fakecore.act(p, "unread", {})["float"] is True
    f = fakecore.act(p, "float_js")
    assert f["ok"] and "__ybcFloat" in f["js"] and "ybf-fab" in f["html"] and ".ybf-fab" in f["css"] and f["float"] is True
    # 홈: 나눈 책 없음
    h = fakecore.act(p, "home")
    assert h["ok"] and h["enabled"] and h["books"] == [] and h["float"] and h["online"]["total"] >= 0
    # 책 나누기 (같은 책 두 번 → 한 번만, 최신이 먼저, 내 서재 표시)
    bid = fakecore.GATEWAY.add(library_id=1, title="데미안", author="헤르만 헤세", isbn="9780000000001")
    fakecore.act(p, "send", {"room": "전체", "text": "", "book_id": bid})
    relay.users["o"] = "t"
    relay.add("o", {"room": "전체", "nick": "철수", "text": mod.bookcard.encode({"t": "코스모스", "a": "칼 세이건"}), "server": "b.net"})
    relay.add("o", {"room": "전체", "nick": "영희", "text": mod.bookcard.encode({"t": "데미안", "a": "헤르만 헤세", "i": "9780000000001"}), "server": "b.net"})
    p.hub().fetch("전체")
    fakecore.act(p, "send", {"room": "@local", "text": "이것도", "book_id": bid})
    books = fakecore.act(p, "home")["books"]
    assert [b["book"]["t"] for b in books] == ["데미안", "코스모스"]
    assert books[0]["have"]["id"] == bid and books[0]["room"] == "@local" and books[1]["have"] is None
    assert "aladin.co.kr" in books[1]["aladin"] and books[1]["nick"] == "철수"
    # 끄기
    p2, _ = make(relay, FLOAT=False)
    assert fakecore.act(p2, "unread", {})["float"] is False and fakecore.act(p2, "home")["float"] is False
    p3, _ = make(relay, CHAT_ENABLED=False)
    assert fakecore.act(p3, "home") == {"ok": True, "enabled": False}


def fake_install(y, *models):
    """받은 것처럼: 모델 파일을 데이터 폴더에 (내용은 가짜)"""
    for m in models:
        for f in y._live2d_files(y._live2d_json(m, "model3.json")):
            path = os.path.join(y.live2d_data(), m, *f.split("/"))
            os.makedirs(os.path.dirname(path), exist_ok=True)
            open(path, "wb").write(b"\x89PNG\r\n\x1a\n" + m.encode())


def test_live2d_character(relay):
    import base64
    p, mod = make(relay)
    y = mod.ym_bo_chat
    l2 = fakecore.act(p, "float_js")["live2d"]
    assert l2["model"] == "hiyori" and len(l2["ver"]) == 12 and l2["credit"] == y.LIVE2D_CREDIT   # 기본은 히요리
    assert l2["meta"]["joy"]["motion"] in l2["model3"]["FileReferences"]["Motions"]
    tex = l2["model3"]["FileReferences"]["Textures"][0]
    got = fakecore.act(p, "live2d_file", {"model": "hiyori", "path": tex})
    assert got["ok"] and base64.b64decode(got["b64"])[:8] == b"\x89PNG\r\n\x1a\n"
    for bad in ({"model": "hiyori", "path": "../../ym_bo_chat.py"}, {"model": "hiyori", "path": "meta.json"},
                {"model": "../hiyori", "path": tex}, {"model": "x", "path": tex}, {"model": "mao", "path": "Mao.moc3"}):
        assert not fakecore.act(p, "live2d_file", bad)["ok"]
    models = [m for m, _ in y.live2d_models()]
    assert models[0] == "hiyori" and "akari" in models and {"hiyori", "haru", "mao", "mark", "rice", "wanko", "hijiki"} <= set(models)
    # live2d.com 샘플의 Live2D 오리지널 캐릭터 (Cubism 3~5.0 데이터가 있는 것 전부)
    assert {"haru_greeter", "miara", "shizuku", "izumi", "epsilon", "chitose", "hibiki", "kei", "koharu", "haruto", "tororo",
            "nito", "ni_j", "nico", "nietzsche", "nipsilon", "gantzert", "simple"} <= set(models) and len(models) == 26
    assert not {"natori", "tsumiki", "miku", "unitychan", "zundamon", "ren"} & set(models)   # 콜라보·외부 라이선스는 넣지 않음, 렌(Cubism 5.3)은 아직 못 그림
    opts = next(c for c in y.YmBoChatMetadataProvider.config_schema if c["key"] == "LIVE2D")["options"]
    assert [o["value"] for o in opts] == models + ["off"]
    assert [m for m, _ in y.live2d_models(ready=True)] == ["hiyori"]   # 플러그인에는 히요리만 들어 있다
    for m in models:   # 모든 모델: 설정이 맞고, 히요리 말고는 받을 곳·크기가 적혀 있다, 소리 파일은 쓰지 않음
        m3 = y._live2d_json(m, "model3.json")
        meta = y._live2d_json(m, "meta.json")
        groups = m3["FileReferences"].get("Motions") or {}
        assert meta["joy"]["motion"] in groups and meta["shock"]["motion"] in groups, m
        assert "Idle" in groups or m in ("kei", "simple"), m   # 케이(말하기 모션뿐)·심플 모델은 원본에 대기 모션이 없다
        assert not any("Sound" in x for lst in groups.values() for x in lst), m
        if m == "hiyori":
            for path in y._live2d_files(m3):
                assert os.path.exists(os.path.join(ROOT, "live2d", m, path)), (m, path)
            continue
        assert sorted(os.listdir(os.path.join(ROOT, "live2d", m))) == ["meta.json", "model3.json"], m
        src = meta["source"]
        assert meta["size"] > 0 and y._get_plan(m), m
        # BO 채팅 저장소의 live2d-models 브랜치 (main 은 플러그인 업데이트가 통째로 받으므로 모델을 두지 않는다)
        assert src == {"raw": "https://raw.githubusercontent.com/yume-script/ym_bo_chat/live2d-models/%s/" % m}, m
        # 받기 전에 관리자가 고른 기본값이면 히요리로 보인다
        p2, _ = make(relay, LIVE2D=m)
        assert fakecore.act(p2, "float_js")["live2d"]["model"] == "hiyori"
        fake_install(y, m)
        info = fakecore.act(p2, "float_js")["live2d"]
        assert info["model"] == m and info["credit"] == ("" if m == "akari" else y.LIVE2D_CREDIT)
        f0 = y._live2d_files(m3)[0]
        assert fakecore.act(p2, "live2d_file", {"model": m, "path": f0})["ok"]
    total = sum(os.path.getsize(os.path.join(a, f)) for a, _, fs in os.walk(os.path.join(ROOT, "live2d")) for f in fs)
    assert total < 8 * 1024 * 1024, total   # 플러그인 업데이트(저장소 통째로 받기)가 오래 걸리지 않게
    p3, _ = make(relay, LIVE2D="off")
    assert fakecore.act(p3, "float_js")["live2d"] is None


def test_live2d_bundled_libs_and_data(relay):
    p, mod = make(relay)
    y = mod.ym_bo_chat
    info = fakecore.act(p, "float_js")["live2d"]
    assert info["libs"] == list(y.LIVE2D_LIBS)
    core = fakecore.act(p, "live2d_lib", {"name": "live2dcubismcore.min.js"})
    assert core["ok"] and "Live2D Cubism Core" in core["js"][:200] and "Redistributable Code" in core["js"][:400]
    assert "PIXI" in fakecore.act(p, "live2d_lib", {"name": "pixi.min.js"})["js"][:2000]
    assert fakecore.act(p, "live2d_lib", {"name": "cubism4.min.js"})["ok"]
    for bad in ("../ym_bo_chat.py", "LICENSE.pixi.js.txt", ""):
        assert not fakecore.act(p, "live2d_lib", {"name": bad})["ok"]
    for f in ("LICENSE.pixi.js.txt", "LICENSE.pixi-live2d-display.txt"):
        assert os.path.exists(os.path.join(ROOT, "live2d", "lib", f))
    assert y._live2d_json("ren", "meta.json")["hidden"] and "ren" not in [m for m, _ in y.live2d_models()]


def test_live2d_per_user_choice(relay):
    p, mod = make(relay)
    assert not fakecore.act(p, "live2d_set", {"model": "mao"})["ok"]          # 아직 받지 않은 모델
    fake_install(mod.ym_bo_chat, "mao", "akari")
    ch = fakecore.act(p, "characters")["characters"]
    assert ch["mine"] == "" and ch["default"] == "hiyori" and ch["default_name"].startswith("히요리")
    assert [x["id"] for x in ch["list"]] == ["hiyori", "akari", "mao"]       # 받은 것만
    r = fakecore.act(p, "live2d_set", {"model": "mao"})
    assert r["ok"] and r["live2d"]["model"] == "mao" and r["characters"]["mine"] == "mao"
    assert fakecore.act(p, "float_js")["live2d"]["model"] == "mao"
    assert not fakecore.act(p, "live2d_set", {"model": "ren"})["ok"]          # 숨긴 모델
    assert not fakecore.act(p, "live2d_set", {"model": "../x"})["ok"]
    # 다른 사람은 기본값 그대로
    fakecore.SESSION.update(username="kim", role="user", user_id=2)
    assert fakecore.act(p, "float_js")["live2d"]["model"] == "hiyori"
    assert fakecore.act(p, "live2d_set", {"model": "off"})["live2d"] is None
    assert fakecore.act(p, "float_js")["live2d"] is None
    fakecore.SESSION.update(username="admin", role="admin", user_id=1)
    assert fakecore.act(p, "float_js")["live2d"]["model"] == "mao"
    # 관리자가 받은 파일을 지우면 고른 사람도 기본값(히요리)으로
    assert fakecore.act(p, "live2d_del", {"model": "mao"})["ok"]
    assert fakecore.act(p, "float_js")["live2d"]["model"] == "hiyori"
    r = fakecore.act(p, "live2d_set", {"model": ""})   # 기본값으로 돌아가기
    assert r["live2d"]["model"] == "hiyori" and r["characters"]["mine"] == ""


def test_live2d_download(relay):
    """환경설정 '캐릭터 받기': 서버가 뒤에서 공식 zip(같은 zip 은 한 번)·GitHub 파일을 받아 데이터 폴더에 둔다"""
    import io
    import threading
    import time
    import zipfile
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    p, mod = make(relay)
    y, g = mod.ym_bo_chat, mod.l2dget
    files = {}   # 경로 → 바이트
    hits = []

    def add_zip(name, parts):   # parts: [(모델, zip 안 폴더)]
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("big_editor_file.cmo3", b"x" * 1000)
            seen = set()
            for m, base in parts:   # 니토 5종은 motion/ 을 함께 쓴다
                for f in y._live2d_files(y._live2d_json(m, "model3.json")):
                    if base + f not in seen:
                        seen.add(base + f)
                        z.writestr(base + f, ("%s:%s" % (zips_name(name), f)).encode())
        files["/zip/" + name] = buf.getvalue()

    def zips_name(name):
        return name.split("_")[0].split(".")[0]

    add_zip("nito_ja.zip", [("nito", "runtime/"), ("ni_j", "runtime/"), ("nico", "runtime/"), ("nietzsche", "runtime/"), ("nipsilon", "runtime/")])
    add_zip("chitose_ja.zip", [("chitose", "runtime/")])
    add_zip("broken.zip", [("chitose", "other/")])
    for f in y._live2d_files(y._live2d_json("mark", "model3.json")):
        files["/raw/Mark/" + f] = ("mark:" + f).encode()

    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            hits.append(self.path)
            body = files.get(self.path.replace("%20", " "))
            self.send_response(200 if body is not None else 404)
            self.end_headers()
            self.wfile.write(body or b"")

        def log_message(self, *a):
            pass

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = "http://127.0.0.1:%d" % srv.server_port
    real_plan = y._get_plan
    zips = {"nito": "nito_ja.zip", "ni_j": "nito_ja.zip", "nico": "nito_ja.zip", "nietzsche": "nito_ja.zip",
            "nipsilon": "nito_ja.zip", "chitose": "chitose_ja.zip", "kei": "broken.zip"}

    def plan(m):
        r = real_plan(m)
        if not r:
            return r
        src, fs = r
        if m in zips:
            return {"zip": base + "/zip/" + zips[m], "dir": "runtime/"}, fs
        if m == "mark":
            return {"raw": base + "/raw/Mark/"}, fs
        return {"zip": base + "/zip/none.zip", "dir": "runtime/"}, fs

    old = (g.HOSTS, g.SCHEMES, g.PATH_PREFIX)
    y._get_plan, g.HOSTS, g.SCHEMES, g.PATH_PREFIX = plan, ("127.0.0.1",), ("http",), "/"
    try:
        def wait():
            for _ in range(200):
                if not any(j["state"] in ("wait", "get") for j in g.status().values()):
                    return fakecore.act(p, "live2d_catalog")["models"]
                time.sleep(0.05)
            raise AssertionError("받기가 끝나지 않음")

        cat = {m["id"]: m for m in fakecore.act(p, "live2d_catalog")["models"]}
        assert cat["hiyori"]["ready"] and cat["hiyori"]["bundled"] and not cat["mark"]["ready"] and cat["mark"]["can_get"]
        assert cat["chitose"]["size"] > 0 and cat["mark"]["src"] == "BO 채팅 GitHub"
        # 관리자만
        fakecore.SESSION.update(username="kim", role="user", user_id=2)
        for a in ("live2d_catalog", "live2d_get", "live2d_del"):
            assert not fakecore.act(p, a, {"models": ["mark"], "model": "hiyori"})["ok"]
        fakecore.SESSION.update(username="admin", role="admin", user_id=1)
        assert not fakecore.act(p, "live2d_get", {"models": ["../x", "nope"]})["ok"]
        r = fakecore.act(p, "live2d_get", {"models": ["nito", "ni_j", "nico", "chitose", "mark", "kei"]})
        assert r["ok"] and {r2["id"]: r2 for r2 in r["models"]}["nito"]["state"] in ("wait", "get", "")
        cat = {m["id"]: m for m in wait()}
        for m in ("nito", "ni_j", "nico", "chitose", "mark"):
            assert cat[m]["ready"] and not cat[m]["bundled"] and cat[m]["state"] == "", m
            for f in y._live2d_files(y._live2d_json(m, "model3.json")):
                got = open(os.path.join(y.live2d_data(), m, *f.split("/")), "rb").read()
                want = "%s:%s" % ("nito" if m in ("nito", "ni_j", "nico") else m, f)
                assert got == want.encode(), (m, f)
        assert hits.count("/zip/nito_ja.zip") == 1   # 같은 zip 은 한 번만 받는다
        assert not os.path.exists(os.path.join(y.live2d_data(), "nito", "big_editor_file.cmo3"))
        assert cat["kei"]["state"] == "error" and "zip 에 없는 파일" in cat["kei"]["error"] and not cat["kei"]["ready"]
        assert not os.path.exists(os.path.join(y.live2d_data(), "kei"))
        assert not [x for x in os.listdir(y.live2d_data()) if "." in x]   # 임시 파일·폴더가 남지 않음
        # 받은 모델은 바로 고를 수 있다
        assert fakecore.act(p, "live2d_set", {"model": "chitose"})["live2d"]["model"] == "chitose"
        # 모두 받기 = 아직 없는 것 모두 (없는 zip 은 오류로)
        r = fakecore.act(p, "live2d_get", {"models": "all"})
        cat = {m["id"]: m for m in wait()}
        assert cat["nipsilon"]["ready"] and cat["haru"]["state"] == "error" and "404" in cat["haru"]["error"]
        # 지우기: 받은 것만 (기본 히요리는 못 지움)
        assert not fakecore.act(p, "live2d_del", {"model": "hiyori"})["ok"]
        r = fakecore.act(p, "live2d_del", {"model": "chitose"})
        assert r["ok"] and not {m["id"]: m for m in r["models"]}["chitose"]["ready"]
        assert fakecore.act(p, "float_js")["live2d"]["model"] == "hiyori"
        # 받을 수 있는 곳만 (적힌 주소라도 다른 호스트·http 는 거절)
        g.HOSTS, g.SCHEMES, g.PATH_PREFIX = old
        for u in ("http://raw.githubusercontent.com/yume-script/ym_bo_chat/live2d-models/x", "https://evil.example/yume-script/ym_bo_chat/x",
                  "https://raw.githubusercontent.com/other/repo/main/x.moc3", "https://cubism.live2d.com/x.zip", "file:///etc/passwd"):
            with pytest.raises(ValueError):
                g._check_url(u)
        g._check_url("https://raw.githubusercontent.com/yume-script/ym_bo_chat/live2d-models/mark/Mark.moc3")
    finally:
        y._get_plan = real_plan
        g.HOSTS, g.SCHEMES, g.PATH_PREFIX = old
        srv.shutdown()


def test_char_image(relay):
    p, mod = make(relay)
    y = mod.ym_bo_chat
    png = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"\0" * 64).decode()
    ch = fakecore.act(p, "characters")["characters"]
    assert ch["has_image"] is False and ch["image"] is False
    assert not fakecore.act(p, "live2d_set", {"model": "img"})["ok"]          # 그림이 없으면 못 고름
    assert not fakecore.act(p, "char_image")["ok"]
    # 그림 파일이 아니거나 너무 크면 거절
    assert not fakecore.act(p, "char_image_put", {"b64": base64.b64encode(b"<svg onload=x>").decode()})["ok"]
    assert not fakecore.act(p, "char_image_put", {"b64": "!!!"})["ok"]
    big = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"\0" * y.IMG_MAX).decode()
    assert "너무 큽니다" in fakecore.act(p, "char_image_put", {"b64": big})["error"]
    # 올리면 바로 그림 캐릭터 (data URL 머리도 받음)
    r = fakecore.act(p, "char_image_put", {"b64": "data:image/png;base64," + png})
    assert r["ok"] and r["live2d"] is None and r["characters"]["image"] and r["characters"]["mine"] == "img"
    got = fakecore.act(p, "char_image")
    assert got["ok"] and got["mime"] == "image/png" and got["b64"] == png
    assert fakecore.act(p, "float_js")["characters"]["image"] is True
    # GIF로 바꾸면 예전 PNG는 없어진다
    gif = base64.b64encode(b"GIF89a" + b"\0" * 20).decode()
    assert fakecore.act(p, "char_image_put", {"b64": gif})["ok"]
    assert fakecore.act(p, "char_image")["mime"] == "image/gif"
    assert len(os.listdir(os.path.join(mod.bochat.data_dir(), y.IMG_DIR))) == 1
    # 다른 사람에게는 안 보임
    fakecore.SESSION.update(username="kim", role="user", user_id=2)
    assert not fakecore.act(p, "char_image")["ok"] and fakecore.act(p, "characters")["characters"]["has_image"] is False
    fakecore.SESSION.update(username="admin", role="admin", user_id=1)
    # 모델로 갔다가 다시 그림으로
    fake_install(y, "mao")
    assert fakecore.act(p, "live2d_set", {"model": "mao"})["characters"]["image"] is False
    assert fakecore.act(p, "live2d_set", {"model": "img"})["characters"]["image"] is True
    # 지우면 기본값으로
    r = fakecore.act(p, "char_image_del")
    assert r["ok"] and r["characters"]["mine"] == "" and r["live2d"]["model"] == "hiyori" and not r["characters"]["has_image"]
    fl = open(os.path.join(ROOT, "float.js"), encoding="utf-8").read()
    assert "char_image_put" in fl and "useImage" in fl and "ybf-pick-file" in open(os.path.join(ROOT, "float.html"), encoding="utf-8").read()


def test_doumi_providers(relay):
    """연결 방식: LiteLLM(예전 그대로)·ChatGPT·Claude·Gemini - 주소·모델·키, 보내는 모양, 받는 모양"""
    _, mod = make(relay)
    lr = mod.localroom
    msgs = [{"role": "system", "content": "너는 독서도우미"}, {"role": "assistant", "content": "앞선 답"},
            {"role": "user", "content": "김: 안녕"}, {"role": "user", "content": "이: 추천해 줘"},
            {"role": "assistant", "content": "답1"}, {"role": "user", "content": "김: 고마워"}]
    llm = FakeLLM(answer="좋은 책이에요")
    try:
        # 준비됐나: LiteLLM은 주소·모델, 나머지는 키 (Claude는 모델을 비우면 기본값)
        assert not lr.bot_ready({"LLM_PROVIDER": "litellm", "LLM_MODEL": "m"})
        assert lr.bot_ready({"LLM_PROVIDER": "litellm", "LLM_BASE_URL": "http://x/v1", "LLM_MODEL": "m"})
        assert not lr.bot_ready({"LLM_PROVIDER": "anthropic"}) and lr.bot_ready({"LLM_PROVIDER": "anthropic", "LLM_API_KEY": "k"})
        assert lr.llm_conf({"LLM_PROVIDER": "anthropic"})[1:3] == ("https://api.anthropic.com/v1", "claude-opus-5-5")
        assert not lr.bot_ready({"LLM_PROVIDER": "openai", "LLM_API_KEY": "k"})            # 모델 이름 필요
        assert lr.bot_ready({"LLM_PROVIDER": "gemini", "LLM_API_KEY": "k", "LLM_MODEL": "gemini-2.5-flash"})
        assert lr.provider({"LLM_PROVIDER": "이상한값"}) == "litellm" and lr.provider({}) == "litellm"
        # ChatGPT: Bearer, max_completion_tokens (temperature 없음)
        assert lr.call_llm({"LLM_PROVIDER": "openai", "LLM_BASE_URL": llm.url, "LLM_API_KEY": "sk-o", "LLM_MODEL": "gpt-x"}, msgs) == "좋은 책이에요"
        b, h = llm.bodies[-1], llm.headers[-1]
        assert llm.path == "/v1/chat/completions" and h["Authorization"] == "Bearer sk-o" and b["model"] == "gpt-x"
        assert "max_completion_tokens" in b and "temperature" not in b and "max_tokens" not in b and b["messages"] == msgs
        # Claude: x-api-key·anthropic-version, system 따로, 앞뒤 도우미 글 빼고 user로 시작·끝, 생각 블록은 빼고 글만
        assert lr.call_llm({"LLM_PROVIDER": "anthropic", "LLM_BASE_URL": llm.url, "LLM_API_KEY": "sk-a"}, msgs) == "좋은 책이에요"
        b, h = llm.bodies[-1], {k.lower(): v for k, v in llm.headers[-1].items()}
        assert llm.path == "/v1/messages" and h["x-api-key"] == "sk-a" and h["anthropic-version"] == "2026-10-21"
        assert "authorization" not in h and b["model"] == "claude-opus-5-5" and b["system"] == "너는 독서도우미"
        assert [m["role"] for m in b["messages"]] == ["user", "user", "assistant", "user"]
        assert "temperature" not in b and b["output_config"] == {"effort": "low"} and b["max_tokens"] >= 4000
        assert b["fallbacks"] == "default" and h["anthropic-beta"] == "server-side-fallback-2026-07-01"
        lr.call_llm({"LLM_PROVIDER": "anthropic", "LLM_BASE_URL": llm.url, "LLM_API_KEY": "sk-a", "LLM_MODEL": "claude-haiku-4-5"}, msgs)
        b, h = llm.bodies[-1], {k.lower(): v for k, v in llm.headers[-1].items()}
        assert "fallbacks" not in b and "anthropic-beta" not in h and "output_config" not in b   # 옛 모델엔 새 기능을 보내지 않음
        # Gemini: x-goog-api-key, models/<모델>:generateContent, user·model 번갈아 (이어진 글은 합침)
        assert lr.call_llm({"LLM_PROVIDER": "gemini", "LLM_BASE_URL": llm.url, "LLM_API_KEY": "g-k", "LLM_MODEL": "gemini-2.5-flash"}, msgs) == "좋은 책이에요"
        b, h = llm.bodies[-1], {k.lower(): v for k, v in llm.headers[-1].items()}
        assert llm.path == "/v1/models/gemini-2.5-flash:generateContent" and h["x-goog-api-key"] == "g-k" and "authorization" not in h
        assert b["systemInstruction"] == {"parts": [{"text": "너는 독서도우미"}]}
        assert [c["role"] for c in b["contents"]] == ["user", "model", "user"]
        assert b["contents"][0]["parts"][0]["text"] == "김: 안녕\n이: 추천해 줘"
        # 키가 없으면 부르지 않고 알려 줌
        with pytest.raises(ValueError):
            lr.call_llm({"LLM_PROVIDER": "openai", "LLM_MODEL": "gpt-x"}, msgs)
    finally:
        llm.stop()
    # Claude가 거절하면 알림 (빈 답 대신)
    llm = FakeLLM(answer="REFUSE")
    try:
        with pytest.raises(RuntimeError, match="답할 수 없"):
            lr.call_llm({"LLM_PROVIDER": "anthropic", "LLM_BASE_URL": llm.url, "LLM_API_KEY": "k"}, msgs)
    finally:
        llm.stop()


def test_doumi_with_claude_in_room(relay):
    """방에서 '@독서도우미' → Claude 방식으로 답"""
    llm = FakeLLM(answer="클로드가 추천해요")
    try:
        p, _ = make(relay, LLM_PROVIDER="anthropic", LLM_BASE_URL=llm.url, LLM_API_KEY="sk-a")
        assert fakecore.act(p, "state")["bot_ready"]
        fakecore.act(p, "send", {"room": "@local", "text": "@독서도우미 추천해 줘"})
        got = wait_for(lambda: [m for m in fakecore.act(p, "list", {"room": "@local"})["messages"] if m["bot"]])
        assert got[0]["text"] == "클로드가 추천해요" and llm.path == "/v1/messages"
    finally:
        llm.stop()


def test_settings_html(relay):
    """환경설정 화면은 config_schema 를 묶음별 표로 그린 settings.html (스키마와 같아야 함)"""
    p, mod = make(relay)
    from importlib import import_module
    sui = import_module(mod.__name__ + ".settingsui")
    schema = p.config_schema
    want = sui.render(schema)
    path = os.path.join(ROOT, "settings.html")
    if os.environ.get("WRITE_SETTINGS"):
        open(path, "w", encoding="utf-8").write(want)
    assert open(path, encoding="utf-8").read() == want, "settings.html 이 오래됨: WRITE_SETTINGS=1 로 다시 만드세요"
    keys = [f["key"] for f in schema]
    grouped = [k for g in sui.GROUPS for k in g[3]]
    assert sorted(grouped) == sorted(keys) and len(grouped) == len(set(grouped))
    for k in keys:  # 호스트는 폼 안 input·select 를 name 으로 모아 저장한다
        assert want.count('name="%s"' % k) == 1, k
    assert want.count('<table class="ybs-table">') == len(sui.GROUPS)
    assert 'name="CHAT_ENABLED" checked' in want and 'value="litellm" selected' in want
    assert 'value="hiyori" selected' in want and 'value="off"' in want
    assert "<script" not in want and 'type="password" name="LLM_API_KEY" value=""' in want
    css = open(os.path.join(ROOT, "settings.css"), encoding="utf-8").read()
    assert all(r.strip().startswith((".ybs", "@media", "}", "/*")) or not r.strip() or r.startswith(" ")
               for r in css.splitlines())
    js = open(os.path.join(ROOT, "settings.js"), encoding="utf-8").read()
    assert "root.querySelector" in js and "document.querySelector" not in js


FAKE_MCP_SERVER = """
import json
from mcp.server.mcpserver import MCPServer
mcp = MCPServer("bookoasis")
CALLS = []

def _quiet(fn, *a, **k):
    raise AssertionError("_quiet 은 바꿔 두어야 한다 (웹 프로세스에서 stdout 을 바꾸지 않게)")

@mcp.tool()
def search_books(query: str = "", db_type: str = "general", limit: int = 20) -> dict:
    \"\"\"서재에서 제목/시리즈명으로 시리즈를 검색합니다.\"\"\"
    def run():
        CALLS.append(("search_books", query, db_type))
        return {"series": [{"series_name": "어린 왕자", "author": "생텍쥐페리", "db_type": db_type}]}
    return _quiet(run)

@mcp.tool()
def get_library_stats(db_type: str = "general") -> dict:
    \"\"\"서재 통계\"\"\"
    return _quiet(lambda: {"total_series_count": 1234})

@mcp.tool()
def run_readonly_query(db_type: str = "general", sql: str = "") -> dict:
    \"\"\"읽기 전용 SQL\"\"\"
    CALLS.append(("run_readonly_query", sql))
    return {"rows": [[42]]}

@mcp.tool()
def broken() -> dict:
    \"\"\"늘 실패\"\"\"
    raise RuntimeError("서비스 오류")
"""


class _FakeTool:
    def __init__(self, fn):
        import inspect
        self.fn, self.name, self.description = fn, fn.__name__, fn.__doc__ or ""
        props = {}
        for n, p in inspect.signature(fn).parameters.items():
            props[n] = {"type": {str: "string", int: "integer"}.get(p.annotation, "string"), "default": p.default}
        self.input_schema = {"type": "object", "properties": props, "title": fn.__name__ + "Arguments"}


class _FakeMCPServer:
    """mcp 패키지의 MCPServer 흉내 (tool 데코레이터·list_tools·call_tool)"""
    def __init__(self, name):
        self.tools = {}

    def tool(self):
        def deco(fn):
            self.tools[fn.__name__] = _FakeTool(fn)
            return fn
        return deco

    async def list_tools(self):
        return list(self.tools.values())

    async def call_tool(self, name, arguments):
        import types
        if name not in self.tools:
            raise ValueError("Unknown tool: %s" % name)
        import inspect
        sig = inspect.signature(self.tools[name].fn).parameters
        args = {k: (int(v) if sig[k].annotation is int else v) for k, v in arguments.items()}   # 인자 검증 흉내
        out = self.tools[name].fn(**args)
        return types.SimpleNamespace(content=[types.SimpleNamespace(type="text", text=json.dumps(out, ensure_ascii=False))],
                                     structured_content=None, is_error=False)


@pytest.fixture()
def fake_mcp(tmp_path, monkeypatch):
    import types
    pkg = types.ModuleType("mcp")
    srv = types.ModuleType("mcp.server")
    ms = types.ModuleType("mcp.server.mcpserver")
    ms.MCPServer = _FakeMCPServer
    for name, m in (("mcp", pkg), ("mcp.server", srv), ("mcp.server.mcpserver", ms)):
        monkeypatch.setitem(sys.modules, name, m)
    path = tmp_path / "mcp_server.py"
    path.write_text(FAKE_MCP_SERVER, encoding="utf-8")
    monkeypatch.setenv("YM_BO_CHAT_MCP_SERVER", str(path))
    yield path


def _summon(p, mod, llm, provider, admin, text="@독서도우미 서재에 어린 왕자 있어?", **cfg):
    fakecore.PLUGIN_CONFIG["ym_bo_chat"].update(dict({"LLM_PROVIDER": provider, "LLM_BASE_URL": llm.url, "LLM_MODEL": "m",
                                                      "LLM_API_KEY": "k"}, **cfg))
    fakecore.SESSION.update(username="admin" if admin else "kim", role="admin" if admin else "user", user_id=1 if admin else 2)
    if not admin:
        mod.bochat.set_nick("kim", "김독서")
    n = len(llm.bodies)
    assert fakecore.act(p, "send", {"room": "@local", "text": text})["ok"]
    before = len([m for m in fakecore.act(p, "list", {"room": "@local"})["messages"] if m["bot"]])
    bots = lambda: [m for m in fakecore.act(p, "list", {"room": "@local"})["messages"] if m["bot"]]
    assert wait_for(lambda: len(bots()) > before - 1 and len(bots()) >= 1 and not mod.bochat_hub_typing(p) and len(llm.bodies) > n, sec=10)
    wait_for(lambda: len(bots()) > before, sec=10)
    return bots(), llm.bodies[n:]


def _tool_names(body):
    ts = body.get("tools") or []
    if ts and "functionDeclarations" in ts[0]:
        return sorted(f["name"] for f in ts[0]["functionDeclarations"])
    return sorted((t.get("function") or t)["name"] for t in ts)


def _tool_results(body):
    """요청에 실린 도구 결과 글들 (세 방식 모두)"""
    out = []
    for m in body.get("messages") or []:
        if m.get("role") == "tool":
            out.append(m["content"])
        if isinstance(m.get("content"), list):
            out += [b["content"] for b in m["content"] if isinstance(b, dict) and b.get("type") == "tool_result"]
    for c in body.get("contents") or []:
        out += [pt["functionResponse"]["response"]["result"] for pt in c["parts"] if "functionResponse" in pt]
    return out


@pytest.mark.parametrize("provider", ["litellm", "openai", "anthropic", "gemini"])
def test_doumi_uses_bookoasis_mcp(relay, fake_mcp, provider):
    """독서도우미가 BookOasis MCP 도구로 서버 서재를 조회한다 (일반 사용자는 서재 조회 도구만, 관리자는 모두)"""
    p, mod = make(relay)
    mod.bochat_hub_typing = lambda prov: prov.hub().local.typing
    llm = FakeLLM(answer="네, 서재에 『어린 왕자』가 있어요!", tool_calls=[("search_books", {"query": "어린 왕자"})])
    try:
        msgs, bodies = _summon(p, mod, llm, provider, admin=False)
        assert msgs[-1]["text"] == "네, 서재에 『어린 왕자』가 있어요!" and msgs[-1]["bot"]
        assert len(bodies) == 2
        assert _tool_names(bodies[0]) == ["get_library_stats", "search_books"]     # 일반 사용자: 서재 조회만
        res = _tool_results(bodies[1])
        assert len(res) == 1 and "어린 왕자" in res[0] and "생텍쥐페리" in res[0]
        system = json.dumps(bodies[0], ensure_ascii=False)
        assert "BookOasis MCP" in system and "일반 사용자" in system
        if provider == "anthropic":   # 생각 블록까지 그대로 돌려준다
            assert bodies[1]["messages"][-2]["content"][0]["type"] == "thinking"
        if provider == "gemini":      # 생각 서명까지 그대로, 스키마는 parametersJsonSchema 로
            assert bodies[1]["contents"][-2]["parts"][0]["thoughtSignature"] == "sig"
            assert "parametersJsonSchema" in bodies[0]["tools"][0]["functionDeclarations"][0]
        # 관리자: 모든 도구, 관리 도구도 실제로 실행
        mod.bomcp_calls = mod.bomcp._STATE["mod"].CALLS
        llm.tool_calls = [("run_readonly_query", {"sql": "SELECT count(*) FROM books"})]
        msgs, bodies = _summon(p, mod, llm, provider, admin=True, text="@도우미 책 몇 권이야?")
        assert _tool_names(bodies[0]) == ["broken", "get_library_stats", "run_readonly_query", "search_books"]
        assert '"rows"' in _tool_results(bodies[1])[0] and "관리자" in json.dumps(bodies[0], ensure_ascii=False)
        assert ("run_readonly_query", "SELECT count(*) FROM books") in mod.bomcp_calls
    finally:
        llm.stop()


def test_doumi_mcp_permissions(relay, fake_mcp):
    p, mod = make(relay)
    mod.bochat_hub_typing = lambda prov: prov.hub().local.typing
    core = None
    llm = FakeLLM(answer="알겠어요")
    try:
        # 일반 사용자가 (AI 가 잘못) 관리 도구·성인 서재를 부르면 거절 결과를 돌려받는다 - 실행되지 않음
        llm.tool_calls = [("run_readonly_query", {"sql": "SELECT * FROM users"}), ("search_books", {"query": "x", "db_type": "adult"}),
                          ("search_books", {"query": "x", "limit": "많이"}), ("broken", {})]
        msgs, bodies = _summon(p, mod, llm, "openai", admin=False)
        core = mod.bomcp._STATE["mod"]
        res = _tool_results(bodies[-1])
        assert "관리자만" in res[0] and "성인 서재" in res[1] and res[2].startswith("오류") and "관리자만" in res[3]
        assert not any(c[0] == "run_readonly_query" for c in core.CALLS) and not any(c[2:] == ("adult",) for c in core.CALLS)
        # 관리자는 성인 서재도, 실패한 도구는 오류 글로 (도우미는 그래도 답한다)
        llm.tool_calls = [("search_books", {"query": "x", "db_type": "adult"}), ("broken", {})]
        msgs, bodies = _summon(p, mod, llm, "openai", admin=True)
        res = _tool_results(bodies[-1])
        assert '"adult"' in res[0] and res[1].startswith("오류") and "서비스 오류" in res[1] and msgs[-1]["text"] == "알겠어요"
        # books: 관리자도 서재 조회만 / off: 도구 없음
        msgs, bodies = _summon(p, mod, llm, "openai", admin=True, BOT_MCP="books")
        assert _tool_names(bodies[0]) == ["get_library_stats", "search_books"]
        msgs, bodies = _summon(p, mod, llm, "openai", admin=True, BOT_MCP="off")
        assert "tools" not in bodies[0] and "BookOasis MCP" not in json.dumps(bodies[0], ensure_ascii=False)
        # 도구를 끝없이 부르면 MAX_STEPS 뒤에는 도구 없이 답하게 한다
        llm.tool_calls = [("get_library_stats", {})] * 20
        msgs, bodies = _summon(p, mod, llm, "anthropic", admin=False, BOT_MCP="all")
        assert len(bodies) == mod.localroom.MAX_STEPS + 1 and bodies[-1]["tool_choice"] == {"type": "none"}
        assert msgs[-1]["text"] == "알겠어요"
        llm.tool_calls = []
    finally:
        llm.stop()


def test_doumi_without_core_mcp(relay, monkeypatch, tmp_path):
    """코어에 MCP 가 없거나 mcp 패키지가 없으면 도구 없이 예전처럼 답한다"""
    p, mod = make(relay)
    mod.bochat_hub_typing = lambda prov: prov.hub().local.typing
    monkeypatch.setenv("YM_BO_CHAT_MCP_SERVER", str(tmp_path / "none.py"))
    llm = FakeLLM(answer="그냥 답")
    try:
        msgs, bodies = _summon(p, mod, llm, "openai", admin=True)
        assert msgs[-1]["text"] == "그냥 답" and "tools" not in bodies[0]
        assert "tools/mcp_server.py" in mod.bomcp.error()
        bad = tmp_path / "bad.py"
        bad.write_text("from mcp.server.mcpserver import MCPServer\n", encoding="utf-8")
        monkeypatch.setitem(sys.modules, "mcp", None)
        monkeypatch.setenv("YM_BO_CHAT_MCP_SERVER", str(bad))
        msgs, bodies = _summon(p, mod, llm, "gemini", admin=True)
        assert "tools" not in bodies[0] and "불러오지 못했습니다" in mod.bomcp.error()
    finally:
        llm.stop()
