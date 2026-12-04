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

- Live2D 오리지널 캐릭터는 **Live2D 무상 제공 머티리얼 사용 허락 계약** 과 **Live2D Cubism 샘플 데이터 이용 약관** 을 따른다.
  - https://www.live2d.com/eula/live2d-free-material-license-agreement_en.html
  - https://www.live2d.com/en/learn/sample/model-terms/
  - 일반 사용자·소규모 사업자(직전 연 매출 1000만 엔 미만) 용도. 그 밖의 쓰임은 계약서를 확인할 것.
  - 저작권 표시: 화면(창 아래·캐릭터에 마우스)에 "This content uses sample data owned and copyrighted by Live2D Inc." 를 보인다.
- 넣지 않은 것: 진 나토리·하루가사 츠미키 (콜라보 캐릭터 - 배포·변경 금지), 하츠네 미쿠·유니티짱·즌다몬 (외부 라이선스),
  그 밖에 live2d.com에서만 받을 수 있는 샘플 (동의 양식을 거쳐야 받을 수 있음).
- 모델 폴더에는 **원본 파일이 모두** 들어 있다 (음성·cdi3·userdata3·VTube Studio 설정·아이콘, 아카리 원본 4096 텍스처 `akari.4096/`).
  화면은 그중 `model3.json`에 적힌 파일만 받는다 (소리 빼고, 아카리는 2048로 줄인 `texture.png`).
- 이 플러그인이 쓰는 것: `model3.json` (쓰는 파일만) + `meta.json` (이름, 도우미가 답할 때 `joy`·불렸을 때 `shock` 모션 무리/표정, 크기 맞춤 `fit`, `credit`, `hidden`)
- `lib/`: 그리는 라이브러리 내장 (CDN 없이 동작, 못 받으면 CDN으로)
  - `live2dcubismcore.min.js` - Live2D Cubism Core, **Live2D Proprietary Software License**의 "Redistributable Code"
    (https://www.live2d.com/eula/live2d-proprietary-software-license-agreement_en.html). 직전 연 매출 1000만 엔 이상 사업자는 Cubism SDK 출판 허락 계약 필요
  - `pixi.min.js` - pixi.js 6.5.9 (MIT, `LICENSE.pixi.js.txt`)
  - `cubism4.min.js` - pixi-live2d-display 0.4.0 (MIT, `LICENSE.pixi-live2d-display.txt`)
