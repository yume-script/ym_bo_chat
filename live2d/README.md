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
| `hijiki/` | 히지키 (고양이) | leeyj/aegis_avata `test_models/hijiki_vts` (Live2D 「토로로 & 히지키」) | Live2D 오리지널 캐릭터 |
| `wanko/` | 완코로모치 | CubismWebSamples `Wanko` | Live2D 오리지널 캐릭터 - 떡(모치) 테마 존중 |

- Live2D 오리지널 캐릭터는 **Live2D 무상 제공 머티리얼 사용 허락 계약** 과 **Live2D Cubism 샘플 데이터 이용 약관** 을 따른다.
  - https://www.live2d.com/eula/live2d-free-material-license-agreement_en.html
  - https://www.live2d.com/en/learn/sample/model-terms/
  - 일반 사용자·소규모 사업자(직전 연 매출 1000만 엔 미만) 용도. 그 밖의 쓰임은 계약서를 확인할 것.
  - 저작권 표시: 화면(창 아래·캐릭터에 마우스)에 "This content uses sample data owned and copyrighted by Live2D Inc." 를 보인다.
- 넣지 않은 것: 진 나토리·하루가사 츠미키 (콜라보 캐릭터 - 배포·변경 금지), 하츠네 미쿠·유니티짱·즌다몬 (외부 라이선스),
  렌 포스터 (Cubism 5.3 기능이라 지금 쓰는 pixi-live2d-display 0.4.0으로 못 그림),
  그 밖에 live2d.com에서만 받을 수 있는 샘플 (동의 양식을 거쳐야 받을 수 있음).
- 그리는 데 쓰는 Live2D Cubism Core는 플러그인에 넣지 않고 Live2D 공식 주소(cubism.live2d.com)에서 받는다
  (Live2D Proprietary Software License). pixi.js·pixi-live2d-display(MIT)는 jsDelivr에서 받는다.
- 폴더 구성: `model3.json` (쓰는 파일만, 소리 뺌) + `meta.json` (이름, 도우미가 답할 때 `joy`·불렸을 때 `shock` 모션 무리/표정, 크기 맞춤 `fit`, `credit`)
