# BO 채팅 (ym_bo_chat)

여러 BookOasis 서버의 사람들이 함께 쓰는 채팅방 플러그인입니다.
글은 BO.RELAY(plugin_data_relay, 기본 `https://bo-plugin-relay.fly.dev`)를 거쳐 오갑니다.

## 설치

`<BookOasis>/plugins/metadata/ym_bo_chat/`에 이 폴더를 넣고 BookOasis를 다시 시작하면 '채팅' 메뉴가 생깁니다.
데이터(이 서버의 릴레이 사용자, 숨김·차단 목록)는 `<BookOasis>/plugins/data/ym_bo_chat/`에 저장됩니다.

## 릴레이 준비 (한 번, 한 사람이)

함께 채팅할 서버들이 쓸 plugin_id 하나를 릴레이에 등록하고 승인받아야 합니다.

1. `POST /regi_user` `{"developer_id": "..."}` → `developer_secret`
2. `POST /register`
   ```json
   {"developer_id": "...", "developer_secret": "...", "plugin_id": "ym_bo_chat",
    "fields": [{"name": "room", "type": "TEXT"}, {"name": "nick", "type": "TEXT"},
               {"name": "text", "type": "TEXT"}, {"name": "server", "type": "TEXT"}],
    "daily_write_limit": 300}
   ```
   `daily_write_limit`은 **서버 하나(릴레이 사용자 하나)가 24시간 동안 쓸 수 있는 글 수**입니다 (최대 500).
3. 릴레이 관리자가 `/admin`에서 승인

각 서버는 따로 할 일이 없습니다. 처음 채팅을 열 때 이 서버의 릴레이 사용자(ID·토큰)가 자동으로 만들어집니다
(설정에 직접 넣어도 됩니다). 관리자는 채팅 화면 아래에서 연결 상태를 볼 수 있습니다.

## 동작

- 릴레이에는 알림이 없어서, 보는 사람이 있는 방만 서버가 `POLL_SEC`(기본 4초)마다 새 글을 받아 둡니다.
  화면은 이 플러그인에게만 묻기 때문에, 보는 사람이 몇 명이든 릴레이 호출은 서버당 한 번입니다. 아무도 안 보면 쉽니다.
- 처음 채팅을 열면 각자 대화명을 정합니다 (2~20자, `@` 없이, 이 서버 안에서 겹치지 않게, 언제든 바꾸기 가능).
  화면에는 `대화명@서버 이름`으로 보입니다 (예: `유메미루@books.zeeps.net`). 대화명은 `plugins/data/ym_bo_chat/nicks.json`에 저장됩니다.
- **프로필**: 위 오른쪽 [내 프로필]에서 프로필 사진, 배경 그림, 대화명, 한 줄 소개(150자)를 정합니다.
  다른 서버 사람의 사진은 글 옆에 보이고, 이름이나 사진을 누르면 프로필 카드가 열립니다.
  그림은 화면에서 줄여(사진 128x128, 배경 900x300 JPEG) 같은 릴레이 plugin_id에 room `@profile` 글로 올립니다 (따로 등록할 것 없음).
  프로필 수정도 서버의 하루 쓰기 수에 들어갑니다. 이 서버에는 `plugins/data/ym_bo_chat/profiles.json`에 저장됩니다.
- **샘플 그림**: [내 프로필] → [샘플에서 고르기]로 이 플러그인이 직접 그린 프로필 사진 12개·배경 8개 중에서 고를 수 있습니다.
- **새 글 알림**: 왼쪽 메뉴 '채팅' 옆에 새 글 수 배지가 붙습니다 (15초마다 확인, 채팅을 열어 보면 지워짐).
  홈 화면에 'BO 채팅' 위젯을 추가해 두면 로그인하자마자 감시가 켜집니다 (위젯 없이도 채팅 탭을 한 번 열면 켜짐).
  BookOasis 메뉴에는 배지 기능이 없어서, 이 감시가 켜진 뒤부터 페이지를 새로 고칠 때까지 동작합니다.
