// BO 채팅 새 글 감시: 왼쪽 메뉴 '채팅' 옆에 새 글 수 배지를 달고, 떠 있는 📚 창을 띄운다. 홈 위젯이나 채팅 탭이 한 번 켜면
// 다른 메뉴로 옮겨도 페이지를 새로 고칠 때까지 계속 돈다 (화면이 안 보일 때는 쉰다).
// 방마다 읽은 마지막 번호를 기억한다 ([전체]는 릴레이 번호, [🏠 개인서버]는 이 서버 번호라 따로 센다).
// 실행: new Function('pluginId', 이 파일)(pluginId)
(function () {
  if (window.__ybcWatch) { window.__ybcWatch.refresh(); return; }
  var EVERY = 15000, key = '', pending = {}, count = 0, last = null, timer = null, busy = false;
  var listeners = [], told = null;   // told: 방마다 알림을 띄운 마지막 글 번호
  function nkey() { return 'ybc_notify:' + location.host + ':' + (key.split(':').pop() || ''); }
  function notifyOn() {
    try { return 'Notification' in window && Notification.permission === 'granted' && localStorage.getItem(nkey()) === '1'; } catch (e) { return false; }
  }
  function chatVisible() {   // 채팅 탭을 보고 있나
    var c = document.querySelector('.ybc');
    return !document.hidden && !!c && c.isConnected && c.offsetParent !== null;
  }
  function notify(r) {
    var latest = r.latest || {};
    if (!told) { told = {}; Object.keys(latest).forEach(function (k) { told[k] = latest[k]; }); return; }   // 처음: 지난 글은 알리지 않음
    var fresh = (r.preview || []).filter(function (m) { return !m.own && m.id > (told[m.room] || 0); });
    Object.keys(latest).forEach(function (k) { told[k] = Math.max(told[k] || 0, latest[k]); });
    if (!fresh.length || !notifyOn() || chatVisible()) return;
    var call = fresh.filter(function (m) { return m.mention; })[0], m = call || fresh[fresh.length - 1];
    var title = call ? '📣 ' + m.nick + '님이 불렀어요' : 'BO 채팅 · ' + (m.room_title || m.room) + (fresh.length > 1 ? ' (새 글 ' + fresh.length + '개)' : '');
    try {
      var n = new Notification(title, { body: m.nick + (m.bot ? '' : '@' + m.server) + ': ' + m.text, tag: 'ybc-' + location.host, renotify: true });
      n.onclick = function () {
        window.focus();
        if (typeof window.selectCategory === 'function') window.selectCategory('plugin_' + pluginId);
        n.close();
      };
    } catch (e) { /* 알림을 못 띄우는 브라우저 */ }
  }
  function call(action, ctx) {
    return fetch('/api/media/context-menu/book/plugins/action', {
      method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ type: 'general', plugin_id: pluginId, action_id: action, context: ctx || {} })
    }).then(function (r) { return r.json(); }).then(function (d) { return (d && d.success && d.r) || { ok: false }; });
  }
  function getSeen() {
    try { var v = JSON.parse(localStorage.getItem(key) || '{}'); return v && typeof v === 'object' ? v : {}; } catch (e) { return {}; }
  }
  function setSeen(v) { try { localStorage.setItem(key, JSON.stringify(v)); } catch (e) { /* 무시 */ } }
  function items() {
    return document.querySelectorAll('[data-plugin-id="' + pluginId + '"].menu-item, .menu-item[data-category-id="plugin_' + pluginId + '"]');
  }
  function paint() {
    items().forEach(function (li) {
      var b = li.querySelector('.ybc-badge');
      if (!count) { if (b) b.remove(); return; }
      if (!b) {
        b = document.createElement('span');
        b.className = 'ybc-badge';
        b.style.cssText = 'display:inline-block;min-width:1.25rem;margin-left:0.45rem;padding:0 0.35rem;border-radius:999px;background:#ef4444;' +
          'color:#fff;font-size:0.7rem;font-weight:700;line-height:1.25rem;text-align:center;vertical-align:middle;';
        li.appendChild(b);
      }
      b.textContent = count > 99 ? '99+' : String(count);
      b.title = '새 채팅 ' + count + '개';
    });
  }
  var floatAsked = false;
  function loadFloat() {   // 떠 있는 📚 독서도우미·채팅 창 (관리자가 켜 두었을 때 한 번)
    if (floatAsked || window.__ybcFloat || window.__ybcFloatLoading) return;
    floatAsked = true;
    call('float_js').then(function (f) {
      if (f.ok && f.js && !window.__ybcFloat) new Function('pluginId', 'html', 'css', 'live2d', f.js)(pluginId, f.html || '', f.css || '', f.live2d || null);
    }).catch(function () { floatAsked = false; });
  }
  function emit() { listeners.forEach(function (f) { try { f(last, count); } catch (e) { /* 무시 */ } }); }
  function tick() {
    clearTimeout(timer);
    timer = setTimeout(tick, EVERY);
    if (busy || (document.hidden && !notifyOn())) return;   // 알림을 켰으면 안 보여도 확인
    busy = true;
    var first = !key;
    call('unread', { seen: key ? getSeen() : {} }).then(function (r) {
      if (!r.ok) return;
      key = 'ybc_seen2:' + location.host + ':' + (r.me || '');   // 사람마다 (같은 브라우저를 여럿이 써도)
      var seen = getSeen(), changed = false, latest = r.latest || {};
      Object.keys(latest).forEach(function (room) {
        var want = Math.max(+seen[room] || 0, +pending[room] || 0);
        if (!(room in seen)) want = Math.max(want, latest[room]);   // 처음 보는 방은 지금까지를 읽은 것으로
        if (want !== seen[room]) { seen[room] = want; changed = true; }
      });
      pending = {};
      if (changed) setSeen(seen);
      if (first) { setTimeout(tick, 0); return; }   // 읽은 번호를 알았으니 다시 센다
      last = r;
      count = 0;
      Object.keys(r.rooms || {}).forEach(function (room) { if ((seen[room] || 0) < (latest[room] || 0)) count += r.rooms[room]; });
      paint();
      emit();
      notify(r);
      if (r.float) loadFloat();
    }).catch(function () {}).finally(function () { busy = false; });
  }
  new MutationObserver(function () { if (count && Array.prototype.some.call(items(), function (li) { return !li.querySelector('.ybc-badge'); })) paint(); })
    .observe(document.body, { childList: true, subtree: true });
  document.addEventListener('visibilitychange', function () { if (!document.hidden) tick(); });
  window.__ybcWatch = {
    // 채팅 탭이 그 방에서 보여 준 마지막 글 번호 → 그 방 몫의 배지를 지움
    seen: function (room, id) {
      id = +id || 0;
      if (!room) return;
      if (!key) { pending[room] = Math.max(pending[room] || 0, id); return; }
      var s = getSeen();
      if (id > (+s[room] || 0)) { s[room] = id; setSeen(s); }
      if (last && last.rooms && last.rooms[room] && id >= ((last.latest || {})[room] || 0)) {
        count = Math.max(0, count - last.rooms[room]);
        last.rooms[room] = 0;
        paint();
        emit();
      }
    },
    refresh: function () { tick(); },
    notifyOn: notifyOn,
    setNotify: function (on) {   // 브라우저 알림 켜기/끄기 (켤 때 허락을 묻는다)
      function save(v) { try { localStorage.setItem(nkey(), v ? '1' : '0'); } catch (e) { /* 무시 */ } return v; }
      if (!on || !('Notification' in window)) { save(false); return Promise.resolve(false); }
      if (Notification.permission === 'granted') return Promise.resolve(save(true));
      return Promise.resolve(Notification.requestPermission()).then(function (p) { return save(p === 'granted' && Notification.permission === 'granted'); });
    },
    onChange: function (f) { listeners.push(f); }
  };
  tick();
})();
