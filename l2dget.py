# -*- coding: utf-8 -*-
"""📚 도우미 Live2D 모델 받기 (기본 히요리 말고는 플러그인에 넣지 않고, 관리자가 환경설정에서 받는다).

플러그인 업데이트가 저장소를 통째로 받으므로 모델 원본을 모두 넣으면 너무 크다. 그래서 저장소의
live2d/<모델>/ 에는 meta.json (이름·크기·받을 곳 source) 과 model3.json (쓰는 파일 목록) 만 두고,
받은 파일은 데이터 폴더 (plugins/data/ym_bo_chat/live2d/<모델>/) 에 둔다 - 플러그인을 업데이트해도 남는다.

받을 곳 (meta.json source, 저장소에 적힌 것만):
- {"raw": 파일 하나씩 받을 주소 앞부분} - BO 채팅 GitHub 저장소의 live2d-models 브랜치
  (https://raw.githubusercontent.com/yume-script/ym_bo_chat/live2d-models/<모델>/). 지금 모델은 모두 이것.
- {"zip": zip 주소, "dir": zip 안 폴더} - zip 을 통째로 받아 model3.json 에 적힌 파일만 꺼낸다
  (같은 zip 을 쓰는 모델은 한 번에). 지금은 쓰지 않지만 받을 곳을 바꿀 때를 위해 남겨 둔다
"""
import json
import logging
import os
import shutil
import tempfile
import threading
import time
import urllib.parse
import urllib.request
import zipfile

log = logging.getLogger(__name__)

HOSTS = ("raw.githubusercontent.com",)   # 받을 수 있는 곳
PATH_PREFIX = "/yume-script/ym_bo_chat/"   # 그중 BO 채팅 저장소만
SCHEMES = ("https",)
ZIP_MAX = 300 * 1024 * 1024
FILE_MAX = 40 * 1024 * 1024
TIMEOUT = 60      # 한 번 읽기 (전체 시간이 아님)
UA = "Mozilla/5.0 (BookOasis ym_bo_chat)"

_LOCK = threading.Lock()
_JOBS = {}        # 모델 → {"state": "wait"|"get"|"error", "error": str, "done": 받은 바이트, "at": 시각}
_WORKER = None
_QUEUE = []


def status():
    with _LOCK:
        return {m: dict(j) for m, j in _JOBS.items()}


def _check_url(url):
    u = urllib.parse.urlparse(url)
    if u.scheme not in SCHEMES or u.hostname not in HOSTS or not u.path.startswith(PATH_PREFIX):
        raise ValueError("받을 수 없는 주소: %s" % url)
    return url


def _open(url):
    req = urllib.request.Request(_check_url(url), headers={"User-Agent": UA})
    return urllib.request.urlopen(req, timeout=TIMEOUT)


def _copy(resp, out, limit, model):
    n = 0
    while True:
        chunk = resp.read(256 * 1024)
        if not chunk:
            return n
        n += len(chunk)
        if n > limit:
            raise ValueError("파일이 너무 큽니다.")
        out.write(chunk)
        with _LOCK:
            if model in _JOBS:
                _JOBS[model]["done"] = _JOBS[model].get("done", 0) + len(chunk)


def _safe(path):
    p = str(path or "").replace("\\", "/")
    if not p or p.startswith("/") or ".." in p.split("/"):
        raise ValueError("잘못된 파일 이름: %s" % path)
    return p


def _put(dest, rel, data_or_src):
    path = os.path.join(dest, *_safe(rel).split("/"))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        if isinstance(data_or_src, bytes):
            f.write(data_or_src)
        else:
            shutil.copyfileobj(data_or_src, f)


def _finish(final, tmp):
    old = final + ".old"
    shutil.rmtree(old, ignore_errors=True)
    if os.path.isdir(final):
        os.replace(final, old)
    os.replace(tmp, final)
    shutil.rmtree(old, ignore_errors=True)


