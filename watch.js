// BO 채팅 새 글 감시: 왼쪽 메뉴 '채팅' 옆에 새 글 수 배지를 단다. 홈 위젯이나 채팅 탭이 한 번 켜면
// 다른 메뉴로 옮겨도 페이지를 새로 고칠 때까지 계속 돈다 (화면이 안 보일 때는 쉰다).
// 실행: new Function('pluginId', 이 파일)(pluginId)
(function () {
  if (window.__ybcWatch) { window.__ybcWatch.refresh(); return; }
  var EVERY = 15000, key = '', pendingSeen = 0, count = 0, latest = 0, timer = null, busy = false;
  var listeners = [];
  function call(action, ctx) {
    return fetch('/api/media/context-menu/book/plugins/action', {
      method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ type: 'general', plugin_id: pluginId, action_id: action, context: ctx || {} })
    }).then(function (r) { return r.json(); }).then(function (d) { return (d && d.success && d.r) || { ok: false }; });
  }
  function getSeen() { try { return +localStorage.getItem(key) || 0; } catch (e) { return 0; } }
  function setSeen(id) { try { localStorage.setItem(key, String(id)); } catch (e) { /* 무시 */ } }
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
  function tick() {
    clearTimeout(timer);
    timer = setTimeout(tick, EVERY);
    if (document.hidden || busy) return;
    busy = true;
    var first = !key;
    call('unread', { after: key ? getSeen() : 0 }).then(function (r) {
      if (!r.ok) return;
      key = 'ybc_seen:' + location.host + ':' + (r.me || '');   // 사람마다 (같은 브라우저를 여럿이 써도)
      latest = r.latest || 0;
      var seen = getSeen();
      if (pendingSeen > seen) { setSeen(pendingSeen); seen = pendingSeen; }
      pendingSeen = 0;
      if (!seen) { setSeen(latest); seen = latest; }   // 처음에는 지금까지를 읽은 것으로
      if (first && seen < latest) { setTimeout(tick, 0); return; }   // 읽은 번호를 알았으니 다시 센다
      count = seen >= latest ? 0 : (r.count || 0);
      paint();
      listeners.forEach(function (f) { try { f(r, count); } catch (e) { /* 무시 */ } });
    }).catch(function () {}).finally(function () { busy = false; });
  }
  new MutationObserver(function () { if (count && Array.prototype.some.call(items(), function (li) { return !li.querySelector('.ybc-badge'); })) paint(); })
    .observe(document.body, { childList: true, subtree: true });
  document.addEventListener('visibilitychange', function () { if (!document.hidden) tick(); });
  window.__ybcWatch = {
    // 채팅 탭이 보여 준 마지막 글 번호 → 배지 지움
    seen: function (id) {
      id = +id || 0;
      if (!key) { pendingSeen = Math.max(pendingSeen, id); count = 0; paint(); return; }
      if (id > getSeen()) setSeen(id);
      if (id >= latest) { count = 0; paint(); }
    },
    refresh: function () { tick(); },
    onChange: function (f) { listeners.push(f); }
  };
  tick();
})();
