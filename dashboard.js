// BO 채팅 홈 위젯 - core가 new Function('pluginId', 'shadowRoot', 'items', 이 파일)로 실행한다.
// 지금 접속 중인 사람 수와 최근 채팅에서 나눈 책(표지)을 보여 준다. 내 서재에 있는 책은 눌러서 바로 열고, 없으면 알라딘에서 찾는다.
// 왼쪽 메뉴 '채팅'의 새 글 배지 감시(watch.js)도 켠다 → 감시가 떠 있는 📚 창을 띄운다.
(function () {
  var card = shadowRoot.querySelector('.ybw');
  if (!card) return;
  var $ = function (s) { return card.querySelector(s); };
  var booksEl = $('.ybw-books'), countEl = $('.ybw-count'), onlineEl = $('.ybw-online'), floatBtn = $('.ybw-float');
  function call(action, ctx) {
    return fetch('/api/media/context-menu/book/plugins/action', {
      method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ type: 'general', plugin_id: pluginId, action_id: action, context: ctx || {} })
    }).then(function (r) { return r.json(); }).then(function (d) { return (d && d.success && d.r) || { ok: false, error: (d && d.error) || '응답 없음' }; });
  }
  function el(tag, cls, text) { var e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; }
  function empty(t) { booksEl.textContent = ''; booksEl.appendChild(el('div', 'ybw-empty', t)); }
  function bookEl(x) {
    var b = x.book, a = el('a', 'ybw-book'), cov = el('div', 'ybw-cover'), ph = el('span', '', '📖');
    cov.appendChild(ph);
    a.title = b.t + (b.a ? ' - ' + b.a : '') + '\n' + x.nick + (x.bot ? '' : '@' + x.server) + '님이 ' + x.room_title + '에서 나눔' +
      (x.have ? '\n내 서재에 있어요 (눌러서 열기)' : '\n알라딘에서 찾기');
    if (x.have) {
      cov.appendChild(el('span', 'ybw-mine', '내 서재'));
      a.href = '#';
      a.addEventListener('click', function (e) {
        e.preventDefault();
        if (typeof window.openBookDetail === 'function') window.openBookDetail(e, x.have.series, x.have.library_id, x.have.id, x.have.title);
      });
    } else { a.href = x.aladin; a.target = '_blank'; a.rel = 'noopener noreferrer'; }
    if (b.c) call('image', { key: b.c }).then(function (r) {
      if (r.ok && /^data:image\//.test(r.image || '')) { var img = el('img'); img.alt = ''; img.src = r.image; cov.replaceChild(img, ph); }
    }).catch(function () {});
    a.appendChild(cov);
    a.appendChild(el('div', 'ybw-bt', b.t));
    a.appendChild(el('div', 'ybw-by', b.a || (x.nick + (x.bot ? '' : '@' + x.server))));
    return a;
  }
  function draw(r) {
    if (!card.isConnected) return;
    if (!r.ok) { empty(r.error || '채팅을 불러오지 못했습니다.'); return; }
    if (!r.enabled) { empty('채팅이 꺼져 있습니다.'); return; }
    var on = r.online || { total: 0, servers: [] };
    onlineEl.hidden = false;
    onlineEl.textContent = '';
    onlineEl.appendChild(el('b', '', '●'));
    onlineEl.appendChild(document.createTextNode(on.total ? ' 채팅 중 ' + on.total + '명' + (on.servers.length > 1 ? ' · 서버 ' + on.servers.length + '곳' : '') : ' 지금은 조용해요'));
    onlineEl.title = on.servers.map(function (s) { return s.server + ': ' + s.n + '명' + (s.who && s.who.length ? ' (' + s.who.join(', ') + ')' : ''); }).join('\n');
    floatBtn.hidden = !r.float;
    if (r.float) floatBtn.textContent = r.bot_ready ? '📚 ' + r.bot + '와 대화' : '📚 작은 창으로 대화';
    booksEl.textContent = '';
    if (!r.books || !r.books.length) { empty('아직 나눈 책이 없어요. 채팅에서 📕 단추로 읽은 책을 나눠 보세요!'); return; }
    r.books.forEach(function (x) { booksEl.appendChild(bookEl(x)); });
  }
  function load() { call('home').then(draw).catch(function (e) { empty('채팅을 불러오지 못했습니다: ' + e.message); }); }
  $('.ybw-open').addEventListener('click', function () {
    if (typeof window.selectCategory === 'function') window.selectCategory('plugin_' + pluginId);
  });
  floatBtn.addEventListener('click', function () {   // 떠 있는 📚 창 열기 (아직 안 떴으면 지금 띄운다)
    if (window.__ybcFloat) { window.__ybcFloat.open(); return; }
    call('float_js').then(function (f) {
      if (f.ok && f.js && !window.__ybcFloat) new Function('pluginId', 'html', 'css', 'live2d', f.js)(pluginId, f.html || '', f.css || '', f.live2d || null);
      if (window.__ybcFloat) window.__ybcFloat.open();
    }).catch(function () {});
  });
  function badge(r, count) {
    if (!card.isConnected) return;
    countEl.hidden = !count;
    countEl.textContent = '새 글 ' + (count > 99 ? '99+' : count);
  }
  function hook() { window.__ybcWatch.onChange(badge); window.__ybcWatch.refresh(); }
  load();
  if (window.__ybcWatch) hook();
  else call('watch_js').then(function (r) {
    if (r.ok && r.js && !window.__ybcWatch) new Function('pluginId', r.js)(pluginId);
    if (window.__ybcWatch) hook();
  }).catch(function () {});
})();
