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
- 방마다 최근 200개까지 기억하고, 화면은 처음에 최근 50개를 보여 줍니다. 릴레이는 글을 지우지 않습니다.

## 설정

| 키 | 기본값 | 설명 |
|---|---|---|
| CHAT_ENABLED | 켬 | 채팅 켜기 |
| SERVER_NAME | (비움 = 접속 주소) | 글 옆에 보이는 이 서버 이름 |
| ROOMS | 전체 | 방 이름 (쉼표, 최대 8개). 이름이 같으면 다른 서버와 같은 방 |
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
