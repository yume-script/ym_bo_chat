// BO 채팅 화면 (pluginId, container는 BookOasis가 넘겨 준다)
// 몇 초마다 이 플러그인에게만 새 글을 묻는다 (릴레이에는 서버가 대신 묻는다). 글·이름·소개는 textContent로만 그린다.
(function () {
  var root = container.querySelector('.ybc') || container;
  var $ = function (s) { return root.querySelector(s); };
  var roomsEl = $('.ybc-rooms'), infoEl = $('.ybc-info'), noteEl = $('.ybc-note'), listEl = $('.ybc-list');
  var form = $('.ybc-form'), input = $('.ybc-input'), sendBtn = $('.ybc-send'), adminEl = $('.ybc-admin');
  var S = null, room = '', last = 0, timer = null, busy = false, gen = 0;
  var LOCAL = '@local', typingEl = $('.ybc-typing'), botBtn = $('.ybc-callbot');
  var PLACE = input.placeholder;
  function own(m) { return m.own != null ? !!m.own : !!(m.mine && S && m.nick === S.nick); }
  function roomTitle(id) { var x = S && (S.rooms || []).filter(function (r) { return r.id === id; })[0]; return x ? x.title : id; }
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
  // ── 채팅 그림: 보일 때 받아 온다 (한 번 받은 것은 기억) ──
  var pics = {}, picWait = {};
  function getPic(key) {
    if (pics[key]) return Promise.resolve(pics[key]);
    if (!picWait[key]) {
      picWait[key] = call('image', { key: key }).then(function (r) {
        delete picWait[key];
        var d = safeImg(r.ok && r.image);
        if (d) pics[key] = d;
        return d;
      }, function () { delete picWait[key]; return ''; });
    }
    return picWait[key];
  }
  function picEl(key) {
    var wrap = el('div');
    var wait = el('span', 'ybc-pic-wait', '📷 그림 불러오는 중...');
    wrap.appendChild(wait);
    var load = function () {
      getPic(key).then(function (d) {
        if (!d) { wait.textContent = '📷 그림을 볼 수 없습니다 (지워졌거나 받지 못함)'; return; }
        var im = el('img', 'ybc-pic'); im.alt = '첨부 그림'; im.src = d;
        im.onclick = function () { var v = $('.ybc-view'); v.querySelector('img').src = d; v.hidden = false; };
        im.onload = function () { if (listEl.scrollHeight - listEl.scrollTop - listEl.clientHeight < 320) listEl.scrollTop = listEl.scrollHeight; };
        wrap.replaceChild(im, wait);
      });
    };
    if ('IntersectionObserver' in window) {   // 화면에 보일 때만
      var io = new IntersectionObserver(function (es) { if (es.some(function (e) { return e.isIntersecting; })) { io.disconnect(); load(); } }, { root: listEl, rootMargin: '300px' });
      io.observe(wrap);
    } else load();
    return wrap;
  }
  $('.ybc-view').onclick = function () { this.hidden = true; };
  // ── 보낼 그림 ──
  var attach = '';
  function setAttach(d, info) {
    attach = d || '';
    $('.ybc-attach').hidden = !attach;
    $('.ybc-attach-img').src = attach || '';
    $('.ybc-attach-info').textContent = info || '';
  }
  function takeFile(f) {
    if (!f || !/^image\//.test(f.type)) { note('그림 파일만 첨부할 수 있어요.'); return; }
    if (!S || !S.can_write) return;
    $('.ybc-attach').hidden = false; $('.ybc-attach-info').textContent = '그림 줄이는 중...';
    var keep = f.type === 'image/gif' && f.size * 1.37 < 420000;   // 작은 GIF는 움직임 그대로
    (keep ? new Promise(function (ok, no) { var fr = new FileReader(); fr.onload = function () { ok(fr.result); }; fr.onerror = no; fr.readAsDataURL(f); })
      : fitJpeg(f, 1280, 400000)).then(function (d) {
      setAttach(d, (f.name || '붙여넣은 그림') + ' · ' + Math.round(d.length * 0.75 / 1024) + 'KB');
      input.focus();
    }, function (e) { setAttach(''); note(e.message || '그림을 읽지 못했습니다.'); });
  }
  // 긴 쪽을 size로 줄인 JPEG (자르지 않음)
  function fitJpeg(file, size, max) {
    return new Promise(function (resolve, reject) {
      var url = URL.createObjectURL(file), img = new Image();
      img.onload = function () {
        URL.revokeObjectURL(url);
        var s = Math.min(1, size / Math.max(img.naturalWidth, img.naturalHeight));
        for (var tries = 0; tries < 4; tries++, s *= 0.75) {
          var c = document.createElement('canvas');
          c.width = Math.max(1, Math.round(img.naturalWidth * s)); c.height = Math.max(1, Math.round(img.naturalHeight * s));
          var g = c.getContext('2d'); g.fillStyle = '#fff'; g.fillRect(0, 0, c.width, c.height); g.drawImage(img, 0, 0, c.width, c.height);
          for (var q = 0.85; q >= 0.45; q -= 0.1) {
            var d = c.toDataURL('image/jpeg', q);
            if (d.length <= max) { resolve(d); return; }
          }
        }
        reject(new Error('그림을 충분히 줄이지 못했습니다.'));
      };
      img.onerror = function () { URL.revokeObjectURL(url); reject(new Error('그림을 읽지 못했습니다.')); };
      img.src = url;
    });
  }
  $('.ybc-clip').onclick = function () {
    var f = $('.ybc-file-img');
    f.onchange = function () { var x = f.files && f.files[0]; f.value = ''; if (x) takeFile(x); };
    f.click();
  };
  $('.ybc-attach-x').onclick = function () { setAttach(''); };
  input.addEventListener('paste', function (e) {
    var items = (e.clipboardData && e.clipboardData.items) || [];
    for (var i = 0; i < items.length; i++) {
      if (items[i].kind === 'file' && /^image\//.test(items[i].type)) { e.preventDefault(); takeFile(items[i].getAsFile()); return; }
    }
  });
  root.addEventListener('dragover', function (e) { if (e.dataTransfer && Array.prototype.indexOf.call(e.dataTransfer.types || [], 'Files') >= 0) { e.preventDefault(); root.classList.add('drop'); } });
  root.addEventListener('dragleave', function (e) { if (e.target === root || !root.contains(e.relatedTarget)) root.classList.remove('drop'); });
  root.addEventListener('drop', function (e) {
    root.classList.remove('drop');
    var f = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0];
    if (f) { e.preventDefault(); takeFile(f); }
  });
  $('.ybc-card-close').onclick = function () { $('.ybc-card-back').hidden = true; };
  $('.ybc-card-back').addEventListener('click', function (e) { if (e.target === e.currentTarget) e.currentTarget.hidden = true; });

  // ── 글 모양: 주소 → 링크, **굵게**, `코드`, @대화명 ──
  var URL_RE = /https?:\/\/[^\s<>"'`]+[^\s<>"'`.,;:!?)\]}]/g;
  function firstUrl(t) { var m = (t || '').match(URL_RE); return m ? m[0] : ''; }
  function inline(parent, t) {   // **굵게**, `코드`, @이름
    var re = /\*\*([^*\n]+)\*\*|`([^`\n]+)`|@([^\s@]{2,20})/g, at = 0, x;
    while ((x = re.exec(t))) {
      if (x.index > at) parent.appendChild(document.createTextNode(t.slice(at, x.index)));
      if (x[1] != null) parent.appendChild(el('b', '', x[1]));
      else if (x[2] != null) parent.appendChild(el('code', '', x[2]));
      else parent.appendChild(el('span', 'ybc-at' + (S && x[3] === S.nick ? ' me' : ''), '@' + x[3]));
      at = re.lastIndex;
    }
    if (at < t.length) parent.appendChild(document.createTextNode(t.slice(at)));
  }
  function richText(t) {
    var box = el('div', 'ybc-text'), at = 0, x;
    t = t || '';
    URL_RE.lastIndex = 0;
    while ((x = URL_RE.exec(t))) {
      if (x.index > at) inline(box, t.slice(at, x.index));
      var a = el('a', '', x[0].length > 60 ? x[0].slice(0, 57) + '…' : x[0]);
      a.href = x[0]; a.target = '_blank'; a.rel = 'noopener noreferrer nofollow'; a.title = x[0];
      box.appendChild(a);
      at = URL_RE.lastIndex;
    }
    if (at < t.length) inline(box, t.slice(at));
    return box;
  }
  var previews = {};
  function previewEl(url) {   // 링크 미리 보기 (제목·설명만, 서버가 읽어 옴)
    var card = el('a', 'ybc-link'); card.hidden = true;
    card.href = url; card.target = '_blank'; card.rel = 'noopener noreferrer nofollow';
    if (!previews[url]) previews[url] = call('preview', { url: url }).then(function (r) { return r.ok && r.preview; }, function () { return null; });
    previews[url].then(function (p) {
      if (!p || !p.title) return;
      card.appendChild(el('div', 'ybc-link-site', p.site || ''));
      card.appendChild(el('div', 'ybc-link-title', p.title));
      if (p.desc) card.appendChild(el('div', 'ybc-link-desc', p.desc));
      card.hidden = false;
    });
    return card;
  }
  // ── 책 카드 ──
  var ALADIN = 'https://www.aladin.co.kr/search/wsearchresult.aspx?SearchTarget=All&SearchWord=';
  var haves = {}, haveWait = [], haveTimer = null;   // 카드 → 내 서재에 있나 (Promise)
  function cardKey(b) { return [b.i || '', b.t || '', b.a || ''].join('|'); }
  function haveOf(b) {   // 잠깐 모았다가 한 번에 묻는다
    var k = cardKey(b);
    if (!haves[k]) haves[k] = new Promise(function (ok) {
      haveWait.push({ b: b, ok: ok });
      clearTimeout(haveTimer);
      haveTimer = setTimeout(flushHave, 250);
    });
    return haves[k];
  }
  function flushHave() {
    var batch = haveWait.splice(0, 10);
    if (haveWait.length) haveTimer = setTimeout(flushHave, 50);
    call('book_find', { cards: batch.map(function (x) { return x.b; }) }).then(function (r) {
      batch.forEach(function (x, i) { x.ok((r.ok && r.found && r.found[i]) || null); });
    }, function () { batch.forEach(function (x) { x.ok(null); }); });
  }
  function cardEl(b) {
    var c = el('div', 'ybc-card'), cv;
    if (b.c) {
      cv = el('img', 'ybc-card-cover'); cv.alt = ''; cv.hidden = true;
      getPic(b.c).then(function (d) { if (d) { cv.src = d; cv.hidden = false; } else cv.replaceWith(el('div', 'ybc-card-cover', '📖')); });
    } else cv = el('div', 'ybc-card-cover', '📖');
    c.appendChild(cv);
    var bd = el('div', 'ybc-card-body');
    bd.appendChild(el('div', 'ybc-card-title', '📚 ' + b.t));
    var meta = [b.a, b.p, b.y].filter(Boolean).join(' · ');
    if (meta) bd.appendChild(el('div', 'ybc-card-meta', meta));
    if (b.s) bd.appendChild(el('div', 'ybc-card-sum', b.s));
    if (b.i) bd.appendChild(el('div', 'ybc-card-meta', 'ISBN ' + b.i));
    var foot = el('div', 'ybc-card-foot', '내 서재 확인 중...');
    bd.appendChild(foot); c.appendChild(bd);
    haveOf(b).then(function (h) {
      foot.textContent = '';
      if (h) {
        foot.appendChild(el('span', 'have', '📗 내 서재에 있음'));
        var o = el('button', '', '열기'); o.type = 'button';
        o.onclick = function () {
          if (typeof window.openBookDetail === 'function') window.openBookDetail(null, h.series || h.title, h.library_id, h.id, h.title);
          else note('이 화면에서는 책을 열 수 없습니다. 서재에서 "' + (h.series || h.title) + '"을 찾아 주세요.');
        };
        foot.appendChild(o);
        return;
      }
      foot.appendChild(el('span', 'nohave', '📕 내 서재에 없음'));
      var a = el('a', '', '알라딘에서 찾기');
      a.href = ALADIN + encodeURIComponent(b.i || [b.t, b.a].filter(Boolean).join(' '));
      a.target = '_blank'; a.rel = 'noopener noreferrer';
      foot.appendChild(a);
      var cp = el('button', '', '제목 복사'); cp.type = 'button';
      cp.onclick = function () {
        var t = b.t + (b.a ? ' - ' + b.a : '');
        (navigator.clipboard ? navigator.clipboard.writeText(t) : Promise.reject()).then(function () { cp.textContent = '복사됨'; },
          function () { window.prompt('제목을 복사하세요', t); });
      };
      foot.appendChild(cp);
    });
    return c;
  }
  // 책 고르기 (내 서재에서)
  var pickBook = null, bookTimer = null;
  var bpEl = $('.ybc-bookpick'), bpQ = $('.ybc-bookpick-q'), bpList = $('.ybc-bookpick-list');
  function coverImg(urls) {
    var i = 0, img = el('img'); img.alt = ''; img.loading = 'lazy';
    img.onerror = function () { i++; if (i < urls.length) img.src = urls[i]; else img.replaceWith(el('div', 'ybc-nocover')); };
    if (urls.length) img.src = urls[0]; else return el('div', 'ybc-nocover');
    return img;
  }
  function setBook(b) {
    pickBook = b;
    $('.ybc-attachbook').hidden = !b;
    if (b) $('.ybc-attachbook-text').textContent = '📚 ' + (b.series || b.title) + (b.author ? ' - ' + b.author : '') + ' (책 카드로 보냄)';
  }
  function findBooks() {
    var q = bpQ.value.trim();
    if (!q) { bpList.textContent = '제목·저자·ISBN을 적어 보세요.'; return; }
    bpList.textContent = '찾는 중...';
    call('book_search', { q: q }).then(function (r) {
      bpList.textContent = '';
      if (!r.ok) { bpList.textContent = r.error || '찾지 못했습니다.'; return; }
      if (!r.books.length) { bpList.textContent = '내 서재에서 찾지 못했습니다.'; return; }
      r.books.forEach(function (b) {
        var it = el('button', 'ybc-bookpick-item'); it.type = 'button'; it.title = (b.series || b.title) + (b.author ? ' - ' + b.author : '');
        it.appendChild(coverImg(b.covers || []));
        it.appendChild(el('b', '', b.series || b.title));
        it.appendChild(el('span', '', b.author || ''));
        it.onclick = function () { setBook(b); bpEl.hidden = true; input.focus(); };
        bpList.appendChild(it);
      });
    });
  }
  $('.ybc-bookbtn').onclick = function () {
    bpEl.hidden = !bpEl.hidden;
    if (!bpEl.hidden) { bpQ.focus(); if (!bpList.childNodes.length) bpList.textContent = '제목·저자·ISBN을 적어 보세요.'; }
  };
  $('.ybc-bookpick-x').onclick = function () { bpEl.hidden = true; };
  $('.ybc-attachbook-x').onclick = function () { setBook(null); };
  bpQ.addEventListener('input', function () { clearTimeout(bookTimer); bookTimer = setTimeout(findBooks, 350); });
  bpQ.addEventListener('keydown', function (e) { if (e.key === 'Enter') { e.preventDefault(); clearTimeout(bookTimer); findBooks(); } if (e.key === 'Escape') bpEl.hidden = true; });
  function bookCover(b) {   // 표지를 160x240 JPEG로 (안 되면 표지 없이)
    var urls = (b.covers || []).slice(), i = 0;
    function next() {
      if (i >= urls.length) return Promise.resolve('');
      return toJpeg(urls[i++], 160, 240, 60000).catch(next);
    }
    return next();
  }

  // ── 답장 ──
  var replyTo = null;
  function quoteEl(q) {
    var d = el('div', 'ybc-quote');
    if (q.missing) { d.textContent = '↩ 이전 글'; return d; }
    d.appendChild(el('b', '', '↩ ' + q.nick + (q.server && !q.bot ? '@' + q.server : '') + ' '));
    d.appendChild(document.createTextNode((q.img ? '📷 ' : '') + ((q.text || '').replace(/\*\*|`/g, '') || (q.img ? '사진' : ''))));
    d.title = '원래 글 보기';
    d.onclick = function () {
      var t = listEl.querySelector('.ybc-msg[data-id="' + q.id + '"]');
      if (!t) { note('원래 글이 화면에 없습니다 (오래된 글).'); return; }
      t.scrollIntoView({ block: 'center', behavior: 'smooth' });
      t.classList.add('flash'); setTimeout(function () { t.classList.remove('flash'); }, 1600);
    };
    return d;
  }
  function setReply(m) {
    replyTo = m;
    var bar = $('.ybc-replybar');
    bar.hidden = !m;
    if (m) {
      bar.querySelector('.ybc-replybar-text').textContent = '↩ ' + m.nick + (m.server ? '@' + m.server : '') + ': ' + ((m.img ? '📷 ' : '') + (m.text || '')).slice(0, 80);
      input.focus();
    }
  }
  $('.ybc-replybar-x').onclick = function () { setReply(null); };
  // ── 공감 ──
  var pending = {};   // 글 번호 → 보낼 고른 것 (잠깐 모았다가 한 번에)
  function paintReacts(box) {
    var rx = box._rx || box.querySelector('.ybc-reacts'); if (!rx) return;
    rx.textContent = '';
    (box._react || []).forEach(function (r) {
      var c = el('button', 'ybc-chip' + (r.me ? ' me' : ''), r.e + ' ' + r.n); c.type = 'button';
      c.title = (r.who || []).join(', ');
      c.onclick = function () { if (S && S.can_write) toggleReact(box, r.e); };
      rx.appendChild(c);
    });
  }
  function toggleReact(box, e) {
    var list = (box._react || []).map(function (r) { return { e: r.e, n: r.n, me: r.me, who: r.who }; });
    var hit = list.filter(function (r) { return r.e === e; })[0];
    if (hit) { hit.me = !hit.me; hit.n += hit.me ? 1 : -1; } else list.push({ e: e, n: 1, me: true, who: [] });
    list = list.filter(function (r) { return r.n > 0; });
    var order = (S && S.emojis) || []; list.sort(function (a, b) { return order.indexOf(a.e) - order.indexOf(b.e); });
    box._react = list; paintReacts(box);
    var id = +box.dataset.id, rm = room;
    clearTimeout(pending[id]);
    pending[id] = setTimeout(function () {   // 여러 번 눌러도 마지막 것만 한 번 보낸다
      delete pending[id];
      var mine = (box._react || []).filter(function (r) { return r.me; }).map(function (r) { return r.e; });
      call('react', { room: rm, id: id, emojis: mine }).then(function (r) {
        if (!r.ok) { note(r.error); return; }
        box._react = r.react || []; paintReacts(box);
      });
    }, 1200);
  }
  var picker = null;
  function openPicker(box, anchor) {
    if (picker) picker.remove();
    picker = el('div', 'ybc-picker');
    ((S && S.emojis) || []).forEach(function (e) {
      var b = el('button', '', e); b.type = 'button';
      b.onclick = function (ev) { ev.stopPropagation(); toggleReact(box, e); picker.remove(); picker = null; };
      picker.appendChild(b);
    });
    anchor.parentNode.insertBefore(picker, anchor.nextSibling);
  }
  document.addEventListener('click', function () { if (picker) { picker.remove(); picker = null; } });
  function applyReacts(map) {   // 다른 사람 공감이 바뀌면
    if (!map) return;
    listEl.querySelectorAll('.ybc-msg').forEach(function (box) {
      var id = box.dataset.id;
      if (!(id in map) || pending[id]) return;
      var a = JSON.stringify(box._react || []), b = JSON.stringify(map[id] || []);
      if (a !== b) { box._react = map[id] || []; paintReacts(box); }
    });
  }
  // ── 지금 접속 중 ──
  var onlineEl = $('.ybc-online');
  function paintOnline(o) {
    if (!o || !S || !S.presence && room !== LOCAL) { onlineEl.hidden = true; return; }
    onlineEl.hidden = false;
    onlineEl.textContent = '🟢 지금 ' + o.total + '명';
    onlineEl.title = (o.servers || []).map(function (x) {
      return x.server + ' ' + x.n + '명' + (x.who && x.who.length ? ': ' + x.who.join(', ') : '');
    }).join('\n');
  }
  // ── 글 ──
  function draw(m) {
    if (listEl.querySelector('[data-id="' + m.id + '"]')) return;
    var me = own(m), local = m.room === LOCAL;
    var box = el('div', 'ybc-msg' + (me ? ' mine' : '') + (m.bot ? ' bot' : ''));
    box.dataset.id = m.id; box.dataset.src = m.src || '';
    box.dataset.nick = m.nick; box.dataset.server = m.server || ''; box.dataset.who = m.bot ? '' : m.nick + '@' + (m.server || '');
    var open = m.bot ? function () {} : function () { openCard(m.nick, m.server || ''); };
    if (!me) {
      var av = el('div', 'ybc-av');
      if (m.bot) { av.textContent = '📚'; av.title = m.nick; }
      else { av.title = '프로필 보기'; av.onclick = open; paintAv(av, m.nick, profs[box.dataset.who] && profs[box.dataset.who].avatar); }
      box.appendChild(av);
    }
    var body = el('div', 'ybc-body');
    var meta = el('div', 'ybc-meta');
    var who = el('span', 'ybc-who', m.nick + (m.server && !m.bot ? '@' + m.server : '')); who.onclick = open;
    if (!m.bot) who.title = '프로필 보기';
    meta.appendChild(who);
    if (m.bot) meta.appendChild(el('span', 'ybc-tag', 'AI'));
    meta.appendChild(document.createTextNode(' · ' + when(m.at) + ' '));
    if (local ? (me || (S && S.admin)) : (m.mine && S && (S.admin || me))) {   // 내 글 (관리자는 이 서버 사람 글)
      var del = el('button', '', '삭제'); del.type = 'button';
      del.title = local ? '이 글을 지웁니다' : '이 글을 지웁니다 (다른 서버에서도 사라짐)';
      del.onclick = function () {
        if (!confirm(local ? '이 글을 지울까요?' : '이 글을 지울까요? 다른 서버에서도 사라집니다.')) return;
        call('delete', { id: m.id, room: m.room }).then(function (r) { if (r.ok) box.remove(); else note(r.error); });
      };
      meta.appendChild(del);
    }
    if (S && S.admin && !m.mine && !local) {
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
    if (S && S.can_write) {
      var rb = el('button', '', '답장'); rb.type = 'button'; rb.title = '이 글에 답장';
      rb.onclick = function () { setReply(m); };
      meta.appendChild(rb);
    }
    if (S && S.can_write) {
      var eb = el('button', 'ybc-react-add', '😊'); eb.type = 'button'; eb.title = '공감';
      eb.onclick = function (e) { e.stopPropagation(); openPicker(box, eb); };
      meta.appendChild(eb);
    }
    body.appendChild(meta);
    if (m.reply) body.appendChild(quoteEl(m.reply));
    if (m.book) body.appendChild(cardEl(m.book));
    if (m.img) body.appendChild(picEl(m.img));
    if (m.text || !m.img) body.appendChild(richText(m.text));
    if (S && S.nick && !me && m.text && m.text.indexOf('@' + S.nick) >= 0) box.classList.add('mention');
    var url = S && S.link_preview && firstUrl(m.text);
    if (url) body.appendChild(previewEl(url));
    var rx = el('div', 'ybc-reacts'); box._rx = rx; box._react = m.react || [];
    body.appendChild(rx); paintReacts(box);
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
    ensureMore();
    if (stick || msgs.some(own)) listEl.scrollTop = listEl.scrollHeight;
    loadProfiles();
    markSeen();
  }
  // ── 이전 글 더 보기 (위로 올리거나 단추) ──
  var moreEl = null, olderBusy = false, noMore = false;
  function ensureMore() {
    if (noMore || !listEl.querySelector('.ybc-msg')) { if (moreEl) moreEl.remove(); return; }
    if (moreEl && moreEl.isConnected && listEl.firstChild === moreEl) return;
    moreEl = el('button', 'ybc-more', '▲ 이전 글 더 보기'); moreEl.type = 'button';
    moreEl.onclick = loadOlder;
    listEl.insertBefore(moreEl, listEl.firstChild);
  }
  function loadOlder() {
    if (olderBusy || noMore) return;
    var first = listEl.querySelector('.ybc-msg');
    if (!first) return;
    olderBusy = true;
    var g = gen, rm = room;
    if (moreEl) moreEl.textContent = '불러오는 중...';
    call('older', { room: rm, before: +first.dataset.id }).then(function (r) {
      if (g !== gen) return;
      if (!r.ok) { note(r.error); return; }
      var h = listEl.scrollHeight, top = listEl.scrollTop;
      (r.messages || []).forEach(draw);
      if (!r.more || !(r.messages || []).length) {
        noMore = true;
        if (moreEl) moreEl.remove();
        listEl.insertBefore(el('div', 'ybc-start', '— 이 방에서 볼 수 있는 처음 글입니다 —'), listEl.firstChild);
      }
      listEl.scrollTop = top + (listEl.scrollHeight - h);   // 보던 자리 그대로
      loadProfiles();
    }).catch(function (e) { note('이전 글을 받지 못했습니다: ' + e.message); })
      .finally(function () { olderBusy = false; if (moreEl) moreEl.textContent = '▲ 이전 글 더 보기'; });
  }
  listEl.addEventListener('scroll', function () {
    if (listEl.scrollTop < 30 && listEl.scrollHeight > listEl.clientHeight + 40) loadOlder();
  });
  function markSeen() {   // 보고 있으면 왼쪽 메뉴의 새 글 배지를 지운다
    if (!document.hidden && root.isConnected && window.__ybcWatch) {
      var top = 0;
      listEl.querySelectorAll('.ybc-msg').forEach(function (x) { top = Math.max(top, +x.dataset.id || 0); });
      if (room) window.__ybcWatch.seen(room, top);
    }
  }
  // 새 글 배지 감시 켜기 (이미 켜져 있으면 그대로)
  if (!window.__ybcWatch) {
    call('watch_js').then(function (r) {
      if (r.ok && r.js && !window.__ybcWatch) { new Function('pluginId', r.js)(pluginId); markSeen(); }
    }).catch(function () {});
  }
  function prune(gone, cleared) {   // 지워진 글·방청소한 글을 화면에서 뺀다
    var g = {}; (gone || []).forEach(function (id) { g[id] = 1; });
    var any = false;
    listEl.querySelectorAll('.ybc-msg').forEach(function (x) {
      if (g[x.dataset.id] || +x.dataset.id <= (cleared || 0)) { x.remove(); any = true; }
    });
    if (any && !listEl.querySelector('.ybc-msg')) { listEl.textContent = ''; listEl.appendChild(el('div', 'ybc-empty', '아직 글이 없습니다. 첫 인사를 남겨 보세요!')); }
  }
  function cleanRoom() {   // 방청소 (관리자)
    if (room === LOCAL) {   // 이 서버에만 있는 방: 정말로 모두 지운다
      if (!confirm('[' + roomTitle(room) + '] 방의 글과 그림을 모두 지울까요?\n(이 서버에만 있는 방이라 되돌릴 수 없습니다)')) return;
      call('clear', { room: room }).then(function (r) {
        if (!r.ok) { note(r.error); return; }
        note('방청소를 마쳤습니다. ' + r.deleted + '개를 지웠습니다.');
        prune([], r.cleared);
      }).catch(function (e) { note('방청소를 하지 못했습니다: ' + e.message); });
      return;
    }
    if (!confirm('[' + room + '] 방의 지금까지 글을 이 서버 화면에서 모두 지울까요?\n(다른 서버 화면에는 남아 있습니다)')) return;
    var own = confirm('이 서버 사람들이 쓴 글은 릴레이에서도 지울까요?\n[확인] 다른 서버에서도 사라짐 / [취소] 이 서버 화면만 지움');
    note('방청소 중...');
    call('clear', { room: room, delete_own: own }).then(function (r) {
      if (!r.ok) { note(r.error); return; }
      note('방청소를 마쳤습니다.' + (own ? ' 릴레이에서 ' + r.deleted + '개를 지웠습니다.' : ''));
      prune([], r.cleared);
    }).catch(function (e) { note('방청소를 하지 못했습니다: ' + e.message); });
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
      prune(r.gone, r.cleared);
      show(r.messages);
      applyReacts(r.reacts);
      paintOnline(r.online);
      typingEl.hidden = !r.typing;
      typingEl.textContent = r.typing ? '📚 ' + r.typing + '가 답을 쓰는 중' : '';
      markSeen();
    }).catch(function (e) { note('채팅을 받지 못했습니다: ' + e.message); })
      .finally(function () { busy = false; if (root.isConnected) timer = setTimeout(poll, (S && S.poll || 3) * 1000); });
  }
  function pick(r) {
    room = r; last = 0; gen++; setReply(null); noMore = false; olderBusy = false; moreEl = null;
    roomsEl.querySelectorAll('.ybc-room').forEach(function (b) { b.classList.toggle('on', b.dataset.room === r); });
    var bot = r === LOCAL && S && S.bot_ready && S.can_write;
    botBtn.hidden = !bot; typingEl.hidden = true;
    if (S && S.can_write) input.placeholder = bot ? '이 서버 사람끼리 이야기해요. 📚 또는 "@' + S.bot + '"로 ' + S.bot + '를 불러 보세요' : PLACE;
    listEl.textContent = ''; listEl.appendChild(el('div', 'ybc-empty', '불러오는 중...'));
    busy = false; poll();
  }
  function send() {
    var text = input.value.trim();
    if ((!text && !attach && !pickBook) || sendBtn.disabled) return;
    if (!S.nick) { note('먼저 대화명을 정해 주세요.'); openEditor(false); return; }
    sendBtn.disabled = true;
    var book = pickBook;
    (book ? bookCover(book) : Promise.resolve('')).then(function (cover) {
      return call('send', { room: room, text: text, image: attach, reply: replyTo ? replyTo.id : 0, book_id: book ? book.id : 0, cover: cover });
    }).then(function (r) {
      if (!r.ok) { note(r.error); return; }
      note(''); input.value = ''; setAttach(''); setReply(null); setBook(null);
      if (r.message) show([r.message], true);
    }).catch(function (e) { note('보내지 못했습니다: ' + e.message); })
      .finally(function () { sendBtn.disabled = !(S && S.can_write); input.focus(); });
  }
  form.addEventListener('submit', function (e) { e.preventDefault(); send(); });
  input.addEventListener('keydown', function (e) {
    if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); send(); }
  });
  document.addEventListener('visibilitychange', function () { if (!document.hidden && root.isConnected) poll(); });

  // ── 화면 높이 맞추기: 채팅 전체가 모니터 한 화면에 들어오고, 글 목록만 오른쪽 스크롤 ──
  function scroller(x) {   // 페이지를 실제로 스크롤하는 조상 (BookOasis 본문 칸 또는 창)
    for (var p = x.parentElement; p && p !== document.body; p = p.parentElement) {
      var o = getComputedStyle(p).overflowY;
      if ((o === 'auto' || o === 'scroll') && p.scrollHeight > p.clientHeight + 1) return p;
    }
    return null;
  }
  function fit() {
    if (!root.isConnected || root === container) return;
    var sc = scroller(root), top = root.getBoundingClientRect().top + (sc ? sc.scrollTop : window.scrollY);   // 맨 위로 올렸을 때 화면 속 위치
    var bottom = 0;   // 본문 칸 아래 여백 (칸 바깥 + 안쪽 여백)
    if (sc) bottom = Math.max(0, window.innerHeight - sc.getBoundingClientRect().bottom) + (parseFloat(getComputedStyle(sc).paddingBottom) || 0);
    var h = window.innerHeight - bottom - Math.max(0, Math.min(top, window.innerHeight * 0.5)) - 16;
    var stick = listEl.scrollHeight - listEl.scrollTop - listEl.clientHeight < 60;
    root.classList.add('fit');
    root.style.height = Math.max(380, Math.round(h)) + 'px';
    if (stick) listEl.scrollTop = listEl.scrollHeight;
  }
  var fitTimer = null;
  function onResize() {
    if (!root.isConnected) { window.removeEventListener('resize', onResize); return; }
    clearTimeout(fitTimer); fitTimer = setTimeout(fit, 80);
  }
  window.addEventListener('resize', onResize);
  requestAnimationFrame(fit); setTimeout(fit, 400);

  // ── 샘플 그림 (이 플러그인이 직접 그린 SVG, 저작권 걱정 없음) → 고르면 JPEG로 바꿔 저장 ──
  var SAMPLES = (function () {
    function svg(w, h, body) { return '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ' + w + ' ' + h + '" width="' + w + '" height="' + h + '">' + body + '</svg>'; }
    function eye(x, y, r) { r = r || 4.5; return '<circle cx="' + x + '" cy="' + y + '" r="' + r + '" fill="#2b2b2b"/><circle cx="' + (x + r / 3) + '" cy="' + (y - r / 3) + '" r="' + (r / 3) + '" fill="#fff"/>'; }
    var EYES = eye(40, 56) + eye(60, 56);
    var CHEEK = '<ellipse cx="31" cy="66" rx="6" ry="3.5" fill="#f49ab0" opacity=".6"/><ellipse cx="69" cy="66" rx="6" ry="3.5" fill="#f49ab0" opacity=".6"/>';
    var SMILE = '<path d="M44 67 q3 4 6 0 q3 4 6 0" stroke="#2b2b2b" stroke-width="2" fill="none" stroke-linecap="round"/>';
    var BODY = function (c) { return '<ellipse cx="50" cy="112" rx="40" ry="26" fill="' + c + '"/>'; };
    function av(bg, body) { return svg(100, 100, '<rect width="100" height="100" fill="' + bg + '"/>' + body); }
    var avatars = [
      // 고양이
      av('#cfe3f5', BODY('#9aa5b1') + '<path d="M22 46 L26 14 L46 32Z" fill="#9aa5b1"/><path d="M78 46 L74 14 L54 32Z" fill="#9aa5b1"/>' +
        '<path d="M27 38 L29 21 L40 31Z" fill="#f4b6c2"/><path d="M73 38 L71 21 L60 31Z" fill="#f4b6c2"/><circle cx="50" cy="57" r="29" fill="#b8c2cc"/>' +
        EYES + CHEEK + '<path d="M47 62 h6 l-3 3z" fill="#e57f95"/>' + SMILE +
        '<path d="M22 60 h12 M22 65 l12 -2 M78 60 h-12 M78 65 l-12 -2" stroke="#6b7580" stroke-width="1.3"/>'),
      // 토끼
      av('#ffe3ec', BODY('#ffffff') + '<ellipse cx="38" cy="22" rx="8" ry="22" fill="#fff"/><ellipse cx="62" cy="22" rx="8" ry="22" fill="#fff"/>' +
        '<ellipse cx="38" cy="24" rx="4" ry="15" fill="#f7b7c8"/><ellipse cx="62" cy="24" rx="4" ry="15" fill="#f7b7c8"/><circle cx="50" cy="58" r="28" fill="#fff"/>' +
        EYES + CHEEK + '<ellipse cx="50" cy="63" rx="2.6" ry="2" fill="#e57f95"/>' + SMILE),
      // 곰
      av('#ffe9c7', BODY('#a0703e') + '<circle cx="25" cy="33" r="11" fill="#a0703e"/><circle cx="75" cy="33" r="11" fill="#a0703e"/>' +
        '<circle cx="25" cy="33" r="5.5" fill="#d9a675"/><circle cx="75" cy="33" r="5.5" fill="#d9a675"/><circle cx="50" cy="57" r="30" fill="#b07a45"/>' +
        '<ellipse cx="50" cy="67" rx="13" ry="10" fill="#e8c9a0"/>' + EYES + '<ellipse cx="50" cy="63" rx="4" ry="3" fill="#3a2a1a"/>' + SMILE),
      // 강아지
      av('#d8f0d2', BODY('#e9c08f') + '<circle cx="50" cy="56" r="29" fill="#f2d3a7"/><ellipse cx="24" cy="54" rx="9" ry="19" fill="#9c6b3f" transform="rotate(18 24 54)"/>' +
        '<ellipse cx="76" cy="54" rx="9" ry="19" fill="#9c6b3f" transform="rotate(-18 76 54)"/><ellipse cx="60" cy="52" rx="8" ry="7" fill="#c89462" opacity=".7"/>' +
        EYES + CHEEK + '<ellipse cx="50" cy="63" rx="4.5" ry="3.2" fill="#3a2a1a"/>' + SMILE),
      // 여우
      av('#fde2cf', BODY('#f0883e') + '<path d="M22 44 L24 12 L44 30Z" fill="#f0883e"/><path d="M78 44 L76 12 L56 30Z" fill="#f0883e"/>' +
        '<path d="M27 36 L28 20 L38 29Z" fill="#3a2a1a"/><path d="M73 36 L72 20 L62 29Z" fill="#3a2a1a"/><circle cx="50" cy="56" r="29" fill="#f0883e"/>' +
        '<path d="M21 58 Q50 98 79 58 Q66 72 50 72 Q34 72 21 58Z" fill="#fff"/>' + EYES + '<ellipse cx="50" cy="65" rx="3.4" ry="2.6" fill="#2b2b2b"/>'),
      // 판다
      av('#e3f2e1', BODY('#2b2b2b') + '<circle cx="26" cy="32" r="10" fill="#2b2b2b"/><circle cx="74" cy="32" r="10" fill="#2b2b2b"/><circle cx="50" cy="57" r="30" fill="#fff"/>' +
        '<ellipse cx="39" cy="56" rx="8" ry="10" fill="#2b2b2b" transform="rotate(25 39 56)"/><ellipse cx="61" cy="56" rx="8" ry="10" fill="#2b2b2b" transform="rotate(-25 61 56)"/>' +
        '<circle cx="40" cy="55" r="3.2" fill="#fff"/><circle cx="60" cy="55" r="3.2" fill="#fff"/><ellipse cx="50" cy="66" rx="4" ry="3" fill="#2b2b2b"/>' + SMILE.replace('67', '70').replace('67', '70') + CHEEK),
      // 부엉이 (안경)
      av('#e8defa', BODY('#8d6e63') + '<path d="M24 34 L28 18 L38 30Z M76 34 L72 18 L62 30Z" fill="#6d4c41"/><circle cx="50" cy="56" r="30" fill="#8d6e63"/>' +
        '<ellipse cx="50" cy="72" rx="16" ry="12" fill="#d7c1a8"/><circle cx="39" cy="52" r="11" fill="#fff"/><circle cx="61" cy="52" r="11" fill="#fff"/>' +
        eye(39, 52, 5) + eye(61, 52, 5) + '<circle cx="39" cy="52" r="12" fill="none" stroke="#3a2a1a" stroke-width="2"/><circle cx="61" cy="52" r="12" fill="none" stroke="#3a2a1a" stroke-width="2"/>' +
        '<path d="M51 52 h-2" stroke="#3a2a1a" stroke-width="2"/><path d="M46 62 L54 62 L50 69Z" fill="#f2a33a"/>'),
      // 펭귄
      av('#d6ecff', BODY('#2f3e50') + '<circle cx="50" cy="56" r="30" fill="#2f3e50"/><path d="M50 40 Q30 34 28 58 Q30 82 50 82 Q70 82 72 58 Q70 34 50 40Z" fill="#fff"/>' +
        EYES + CHEEK + '<path d="M44 63 L56 63 L50 69Z" fill="#f2a33a"/>'),
      // 개구리
      av('#e6f7d4', BODY('#6fb85e') + '<ellipse cx="50" cy="62" rx="33" ry="25" fill="#7cc46b"/><circle cx="34" cy="40" r="12" fill="#7cc46b"/><circle cx="66" cy="40" r="12" fill="#7cc46b"/>' +
        '<circle cx="34" cy="40" r="8" fill="#fff"/><circle cx="66" cy="40" r="8" fill="#fff"/>' + eye(34, 41, 4.5) + eye(66, 41, 4.5) + CHEEK +
        '<path d="M34 66 Q50 80 66 66" stroke="#2b2b2b" stroke-width="2.4" fill="none" stroke-linecap="round"/>'),
      // 병아리
      av('#fff6c7', BODY('#ffd54a') + '<path d="M46 26 q4 -12 8 0 q2 -8 6 -2" stroke="#f2b632" stroke-width="3" fill="none" stroke-linecap="round"/><circle cx="50" cy="57" r="30" fill="#ffd54a"/>' +
        EYES + CHEEK + '<path d="M44 63 L56 63 L50 70Z" fill="#f08a24"/>'),
      // 햄스터
      av('#f9e1d0', BODY('#e8a86b') + '<circle cx="28" cy="33" r="8" fill="#e8a86b"/><circle cx="72" cy="33" r="8" fill="#e8a86b"/><circle cx="28" cy="33" r="4" fill="#f7c6b5"/>' +
        '<circle cx="72" cy="33" r="4" fill="#f7c6b5"/><circle cx="50" cy="57" r="30" fill="#e8a86b"/><path d="M22 64 Q50 98 78 64 Q72 54 50 58 Q28 54 22 64Z" fill="#fff4e8"/>' +
        EYES + CHEEK + '<ellipse cx="50" cy="63" rx="2.6" ry="2" fill="#e57f95"/>' + SMILE),
      // 책
      av('#e0f0ff', '<path d="M12 34 Q30 26 50 34 L50 84 Q30 76 12 84Z" fill="#fff" stroke="#5b8def" stroke-width="3" stroke-linejoin="round"/>' +
        '<path d="M88 34 Q70 26 50 34 L50 84 Q70 76 88 84Z" fill="#fff" stroke="#5b8def" stroke-width="3" stroke-linejoin="round"/>' +
        '<path d="M20 70 h20 M60 70 h20 M20 76 h16 M60 76 h16" stroke="#c9d8f2" stroke-width="2"/>' + eye(31, 52) + eye(69, 52) +
        '<path d="M44 60 Q50 66 56 60" stroke="#2b2b2b" stroke-width="2.2" fill="none" stroke-linecap="round"/>' +
        '<ellipse cx="22" cy="60" rx="5" ry="3" fill="#f49ab0" opacity=".6"/><ellipse cx="78" cy="60" rx="5" ry="3" fill="#f49ab0" opacity=".6"/>')
    ];
    // 배경: 정해진 씨앗으로 그린다 (언제나 같은 그림)
    function rnd(seed) { return function () { seed = (seed * 16807) % 2147483647; return (seed - 1) / 2147483646; }; }
    function grad(id, a, b, vertical) {
      return '<defs><linearGradient id="' + id + '" x1="0" y1="0" x2="' + (vertical ? 0 : 1) + '" y2="' + (vertical ? 1 : 0) + '"><stop offset="0" stop-color="' + a + '"/><stop offset="1" stop-color="' + b + '"/></linearGradient></defs>' +
        '<rect width="900" height="300" fill="url(#' + id + ')"/>';
    }
    function bn(body) { return svg(900, 300, body); }
    var r, i, s;
    var banners = [];
    // 노을
    banners.push(bn(grad('g', '#ff9a8b', '#ffd36e', true) + '<circle cx="680" cy="210" r="70" fill="#fff3c4" opacity=".85"/>' +
      '<path d="M0 240 Q225 200 450 240 T900 240 V300 H0Z" fill="#e8746a" opacity=".55"/><path d="M0 265 Q225 235 450 265 T900 265 V300 H0Z" fill="#c9585a" opacity=".6"/>'));
    // 밤하늘
    r = rnd(7); s = '';
    for (i = 0; i < 90; i++) s += '<circle cx="' + (r() * 900).toFixed(1) + '" cy="' + (r() * 300).toFixed(1) + '" r="' + (0.6 + r() * 1.8).toFixed(2) + '" fill="#fff" opacity="' + (0.4 + r() * 0.6).toFixed(2) + '"/>';
    banners.push(bn(grad('g', '#0f1c3f', '#3a2a6b', true) + s + '<circle cx="760" cy="80" r="34" fill="#fdf3c0"/><circle cx="776" cy="70" r="30" fill="#1d2550"/>'));
    // 책장
    r = rnd(11); s = '';
    var cols = ['#c0392b', '#2e86c1', '#27ae60', '#f39c12', '#8e44ad', '#16a085', '#d35400', '#7f8c8d', '#e84393', '#34495e'];
    for (var row = 0; row < 3; row++) {
      var x = 10, base = 95 + row * 100;
      while (x < 890) {
        var w = 14 + Math.floor(r() * 16), h = 55 + Math.floor(r() * 30), c = cols[Math.floor(r() * cols.length)];
        if (x + w > 890) break;
        s += '<rect x="' + x + '" y="' + (base - h) + '" width="' + w + '" height="' + h + '" rx="2" fill="' + c + '"/><rect x="' + x + '" y="' + (base - h + 10) + '" width="' + w + '" height="3" fill="#fff" opacity=".35"/>';
        x += w + 2 + (r() < 0.08 ? 20 : 0);
      }
      s += '<rect x="0" y="' + base + '" width="900" height="8" fill="#6b4226"/>';
    }
    banners.push(bn('<rect width="900" height="300" fill="#8b5a3c"/>' + s));
    // 바다
    banners.push(bn(grad('g', '#a1e3f9', '#3a86c8', true) + '<path d="M0 150 Q112 120 225 150 T450 150 T675 150 T900 150 V300 H0Z" fill="#5fb0e5" opacity=".7"/>' +
      '<path d="M0 200 Q112 170 225 200 T450 200 T675 200 T900 200 V300 H0Z" fill="#2f78bd" opacity=".75"/><path d="M0 250 Q112 225 225 250 T450 250 T675 250 T900 250 V300 H0Z" fill="#1d5b99"/>'));
    // 산
    banners.push(bn(grad('g', '#d9f0ff', '#f7e8ff', true) + '<path d="M0 230 L150 110 L280 210 L420 80 L560 200 L700 100 L900 230 V300 H0Z" fill="#9fb7d6"/>' +
      '<path d="M0 260 L120 180 L260 250 L400 160 L560 250 L720 170 L900 250 V300 H0Z" fill="#6f8fb8"/><path d="M420 80 L450 108 L432 104 L420 116 L405 104 L392 108Z" fill="#fff"/>'));
    // 파스텔 물방울
    r = rnd(3); s = '';
    var pas = ['#ffd6e0', '#d6f0ff', '#e2ffd6', '#fff3c4', '#e9dcff'];
    for (i = 0; i < 40; i++) s += '<circle cx="' + (r() * 900).toFixed(0) + '" cy="' + (r() * 300).toFixed(0) + '" r="' + (10 + r() * 38).toFixed(0) + '" fill="' + pas[i % pas.length] + '" opacity=".9"/>';
    banners.push(bn('<rect width="900" height="300" fill="#fdfbf7"/>' + s));
    // 숲
    r = rnd(5); s = '';
    for (var layer = 0; layer < 3; layer++) {
      var col = ['#a8d5a2', '#6aa96a', '#3f7d4a'][layer], y0 = 190 + layer * 40;
      for (i = -1; i < 22; i++) { var tx = i * 45 + r() * 20 + layer * 15, th = 70 + r() * 50; s += '<path d="M' + tx + ' ' + y0 + ' L' + (tx + 22) + ' ' + (y0 - th) + ' L' + (tx + 44) + ' ' + y0 + 'Z" fill="' + col + '"/>'; }
      s += '<rect x="0" y="' + y0 + '" width="900" height="' + (300 - y0) + '" fill="' + col + '"/>';
    }
    banners.push(bn(grad('g', '#e3f6ff', '#f2ffe8', true) + s));
    // 줄무늬
    s = '';
    for (i = -300; i < 900; i += 60) s += '<path d="M' + i + ' 300 L' + (i + 300) + ' 0 L' + (i + 330) + ' 0 L' + (i + 30) + ' 300Z" fill="#fff" opacity=".25"/>';
    banners.push(bn(grad('g', '#a18cd1', '#fbc2eb', false) + s));
    return { avatars: avatars, banners: banners };
  })();
  function svgUrl(s) { return 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(s); }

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
    if ('Notification' in window) {
      var nb = el('button', 'ybc-bell'); nb.type = 'button';
      var paint = function () {
        var on = window.__ybcWatch && window.__ybcWatch.notifyOn();
        nb.textContent = on ? '🔔 알림 켜짐' : '🔕 알림';
        nb.title = on ? '다른 탭·창에 있을 때 새 글·나를 부른 글을 알려 줍니다 (누르면 끔)' : '브라우저 알림 켜기';
      };
      nb.onclick = function () {
        if (!window.__ybcWatch) return;
        window.__ybcWatch.setNotify(!window.__ybcWatch.notifyOn()).then(function (ok) {
          if (!ok && Notification.permission === 'denied') note('브라우저에서 이 사이트 알림이 막혀 있습니다. 주소창 왼쪽 자물쇠에서 알림을 허용해 주세요.');
          paint();
        });
      };
      paint(); setTimeout(paint, 1500);
      infoEl.appendChild(nb);
    }
  }
  function edPaint() {
    paintAv(edAv, edNick.value || S.me, draft.avatar); paintBanner(edBn, draft.banner);
    edBn.firstElementChild.hidden = !!draft.banner;
  }
  function openEditor(canCancel) {
    ed.hidden = false; $('.ybc-prof-cancel').hidden = !canCancel;
    edHint.textContent = '사진·배경을 누르면 내 그림을, [샘플에서 고르기]로 준비된 그림을 고를 수 있어요.';
    call('me').then(function (r) {
      if (!r.ok) { note(r.error); return; }
      edNick.value = r.nick || ''; edBio.value = r.bio || '';
      draft = { avatar: r.avatar || '', banner: r.banner || '' };
      edPaint(); edNick.focus();
    });
  }
  // 그림은 여기서 줄여 JPEG data: 주소로 (사진 128x128, 배경 900x300, 가운데를 잘라 채움)
  function shrink(file, w, h, max) {
    if (!file || !/^image\//.test(file.type)) return Promise.reject(new Error('그림 파일을 골라 주세요.'));
    var url = URL.createObjectURL(file);
    return toJpeg(url, w, h, max).finally(function () { URL.revokeObjectURL(url); });
  }
  function toJpeg(url, w, h, max) {
    return new Promise(function (resolve, reject) {
      var img = new Image();
      img.onload = function () { try {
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
      } catch (e) { reject(e); } };   // 다른 주소 그림은 캔버스가 막을 수 있다
      img.onerror = function () { reject(new Error('그림을 읽지 못했습니다.')); };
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
  // 샘플에서 고르기
  var smp = $('.ybc-samples');
  function fillSamples() {
    if (smp.dataset.done) return;
    smp.dataset.done = '1';
    [['avatars', 'avatar', '.ybc-smp-av', 128, 128, 46000], ['banners', 'banner', '.ybc-smp-bn', 900, 300, 150000]].forEach(function (k) {
      var box = smp.querySelector(k[2]);
      SAMPLES[k[0]].forEach(function (svgText, n) {
        var b = el('button', 'ybc-smp'); b.type = 'button'; b.title = '샘플 ' + (n + 1);
        var im = el('img'); im.alt = ''; im.src = svgUrl(svgText); b.appendChild(im);
        b.onclick = function () {
          toJpeg(svgUrl(svgText), k[3], k[4], k[5]).then(function (d) { draft[k[1]] = d; edPaint(); edHint.textContent = '저장을 눌러야 바뀝니다.'; },
            function (e) { edHint.textContent = e.message; });
        };
        box.appendChild(b);
      });
    });
  }
  $('.ybc-prof-samples').onclick = function () { fillSamples(); smp.hidden = !smp.hidden; };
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
      input.disabled = sendBtn.disabled = $('.ybc-clip').disabled = true; loadAdmin(); return;
    }
    if (!r.can_write) { input.disabled = sendBtn.disabled = $('.ybc-clip').disabled = $('.ybc-bookbtn').disabled = true; input.placeholder = '이 서버에서는 관리자만 글을 쓸 수 있습니다 (읽기만 가능)'; }
    r.rooms.forEach(function (x) {
      var b = el('button', 'ybc-room' + (x.local ? ' local' : ''), x.title); b.type = 'button'; b.dataset.room = x.id;
      b.title = x.local ? '이 서버(같은 도메인)로 들어온 사람끼리만 쓰는 방' + (r.bot_ready ? ' · ' + r.bot + '를 부를 수 있어요' : '') : '다른 BookOasis 서버 사람들과 함께 쓰는 방';
      b.onclick = function () { if (room !== x.id) pick(x.id); };
      roomsEl.appendChild(b);
    });
    botBtn.title = r.bot + ' 부르기';
    botBtn.onclick = function () {
      var tag = '@' + r.bot + ' ';
      if (input.value.indexOf('@' + r.bot) < 0) input.value = tag + input.value.replace(/^\s+/, '');
      input.focus(); input.setSelectionRange(input.value.length, input.value.length);
    };
    if (r.admin) {
      var cb = el('button', 'ybc-room ybc-clean', '🧹 방청소'); cb.type = 'button'; cb.title = '지금 방의 글을 지웁니다 (관리자)';
      cb.onclick = cleanRoom;
      roomsEl.appendChild(cb);
    }
    pick(r.rooms[0].id);
    if (r.can_write && !r.nick) openEditor(false);
    loadAdmin();
  }).catch(function (e) { listEl.textContent = ''; note('채팅을 열지 못했습니다: ' + e.message); });
})();
