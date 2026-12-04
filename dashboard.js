// BO 채팅 홈 위젯 - core가 new Function('pluginId', 'shadowRoot', 'items', 이 파일)로 실행한다.
// 새 글 수와 최근 글 3개를 보여 주고, 왼쪽 메뉴 '채팅'의 새 글 배지 감시(watch.js)를 켠다.
(function () {
  var card = shadowRoot.querySelector('.ybw');
  if (!card) return;
  var listEl = card.querySelector('.ybw-list'), countEl = card.querySelector('.ybw-count');
  function call(action, ctx) {
    return fetch('/api/media/context-menu/book/plugins/action', {
      method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ type: 'general', plugin_id: pluginId, action_id: action, context: ctx || {} })
    }).then(function (r) { return r.json(); }).then(function (d) { return (d && d.success && d.r) || { ok: false, error: (d && d.error) || '응답 없음' }; });
  }
  function draw(r, count) {
    if (!card.isConnected) return;
    countEl.hidden = !count;
    countEl.textContent = '새 글 ' + (count > 99 ? '99+' : count);
    listEl.textContent = '';
    if (!r.enabled) { var off = document.createElement('li'); off.className = 'ybw-empty'; off.textContent = '채팅이 꺼져 있습니다.'; listEl.appendChild(off); return; }
    if (!r.preview || !r.preview.length) { var e = document.createElement('li'); e.className = 'ybw-empty'; e.textContent = '아직 글이 없습니다.'; listEl.appendChild(e); return; }
    r.preview.forEach(function (m) {
      var li = document.createElement('li'), who = document.createElement('span');
      who.className = 'ybw-who'; who.textContent = (m.room === '@local' ? '🏠 ' : '') + m.nick + (m.bot ? ' 📚' : '@' + m.server);
      li.appendChild(who); li.appendChild(document.createTextNode(m.text));
      li.title = m.nick + '@' + m.server + ': ' + m.text;
      listEl.appendChild(li);
    });
  }
  card.querySelector('.ybw-open').addEventListener('click', function () {
    if (typeof window.selectCategory === 'function') window.selectCategory('plugin_' + pluginId);
  });
  function hook() { window.__ybcWatch.onChange(draw); window.__ybcWatch.refresh(); }
  if (window.__ybcWatch) { hook(); return; }
  call('watch_js').then(function (r) {
    if (!r.ok || !r.js) { listEl.textContent = r.error || '채팅을 불러오지 못했습니다.'; return; }
    if (!window.__ybcWatch) new Function('pluginId', r.js)(pluginId);
    hook();
  }).catch(function (e) { listEl.textContent = '채팅을 불러오지 못했습니다: ' + e.message; });
})();