def install_zip(url, models, data_root, workdir):
    """models: [(모델, zip 안 폴더, [파일...])] - zip 을 한 번 받아 모델마다 꺼낸다"""
    first = models[0][0]
    fd, zpath = tempfile.mkstemp(suffix=".zip", dir=workdir)
    try:
        with os.fdopen(fd, "wb") as out, _open(url) as resp:
            _copy(resp, out, ZIP_MAX, first)
        with zipfile.ZipFile(zpath) as z:
            names = set(z.namelist())
            for model, base, files in models:
                missing = [f for f in files if base + f not in names]
                if missing:
                    raise ValueError("%s: zip 에 없는 파일 %s" % (model, missing[0]))
                tmp = tempfile.mkdtemp(prefix=model + ".", dir=data_root)
                try:
                    for f in files:
                        info = z.getinfo(base + f)
                        if info.file_size > FILE_MAX:
                            raise ValueError("파일이 너무 큽니다: %s" % f)
                        with z.open(info) as src:
                            _put(tmp, f, src)
                    _finish(os.path.join(data_root, model), tmp)
                except BaseException:
                    shutil.rmtree(tmp, ignore_errors=True)
                    raise
    finally:
        try:
            os.remove(zpath)
        except OSError:
            pass


def install_raw(base, model, files, data_root):
    tmp = tempfile.mkdtemp(prefix=model + ".", dir=data_root)
    try:
        for f in files:
            url = base + "/".join(urllib.parse.quote(x) for x in _safe(f).split("/"))
            path = os.path.join(tmp, *f.split("/"))
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "wb") as out, _open(url) as resp:
                _copy(resp, out, FILE_MAX, model)
        _finish(os.path.join(data_root, model), tmp)
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise


def request(models, plan, data_root):
    """models 를 받기 줄에 넣는다. plan(모델) → (source, files) | None. 이미 받는 중이면 그대로"""
    global _WORKER
    added = []
    with _LOCK:
        for m in models:
            j = _JOBS.get(m)
            if j and j["state"] in ("wait", "get"):
                continue
            _JOBS[m] = {"state": "wait", "error": "", "done": 0, "at": time.time()}
            _QUEUE.append(m)
            added.append(m)
        if _QUEUE and not (_WORKER and _WORKER.is_alive()):
            _WORKER = threading.Thread(target=_run, args=(plan, data_root), name="ybc-l2dget", daemon=True)
            _WORKER.start()
    return added


def _run(plan, data_root):
    while True:
        with _LOCK:
            if not _QUEUE:
                return
            model = _QUEUE.pop(0)
            p = plan(model)
            group = [model]
            if p and "zip" in p[0]:   # 같은 zip 을 기다리는 다른 모델도 함께
                for other in list(_QUEUE):
                    q = plan(other)
                    if q and q[0].get("zip") == p[0]["zip"]:
                        _QUEUE.remove(other)
                        group.append(other)
            for m in group:
                _JOBS[m].update(state="get", at=time.time())
        try:
            if not p:
                raise ValueError("받을 곳이 적혀 있지 않습니다.")
            os.makedirs(data_root, exist_ok=True)
            src = p[0]
            if "zip" in src:
                install_zip(src["zip"], [(m, plan(m)[0]["dir"], plan(m)[1]) for m in group], data_root, data_root)
            else:
                install_raw(src["raw"], model, p[1], data_root)
            with _LOCK:
                for m in group:
                    _JOBS.pop(m, None)
            log.info("[ym_bo_chat] Live2D 모델 받음: %s", ", ".join(group))
        except Exception as e:
            log.warning("[ym_bo_chat] Live2D 모델을 받지 못함 (%s): %s", ", ".join(group), e)
            with _LOCK:
                for m in group:
                    _JOBS[m] = {"state": "error", "error": str(e)[:200], "done": 0, "at": time.time()}