- 서버 이름은 설정에서 정하거나, 비워 두면 사람들이 접속한 주소(예: `books.zeeps.net`)를 씁니다.
- 이 서버에서: 사람마다 1분 횟수, 글자 수, 금칙어를 거르고, 글 쓰기를 관리자만으로 제한할 수 있습니다.
- 관리자는 글 숨기기, 다른 서버 차단을 할 수 있습니다 (이 서버 화면에서만 안 보이고, 릴레이의 글은 그대로입니다).
- **그림 첨부**: 📎 단추, 붙여넣기(Ctrl+V), 끌어다 놓기로 그림을 보낼 수 있습니다 (화면에서 1280px·약 400KB로 줄임).
  그림은 같은 릴레이 plugin_id에 room `@img` 글로 따로 올라가고, 보일 때만 받습니다. 그림이 있는 글은 하루 쓰기 수를 2개 씁니다.
- **글 삭제**: 내가 쓴 글의 [삭제]는 릴레이에서 지워 모든 서버에서 사라집니다 (관리자는 이 서버 사람 글 모두).
  릴레이는 글을 쓴 서버만 지울 수 있어서, 다른 서버 글은 관리자가 [숨기기]만 할 수 있습니다.
- **방청소** (관리자): 방 이름 옆 [🧹 방청소]로 그 방의 지금까지 글을 이 서버 화면에서 지웁니다.
  이어서 묻는 창에서 [확인]을 누르면 이 서버 사람들이 쓴 글은 릴레이에서도 지웁니다 (한 번에 최대 2000개).
- **🏠 개인서버 방**: [전체] 옆에 [🏠 사용 중인 도메인] 방이 있습니다. 같은 BookOasis 서버(도메인)로 들어온 사람끼리만 보이고,
  글·그림은 이 서버 `plugins/data/ym_bo_chat/local_room.json`, `local_img/`에만 저장됩니다 (릴레이를 쓰지 않음, 최근 500개).
- **독서도우미**: 🏠 방에서 `@독서도우미`(또는 `@도우미`, 📚 단추)라고 부르면 고른 AI에 최근 대화 20개를 보내 받은 답을 방에 올립니다.
  방 사람 모두가 함께 보고 이어서 대화할 수 있습니다. 설정 '독서도우미 AI 연결 방식'(`LLM_PROVIDER`)에서 고릅니다.
  - **LiteLLM** (기본): `LLM_BASE_URL`(예: `http://litellm:4000/v1`, 뒤에 `/chat/completions`를 붙여 부름)과 `LLM_MODEL`(LiteLLM `model_name`)
  - **ChatGPT (OpenAI API)**: `LLM_API_KEY`와 `LLM_MODEL`(예: `gpt-5-mini`). 주소는 비우면 `https://api.openai.com/v1`
  - **Claude (Anthropic API)**: `LLM_API_KEY`만 넣으면 됩니다. 모델은 비우면 `claude-opus-5-5` (예: `claude-sonnet-5-5`, `claude-haiku-5-5`).
    채팅 답이라 노력(effort)을 `low`로 보내고, 최신 모델은 거절되면 다른 Claude 모델이 이어 답하게(`fallbacks: "default"`) 합니다.
  - **Gemini (Google AI API)**: `LLM_API_KEY`와 `LLM_MODEL`(예: `gemini-2.5-flash`). 주소는 비우면 `https://generativelanguage.googleapis.com/v1beta`
  - 키는 각 회사 콘솔(platform.openai.com, platform.claude.com, aistudio.google.com)에서 만들고, 쓴 만큼 그 회사에 요금이 나갑니다.
- **답장·공감**: 글의 [답장]으로 원래 글을 붙여 답하고, 😊로 👍 ❤️ 😂 😮 😢 📖 공감을 남깁니다 (릴레이 room `@react`).
- **링크·꾸미기**: 주소는 링크가 되고 제목·설명 미리 보기가 붙습니다 (서버가 공개 주소만 읽음). `**굵게**`, `` `코드` ``, `@대화명`.
- **지금 접속 중**: 위에 접속 인원과 서버별 대화명. 서버끼리는 릴레이 room `@presence`로 알립니다 (바뀔 때만, 2분에 한 번까지).
- **브라우저 알림**: [🔕 알림]을 눌러 켜면 다른 탭에 있어도 새 글·나를 부른 글을 알려 줍니다 (브라우저마다, 사람마다).
- **책 카드**: 📕로 내 서재의 책을 골라 카드로 공유합니다 (책 정보와 작은 표지만, 파일·주소는 공유하지 않음).
  받은 사람의 서버가 자기 서재에서 같은 책을 찾아 [열기] 또는 [알라딘에서 찾기]·[제목 복사]를 보여 줍니다.
