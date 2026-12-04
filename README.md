# 가림캡처

Windows에서 화면 영역을 캡처하거나 PNG를 불러와 개인정보 후보를 찾고, 선택한 영역의 픽셀을 가려 미리보기와 이미지 클립보드 복사를 제공한다. 이름·전화번호·이메일·계정 후보를 처리하며, 모든 개인정보 탐지나 Windows 전체의 공유 차단을 보장하지 않는다.

## 소스 코드 바로가기

| 목적 | 위치 |
|---|---|
| 앱 진입점·화면·선택 상태 | [app.py](src/gui/app.py), [GUI 소스](src/gui/) |
| 캡처·파일 입력 | [capture_backend.py](src/gui/capture_backend.py), [capture_input.py](src/gui/capture_input.py) |
| 픽셀 마스킹·유형 라벨 | [core.py](src/gui/core.py), [type_labels.py](src/gui/type_labels.py) |
| OCR·분석 처리 | [OCR 통합](src/ocr-integration-v0/), [분석 엔진](src/gui/fresh_engine.py) |
| 자동 시험 | [tests/](tests/), [시험 실행기](scripts/test.py) |
| 실제 실행 기록 | [입력](docs/qa/windows-input.md), [마스킹](docs/qa/masking.md), [GUI·복사](docs/qa/gui-flow.md) |

## 프로젝트 구조

```text
capture-masking/
├── run.py                 # 실행 전 점검과 앱 진입점
├── src/
│   ├── gui/               # GUI·입력·선택·출력·분석 워커
│   └── *-v*/              # OCR·탐지·좌표 연결의 버전별 분석 모듈
├── tests/                 # gui, coordinates, masks, labels, layout 등
├── assets/fixtures/       # 공개 합성 PNG 3개
├── scripts/test.py        # 공개 시험·비공개 사례 시험 실행
├── packaging/rc1/         # 기존 RC1 조립·검사·고지·고정 명세
└── docs/                  # 개발 안내·QA·과거 기록
```

제품 소스, 시험 코드, 입력 자료를 분리했다. 분석 모듈의 버전 이름은 동결 명세·producer 식별자와 연결되어 있어 유지한다. 이전·현재 경로는 [이동 목록](docs/project-layout.json)에 있다.

## 실행과 개발

Windows 개발 환경에서 저장소 루트를 기준으로 실행한다.

```powershell
python -B run.py --check
python -B run.py
```

--check는 파일·패키지·하위 Python의 존재를 확인하며 GUI를 열거나 다운로드하지 않는다. 미준비 항목이 있으면 목록과 종료 코드 2를 반환한다. 모델·소스 무결성 검사는 실제 분석 엔진에서 계속 수행한다.

공개 저장소에는 모델 가중치·개인 경로가 담긴 동결 설정·저장 분석·일부 아이콘을 포함하지 않는다. 새 클론만으로 전체 GUI/OCR 실행이나 RC1 재빌드가 완료되지는 않는다. 준비 조건과 시험 명령은 [개발 안내](docs/development.md), 배포 이력은 [RC1 안내](packaging/rc1/README.md)를 따른다.

## 통합과 검증 상태

- 2026-12-04 PR #1~#4로 네 역할의 10일분 커밋을 통합했다. 구조 개편 전 기준은 `3f245339de9127fa3244f27b1b357b37a75c3f35`다.
- 기존 Windows 직접 캡처·붙여넣기, 픽셀 비교, GUI-CHECK01 재선택 시험을 검토해 QA에 반영했다. 대상과 소스의 대응·한계는 [검증 요약](docs/qa/verification-summary.json)에 기록한다.
- 기존 제품 소스 본문 65개와 RC1 잠금값을 보존하고 시험·빌드 도구의 경로를 갱신했다. 누락된 평가 의존 파일을 복원하고 합성 라벨 시험의 개인 카탈로그 의존을 제거했다.
- 이번 공개 합성 회귀와 경로 시험은 과거 직접 실행과 구분한다. 전체 탐지 정확도·모든 PC/DPI·공개 클론의 전체 실행 완료를 주장하지 않는다.

기존 팀원 기록과 날짜별 통합 기록은 [QA 문서](docs/qa/)와 [과거 통합 기록](docs/history/integration-2026.md)에 보존한다.
