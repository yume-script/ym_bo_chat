// BO 채팅 환경설정: 꺼진 기능에 딸린 칸은 흐리게, AI 연결 방식에 맞춰 모델 예시를 바꾼다 (저장 값은 건드리지 않음)
(function () {
  var q = function (n) { return root.querySelector('[name="' + n + '"]'); };
  var row = function (n) { return root.querySelector('tr[data-key="' + n + '"]'); };
  var MODEL = { litellm: 'LiteLLM에 등록한 model_name', openai: '예: gpt-5-mini', anthropic: '비우면 claude-opus-5-5', gemini: '예: gemini-2.5-flash' };
  var URL = { litellm: 'http://litellm:4000/v1', openai: '비우면 공식 주소', anthropic: '비우면 공식 주소', gemini: '비우면 공식 주소' };
  var DEP = { CHAT_ENABLED: ['SERVER_NAME', 'ROOMS'], LOCAL_ROOM: ['LOCAL_ROOM_NAME'],
    BOT_ENABLED: ['LLM_PROVIDER', 'LLM_BASE_URL', 'LLM_API_KEY', 'LLM_MODEL', 'BOT_NAME', 'BOT_PROMPT'], FLOAT: ['LIVE2D'] };
  function sync() {
    Object.keys(DEP).forEach(function (k) {
      var on = !q(k) || q(k).checked;
      DEP[k].forEach(function (d) { var r = row(d); if (r) r.classList.toggle('ybs-off', !on); });
    });
    var p = q('LLM_PROVIDER') ? q('LLM_PROVIDER').value : 'litellm';
    if (q('LLM_MODEL')) q('LLM_MODEL').placeholder = MODEL[p] || '';
    if (q('LLM_BASE_URL')) q('LLM_BASE_URL').placeholder = URL[p] || '';
  }
  root.addEventListener('change', sync);
  setTimeout(sync, 0);  // 저장된 값이 채워진 뒤
})();

// 🎭 캐릭터 받기: 관리자가 단추로 모델을 받는다 (서버가 뒤에서 받고, 여기서는 진행 상황만 몇 초마다 묻는다)
(function () {
  var box = root.querySelector('.ybs-l2d');
  if (!box) return;
  var list = box.querySelector('.ybs-l2d-list'), msg = box.querySelector('.ybs-l2d-msg'), allBtn = box.querySelector('.ybs-l2d-all');
  var timer = null, sel = root.querySelector('[name="LIVE2D"]'), labels = {};
  if (sel) Array.prototype.forEach.call(sel.options, function (o) { labels[o.value] = o.textContent; });
  function call(action, ctx) {
    return fetch('/api/media/context-menu/book/plugins/action', {
      method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ type: 'general', plugin_id: pluginId, action_id: action, context: ctx || {} })
    }).then(function (r) { return r.json(); })
      .then(function (d) { return (d && d.success && d.r) || { ok: false, error: (d && d.error) || '응답 없음' }; })
      .catch(function (e) { return { ok: false, error: String(e) }; });
  }
  function mb(n) { return n >= 1048576 ? (n / 1048576).toFixed(1) + 'MB' : Math.max(1, Math.round(n / 1024)) + 'KB'; }
  function el(tag, cls, text) { var e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; }
  function btn(text, cls, fn) { var b = el('button', 'ybs-btn' + (cls ? ' ' + cls : ''), text); b.type = 'button'; b.addEventListener('click', fn); return b; }
  function draw(r) {
    if (!r.ok) { msg.textContent = '⚠️ ' + (r.error || '실패'); return; }
    var busy = false, left = 0, need = 0;
    list.textContent = '';
    r.models.forEach(function (m) {
      var tr = el('tr'), st = el('td'), act = el('td', 'ybs-l2d-act');
      tr.appendChild(el('th', '', m.name));
      tr.appendChild(el('td', '', m.bundled ? '플러그인에 포함' : mb(m.size) + ' · ' + m.src));
      if (m.state === 'get' || m.state === 'wait') {
        busy = true;
        st.textContent = m.state === 'wait' ? '⏳ 기다리는 중' : '⬇ 받는 중' + (m.done ? ' (' + mb(m.done) + ')' : '');
      } else if (m.ready) {
        st.appendChild(el('span', 'ybs-ok', m.bundled ? '✔ 기본 포함' : '✔ 받음'));
        if (!m.bundled) act.appendChild(btn('지우기', 'ybs-del', function () {
          if (!confirm(m.name + ' 캐릭터 파일을 지울까요? (고른 사람은 기본 캐릭터로 보입니다)')) return;
          call('live2d_del', { model: m.id }).then(draw);
        }));
      } else {
        if (m.state === 'error') st.appendChild(el('span', 'ybs-err', '⚠️ ' + m.error));
        else st.textContent = '받기 전';
        if (m.can_get) { left++; need += m.size; act.appendChild(btn('⬇ 받기', '', function () { call('live2d_get', { models: [m.id] }).then(draw); })); }
      }
      tr.appendChild(st); tr.appendChild(act); list.appendChild(tr);
      if (sel && labels[m.id] != null) {
        var o = sel.querySelector('option[value="' + m.id + '"]');
        if (o) o.textContent = labels[m.id] + (m.ready ? '' : ' (받기 전 - 히요리로 보임)');
      }
    });
    allBtn.disabled = busy || !left;
    allBtn.textContent = '⬇ 모두 받기' + (left ? ' (' + left + '개, 약 ' + mb(need) + ')' : '');
    msg.textContent = busy ? '받는 중… 이 화면을 닫아도 서버가 계속 받습니다.' : (left ? '' : '모두 받았습니다.');
    clearTimeout(timer);
    if (busy && document.body.contains(box)) timer = setTimeout(load, 2000);
  }
  function load() { call('live2d_catalog').then(draw); }
  allBtn.addEventListener('click', function () { allBtn.disabled = true; call('live2d_get', { models: 'all' }).then(draw); });
  load();
})();