- **이전 글 더 보기**: 목록 맨 위 단추나 위로 끝까지 올리면 50개씩 더 불러옵니다.
- **떠 있는 📚 창**: 오른쪽 아래 📚 단추로 어느 메뉴에서든 🏠 방(독서도우미)·전체 방에서 바로 대화합니다. 채팅 탭을 볼 때는 숨습니다.
  - 📚 단추 대신 Live2D 캐릭터(기본 히요리 외 25종 - 아카리와 Live2D 공식 샘플의 오리지널 캐릭터 전부, 출처·약관은 `live2d/README.md`)가 나옵니다. 관리자 설정 '📚 도우미 캐릭터'가 기본값이고, 사람마다 창 머리의 🎭에서 바꾸거나 끌 수 있습니다. 🎭 → '🖼 그림 올리기'로 내 그림(PNG·JPEG·GIF·WebP)을 도우미로 쓸 수도 있습니다 (나에게만 보이고, 흰 배경은 저절로 투명하게). 도우미는 마우스로 끌어 원하는 자리로 옮길 수 있습니다 (🎭 → '📍 처음 자리로'로 되돌리기). 폰 크기 화면에서는 도우미가 나오지 않습니다 (채팅 탭을 쓰세요). 모델 원본 데이터와 그리는 라이브러리가 플러그인에 들어 있어 외부 CDN 없이 동작합니다.
- **홈 위젯**: 'BO 채팅' 위젯은 채팅에서 나눈 책(표지, 내 서재에 있으면 바로 열기)과 지금 채팅 중인 인원을 보여 줍니다.
- 방마다 최근 200개까지 기억하고, 화면은 처음에 최근 50개를 보여 줍니다. 릴레이는 저절로 글을 지우지 않습니다.

## 설정

환경설정 화면에서는 아래 항목이 기본·🏠 개인서버 방·🤖 독서도우미 AI·📚 화면·✍️ 글쓰기 제한·🔗 릴레이 연결 묶음별 표로 나뉘어 보입니다
(`settings.html` - `settingsui.py`의 `GROUPS`로 `config_schema`에서 만듭니다. 항목을 고친 뒤 `WRITE_SETTINGS=1 python -m pytest tests -k settings_html`).

| 키 | 기본값 | 설명 |
|---|---|---|
| CHAT_ENABLED | 켬 | 채팅 켜기 |
| SERVER_NAME | (비움 = 접속 주소) | 글 옆에 보이는 이 서버 이름 |
| ROOMS | 전체 | 방 이름 (쉼표, 최대 8개). 이름이 같으면 다른 서버와 같은 방 |
| LOCAL_ROOM | 켬 | 🏠 개인서버 방 |
| LOCAL_ROOM_NAME | (비움 = 도메인) | 🏠 방 이름 |
| BOT_ENABLED | 켬 | 독서도우미 |
| LLM_PROVIDER | litellm | 독서도우미 AI 연결 방식: litellm / openai / anthropic / gemini |
| LLM_BASE_URL | | AI 주소 (LiteLLM은 필수, 예: http://litellm:4000/v1 / 나머지는 비우면 공식 주소) |
| LLM_API_KEY | | AI API 키 (LiteLLM은 없으면 비움) |
| LLM_MODEL | | AI 모델 이름 (Claude는 비우면 claude-opus-5-5) |
| BOT_NAME | 독서도우미 | 부르는 이름 (`@이름`) |
| BOT_PROMPT | (기본 독서도우미) | 도우미 성격·지시 |
| PRESENCE | 켬 | 지금 접속 중 알리기·보기 |
| LINK_PREVIEW | 켬 | 링크 미리 보기 |
| WRITE_ROLE | all | all = 로그인한 모두, admin = 관리자만 |
| USER_PER_MIN | 6 | 사람마다 1분에 쓸 수 있는 글 수 |
| MAX_LEN | 300 | 글 최대 글자 수 (10~1000) |
| BANNED_WORDS | | 금칙어 (쉼표) |
| POLL_SEC | 4 | 새 글 확인 간격 (2~60초) |
| RELAY_URL | https://bo-plugin-relay.fly.dev | 릴레이 주소 |
| RELAY_PLUGIN_ID | ym_bo_chat | 릴레이에 등록된 plugin_id |
| RELAY_USER_ID / RELAY_SECRET_TOKEN | (자동) | 이 서버의 릴레이 사용자 |

## 시험

```bash
python3 -m pytest -q
```
