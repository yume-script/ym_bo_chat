# -*- coding: utf-8 -*-
"""링크 미리 보기: 글 속 첫 주소의 제목·설명을 이 서버가 대신 읽어 온다 (그림은 가져오지 않음)

- http/https만, 공개 인터넷 주소만 (내부망·localhost·사설 IP는 거절, 옮겨 가기도 한 번씩 확인)
- HTML만, 앞 256KB만 읽고 5초 안에. 결과는 1시간 기억 (최대 300개)
"""
import collections
import html
import ipaddress
import re
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

TIMEOUT = 5
READ_MAX = 256 * 1024
TTL = 3600
CACHE_MAX = 300
UA = "Mozilla/5.0 (compatible; BookOasis-ym_bo_chat link preview)"
_cache = collections.OrderedDict()
_lock = threading.Lock()


class Blocked(Exception):
    pass


def _public(host):
    """호스트의 모든 주소가 공개 인터넷 주소인가"""
    try:
        infos = socket.getaddrinfo(host, None)
    except (OSError, UnicodeError):
        return False
    if not infos:
        return False
    for info in infos:
        try:
            ip = ipaddress.ip_address(info[4][0].split("%")[0])
        except ValueError:
            return False
        if not ip.is_global or ip.is_multicast:
            return False
    return True


def check_url(url):
    u = urllib.parse.urlsplit(str(url or "").strip())
    if u.scheme not in ("http", "https") or not u.hostname or u.username or u.password:
        raise Blocked("http/https 주소만")
    if u.port not in (None, 80, 443, 8080, 8443):
        raise Blocked("쓸 수 없는 포트")
    if not _public(u.hostname):
        raise Blocked("내부 주소")
    return u.geturl()


class _Redirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check_url(newurl)   # 옮겨 간 곳도 공개 주소여야
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_opener = urllib.request.build_opener(_Redirect)
_META = re.compile(r"<meta\s[^>]*>", re.I)
_ATTR = re.compile(r"""([a-zA-Z:_-]+)\s*=\s*("([^"]*)"|'([^']*)'|([^\s>]+))""")
_TITLE = re.compile(r"<title[^>]*>(.*?)</title>", re.I | re.S)
_SPACE = re.compile(r"\s+")


def _clean(s, n):
    s = _SPACE.sub(" ", html.unescape(s or "")).strip()
    return s[:n - 1] + "…" if len(s) > n else s


def parse(page, url):
    meta = {}
    for tag in _META.findall(page):
        a = {m.group(1).lower(): (m.group(3) if m.group(3) is not None else m.group(4) if m.group(4) is not None else m.group(5))
             for m in _ATTR.finditer(tag)}
        k = (a.get("property") or a.get("name") or "").lower()
        if k and a.get("content") and k not in meta:
            meta[k] = a["content"]
    t = _TITLE.search(page)
    title = meta.get("og:title") or meta.get("twitter:title") or (t.group(1) if t else "")
    desc = meta.get("og:description") or meta.get("twitter:description") or meta.get("description") or ""
    site = meta.get("og:site_name") or urllib.parse.urlsplit(url).hostname or ""
    return {"url": url, "title": _clean(title, 120), "desc": _clean(desc, 200), "site": _clean(site, 60)}


def preview(url):
    url = str(url or "").strip()[:1000]
    now = time.time()
    with _lock:
        hit = _cache.get(url)
        if hit and now - hit[0] < TTL:
            return hit[1]
    try:
        safe = check_url(url)
        req = urllib.request.Request(safe, headers={"User-Agent": UA, "Accept": "text/html,application/xhtml+xml", "Accept-Language": "ko,en;q=0.8"})
        with _opener.open(req, timeout=TIMEOUT) as r:
            if "html" not in (r.headers.get("Content-Type") or "").lower():
                out = None
            else:
                raw = r.read(READ_MAX)
                cs = r.headers.get_content_charset() or "utf-8"
                m = re.search(rb"<meta[^>]+charset=[\"']?([\w-]+)", raw[:4096], re.I)
                if m:
                    cs = m.group(1).decode("ascii", "replace")
                try:
                    page = raw.decode(cs, "replace")
                except LookupError:
                    page = raw.decode("utf-8", "replace")
                out = parse(page, r.geturl())
                if not out["title"]:
                    out = None
    except (Blocked, urllib.error.URLError, OSError, ValueError):
        out = None
    with _lock:
        _cache[url] = (now, out)
        _cache.move_to_end(url)
        while len(_cache) > CACHE_MAX:
            _cache.popitem(last=False)
    return out
