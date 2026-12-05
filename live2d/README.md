# 📚 도우미 Live2D 모델

떠 있는 📚 독서도우미 창의 캐릭터. 관리자 설정 '📚 도우미 캐릭터 (Live2D)'에서 고른다 (폴더마다 하나, 목록은 자동).

| 폴더 | 모델 | 출처 | 약관 |
|---|---|---|---|
| `akari/` | 아카리 | leeyj/aegis_avata `models/akari_vts` (VTube Studio 기본 모델) - 텍스처 4096 → 2048 | ⚠️ Live2D 샘플 데이터 목록에 없음. VTube Studio 쪽 약관 확인 필요 |
| `hiyori/` | 모모세 히요리 | Live2D/CubismWebSamples `Samples/Resources/Hiyori` | Live2D 오리지널 캐릭터 - 디자인 변경 금지 |
| `haru/` | 하루 | CubismWebSamples `Haru` (소리 파일 뺌) | Live2D 오리지널 캐릭터 |
| `mao/` | 니지이로 마오 | CubismWebSamples `Mao` | Live2D 오리지널 캐릭터 |
| `rice/` | 라이스 글래스필드 | CubismWebSamples `Rice` | Live2D 오리지널 캐릭터 |
| `mark/` | 마크 | CubismWebSamples `Mark` | Live2D 오리지널 캐릭터 - 만화 캐릭터 성격 유지 |
| `ren/` | 렌 포스터 | CubismWebSamples `Ren` | Live2D 오리지널 캐릭터 - **데이터만** (Cubism 5.3 기능이라 지금 라이브러리로 못 그려 목록에서 숨김: `meta.json`의 `hidden`) |
| `hijiki/` | 히지키 (고양이) | leeyj/aegis_avata `test_models/hijiki_vts` (Live2D 「토로로 & 히지키」) | Live2D 오리지널 캐릭터 |
| `wanko/` | 완코로모치 | CubismWebSamples `Wanko` | Live2D 오리지널 캐릭터 - 떡(모치) 테마 존중 |
| `haru_greeter/` | 하루 (접수처 직원 버전) | live2d.com 샘플 `haru_greeter_ja.zip` runtime | Live2D 오리지널 캐릭터 |
| `miara/` | 미아라 | live2d.com 샘플 `miara_en.zip` runtime | Live2D 오리지널 캐릭터 - 디자인 변경 금지 |
| `shizuku/` | 시즈쿠 | live2d.com 샘플 `shizuku_ja.zip` runtime | Live2D 오리지널 캐릭터 - 이름·설정 그대로 |
| `izumi/` | 이즈미 | live2d.com 샘플 `izumi_ja.zip` runtime (일러스트 버전 - 런타임 데이터가 있는 것) | Live2D 오리지널 캐릭터 |
| `epsilon/` | 엡실론 | live2d.com 샘플 `epsilon_ja.zip` `epsilon_pro/runtime` | Live2D 오리지널 캐릭터 |
| `chitose/` | 치토세 | live2d.com 샘플 `chitose_ja.zip` runtime | Live2D 오리지널 캐릭터 |
| `hibiki/` | 히비키 | live2d.com 샘플 `hibiki_ja.zip` runtime | Live2D 오리지널 캐릭터 |
| `kei/` | 케이 | live2d.com 샘플 `kei_ko.zip` `kei_basic_free/runtime` (원본 소리 포함, 화면은 한국어 말하기 모션만·소리 없이) | Live2D 오리지널 캐릭터 |
| `koharu/` `haruto/` | 코하루·하루토 | live2d.com 샘플 `koharu_haruto_ja.zip` runtime | Live2D 오리지널 캐릭터 |
| `tororo/` | 토로로 (고양이) | live2d.com 샘플 `tororo_hijiki_ja.zip` `tororo/runtime` | Live2D 오리지널 캐릭터 |
| `nito/` `ni_j/` `nico/` `nietzsche/` `nipsilon/` | 니토 (5종) | live2d.com 샘플 `nito_ja.zip` runtime (모델마다 폴더 + 공용 `motion/`) | Live2D 오리지널 캐릭터 - 2등신 비율 유지 |
| `gantzert/` | 간체르트 & 펠릭산더 | live2d.com 샘플 `gantzert_felixander_ja.zip` runtime | Live2D 오리지널 캐릭터 |
| `simple/` | 심플 모델 | live2d.com 샘플 `simple_ja.zip` runtime | Live2D 오리지널 캐릭터 |

