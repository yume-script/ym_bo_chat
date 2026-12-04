# -*- coding: utf-8 -*-
import ast
import json
import os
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
    assert st["ok"] and st["rooms"] == ["전체", "만화"] and st["admin"] and st["can_write"]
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
    assert len(relay.calls) == n + 1 and relay.calls[-1][2]["filter_value"] == "전체"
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
    assert fakecore.act(p, "state")["rooms"] == ["profile"]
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
    u = fakecore.act(p, "unread", {"after": 0})
    assert u["count"] == 2 and u["rooms"] == {"전체": 1, "만화": 1} and u["latest"] == 3 and u["me"] == "admin"
    assert [m["nick"] for m in u["preview"]] == ["관리자", "철수", "철수"] and len(u["preview"][-1]["text"]) == 80
    assert fakecore.act(p, "unread", {"after": 2})["count"] == 1
    assert fakecore.act(p, "unread", {"after": 3})["count"] == 0
    # 같은 서버의 다른 사람이 쓴 글은 새 글로 센다
    fakecore.SESSION.update(username="kim", role="user")
    fakecore.act(p, "nick", {"nick": "김씨"})
    assert fakecore.act(p, "unread", {"after": 0})["count"] == 3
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
    assert fakecore.act(p, "unread", {"after": 0})["rooms"]["전체"] == 0
    # 청소 뒤 새 글은 보인다
    relay.add("o", {"room": "전체", "nick": "철수", "text": "청소 뒤", "server": "b.net"})
    p.hub().fetch("전체")
    assert [m["text"] for m in fakecore.act(p, "list", {"room": "전체"})["messages"]] == ["청소 뒤"]
    # 내 서버 글은 릴레이에서도 (다른 방·프로필·남의 글은 그대로)
    fakecore.act(p, "send", {"room": "전체", "text": "내 글2"})
    r = fakecore.act(p, "clear", {"room": "전체", "delete_own": True})
    assert r["deleted"] == 2
    assert sorted(x["text"] for x in relay.rows if x["room"] != "@profile") == ["남의 글", "다른 방", "청소 뒤"]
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
    assert fakecore.act(pb, "unread", {"after": 0})["preview"][-1]["text"].startswith("📷")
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
