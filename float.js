// BO 채팅 떠 있는 창 - watch.js가 new Function('pluginId', 'html', 'css', 'live2d', 이 파일)로 한 번 실행한다.
// live2d: 서버 설정의 📚 도우미 캐릭터 ({model, ver, files, model3, meta, credit} 또는 null) → 📚 단추 대신 움직이는 캐릭터.
// 오른쪽 아래 📚 단추 → 작은 창: 🏠 개인서버 방(독서도우미를 부를 수 있음)과 전체 방에서 바로 대화 (채팅 탭과 같은 대화).
// 어느 메뉴에 있든 떠 있고, 채팅 탭을 보고 있을 때는 숨는다. 창을 열었을 때만 글을 받는다.
(function () {
  if (window.__ybcFloat) return;
  var host = document.createElement('div');
  host.id = 'ybc-float';
  host.style.cssText = 'position:fixed;right:18px;bottom:18px;z-index:1000000;';
  var shadow = host.attachShadow({ mode: 'open' });
  shadow.innerHTML = '<style>' + css + '</style>' + html;
  document.body.appendChild(host);
  var card = shadow.querySelector('.ybf-panel'), fab = shadow.querySelector('.ybf-fab'), fabBadge = shadow.querySelector('.ybf-badge');
  var avatar = shadow.querySelector('.ybf-avatar'), sayEl = shadow.querySelector('.ybf-say'), creditEl = shadow.querySelector('.ybf-credit'), L2D = null;
  var $ = function (s) { return card.querySelector(s); };
  var listEl = $('.ybw-list'), countEl = $('.ybw-count'), roomsEl = $('.ybw-rooms'), input = $('.ybw-input'), sendBtn = $('.ybw-send');
  var typingEl = $('.ybw-typing'), noteEl = $('.ybw-note'), botBtn = $('.ybw-bot');
  var S = null, room = '', last = 0, timer = null, busy = false, gen = 0;
  var LOCAL = '@local';
  function call(action, ctx) {
    return fetch('/api/media/context-menu/book/plugins/action', {
      method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ type: 'general', plugin_id: pluginId, action_id: action, context: ctx || {} })
    }).then(function (r) { return r.json(); }).then(function (d) { return (d && d.success && d.r) || { ok: false, error: (d && d.error) || '응답 없음' }; });
  }
  function el(tag, cls, text) { var e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; }
  function note(t) { noteEl.hidden = !t; noteEl.textContent = t || ''; }
  function empty(t) { listEl.textContent = ''; listEl.appendChild(el('div', 'ybw-empty', t)); }
  function textOf(m) {
    var t = m.text || '';
    if (m.book) t = '📚 ' + m.book.t + (m.book.a ? ' - ' + m.book.a : '') + (t ? '\n' + t : '');
    if (m.img) t = '📷 사진' + (t ? '\n' + t : '');
    return t.replace(/\*\*([^*\n]+)\*\*/g, '$1').replace(/`([^`\n]+)`/g, '$1');
  }
  function draw(m) {
    if (listEl.querySelector('[data-id="' + m.id + '"]')) return;
    var own = m.own != null ? m.own : (m.mine && S && m.nick === S.nick);
    var box = el('div', 'ybw-msg' + (own ? ' mine' : '') + (m.bot ? ' bot' : '') +
      (S && S.nick && !own && (m.text || '').indexOf('@' + S.nick) >= 0 ? ' mention' : ''));
    box.dataset.id = m.id;
    var who = el('span', 'ybw-who', (m.bot ? '📚 ' : '') + m.nick + (m.server && !m.bot && !own ? '@' + m.server : ''));
    if (m.bot) who.appendChild(el('span', 'ybw-tag', 'AI'));
    box.appendChild(who);
    box.appendChild(el('div', 'ybw-text', textOf(m)));
    var after = null;
    listEl.querySelectorAll('.ybw-msg').forEach(function (x) { if (!after && +x.dataset.id > m.id) after = x; });
    listEl.insertBefore(box, after);
  }
  function react(msgs, sent) {   // 캐릭터: 도우미가 답하면 기뻐하고, 나를 부르면 놀란다
    if (!L2D || sent || !loadedOnce) return;
    msgs.forEach(function (m) {
      if (m.bot) L2D.act('joy', m.text);
      else if (S && S.nick && !m.own && (m.text || '').indexOf('@' + S.nick) >= 0) L2D.act('shock');
    });
  }
  var loadedOnce = false;
  function show(msgs, sent) {
    if (msgs && msgs.length) react(msgs, sent);
    if (!msgs || !msgs.length) { if (!listEl.querySelector('.ybw-msg')) empty(room === LOCAL && S && S.bot_ready ? '아직 글이 없어요. 📚를 눌러 ' + S.bot + '를 불러 보세요!' : '아직 글이 없습니다.'); return; }
    var stick = listEl.scrollHeight - listEl.scrollTop - listEl.clientHeight < 40;
    var e = listEl.querySelector('.ybw-empty'); if (e) e.remove();
    msgs.forEach(function (m) { draw(m); if (!sent && m.id > last) last = m.id; });
    var extra = listEl.querySelectorAll('.ybw-msg');
    for (var i = 0; i < extra.length - 60; i++) extra[i].remove();   // 작은 창에서는 최근 60개만
    if (stick || sent) listEl.scrollTop = listEl.scrollHeight;
    seen();
  }
  function opened() { return host.isConnected && !card.hidden && host.style.display !== 'none'; }
  function seen() {   // 창에서 보고 있으면 그 방 배지를 지운다
    if (!document.hidden && opened() && window.__ybcWatch && room) {
      var top = 0; listEl.querySelectorAll('.ybw-msg').forEach(function (x) { top = Math.max(top, +x.dataset.id || 0); });
      if (top) window.__ybcWatch.seen(room, top);
    }
  }
  function prune(gone, cleared) {
    var g = {}; (gone || []).forEach(function (id) { g[id] = 1; });
    listEl.querySelectorAll('.ybw-msg').forEach(function (x) { if (g[x.dataset.id] || +x.dataset.id <= (cleared || 0)) x.remove(); });
  }
  function poll() {
    clearTimeout(timer);
    if (!opened()) return;   // 창을 닫았으면 멈춘다
    if (document.hidden || busy) { timer = setTimeout(poll, 2000); return; }
    var g = gen; busy = true;
    call('list', { room: room, after: last }).then(function (r) {
      if (g !== gen) return;
      if (!r.ok) { note(r.error); return; }
      note(r.error || '');
      prune(r.gone, r.cleared);
      show(r.messages);
      loadedOnce = true;
      typingEl.hidden = !r.typing;
      typingEl.textContent = r.typing ? '📚 ' + r.typing + '가 답을 쓰는 중...' : '';
    }).catch(function (e) { note('채팅을 받지 못했습니다: ' + e.message); })
      .finally(function () { busy = false; if (opened()) timer = setTimeout(poll, Math.max(3, (S && S.poll) || 3) * 1000); });
  }
  function pick(id) {
    room = id; last = 0; gen++; busy = false; loadedOnce = false;
    roomsEl.querySelectorAll('.ybw-room').forEach(function (b) { b.classList.toggle('on', b.dataset.room === id); });
    var bot = id === LOCAL && S.bot_ready && S.can_write;
    botBtn.hidden = !bot; typingEl.hidden = true;
    if (S.can_write) input.placeholder = bot ? '"@' + S.bot + '"로 ' + S.bot + '를 부를 수 있어요' : '메시지 (Enter 보내기)';
    empty('불러오는 중...');
    poll();
  }
  function send() {
    var text = input.value.trim();
    if (!text || sendBtn.disabled) return;
    if (!S.nick) { note('채팅 탭에서 먼저 대화명을 정해 주세요.'); return; }
    sendBtn.disabled = true;
    call('send', { room: room, text: text }).then(function (r) {
      if (!r.ok) { note(r.error); return; }
      note(''); input.value = '';
      if (r.message) show([r.message], true);
      if (r.message && room === LOCAL && S.bot_ready && text.indexOf('@') >= 0) setTimeout(poll, 800);   // 도우미가 답 쓰는 중을 빨리 보이게
    }).catch(function (e) { note('보내지 못했습니다: ' + e.message); })
      .finally(function () { sendBtn.disabled = !S.can_write; input.focus(); });
  }
  $('.ybw-form').addEventListener('submit', function (e) { e.preventDefault(); send(); });
  input.addEventListener('keydown', function (e) { if (e.key === 'Enter' && !e.isComposing) { e.preventDefault(); send(); } });
  botBtn.addEventListener('click', function () {
    if (input.value.indexOf('@' + S.bot) < 0) input.value = '@' + S.bot + ' ' + input.value.replace(/^\s+/, '');
    input.focus();
  });
  $('.ybw-open').addEventListener('click', function () {
    close();
    if (typeof window.selectCategory === 'function') window.selectCategory('plugin_' + pluginId);
  });
  document.addEventListener('visibilitychange', function () { if (!document.hidden && opened()) poll(); });
  shadow.querySelector('.ybf-close').addEventListener('click', function () { close(); });
  fab.addEventListener('click', function () { if (card.hidden) open(); else close(); });
  var started = false;
  function open() {
    card.hidden = false; fab.classList.add('on');
    if (!started) { started = true; start(); } else if (room) { poll(); }
    setTimeout(function () { listEl.scrollTop = listEl.scrollHeight; input.focus(); }, 0);
  }
  function close() { card.hidden = true; fab.classList.remove('on'); clearTimeout(timer); }
  avatar.addEventListener('click', function () { if (card.hidden) { open(); if (L2D) L2D.act('joy'); } else close(); });
  function homeVisible() {   // BO 채팅 홈 위젯이 보이면 홈 화면이다 (채팅 탭이 DOM에 남아 있어도 안 보는 중)
    var w = window.__ybcHomeCard;
    if (!w || !w.isConnected) return false;
    var r = w.getBoundingClientRect();
    return r.width > 0 && r.height > 0;
  }
  function chatVisible() {   // 채팅 탭을 보고 있으면 숨는다 (같은 대화가 두 번 보이지 않게)
    if (homeVisible()) return false;
    var c = document.querySelector('.ybc');
    if (!c || !c.isConnected || c.offsetParent === null) return false;
    var r = c.getBoundingClientRect();
    return r.width > 0 && r.height > 0 && r.bottom > 0 && r.right > 0 && r.top < innerHeight && r.left < innerWidth &&
      getComputedStyle(c).visibility !== 'hidden';
  }
  // 다른 플러그인의 오른쪽 아래 마스코트(3D 서재 독서도우미 등)와 겹치지 않게 그 왼쪽으로 비킨다
  var OTHERS = ['#ym_reading-mate-mascot'];
  function dodge() {
    var right = 18;
    OTHERS.forEach(function (sel) {
      var o = document.querySelector(sel);
      if (!o || o === host || !o.getClientRects().length || getComputedStyle(o).visibility === 'hidden') return;   // 고정 위치라 offsetParent는 늘 null
      var r = o.getBoundingClientRect();
      if (r.width && r.height && r.bottom > innerHeight - 260 && r.right > innerWidth - 260) right = Math.max(right, innerWidth - r.left + 12);
    });
    var v = Math.min(right, Math.max(18, innerWidth - 200)) + 'px';
    if (host.style.right !== v) host.style.right = v;
  }
  dodge();
  window.addEventListener('resize', dodge);
  setInterval(function () {
    dodge();
    var hide = chatVisible();
    if (hide && host.style.display !== 'none') { host.style.display = 'none'; clearTimeout(timer); if (L2D) L2D.pause(true); }
    else if (!hide && host.style.display === 'none') { host.style.display = ''; if (opened()) poll(); if (L2D) L2D.pause(false); }
  }, 1000);

  // 새 글 배지 (다른 방 포함) - 📚 단추와 창 머리에
  function badge(r, count) {
    var t = count > 99 ? '99+' : String(count);
    countEl.hidden = !count; countEl.textContent = '새 글 ' + t;
    fabBadge.hidden = !count; fabBadge.textContent = t;
    heard(r);
  }
  var heardTop = null;   // 창을 닫아 두었을 때: 새 글 감시가 알려 준 도우미 답·나를 부른 글에 캐릭터가 반응
  function heard(r) {
    var pv = (r && r.preview) || [], fresh = [];
    if (heardTop === null) { heardTop = {}; pv.forEach(function (m) { heardTop[m.room] = Math.max(heardTop[m.room] || 0, m.id); }); return; }
    pv.forEach(function (m) { if (m.id > (heardTop[m.room] || 0)) { fresh.push(m); heardTop[m.room] = m.id; } });
    if (!L2D || !card.hidden || host.style.display === 'none') return;
    var bot = fresh.filter(function (m) { return m.bot; }).pop(), ask = fresh.filter(function (m) { return m.mention && !m.own; }).pop();
    if (bot) L2D.act('joy', bot.text);
    else if (ask) L2D.act('shock', '📣 ' + ask.nick + '님이 불렀어요: ' + ask.text);
  }
  window.__ybcFloat = { open: open, close: close, live2d: function () { return L2D; },
    why: function () { return host.isConnected ? (host.style.display === 'none' ? '채팅 탭이 보인다고 판단해 숨김' : '') : '화면에서 지워짐'; } };
  if (window.__ybcWatch) { window.__ybcWatch.onChange(badge); window.__ybcWatch.refresh(); }

  function start() { call('state').then(function (r) {
    if (!r.ok) { empty(r.error || '채팅을 불러오지 못했습니다.'); return; }
    S = r;
    if (!r.enabled) { empty('채팅이 꺼져 있습니다.'); input.disabled = sendBtn.disabled = true; return; }
    if (!r.can_write) { input.disabled = sendBtn.disabled = true; input.placeholder = '읽기만 할 수 있습니다'; }
    input.maxLength = r.max_len || 300;
    var rooms = (r.rooms || []).slice().sort(function (a, b) { return (b.local ? 1 : 0) - (a.local ? 1 : 0); });   // 🏠 방 먼저
    rooms.forEach(function (x) {
      var b = el('button', 'ybw-room', x.title); b.type = 'button'; b.dataset.room = x.id;
      b.onclick = function () { if (room !== x.id) pick(x.id); };
      roomsEl.appendChild(b);
    });
    botBtn.title = r.bot + ' 부르기';
    if (rooms.length) pick(rooms[0].id);
  }).catch(function (e) { started = false; empty('채팅을 불러오지 못했습니다: ' + e.message); }); }

  // ── 📚 도우미 캐릭터 (Live2D) ──
  // 그리는 라이브러리·모델 파일은 플러그인에 내장 (못 받으면 라이브러리만 공식 주소·jsDelivr에서).
  // 모델 파일은 플러그인 동작(live2d_file)으로 받아 브라우저 Cache Storage에 버전별로 둔다. 무엇이든 실패하면 📚 단추 그대로.
  // 그리는 라이브러리: 플러그인에 내장된 것(live2d_lib)을 먼저 쓰고, 못 받으면 공식 주소·jsDelivr에서 받는다
  var LIBS = [
    { name: 'live2dcubismcore.min.js', src: 'https://cubism.live2d.com/sdk-web/cubismcore/live2dcubismcore.min.js', has: function () { return !!window.Live2DCubismCore; } },
    { name: 'pixi.min.js', src: 'https://cdn.jsdelivr.net/npm/pixi.js@6.5.9/dist/browser/pixi.min.js', has: function () { return !!window.PIXI; } },
    { name: 'cubism4.min.js', src: 'https://cdn.jsdelivr.net/npm/pixi-live2d-display@0.4.0/dist/cubism4.min.js', has: function () { return !!(window.PIXI && window.PIXI.live2d); } }
  ];
  var LIBVER = 'core-pixi6.5.9-l2d0.4.0';
  function fromCdn(lib) {
    return new Promise(function (ok, bad) {
      var old = document.querySelector('script[src="' + lib.src + '"]');   // 다른 플러그인이 이미 부르는 중이면 기다린다
      var s = old || document.createElement('script');
      var t = setTimeout(function () { bad(new Error('시간 초과: ' + lib.src)); }, 20000);
      s.addEventListener('load', function () { clearTimeout(t); ok(); });
      s.addEventListener('error', function () { clearTimeout(t); bad(new Error('불러오기 실패: ' + lib.src)); });
      if (!old) { s.src = lib.src; s.async = false; document.head.appendChild(s); }
      else if (lib.has()) { clearTimeout(t); ok(); }
    });
  }
  function script(lib, info) {
    if (lib.has()) return Promise.resolve();
    var key = location.origin + '/__ybc_live2d/lib/' + LIBVER + '/' + lib.name;
    var store = window.caches && window.isSecureContext ? caches.open('ybc-live2d') : Promise.reject();
    return store.then(function (c) { return c.match(key).then(function (hit) { return hit ? hit.text() : Promise.reject(); }); })
      .catch(function () {
        return call('live2d_lib', { name: lib.name }).then(function (r) {
          if (!r.ok || !r.js) throw new Error(r.error || lib.name);
          if (window.caches && window.isSecureContext) caches.open('ybc-live2d').then(function (c) { return c.put(key, new Response(r.js)); }).catch(function () {});
          return r.js;
        });
      })
      .then(function (js) {
        if (lib.has()) return;
        (0, eval)(js);   // 전역에서 실행 (window.Live2DCubismCore / PIXI / PIXI.live2d)
        if (!lib.has()) throw new Error(lib.name);
      })
      .catch(function () { return lib.has() ? null : fromCdn(lib); });
  }
  function mime(path) {
    return /\.png$/.test(path) ? 'image/png' : /\.json$/.test(path) ? 'application/json' : 'application/octet-stream';
  }
  function file(info, path) {   // → Blob (캐시 먼저)
    var key = location.origin + '/__ybc_live2d/' + info.model + '/' + info.ver + '/' + path;
    var store = window.caches && window.isSecureContext ? caches.open('ybc-live2d') : Promise.reject();
    return store.then(function (c) {
      return c.match(key).then(function (hit) { return hit ? hit.blob() : Promise.reject(); });
    }).catch(function () {
      return call('live2d_file', { model: info.model, path: path }).then(function (r) {
        if (!r.ok || !r.b64) throw new Error(r.error || path);
        var bin = atob(r.b64), buf = new Uint8Array(bin.length);
        for (var i = 0; i < bin.length; i++) buf[i] = bin.charCodeAt(i);
        var blob = new Blob([buf], { type: mime(path) });
        if (window.caches && window.isSecureContext) caches.open('ybc-live2d').then(function (c) { return c.put(key, new Response(blob)); }).catch(function () {});
        return blob;
      });
    });
  }
  function oldCaches(info) {   // 다른 버전 캐시는 지운다
    if (!window.caches || !window.isSecureContext) return;
    caches.open('ybc-live2d').then(function (c) {
      return c.keys().then(function (ks) {
        ks.forEach(function (k) {   // 같은 모델의 옛 버전만 (다른 캐릭터 캐시는 남겨 다시 고를 때 빠르게)
          if (k.url.indexOf('/__ybc_live2d/' + info.model + '/') >= 0 && k.url.indexOf('/' + info.ver + '/') < 0) c.delete(k);
        });
      });
    }).catch(function () {});
  }
  function startLive2D(info) {
    var meta = info.meta || {}, urls = {};
    return LIBS.reduce(function (p, lib) { return p.then(function () { return script(lib, info); }); }, Promise.resolve())
      .then(function () { return Promise.all(info.files.map(function (p) { return file(info, p).then(function (b) { urls[p] = URL.createObjectURL(b); }); })); })
      .then(function () {
        // 설정(model3.json)의 상대 경로는 그대로 두고, 읽을 때 받은 Blob 주소로 바꾼다
        var json = JSON.parse(JSON.stringify(info.model3));
        json.url = location.origin + '/__ybc_live2d/' + info.model + '/model3.json';
        var settings = new window.PIXI.live2d.Cubism4ModelSettings(json);
        settings.resolveURL = function (p) { return urls[p] || p; };
        var groups = (info.model3.FileReferences || {}).Motions || {};
        var exps = ((info.model3.FileReferences || {}).Expressions || []).map(function (e) { return e.Name; });
        var old = shadow.querySelector('.ybf-l2d'), canvas = document.createElement('canvas'), W = 170, H = 230;
        canvas.className = 'ybf-l2d';
        if (old) old.replaceWith(canvas); else avatar.insertBefore(canvas, avatar.firstChild);
        var app = new window.PIXI.Application({ view: canvas, width: W, height: H, backgroundAlpha: 0, antialias: true,
          resolution: Math.min(2, window.devicePixelRatio || 1), autoDensity: true });
        var mySeq = l2dSeq;
        return window.PIXI.live2d.Live2DModel.from(settings, { autoInteract: false }).then(function (model) {
          if (mySeq !== l2dSeq) { app.destroy(true, { children: true }); return; }   // 그 사이 다른 캐릭터를 골랐다
          var fit = meta.fit || {}, z = fit.zoom || 1;
          var sc = Math.min(W / model.width, H / model.height) * z;
          model.scale.set(sc);
          model.x = (W - model.width) / 2;
          model.y = fit.top != null ? 6 - fit.top * model.height : (H - model.height) / 2;   // top: 위에서 얼마나 잘라 보일지 (몸 높이 비율)
          app.stage.addChild(model);
          model.on('hit', function () {});
          var sayTimer = null, exTimer = null, P = window.PIXI.live2d.MotionPriority;
          L2D = {
            model: model, app: app, canvas: canvas, urls: urls,
            act: function (kind, text) {   // kind: 'joy' | 'shock' → meta.json의 모션 무리·표정
              var how = meta[kind] || {};
              try {
                if (how.motion && groups[how.motion]) model.motion(how.motion, undefined, P ? P.FORCE : 3);
                if (how.exp && exps.indexOf(how.exp) >= 0) {
                  model.expression(how.exp);
                  clearTimeout(exTimer);
                  exTimer = setTimeout(function () {
                    try { model.internalModel.motionManager.expressionManager.resetExpression(); } catch (e) { /* 무시 */ }
                  }, 4000);
                }
              } catch (e) { /* 모션이 없으면 무시 */ }
              if (text && card.hidden) {   // 창을 닫아 두었으면 말풍선으로 살짝
                sayEl.textContent = text.length > 70 ? text.slice(0, 70) + '…' : text;
                sayEl.hidden = false;
                clearTimeout(sayTimer);
                sayTimer = setTimeout(function () { sayEl.hidden = true; }, 7000);
              }
            },
            pause: function (on) { if (on) app.stop(); else app.start(); }
          };
          avatar.hidden = false; fab.hidden = true;
          avatar.title = '📚 ' + (meta.name || '') + ' · 독서도우미' + (info.credit ? '\n' + info.credit : '');
          creditEl.textContent = info.credit || ''; creditEl.hidden = !info.credit;
          avatar.appendChild(fabBadge);
          host.classList.add('l2d');
          oldCaches(info);
        });
      });
  }
  window.addEventListener('pointermove', function (e) {   // 시선이 마우스를 따라온다
    if (!L2D || host.style.display === 'none') return;
    var r = L2D.canvas.getBoundingClientRect();
    L2D.model.focus(e.clientX - r.left, e.clientY - r.top);
  }, { passive: true });
  var l2dSeq = 0;
  function stopLive2D() {   // 캐릭터를 내리고 📚 단추로
    l2dSeq++;
    if (L2D) {
      try { L2D.app.destroy(true, { children: true, texture: true, baseTexture: true }); } catch (e) { /* 무시 */ }
      Object.keys(L2D.urls || {}).forEach(function (k) { URL.revokeObjectURL(L2D.urls[k]); });
      L2D = null;
    }
    avatar.hidden = true; fab.hidden = false; fab.appendChild(fabBadge);
    host.classList.remove('l2d'); creditEl.hidden = true; sayEl.hidden = true;
  }
  function useLive2D(info) {
    stopLive2D();
    if (!(info && info.model3 && info.files && window.WebGLRenderingContext)) return Promise.resolve(false);
    var seq = l2dSeq;
    return startLive2D(info).then(function () { return seq === l2dSeq && !!L2D; }).catch(function (e) {
      if (window.console) console.warn('[BO 채팅] 📚 도우미 캐릭터를 띄우지 못했습니다:', e && e.message);
      if (seq === l2dSeq) stopLive2D();
      return false;
    });
  }

  // 🎭 캐릭터 고르기 (사람마다, 서버에 저장)
  var chrBtn = shadow.querySelector('.ybf-chr'), pickEl = shadow.querySelector('.ybf-pick'),
    pickList = shadow.querySelector('.ybf-pick-list'), pickNote = shadow.querySelector('.ybf-pick-note');
  var CH = null;
  function drawPick() {
    pickList.textContent = '';
    if (!CH) return;
    var items = [{ id: '', name: '기본 (' + CH.default_name + ')' }].concat(CH.list).concat([{ id: 'off', name: '📚 단추만' }]);
    items.forEach(function (x) {
      var b = el('button', x.id === CH.mine ? 'on' : '', x.name); b.type = 'button';
      b.onclick = function () { pick2d(x.id); };
      pickList.appendChild(b);
    });
  }
  function pick2d(id) {
    if (CH && id === CH.mine) return;
    pickList.querySelectorAll('button').forEach(function (b) { b.disabled = true; });
    pickNote.textContent = '바꾸는 중...';
    call('live2d_set', { model: id }).then(function (r) {
      if (!r.ok) throw new Error(r.error || '바꾸지 못했습니다');
      CH = r.characters; drawPick();
      return useLive2D(r.live2d).then(function (ok) {
        pickNote.textContent = r.live2d && !ok ? '캐릭터를 띄우지 못해 📚 단추로 보여요' : '';
        if (ok && L2D) L2D.act('joy');
      });
    }).catch(function (e) { pickNote.textContent = e.message; drawPick(); });
  }
  chrBtn.addEventListener('click', function () {
    pickEl.hidden = !pickEl.hidden; chrBtn.classList.toggle('on', !pickEl.hidden);
    if (!pickEl.hidden && !CH) call('characters').then(function (r) { if (r.ok) { CH = r.characters; drawPick(); } });
  });
  call('characters').then(function (r) {
    if (r.ok && r.characters && r.characters.list && r.characters.list.length) { CH = r.characters; chrBtn.hidden = false; drawPick(); }
  }).catch(function () {});

  useLive2D(live2d);
})();
