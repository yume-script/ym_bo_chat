// BO 채팅 떠 있는 창 - watch.js가 new Function('pluginId', 'html', 'css', 'live2d', 이 파일)로 한 번 실행한다.
// live2d: 서버 설정의 📚 도우미 캐릭터 ({model, ver, files, model3, meta, credit} 또는 null) → 📚 단추 대신 움직이는 캐릭터.
// 오른쪽 아래 📚 단추 → 작은 창: 🏠 개인서버 방(독서도우미를 부를 수 있음)과 전체 방에서 바로 대화 (채팅 탭과 같은 대화).
// 어느 메뉴에 있든 떠 있고, 채팅 탭을 보고 있을 때는 숨는다. 창을 열었을 때만 글을 받는다.
// 창을 닫아 두면: 새 채팅은 캐릭터 옆 말풍선으로, 작은 입력창으로 보낸 물음에 대한 독서도우미의 답도 말풍선으로 (말풍선을 누르면 채팅방).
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
  var mini = shadow.querySelector('.ybf-mini'), miniInput = shadow.querySelector('.ybf-mini-input'), miniSend = shadow.querySelector('.ybf-mini-send');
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
  fab.addEventListener('click', function () { if (dragged()) return; if (card.hidden) open(); else close(); });
  var started = false;
  function open(toRoom) {
    card.hidden = false; fab.classList.add('on'); drawMini();
    if (toRoom && started && S && room !== toRoom && roomsEl.querySelector('[data-room="' + toRoom + '"]')) { pick(toRoom); toRoom = ''; }
    if (!started) wantRoom = toRoom || '';
    if (!started) { started = true; start(); } else if (room) { poll(); }
    setTimeout(function () { listEl.scrollTop = listEl.scrollHeight; input.focus(); }, 0);
  }
  function close() { card.hidden = true; fab.classList.remove('on'); clearTimeout(timer); drawMini(); }
  avatar.addEventListener('click', function () { if (dragged()) return; if (card.hidden) { open(); if (L2D) L2D.act('joy'); } else close(); });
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
  // 폰 크기 화면(폭 600px 이하, 또는 눕힌 폰: 높이 500px 이하 + 터치)에서는 나오지 않는다
  var PHONE = window.matchMedia ? window.matchMedia('(max-width: 600px), (max-height: 500px) and (pointer: coarse)') : null;
  var COARSE = window.matchMedia ? window.matchMedia('(pointer: coarse)') : null;
  function phone() {   // 화면 폭으로, 또는 터치 기기의 화면 크기로 (모바일용 viewport 설정이 없는 페이지에서도)
    if (PHONE && PHONE.matches) return true;
    return !!(COARSE && COARSE.matches && window.screen && Math.min(screen.width, screen.height) <= 600);
  }
  // 다른 플러그인의 오른쪽 아래 마스코트(3D 서재 독서도우미 등)와 겹치지 않게 그 왼쪽으로 비킨다
  var OTHERS = ['#ym_reading-mate-mascot'];
  function dodge() {
    if (POS) return place();   // 사람이 옮겨 둔 자리가 먼저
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

  // 끌어서 옮기기: 📚 단추·캐릭터를 끌면 그 자리에 (브라우저에 기억). 화면 위·왼쪽이면 창과 말풍선은 반대쪽으로 펼친다
  var POS_KEY = 'ybc-float-pos', POS = null, drag = null, justDragged = 0;
  try { POS = JSON.parse(localStorage.getItem(POS_KEY) || 'null'); } catch (e) { POS = null; }
  if (!(POS && isFinite(POS.x) && isFinite(POS.y))) POS = null;
  function handle() { return avatar.hidden ? fab : avatar; }
  function dragged() { return Date.now() - justDragged < 400; }
  function place() {   // POS(손잡이 왼쪽 위, px)에 손잡이가 오게 host를 붙인다 - 가까운 모서리 기준
    if (!POS || host.style.display === 'none') return;
    var h = handle(), r = h.getBoundingClientRect();
    if (!r.width) return;
    var x = Math.max(0, Math.min(POS.x, innerWidth - r.width)), y = Math.max(0, Math.min(POS.y, innerHeight - r.height));
    var left = x + r.width / 2 < innerWidth / 2, top = y + r.height / 2 < innerHeight / 2;
    host.classList.toggle('left', left); host.classList.toggle('top', top);
    for (var i = 0; i < 2; i++) {   // 여백(margin) 때문에 한 번 재어 보고 맞춘다
      r = h.getBoundingClientRect();
      var hs = host.getBoundingClientRect();
      if (left) { host.style.left = (hs.left + x - r.left) + 'px'; host.style.right = ''; }
      else { host.style.right = (innerWidth - hs.right + (r.right - (x + r.width))) + 'px'; host.style.left = ''; }
      if (top) { host.style.top = (hs.top + y - r.top) + 'px'; host.style.bottom = ''; }
      else { host.style.bottom = (innerHeight - hs.bottom + (r.bottom - (y + r.height))) + 'px'; host.style.top = ''; }
    }
  }
  function unplace() {   // 처음 자리 (오른쪽 아래)
    POS = null;
    try { localStorage.removeItem(POS_KEY); } catch (e) { /* 무시 */ }
    host.classList.remove('left', 'top');
    host.style.left = host.style.top = ''; host.style.right = '18px'; host.style.bottom = '18px';
    dodge(); drawPosBtn();
  }
  function onDown(e) {
    if (e.button !== 0) return;
    var r = handle().getBoundingClientRect();
    drag = { id: e.pointerId, sx: e.clientX, sy: e.clientY, x: r.left, y: r.top, on: false, el: e.currentTarget };
  }
  function onMove(e) {
    if (!drag || e.pointerId !== drag.id) return;
    var dx = e.clientX - drag.sx, dy = e.clientY - drag.sy;
    if (!drag.on) {
      if (Math.abs(dx) + Math.abs(dy) < 6) return;   // 조금 움직인 것은 누르기
      drag.on = true; host.classList.add('drag'); sayEl.hidden = true;
      try { drag.el.setPointerCapture(drag.id); } catch (er) { /* 무시 */ }
    }
    POS = { x: Math.round(drag.x + dx), y: Math.round(drag.y + dy) };
    place();
    e.preventDefault();
  }
  function onUp(e) {
    if (!drag || e.pointerId !== drag.id) return;
    if (drag.on) {
      justDragged = Date.now(); host.classList.remove('drag');
      var r = handle().getBoundingClientRect();
      POS = { x: Math.round(r.left), y: Math.round(r.top) };
      try { localStorage.setItem(POS_KEY, JSON.stringify(POS)); } catch (er) { /* 무시 */ }
      drawPosBtn();
    }
    drag = null;
  }
  [fab, avatar].forEach(function (h) {
    h.addEventListener('pointerdown', onDown);
    h.addEventListener('dragstart', function (e) { e.preventDefault(); });
  });
  // 빨리 끌면 첫 움직임이 손잡이 밖에서 나므로 화면 전체에서 받는다
  window.addEventListener('pointermove', onMove, true);
  window.addEventListener('pointerup', onUp, true);
  window.addEventListener('pointercancel', onUp, true);
  var posBtn = shadow.querySelector('.ybf-pick-pos');
  function drawPosBtn() { posBtn.hidden = !POS; }
  posBtn.addEventListener('click', unplace);
  drawPosBtn();

  dodge();
  window.addEventListener('resize', dodge);
  function vis() {   // 채팅 탭을 보고 있거나 폰 크기 화면이면 숨긴다
    var hide = phone() || chatVisible();
    if (hide && host.style.display !== 'none') { host.style.display = 'none'; clearTimeout(timer); if (L2D) L2D.pause(true); }
    else if (!hide && host.style.display === 'none') { host.style.display = ''; if (opened()) poll(); if (L2D) L2D.pause(false); dodge(); }
  }
  setInterval(function () { dodge(); vis(); }, 1000);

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
    if (!card.hidden || host.style.display === 'none') return;
    fresh = fresh.filter(function (m) { return !m.own && !shown[m.room + ':' + m.id] && !(waiting && m.bot && m.room === waiting.room); });
    if (!fresh.length) return;
    var bot = fresh.filter(function (m) { return m.bot; }).pop(), ask = fresh.filter(function (m) { return m.mention; }).pop();
    var m = bot || ask || fresh[fresh.length - 1], more = fresh.length - 1;
    var text = (ask && !bot ? '📣 ' + m.nick + '님이 불렀어요: ' : (m.bot ? '' : m.nick + ': ')) + m.text + (more > 0 ? '\n(새 글 ' + more + '개 더)' : '');
    react1(bot ? 'joy' : ask ? 'shock' : '', text, { room: m.room, who: m.bot ? '' : (m.room_title || '') });
  }
  var shown = {};   // 말풍선으로 이미 보인 글 (작은 입력창의 답을 새 글 감시가 다시 띄우지 않게)
  function react1(kind, text, opt) {   // 캐릭터가 움직이고(있으면) 말풍선
    if (L2D && kind) L2D.act(kind, null);   // (보통 채팅은 말풍선만)
    say(text, opt);
  }
  // ── 작은 입력창: 창을 닫아 두었을 때 🏠 방으로 보낸다. 독서도우미가 있으면 그에게 묻고(@도우미를 붙여) 답을 말풍선으로 ──
  var waiting = null;   // {room, after, until, seq}
  function drawMini() {
    var ok = !!(S && S.enabled && S.can_write) && card.hidden;
    mini.hidden = !ok;
    if (ok) {
      var bot = miniRoom() === LOCAL && S.bot_ready;
      miniInput.placeholder = bot ? S.bot + '에게 물어보기' : '메시지 (Enter 보내기)';
      miniInput.maxLength = S.max_len || 300;
    }
  }
  function miniRoom() {   // 🏠 개인서버 방이 있으면 거기, 없으면 첫 방
    var rs = (S && S.rooms) || [];
    return rs.some(function (x) { return x.id === LOCAL; }) ? LOCAL : (rs[0] && rs[0].id) || '';
  }
  function miniSendIt() {
    var text = miniInput.value.trim();
    if (!text || miniSend.disabled || !S) return;
    if (!S.nick) { say('채팅방에서 먼저 대화명을 정해 주세요.', { room: miniRoom() }); return; }
    var to = miniRoom(), bot = to === LOCAL && S.bot_ready;
    if (bot && text.indexOf('@') < 0) text = '@' + S.bot + ' ' + text;   // 작은 입력창은 도우미에게 묻는 곳
    miniSend.disabled = true;
    call('send', { room: to, text: text }).then(function (r) {
      if (!r.ok) { say('보내지 못했습니다: ' + (r.error || ''), { room: to }); return; }
      miniInput.value = '';
      if (r.message) shown[to + ':' + r.message.id] = 1;
      if (bot && text.indexOf('@' + S.bot) >= 0) {
        waiting = { room: to, after: (r.message && r.message.id) || 0, until: Date.now() + 120000, seq: (waiting ? waiting.seq : 0) + 1 };
        say('💭 ' + S.bot + '가 생각하는 중...', { stay: true, room: to });
        wait(waiting.seq);
      } else say('보냈어요 ✓', { room: to });
    }).catch(function (e) { say('보내지 못했습니다: ' + e.message, { room: to }); })
      .finally(function () { miniSend.disabled = false; });
  }
  function wait(seq) {   // 보낸 글 다음에 도우미의 답이 올 때까지 2.5초마다 (창을 열면 창이 이어받는다)
    if (!waiting || waiting.seq !== seq) return;
    if (!card.hidden) { waiting = null; return; }
    if (Date.now() > waiting.until) { waiting = null; say('답이 늦어요. 채팅방에서 확인해 주세요.', { room: LOCAL }); return; }
    call('list', { room: waiting.room, after: waiting.after }).then(function (r) {
      if (!waiting || waiting.seq !== seq) return;
      var ans = ((r && r.ok && r.messages) || []).filter(function (m) { return m.bot; });
      if (!ans.length) { setTimeout(function () { wait(seq); }, 2500); return; }
      var m = ans[ans.length - 1], w = waiting;
      waiting = null;
      ans.forEach(function (x) { shown[w.room + ':' + x.id] = 1; });
      if (window.__ybcWatch) window.__ybcWatch.seen(w.room, m.id);   // 말풍선으로 봤으니 읽은 것으로
      react1('joy', textOf(m), { room: w.room, full: true });
    }).catch(function () { setTimeout(function () { wait(seq); }, 4000); });
  }
  mini.addEventListener('submit', function (e) { e.preventDefault(); miniSendIt(); });
  miniInput.addEventListener('keydown', function (e) { if (e.key === 'Enter' && !e.isComposing) { e.preventDefault(); miniSendIt(); } });
  shadow.querySelector('.ybf-mini-open').addEventListener('click', function () { open(); });

  window.__ybcFloat = { open: open, close: close, live2d: function () { return L2D; },
    phone: phone,
    why: function () { return host.isConnected ? (host.style.display === 'none' && !phone() ? '채팅 탭이 보인다고 판단해 숨김' : '') : '화면에서 지워짐'; } };
  if (window.__ybcWatch) { window.__ybcWatch.onChange(badge); window.__ybcWatch.refresh(); }

  var stateP = null, wantRoom = '';
  function state() {   // 서버 설정·내 대화명·방 목록 (한 번 받아 창과 작은 입력창이 같이 쓴다)
    if (!stateP) stateP = call('state').then(function (r) { if (r.ok) S = r; else stateP = null; return r; },
      function (e) { stateP = null; throw e; });
    return stateP;
  }
  function start() { state().then(function (r) {
    if (!r.ok) { empty(r.error || '채팅을 불러오지 못했습니다.'); return; }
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
    var first = rooms.filter(function (x) { return x.id === wantRoom; })[0] || rooms[0];
    if (first) pick(first.id);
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
          var exTimer = null, P = window.PIXI.live2d.MotionPriority;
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
              say(text);
            },
            pause: function (on) { if (on) app.stop(); else app.start(); }
          };
          avatar.hidden = false; fab.hidden = true; place();
          avatar.title = '📚 ' + (meta.name || '') + ' · 독서도우미' + (info.credit ? '\n' + info.credit : '');
          creditEl.textContent = info.credit || ''; creditEl.hidden = !info.credit;
          avatar.appendChild(fabBadge);
          host.classList.add('l2d');
          oldCaches(info);
        });
      });
  }
  var sayTimer = null, sayRoom = '';
  // 말풍선: 창을 닫아 두었을 때만. opt.stay - 저절로 닫지 않음 (답 기다리는 중), opt.room - 누르면 그 방으로 창을 연다
  function say(text, opt) {
    opt = opt || {};
    if (!text || !card.hidden) return;
    var max = opt.full ? 600 : 160;
    sayEl.textContent = text.length > max ? text.slice(0, max) + '…' : text;
    sayEl.classList.toggle('wait', !!opt.stay);
    sayEl.hidden = false; sayEl.scrollTop = 0;
    sayRoom = opt.room || '';
    clearTimeout(sayTimer);
    if (!opt.stay) sayTimer = setTimeout(hideSay, Math.min(45000, Math.max(8000, text.length * 90)));   // 긴 답은 더 오래
  }
  function hideSay() {
    if (sayEl.matches(':hover')) { sayTimer = setTimeout(hideSay, 2000); return; }   // 읽는 중이면 기다린다
    sayEl.hidden = true;
  }
  sayEl.addEventListener('click', function () { sayEl.hidden = true; open(sayRoom); });
  function useImage() {   // 그림 캐릭터: 내가 올린 그림 한 장이 통통 움직인다
    stopLive2D();
    var seq = l2dSeq;
    return call('char_image').then(function (r) {
      if (seq !== l2dSeq) return false;
      if (!r.ok) throw new Error(r.error || '그림을 받지 못했습니다');
      var img = el('img', 'ybf-img'), old = shadow.querySelector('.ybf-l2d'), moveT = null;
      img.alt = ''; img.draggable = false; img.src = 'data:' + r.mime + ';base64,' + r.b64;
      if (old) old.replaceWith(img); else avatar.insertBefore(img, avatar.firstChild);
      L2D = {
        canvas: img, kind: 'image',
        model: { focus: function (x, y) {   // 마우스 쪽으로 살짝 기운다
          var r2 = img.getBoundingClientRect(), dx = (x - r2.width / 2) / Math.max(200, window.innerWidth / 3);
          img.style.setProperty('--tilt', Math.max(-8, Math.min(8, dx * 8)).toFixed(1) + 'deg');
        } },
        act: function (kind, text) {
          img.classList.remove('joy', 'shock'); void img.offsetWidth;
          img.classList.add(kind === 'shock' ? 'shock' : 'joy');
          clearTimeout(moveT); moveT = setTimeout(function () { img.classList.remove('joy', 'shock'); }, 1300);
          say(text);
        },
        pause: function (on) { img.style.animationPlayState = on ? 'paused' : ''; },
        destroy: function () { img.replaceWith(el('canvas', 'ybf-l2d')); }
      };
      avatar.hidden = false; fab.hidden = true; place(); avatar.title = '📚 내 그림 · 독서도우미';
      avatar.appendChild(fabBadge); host.classList.add('l2d');
      return true;
    }).catch(function (e) {
      if (window.console) console.warn('[BO 채팅] 그림 캐릭터를 띄우지 못했습니다:', e && e.message);
      if (seq === l2dSeq) stopLive2D();
      return false;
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
    if (L2D && L2D.destroy) { L2D.destroy(); L2D = null; }
    if (L2D) {
      try { L2D.app.destroy(true, { children: true, texture: true, baseTexture: true }); } catch (e) { /* 무시 */ }
      Object.keys(L2D.urls || {}).forEach(function (k) { URL.revokeObjectURL(L2D.urls[k]); });
      L2D = null;
    }
    avatar.hidden = true; fab.hidden = false; fab.appendChild(fabBadge); place();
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
    pickList = shadow.querySelector('.ybf-pick-list'), pickNote = shadow.querySelector('.ybf-pick-note'),
    pickImgBtn = shadow.querySelector('.ybf-pick-img'), pickDelBtn = shadow.querySelector('.ybf-pick-del'), pickFile = shadow.querySelector('.ybf-pick-file');
  var CH = null;
  function drawPick() {
    pickList.textContent = '';
    if (!CH) return;
    var items = [{ id: '', name: '기본 (' + CH.default_name + ')' }];
    if (CH.has_image) items.push({ id: 'img', name: '🖼 내 그림' });
    items = items.concat(CH.list).concat([{ id: 'off', name: '📚 단추만' }]);
    items.forEach(function (x) {
      var b = el('button', x.id === CH.mine ? 'on' : '', x.name); b.type = 'button';
      b.onclick = function () { pick2d(x.id); };
      pickList.appendChild(b);
    });
    pickImgBtn.textContent = CH.has_image ? '🖼 그림 바꾸기' : '🖼 그림 올리기';
    pickDelBtn.hidden = !CH.has_image; pickImgBtn.disabled = pickDelBtn.disabled = false;
  }
  function apply(r) {   // live2d_set·그림 올리기 응답 → 캐릭터 다시 띄우기
    CH = r.characters; drawPick();
    var go = CH.image ? useImage() : useLive2D(r.live2d);
    return go.then(function (ok) {
      pickNote.textContent = (CH.image || r.live2d) && !ok ? '캐릭터를 띄우지 못해 📚 단추로 보여요' : '';
      if (ok && L2D) L2D.act('joy');
    });
  }
  function busyPick(t) { pickEl.querySelectorAll('button').forEach(function (b) { b.disabled = true; }); pickNote.textContent = t; }
  function clearBg(cx, w, h) {   // 가장자리와 이어진 흰(밝은 단색) 배경 → 투명 (캐릭터 안쪽 흰색은 테두리 선에 막혀 남는다)
    var d = cx.getImageData(0, 0, w, h), p = d.data, i, n = w * h, R = Math.max(4, Math.round(Math.max(w, h) / 110));
    var light = new Uint8Array(n);
    for (i = 0; i < n; i++) light[i] = p[i * 4 + 3] > 250 && p[i * 4] > 232 && p[i * 4 + 1] > 232 && p[i * 4 + 2] > 232 ? 1 : 0;
    if (!(light[0] && light[w - 1] && light[n - w] && light[n - 1])) return false;   // 네 귀퉁이가 흰색일 때만
    // 선을 R픽셀 두껍게 본다 (손그림 선의 틈으로 몸 안쪽까지 지워지지 않게)
    var wall = new Uint8Array(n), x, y, dx, dy;
    for (y = 0; y < h; y++) for (x = 0; x < w; x++) {
      if (light[y * w + x]) continue;
      for (dy = -R; dy <= R; dy++) for (dx = -R; dx <= R; dx++) {
        var yy = y + dy, xx = x + dx;
        if (yy >= 0 && yy < h && xx >= 0 && xx < w) wall[yy * w + xx] = 1;
      }
    }
    var seen = new Uint8Array(n), st = [];
    for (i = 0; i < w; i++) { st.push(i, n - w + i); }
    for (i = 0; i < h; i++) { st.push(i * w, i * w + w - 1); }
    while (st.length) {
      var j = st.pop();
      if (seen[j] || wall[j]) continue;
      seen[j] = 1;
      x = j % w;
      if (x > 0) st.push(j - 1);
      if (x < w - 1) st.push(j + 1);
      if (j >= w) st.push(j - w);
      if (j < n - w) st.push(j + w);
    }
    for (var k = 0; k < R; k++) {   // 두껍게 본 만큼, 선 바깥쪽 흰 띠를 지운다
      var add = [];
      for (i = 0; i < n; i++) {
        if (seen[i] || !light[i]) continue;
        x = i % w;
        if ((x > 0 && seen[i - 1] === 1) || (x < w - 1 && seen[i + 1] === 1) || (i >= w && seen[i - w] === 1) || (i < n - w && seen[i + w] === 1)) add.push(i);
      }
      add.forEach(function (q) { seen[q] = 1; });
    }
    var cleared = 0;
    for (i = 0; i < n; i++) {
      if (seen[i]) { p[i * 4 + 3] = 0; cleared++; continue; }
      x = i % w;   // 지운 곳과 닿은 밝은 가장자리는 반쯤 투명하게 (흰 테두리 줄이기)
      if ((x > 0 && seen[i - 1]) || (x < w - 1 && seen[i + 1]) || (i >= w && seen[i - w]) || (i < n - w && seen[i + w])) {
        var lum = (p[i * 4] + p[i * 4 + 1] + p[i * 4 + 2]) / 3;
        if (lum > 180) p[i * 4 + 3] = Math.min(p[i * 4 + 3], Math.round(255 * (255 - lum) / 75));
      }
    }
    if (!cleared) return false;
    cx.putImageData(d, 0, 0);
    return true;
  }
  function shrink(file) {   // 600px 안으로 줄이고 흰 배경은 투명하게, PNG로 (움직이는 GIF는 그대로)
    return new Promise(function (ok, bad) {
      var rd = new FileReader();
      rd.onerror = function () { bad(new Error('그림을 읽지 못했습니다')); };
      rd.onload = function () {
        if (file.type === 'image/gif') return ok(rd.result);
        var im = new Image();
        im.onerror = function () { bad(new Error('그림 파일이 아닙니다')); };
        im.onload = function () {
          var k = Math.min(1, 600 / Math.max(im.naturalWidth, im.naturalHeight));
          var c = document.createElement('canvas'), cx;
          c.width = Math.max(1, Math.round(im.naturalWidth * k)); c.height = Math.max(1, Math.round(im.naturalHeight * k));
          cx = c.getContext('2d', { willReadFrequently: true });
          cx.drawImage(im, 0, 0, c.width, c.height);
          var cleared = false;
          try { cleared = clearBg(cx, c.width, c.height); } catch (e) { /* 읽을 수 없는 그림이면 그대로 */ }
          if (!cleared && k === 1 && file.size < 1500000) return ok(rd.result);
          ok(c.toDataURL('image/png'));
        };
        im.src = rd.result;
      };
      rd.readAsDataURL(file);
    });
  }
  function pick2d(id) {
    if (CH && id === CH.mine) return;
    busyPick('바꾸는 중...');
    call('live2d_set', { model: id }).then(function (r) {
      if (!r.ok) throw new Error(r.error || '바꾸지 못했습니다');
      return apply(r);
    }).catch(function (e) { pickNote.textContent = e.message; drawPick(); });
  }
  pickImgBtn.addEventListener('click', function () { pickFile.value = ''; pickFile.click(); });
  pickFile.addEventListener('change', function () {
    var f = pickFile.files && pickFile.files[0];
    if (!f) return;
    busyPick('올리는 중...');
    shrink(f).then(function (url) {
      if (url.length > 2900000) throw new Error('그림이 너무 큽니다 (2MB까지)');
      return call('char_image_put', { b64: url });
    }).then(function (r) {
      if (!r.ok) throw new Error(r.error || '올리지 못했습니다');
      return apply(r);
    }).catch(function (e) { pickNote.textContent = e.message; drawPick(); });
  });
  pickDelBtn.addEventListener('click', function () {
    if (!window.confirm('올린 그림을 지울까요?')) return;
    busyPick('지우는 중...');
    call('char_image_del').then(function (r) {
      if (!r.ok) throw new Error(r.error || '지우지 못했습니다');
      return apply(r);
    }).catch(function (e) { pickNote.textContent = e.message; drawPick(); });
  });
  chrBtn.addEventListener('click', function () {
    pickEl.hidden = !pickEl.hidden; chrBtn.classList.toggle('on', !pickEl.hidden);
    if (!pickEl.hidden && !CH) call('characters').then(function (r) { if (r.ok) { CH = r.characters; drawPick(); } });
  });
  call('characters').then(function (r) {
    if (r.ok && r.characters && r.characters.list) { CH = r.characters; chrBtn.hidden = false; drawPick(); }
  }).catch(function () {});

  vis();
  state().then(drawMini).catch(function () {});
  function first() {   // 폰에서는 캐릭터를 불러오지도 않는다 (넓어지면 그때)
    if (phone()) return;
    if (PHONE && PHONE.removeEventListener) PHONE.removeEventListener('change', first);
    useLive2D(live2d);
    if (!live2d) call('characters').then(function (r) { if (r.ok && r.characters && r.characters.image && !L2D) useImage(); }).catch(function () {});
  }
  if (PHONE && PHONE.addEventListener) PHONE.addEventListener('change', function () { vis(); });
  if (phone() && PHONE && PHONE.addEventListener) PHONE.addEventListener('change', first); else first();
})();
