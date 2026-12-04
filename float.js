// BO 채팅 떠 있는 창 - watch.js가 new Function('pluginId', 'html', 'css', 이 파일)로 한 번 실행한다.
// 오른쪽 아래 📚 단추 → 작은 창: 🏠 개인서버 방(독서도우미를 부를 수 있음)과 전체 방에서 바로 대화 (채팅 탭과 같은 대화).
// 어느 메뉴에 있든 떠 있고, 채팅 탭을 보고 있을 때는 숨는다. 창을 열었을 때만 글을 받는다.
(function () {
  if (window.__ybcFloat) return;
  var host = document.createElement('div');
  host.id = 'ybc-float';
  host.style.cssText = 'position:fixed;right:18px;bottom:18px;z-index:9990;';
  var shadow = host.attachShadow({ mode: 'open' });
  shadow.innerHTML = '<style>' + css + '</style>' + html;
  document.body.appendChild(host);
  var card = shadow.querySelector('.ybf-panel'), fab = shadow.querySelector('.ybf-fab'), fabBadge = shadow.querySelector('.ybf-badge');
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
  function show(msgs, sent) {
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
      typingEl.hidden = !r.typing;
      typingEl.textContent = r.typing ? '📚 ' + r.typing + '가 답을 쓰는 중...' : '';
    }).catch(function (e) { note('채팅을 받지 못했습니다: ' + e.message); })
      .finally(function () { busy = false; if (opened()) timer = setTimeout(poll, Math.max(3, (S && S.poll) || 3) * 1000); });
  }
  function pick(id) {
    room = id; last = 0; gen++; busy = false;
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
  function chatVisible() {   // 채팅 탭을 보고 있으면 숨는다 (같은 대화가 두 번 보이지 않게)
    var c = document.querySelector('.ybc');
    return !!c && c.isConnected && c.offsetParent !== null;
  }
  setInterval(function () {
    var hide = chatVisible();
    if (hide && host.style.display !== 'none') { host.style.display = 'none'; clearTimeout(timer); }
    else if (!hide && host.style.display === 'none') { host.style.display = ''; if (opened()) poll(); }
  }, 1000);

  // 새 글 배지 (다른 방 포함) - 📚 단추와 창 머리에
  function badge(r, count) {
    var t = count > 99 ? '99+' : String(count);
    countEl.hidden = !count; countEl.textContent = '새 글 ' + t;
    fabBadge.hidden = !count; fabBadge.textContent = t;
  }
  window.__ybcFloat = { open: open, close: close };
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
})();
