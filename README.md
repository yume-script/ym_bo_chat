# BO 채팅 📚 도우미 캐릭터 모델 (받기 전용 브랜치)

이 브랜치는 BO 채팅(ym_bo_chat) 플러그인이 **환경설정 > BO 채팅 > 🎭 캐릭터 받기**에서 내려받는 Live2D 모델 파일만 둔다.
플러그인 업데이트는 기본 브랜치(main)만 받으므로 여기 파일은 업데이트 크기에 들어가지 않는다.

- 폴더마다 모델 하나: 플러그인 `live2d/<모델>/model3.json`에 적힌 파일만 (원본 경로 그대로, 소리·편집용 파일 없음)
- 받는 주소: `https://raw.githubusercontent.com/yume-script/ym_bo_chat/live2d-models/<모델>/<파일>` (플러그인 `meta.json`의 `source.raw`)
- 기본 모델 히요리는 플러그인(main)에 들어 있어 여기에 없다

## 출처·약관

출처는 main 브랜치 `live2d/README.md`의 표와 같다 (히지키는 공식 샘플 `tororo_hijiki_ja.zip`의 `hijiki/runtime` 판).

- 아카리 말고는 Live2D Inc. 샘플 데이터 (Live2D 오리지널 캐릭터). **Live2D 무상 제공 머티리얼 사용 허락 계약**과 **Live2D Cubism 샘플 데이터 이용 약관**을 따른다.
  - https://www.live2d.com/eula/live2d-free-material-license-agreement_en.html
  - https://www.live2d.com/en/learn/sample/model-terms/
  - This content uses sample data owned and copyrighted by Live2D Inc.
- `akari/`: leeyj/aegis_avata `models/akari_vts` (VTube Studio 기본 모델, 텍스처 4096 → 2048). Live2D 샘플 데이터 목록에 없으며 VTube Studio 쪽 약관 확인 필요.
- `ren/`: Cubism 5.3 데이터라 지금 플러그인 라이브러리로 그리지 못해 목록에서 숨겨 둔 모델 (데이터만).
