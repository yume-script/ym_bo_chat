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
