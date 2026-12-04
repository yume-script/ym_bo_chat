# -*- coding: utf-8 -*-
"""책 카드: 내 서재의 책을 채팅에 카드로 올리고, 받은 쪽은 자기 서재에 같은 책이 있는지 찾는다

- 카드에는 책 정보만 (제목·저자·출판사·연도·ISBN·짧은 소개 + 작게 줄인 표지 그림 열쇠). 책 파일·주소는 넣지 않는다.
- 릴레이 글에는 '[[book:base64url(JSON)]]' 표시, 🏠 방은 글에 그대로 저장.
- 서재 찾기는 BookOasis 플러그인 DB 게이트웨이로 books 표를 읽는다 (사용자 서재 권한을 지킨다).
"""
import base64
import hashlib
import json
import re
import urllib.parse

MARK = re.compile(r"\[\[book:([A-Za-z0-9_-]{4,6000})\]\]")
FIELDS = {"t": 200, "a": 120, "p": 80, "y": 10, "i": 20, "s": 300, "c": 16}
ALADIN = "https://www.aladin.co.kr/search/wsearchresult.aspx?SearchTarget=All&SearchWord="
_KEY_RE = re.compile(r"^i[0-9a-f]{15}$")


def _s(v, n):
    return re.sub(r"\s+", " ", str(v or "")).strip()[:n]


def isbn_of(v):
    """ISBN 숫자만 (10자리·13자리)"""
    d = re.sub(r"[^0-9Xx]", "", str(v or "")).upper()
    return d if len(d) in (10, 13) else ""


def year_of(v):
    m = re.search(r"(1[5-9]\d\d|20\d\d)", str(v or ""))
    return m.group(1) if m else ""


def clean(card):
    """화면·다른 서버에서 온 카드를 믿을 수 있는 모양으로"""
    if not isinstance(card, dict):
        return None
    out = {k: _s(card.get(k), n) for k, n in FIELDS.items()}
    out["i"] = isbn_of(out["i"])
    out["y"] = year_of(out["y"])
    if out["c"] and not _KEY_RE.match(out["c"]):
        out["c"] = ""
    if not out["t"]:
        return None
    return {k: v for k, v in out.items() if v}