- Live2D 오리지널 캐릭터는 **Live2D 무상 제공 머티리얼 사용 허락 계약** 과 **Live2D Cubism 샘플 데이터 이용 약관** 을 따른다.
  - https://www.live2d.com/eula/live2d-free-material-license-agreement_en.html
  - https://www.live2d.com/en/learn/sample/model-terms/
  - 일반 사용자·소규모 사업자(직전 연 매출 1000만 엔 미만) 용도. 그 밖의 쓰임은 계약서를 확인할 것.
  - 저작권 표시: 화면(창 아래·캐릭터에 마우스)에 "This content uses sample data owned and copyrighted by Live2D Inc." 를 보인다.
- live2d.com 샘플 페이지(https://www.live2d.com/ko/learn/sample/)의 **Live2D 오리지널 캐릭터는 모두** 넣었다. 받은 곳: `https://cubism.live2d.com/sample-data/bin/<모델>/<모델>_<언어>.zip` 의 `runtime/` (편집용 cmo3·PSD 등은 넣지 않음)
- 넣지 않은 것:
  - 진 나토리·하루가사 츠미키 - 콜라보 캐릭터 (영리 이용·변경·배포 금지)
  - 하츠네 미쿠·유니티짱 - 외부 라이선스 캐릭터, 즌다몬 - 샘플 약관의 분류표에 없음 (외부 프로젝트 캐릭터)
  - 렌 포스터 - 데이터만 (위 표)
  - 히요리·마크 영상용 버전, 파라미터 컨트롤러용 샘플 - 런타임 데이터(moc3)가 없는 편집·영상용 자료
- **플러그인에 든 모델은 히요리(`hiyori/`)뿐** (기본값). 나머지 폴더에는 `meta.json`·`model3.json`만 있고, 관리자가 환경설정
  '🎭 캐릭터 받기'에서 받으면 서버가 `meta.json`의 `source`에서 받아 데이터 폴더(`plugins/data/ym_bo_chat/live2d/<모델>/`)에 둔다 (`l2dget.py`).
  - `source: {"raw": "https://raw.githubusercontent.com/yume-script/ym_bo_chat/live2d-models/<모델>/"}` - 이 저장소의
    **`live2d-models` 브랜치**에 `model3.json`에 적힌 파일만 둔다 (소리·편집용 파일 없음). 파일을 하나씩 받는다
  - 플러그인 업데이트는 main 만 받으므로 그 브랜치는 업데이트 크기에 들어가지 않는다. 모델을 고치면 그 브랜치에 올린다
  - 받는 곳은 `https://raw.githubusercontent.com/yume-script/ym_bo_chat/` 아래만. `size`는 받을 파일 크기 합 (화면 표시용)
  - 아카리는 2048로 줄인 `texture.png`
  - 히지키는 공식 zip(`tororo_hijiki_ja.zip`)의 `hijiki/runtime` 판 (위 표의 VTube Studio 판 대신)
- 이 플러그인이 쓰는 것: `model3.json` (쓰는 파일만) + `meta.json` (이름, 도우미가 답할 때 `joy`·불렸을 때 `shock` 모션 무리/표정, 크기 맞춤 `fit`, `credit`, `hidden`)
- `lib/`: 그리는 라이브러리 내장 (CDN 없이 동작, 못 받으면 CDN으로)
  - `live2dcubismcore.min.js` - Live2D Cubism Core, **Live2D Proprietary Software License**의 "Redistributable Code"
    (https://www.live2d.com/eula/live2d-proprietary-software-license-agreement_en.html). 직전 연 매출 1000만 엔 이상 사업자는 Cubism SDK 출판 허락 계약 필요
  - `pixi.min.js` - pixi.js 6.5.9 (MIT, `LICENSE.pixi.js.txt`)
  - `cubism4.min.js` - pixi-live2d-display 0.4.0 (MIT, `LICENSE.pixi-live2d-display.txt`)
