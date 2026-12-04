# 가림캡처

메신저 화면이나 문서 이미지를 공유하기 전에 이름·전화번호·이메일·계정 ID 후보를 찾아 가리는 Windows 데스크톱 앱입니다. 화면을 직접 캡처하거나 로컬 PNG를 열어 결과를 확인하고, 다른 앱에 이미지로 붙여넣을 수 있습니다. 이 저장소에는 오픈소스기초설계 팀 프로젝트의 2026년 11월 23일 평가용 소스를 담았습니다.

**[Windows x64 실행 ZIP 다운로드](https://github.com/HighKcal/capture-masking-private/releases/download/eval-20261123/capture-masking-eval-20261123-windows-x64.zip)** · [평가 버전 릴리스](https://github.com/HighKcal/capture-masking-private/releases/tag/eval-20261123)

## 실행

1. 위 Windows ZIP을 내려받아 쓰기 가능한 로컬 폴더에 **모두 압축 풀기**를 선택합니다.
2. 압축을 푼 폴더 안의 **가림캡처.exe**를 더블클릭합니다. 함께 들어 있는 파일과 폴더를 같은 위치에 둡니다.
3. 처음 실행할 때 화면 안내에 따라 엔진 파일을 준비합니다. 이때 인터넷 연결이 필요하며, PC 상태에 따라 Microsoft 런타임 설치 안내가 나올 수 있습니다. 이후 이미지 분석은 PC의 CPU에서 처리합니다. Python이나 GPU를 따로 설치할 필요가 없습니다.

## 두 가지 사용 예

- **바로 공유하기** — 기본 설정인 **마스킹 ON · 완전 자동**에서 **영역 캡처**를 누르고 주 모니터의 원하는 영역을 드래그합니다. 복사 완료 안내가 뜨면 그림판이나 대화 입력창에서 **Ctrl+V**를 누릅니다. 분석이 정상적으로 끝났고 후보가 0개면 이번에 캡처한 원본이 복사됩니다. 위치 확인이 필요할 때는 앱의 안내를 따릅니다.
- **일부만 가리기** — 가림 설정을 **개별 승인**으로 바꾸고 로컬 PNG를 엽니다. 처음에는 모든 후보가 선택돼 있습니다. 후보 하나를 해제했다가 다시 선택하면 체크 표시, 선택 개수, 실제 가림이 함께 바뀝니다. 최종 미리보기를 확인한 뒤 **이 이미지 복사**를 누릅니다.

파일 입력은 8비트 RGB 또는 모든 픽셀이 불투명한 RGBA PNG를 지원합니다. 작은 글씨나 이어 붙여 읽힌 문자열에서는 개인정보를 놓칠 수 있으니 공유 전에 결과를 확인하세요. 자세한 입력 조건과 최초 실행 문제 해결 방법은 [빠른 시작 안내](빠른%20시작.txt)에 있습니다.

## 평가용 소스 살펴보기

| 구성 | 위치 |
|---|---|
| Windows 앱 시작 및 화면 구성 | [시작 코드](start.py) · [GUI](experiments/gui-selection-v0/app.py) |
| 영역 선택과 원본 픽셀 캡처 | [캡처 백엔드](experiments/gui-selection-v0/capture_backend.py) |
| 한국어 OCR과 개인정보 탐지 | [RapidOCR 어댑터](experiments/ocr-adapters-v0/adapters/rapid.py) · [분석 단계 연결](experiments/gui-selection-v0/fresh_engine.py) |
| 개별 승인과 최종 이미지 | [후보 선택 화면](experiments/gui-selection-v0/flow_view.py) · [픽셀 가림](experiments/gui-selection-v0/core.py) · [유형 라벨](experiments/gui-selection-v0/type_labels.py) |
| 소스와 배포 파일 대조 | [앱 파일별 SHA-256](application.sha256) · [소스와 실행 파일 대응표](release/source-runtime-map.json) |
| 검증과 재조립 | [이 버전의 실제 Windows 검증 결과](release/EVALUATION.md) · [재조립 안내](release/BUILD.md) |

실행 ZIP에는 모델 가중치와 Windows 런타임이 함께 들어 있습니다. ZIP 전체의 SHA-256은 `a2002cdc777ea14a4d0e79a2a934d249e969ee67e56431cbc70349b4774ebf32`입니다. 외부 구성요소의 출처와 이용 조건은 [라이선스 고지](notices/THIRD_PARTY_NOTICES.ko.md)를 참고하세요.