def encode(card):
    raw = json.dumps(card, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return "[[book:%s]]" % base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def decode(text):
    """글에서 책 카드를 꺼낸다 → (카드|None, 표시를 뺀 글)"""
    m = MARK.search(text or "")
    if not m:
        return None, text
    rest = MARK.sub("", text).strip()
    try:
        b = m.group(1)
        card = clean(json.loads(base64.urlsafe_b64decode(b + "=" * (-len(b) % 4)).decode("utf-8")))
    except (ValueError, TypeError):
        card = None
    return card, rest


def aladin(card):
    q = card.get("i") or " ".join(x for x in (card.get("t"), card.get("a")) if x)
    return ALADIN + urllib.parse.quote(q)


# ── 서재 ──
def _perm(user_id, role):
    if role == "admin" or not user_id:
        return "", []
    return (" AND EXISTS (SELECT 1 FROM user_category_permissions p WHERE p.library_id = books.library_id"
            " AND p.user_id = ? AND p.has_access = 1)", [user_id])


_COLS = "id, library_id, title, series_name, author, publisher, isbn, release_date, summary, cover_image"
_ALIVE = " (is_deleted IS NULL OR is_deleted = 0)"


def _cover_urls(row):
    """BookOasis 화면이 쓰는 표지 주소 후보 (시리즈 대표 → 이 책)"""
    out = []
    series, lib = str(row.get("series_name") or ""), row.get("library_id")
    if series:
        h = hashlib.md5(series.encode("utf-8")).hexdigest()
        if lib is not None:
            out.append("/covers/%s/series_%s.jpg" % (lib, h))
        out.append("/covers/series_%s.jpg" % h)
    c = str(row.get("cover_image") or "").strip()
    if c.startswith(("http://", "https://")):
        out.append(c)
    elif c and not c.startswith("/api/"):
        c = c.lstrip("/\\").split("?", 1)[0]
        if c.lower().startswith("covers/"):
            c = c[7:].lstrip("/\\")
        if c and "." in c.rsplit("/", 1)[-1]:
            out.append("/covers/" + urllib.parse.quote(c.replace("\\", "/")))
    return out


def _book(row):
    return {"id": int(row["id"]), "library_id": row.get("library_id"), "title": _s(row.get("title"), 200),
            "series": _s(row.get("series_name"), 200), "author": _s(row.get("author"), 120),
            "publisher": _s(row.get("publisher"), 80), "isbn": isbn_of(row.get("isbn")), "year": year_of(row.get("release_date")),
            "summary": _s(row.get("summary"), 300), "covers": _cover_urls(row)}


def search(gw, q, user_id, role, limit=12):
    """내 서재에서 책 찾기 (제목·시리즈·저자·ISBN)"""
    q = _s(q, 80)
    if not q:
        return []
    perm, pp = _perm(user_id, role)
    like = "%" + q.replace("\\", "").replace("%", "").replace("_", " ") + "%"
    isbn = isbn_of(q)
    if isbn:
        rows = gw.fetch_all("SELECT " + _COLS + " FROM books WHERE" + _ALIVE + " AND REPLACE(REPLACE(isbn, '-', ''), ' ', '') LIKE ?" + perm + " ORDER BY id DESC LIMIT ?",
                            ["%" + isbn + "%"] + pp + [limit])
    else:
        rows = gw.fetch_all("SELECT " + _COLS + " FROM books WHERE" + _ALIVE +
                            " AND (title LIKE ? OR series_name LIKE ? OR author LIKE ?)" + perm + " ORDER BY id DESC LIMIT ?",
                            [like, like, like] + pp + [limit * 3])
    groups = {}
    for r in rows:   # 시리즈는 한 권만 (첫 권 = 가장 작은 번호, 최근에 넣은 시리즈부터)
        key = (r.get("series_name") or "") or "#%s" % r["id"]
        if key not in groups or r["id"] < groups[key]["id"]:
            groups[key] = r
    return [_book(r) for r in list(groups.values())[:limit]]


def get(gw, book_id, user_id, role):
    perm, pp = _perm(user_id, role)
    r = gw.fetch_one("SELECT " + _COLS + " FROM books WHERE id = ? AND" + _ALIVE + perm, [int(book_id)] + pp)
    return _book(r) if r else None


def card_from(book, cover_key=""):
    return clean({"t": book["series"] or book["title"], "a": book["author"], "p": book["publisher"], "y": book["year"],
                  "i": book["isbn"], "s": book["summary"], "c": cover_key})


def find(gw, card, user_id, role):
    """받은 카드와 같은 책이 내 서재에 있나 (ISBN → 제목·저자)"""
    card = clean(card)
    if not card:
        return None
    perm, pp = _perm(user_id, role)
    rows = []
    if card.get("i"):
        rows = gw.fetch_all("SELECT " + _COLS + " FROM books WHERE" + _ALIVE + " AND REPLACE(REPLACE(isbn, '-', ''), ' ', '') LIKE ?" + perm + " ORDER BY id LIMIT 3",
                            ["%" + card["i"] + "%"] + pp)
    if not rows:
        rows = gw.fetch_all("SELECT " + _COLS + " FROM books WHERE" + _ALIVE + " AND (title = ? OR series_name = ? OR title_alias = ? OR series_alias = ?)"
                            + perm + " ORDER BY id LIMIT 10", [card["t"]] * 4 + pp)
        a = re.sub(r"\s", "", card.get("a") or "")[:6]
        if a and rows:   # 저자가 있으면 저자도 맞는 책 우선
            same = [r for r in rows if a in re.sub(r"\s", "", str(r.get("author") or ""))]
            rows = same or rows
    if not rows:
        return None
    b = _book(rows[0])
    return {"id": b["id"], "library_id": b["library_id"], "series": b["series"] or b["title"], "title": b["title"]}
