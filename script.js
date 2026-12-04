// BO 채팅 화면 (pluginId, container는 BookOasis가 넘겨 준다)
// 몇 초마다 이 플러그인에게만 새 글을 묻는다 (릴레이에는 서버가 대신 묻는다). 글·이름·소개는 textContent로만 그린다.
(function () {
  var root = container.querySelector('.ybc') || container;
  var $ = function (s) { return root.querySelector(s); };
  var roomsEl = $('.ybc-rooms'), infoEl = $('.ybc-info'), noteEl = $('.ybc-note'), listEl = $('.ybc-list');
  var form = $('.ybc-form'), input = $('.ybc-input'), sendBtn = $('.ybc-send'), adminEl = $('.ybc-admin');
  var S = null, room = '', last = 0, timer = null, busy = false, gen = 0;
  var profs = {}, profWait = {};   // '대화명@서버' → 작은 프로필 | null (없음)

  function call(action, ctx) {
    return fetch('/api/media/context-menu/book/plugins/action', {
      method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ type: 'general', plugin_id: pluginId, action_id: action, context: ctx || {} })
    }).then(function (r) {
      return r.json().catch(function () { return null; }).then(function (d) {
        if (d && d.success && d.r) return d.r;
        if (r.status === 401) return { ok: false, error: 'BookOasis 로그인이 필요합니다.' };
        return { ok: false, error: (d && d.error) || ('응답 없음 (' + r.status + ')') };
      });
    });
  }
  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }
  function note(msg) { noteEl.hidden = !msg; noteEl.textContent = msg || ''; }
  function safeImg(u) { return /^data:image\/(png|jpeg|webp|gif);base64,[A-Za-z0-9+/=]+$/.test(u || '') ? u : ''; }
  function paintAv(box, nick, avatar) {   // 사진이 없으면 이름 첫 글자, 색은 이름으로
    var img = safeImg(avatar);
    box.style.backgroundImage = img ? 'url("' + img + '")' : '';
    box.textContent = img ? '' : (Array.from(nick || '?')[0] || '?').toUpperCase();
    var h = 0; for (var i = 0; i < (nick || '').length; i++) h = (h * 31 + nick.charCodeAt(i)) % 360;
    box.style.backgroundColor = img ? 'transparent' : 'hsl(' + h + ',45%,52%)';
  }
  function paintBanner(box, banner) {
    var img = safeImg(banner);
    box.style.backgroundImage = img ? 'url("' + img + '")' : '';
  }
  function when(at) {   // 릴레이 시각(UTC, 'YYYY-MM-DD HH:MM:SS' 또는 ISO) → 내 시각 HH:MM
    if (!at) return '';
    var d = new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(at) ? at : at.replace(' ', 'T') + 'Z');
    if (isNaN(d)) return at;
    var p = function (n) { return (n < 10 ? '0' : '') + n; };
    var today = new Date().toDateString() === d.toDateString();
    return (today ? '' : (d.getMonth() + 1) + '/' + d.getDate() + ' ') + p(d.getHours()) + ':' + p(d.getMinutes());
  }

  // ── 글쓴이 프로필 (사진) ──
  function loadProfiles() {
    var want = [], seen = {};
    listEl.querySelectorAll('.ybc-msg').forEach(function (x) {
      var k = x.dataset.who;
      if (k && !(k in profs) && !profWait[k] && !seen[k] && want.length < 6) { seen[k] = 1; want.push([x.dataset.nick, x.dataset.server]); }
    });
    if (!want.length) return;
    var keys = want.map(function (w) { return w[0] + '@' + w[1]; });
    keys.forEach(function (k) { profWait[k] = true; });
    call('profiles', { who: want }).then(function (r) {
      keys.forEach(function (k) { delete profWait[k]; });
      if (!r.ok) return;
      keys.forEach(function (k) { profs[k] = (r.profiles || {})[k] || null; });
      repaintAvatars();
      loadProfiles();   // 남은 사람
    }, function () { keys.forEach(function (k) { delete profWait[k]; }); });
  }
  function repaintAvatars() {
    listEl.querySelectorAll('.ybc-msg').forEach(function (x) {
      var p = profs[x.dataset.who], av = x.querySelector('.ybc-av');
      if (av && p !== undefined) paintAv(av, x.dataset.nick, p && p.avatar);
    });
  }
  function openCard(nick, server) {
    var back = $('.ybc-card-back');
    $('.ybc-card-name').textContent = nick + '@' + server;
    $('.ybc-card-bio').textContent = '불러오는 중...';
    var p0 = profs[nick + '@' + server];
    paintAv($('.ybc-card-av'), nick, p0 && p0.avatar); paintBanner($('.ybc-card-banner'), '');
    back.hidden = false;
    call('profile', { nick: nick, server: server }).then(function (r) {
      var p = r.ok && r.profile;
      $('.ybc-card-bio').textContent = p ? (p.bio || '') : '등록된 프로필이 없습니다.';
      if (p) { paintAv($('.ybc-card-av'), nick, p.avatar); paintBanner($('.ybc-card-banner'), p.banner); }
    }, function () { $('.ybc-card-bio').textContent = '프로필을 불러오지 못했습니다.'; });
  }
  $('.ybc-card-close').onclick = function () { $('.ybc-card-back').hidden = true; };
  $('.ybc-card-back').addEventListener('click', function (e) { if (e.target === e.currentTarget) e.currentTarget.hidden = true; });

  // ── 글 ──
  function draw(m) {
    if (listEl.querySelector('[data-id="' + m.id + '"]')) return;
    var box = el('div', 'ybc-msg' + (m.mine ? ' mine' : ''));
    box.dataset.id = m.id; box.dataset.src = m.src || '';
    box.dataset.nick = m.nick; box.dataset.server = m.server || ''; box.dataset.who = m.nick + '@' + (m.server || '');
    var open = function () { openCard(m.nick, m.server || ''); };
    if (!m.mine) {
      var av = el('div', 'ybc-av'); av.title = '프로필 보기'; av.onclick = open;
      paintAv(av, m.nick, profs[box.dataset.who] && profs[box.dataset.who].avatar);
      box.appendChild(av);
    }
    var body = el('div', 'ybc-body');
    var meta = el('div', 'ybc-meta');
    var who = el('span', 'ybc-who', m.nick + (m.server ? '@' + m.server : '')); who.onclick = open; who.title = '프로필 보기';
    meta.appendChild(who);
    meta.appendChild(document.createTextNode(' · ' + when(m.at) + ' '));
    if (S && S.admin) {
      var hide = el('button', '', '숨기기'); hide.type = 'button'; hide.title = '이 서버 화면에서 이 글을 숨깁니다';
      hide.onclick = function () { call('hide', { id: m.id }).then(function (r) { if (r.ok) box.remove(); else note(r.error); }); };
      meta.appendChild(hide);
      if (!m.mine && m.src) {
        var block = el('button', '', '서버 차단'); block.type = 'button'; block.title = (m.server || m.src) + '의 글을 이 서버에서 보지 않습니다';
        block.onclick = function () {
          if (!confirm((m.server || m.src) + ' 서버의 글을 이 서버 화면에서 모두 숨길까요?')) return;
          call('block', { src: m.src }).then(function (r) {
            if (!r.ok) { note(r.error); return; }
            listEl.querySelectorAll('.ybc-msg').forEach(function (x) { if (x.dataset.src === m.src) x.remove(); });
            loadAdmin();
          });
        };
        meta.appendChild(block);
      }
    }
    body.appendChild(meta);
    body.appendChild(el('div', 'ybc-text', m.text));
    box.appendChild(body);
    var after = null;   // id 순서대로 (늦게 받은 남의 글이 내 글보다 앞일 수 있다)
    listEl.querySelectorAll('.ybc-msg').forEach(function (x) { if (!after && +x.dataset.id > m.id) after = x; });
    listEl.insertBefore(box, after);
  }
  function show(msgs, sent) {   // sent: 방금 내가 보낸 글 - 그 사이 남이 쓴 글을 놓치지 않게 last는 그대로
    if (!msgs || !msgs.length) {
      if (!listEl.querySelector('.ybc-msg')) { listEl.textContent = ''; listEl.appendChild(el('div', 'ybc-empty', '아직 글이 없습니다. 첫 인사를 남겨 보세요!')); }
      return;
    }
    var stick = listEl.scrollHeight - listEl.scrollTop - listEl.clientHeight < 60;
    var empty = listEl.querySelector('.ybc-empty'); if (empty) empty.remove();
    msgs.forEach(function (m) { draw(m); if (!sent && m.id > last) last = m.id; });
    if (stick || msgs.some(function (m) { return m.mine; })) listEl.scrollTop = listEl.scrollHeight;
    loadProfiles();
  }
  function poll() {
    clearTimeout(timer);
    if (!root.isConnected) return;   // 다른 메뉴로 옮겼으면 멈춘다
    if (document.hidden || busy) { timer = setTimeout(poll, 1500); return; }
    var g = gen; busy = true;
    call('list', { room: room, after: last }).then(function (r) {
      if (g !== gen) return;
      if (!r.ok) { note(r.error); return; }
      if (r.error) { note(r.error); noteEl.dataset.relay = '1'; }
      else if (noteEl.dataset.relay) { note(''); delete noteEl.dataset.relay; }   // 릴레이가 다시 되면 지운다
      show(r.messages);
    }).catch(function (e) { note('채팅을 받지 못했습니다: ' + e.message); })
      .finally(function () { busy = false; if (root.isConnected) timer = setTimeout(poll, (S && S.poll || 3) * 1000); });
  }
  function pick(r) {
    room = r; last = 0; gen++;
    roomsEl.querySelectorAll('.ybc-room').forEach(function (b) { b.classList.toggle('on', b.dataset.room === r); });
    listEl.textContent = ''; listEl.appendChild(el('div', 'ybc-empty', '불러오는 중...'));
    busy = false; poll();
  }
  function send() {
    var text = input.value.trim();
    if (!text || sendBtn.disabled) return;
    if (!S.nick) { note('먼저 대화명을 정해 주세요.'); openEditor(false); return; }
    sendBtn.disabled = true;
    call('send', { room: room, text: text }).then(function (r) {
      if (!r.ok) { note(r.error); return; }
      note(''); input.value = '';
      if (r.message) show([r.message], true);
    }).catch(function (e) { note('보내지 못했습니다: ' + e.message); })
      .finally(function () { sendBtn.disabled = !(S && S.can_write); input.focus(); });
  }
  form.addEventListener('submit', function (e) { e.preventDefault(); send(); });
  input.addEventListener('keydown', function (e) {
    if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); send(); }
  });
  document.addEventListener('visibilitychange', function () { if (!document.hidden && root.isConnected) poll(); });

  // ── 내 프로필 ──
  var ed = $('.ybc-prof'), edNick = $('.ybc-prof-nick'), edBio = $('.ybc-prof-bio'), edAv = $('.ybc-prof-avatar'), edBn = $('.ybc-prof-banner');
  var edHint = $('.ybc-prof-hint'), draft = { avatar: '', banner: '' };
  function drawMe() {   // 위 오른쪽: [사진] 대화명@서버 [내 프로필]
    infoEl.textContent = '';
    var av = el('div', 'ybc-av'); paintAv(av, S.nick || S.me, S.avatar);
    infoEl.appendChild(av);
    infoEl.appendChild(el('span', '', (S.nick || '(대화명 없음)') + '@' + S.server));
    var b = el('button', '', '내 프로필'); b.type = 'button';
    b.onclick = function () { openEditor(true); };
    infoEl.appendChild(b);
  }
  function edPaint() {
    paintAv(edAv, edNick.value || S.me, draft.avatar); paintBanner(edBn, draft.banner);
    edBn.firstElementChild.hidden = !!draft.banner;
  }
  function openEditor(canCancel) {
    ed.hidden = false; $('.ybc-prof-cancel').hidden = !canCancel;
    edHint.textContent = '사진·배경을 누르면 그림을 고를 수 있어요.';
    call('me').then(function (r) {
      if (!r.ok) { note(r.error); return; }
      edNick.value = r.nick || ''; edBio.value = r.bio || '';
      draft = { avatar: r.avatar || '', banner: r.banner || '' };
      edPaint(); edNick.focus();
    });
  }
  // 그림은 여기서 줄여 JPEG data: 주소로 (사진 128x128, 배경 900x300, 가운데를 잘라 채움)
  function shrink(file, w, h, max) {
    return new Promise(function (resolve, reject) {
      if (!file || !/^image\//.test(file.type)) { reject(new Error('그림 파일을 골라 주세요.')); return; }
      var url = URL.createObjectURL(file), img = new Image();
      img.onload = function () {
        URL.revokeObjectURL(url);
        var c = document.createElement('canvas'); c.width = w; c.height = h;
        var g = c.getContext('2d'), s = Math.max(w / img.naturalWidth, h / img.naturalHeight);
        var dw = img.naturalWidth * s, dh = img.naturalHeight * s;
        g.fillStyle = '#fff'; g.fillRect(0, 0, w, h);
        g.drawImage(img, (w - dw) / 2, (h - dh) / 2, dw, dh);
        for (var q = 0.85; q >= 0.3; q -= 0.1) {
          var d = c.toDataURL('image/jpeg', q);
          if (d.length <= max) { resolve(d); return; }
        }
        reject(new Error('그림을 충분히 줄이지 못했습니다.'));
      };
      img.onerror = function () { URL.revokeObjectURL(url); reject(new Error('그림을 읽지 못했습니다.')); };
      img.src = url;
    });
  }
  function pickImage(fileEl, kind, w, h, max) {
    fileEl.onchange = function () {
      var f = fileEl.files && fileEl.files[0]; fileEl.value = '';
      if (!f) return;
      edHint.textContent = '그림 줄이는 중...';
      shrink(f, w, h, max).then(function (d) { draft[kind] = d; edPaint(); edHint.textContent = '저장을 눌러야 바뀝니다.'; },
        function (e) { edHint.textContent = e.message; });
    };
    fileEl.click();
  }
  edAv.onclick = function () { pickImage($('.ybc-file-av'), 'avatar', 128, 128, 46000); };
  edBn.onclick = function () { pickImage($('.ybc-file-bn'), 'banner', 900, 300, 150000); };
  $('.ybc-prof-noav').onclick = function () { draft.avatar = ''; edPaint(); };
  $('.ybc-prof-nobn').onclick = function () { draft.banner = ''; edPaint(); };
  edNick.addEventListener('input', edPaint);
  $('.ybc-prof-cancel').onclick = function () { ed.hidden = true; };
  ed.addEventListener('submit', function (e) {
    e.preventDefault();
    var btn = $('.ybc-prof-save'); btn.disabled = true; edHint.textContent = '저장 중...';
    call('profile_save', { nick: edNick.value, bio: edBio.value, avatar: draft.avatar, banner: draft.banner }).then(function (r) {
      if (!r.ok) { edHint.textContent = r.error; return; }
      S.nick = r.nick; S.avatar = r.avatar;
      profs[r.nick + '@' + S.server] = { nick: r.nick, server: S.server, bio: r.bio, avatar: r.avatar };
      ed.hidden = true; drawMe(); repaintAvatars();
      note(r.warning || '');
      input.focus();
    }).catch(function (err) { edHint.textContent = '저장하지 못했습니다: ' + err.message; })
      .finally(function () { btn.disabled = false; });
  });

  // ── 관리자 ──
  function loadAdmin() {
    if (!S || !S.admin) return;
    adminEl.hidden = false; adminEl.textContent = '릴레이 연결 확인 중...';
    call('status').then(function (r) {
      adminEl.textContent = '';
      adminEl.appendChild(el('b', '', '관리자 · 릴레이 '));
      adminEl.appendChild(document.createTextNode(r.ok && r.error === '' ? '연결됨' : '연결 안 됨'));
      adminEl.appendChild(document.createTextNode('\n주소: ' + (r.relay_url || '') + '  plugin_id: ' + (r.plugin_id || '') + '  이 서버의 릴레이 사용자: '));
      adminEl.appendChild(el('code', '', r.user_id || ''));
      if (r.error) {
        adminEl.appendChild(document.createTextNode('\n문제: ' + r.error +
          '\n처음이라면 (한 번만, 한 사람이): 릴레이에 POST /regi_user {developer_id} → developer_secret,\n' +
          'POST /register {developer_id, developer_secret, plugin_id:"' + (r.plugin_id || 'ym_bo_chat') + '", ' +
          'fields:[room, nick, text, server 모두 TEXT], daily_write_limit} → 릴레이 관리자가 /admin 에서 승인.\n' +
          '함께 채팅할 서버들은 같은 릴레이 주소·plugin_id를 쓰면 됩니다 (서버마다 릴레이 사용자는 자동으로 만들어집니다).'));
      }
      (r.blocked || []).forEach(function (src) {
        var line = el('div', '', '차단한 서버: ' + src + ' ');
        var b = el('button', '', '풀기'); b.type = 'button';
        b.onclick = function () { call('unblock', { src: src }).then(function () { loadAdmin(); pick(room); }); };
        line.appendChild(b); adminEl.appendChild(line);
      });
      if (r.hidden) adminEl.appendChild(document.createTextNode('\n숨긴 글: ' + r.hidden + '개'));
    }).catch(function (e) { adminEl.textContent = '릴레이 확인 실패: ' + e.message; });
  }

  call('state').then(function (r) {
    if (!r.ok) { listEl.textContent = ''; note(r.error); return; }
    S = r;
    drawMe();
    input.maxLength = r.max_len;
    if (!r.enabled) {
      listEl.textContent = ''; listEl.appendChild(el('div', 'ybc-empty', '관리자가 채팅을 꺼 두었습니다.'));
      input.disabled = sendBtn.disabled = true; loadAdmin(); return;
    }
    if (!r.can_write) { input.disabled = sendBtn.disabled = true; input.placeholder = '이 서버에서는 관리자만 글을 쓸 수 있습니다 (읽기만 가능)'; }
    r.rooms.forEach(function (name) {
      var b = el('button', 'ybc-room', name); b.type = 'button'; b.dataset.room = name;
      b.onclick = function () { if (room !== name) pick(name); };
      roomsEl.appendChild(b);
    });
    pick(r.rooms[0]);
    if (r.can_write && !r.nick) openEditor(false);
    loadAdmin();
  }).catch(function (e) { listEl.textContent = ''; note('채팅을 열지 못했습니다: ' + e.message); });
})();
