> 구조 개편 전 README 기록을 보존한 문서다. 경로·미실행 상태는 각 기록 당시 기준이며 현재 안내는 저장소 루트 README와 docs/qa를 따른다.

# 가림캡처

팀 저장소용 신규 초안 · 최초 반영일에 기존 README가 있으면 필요한 단락을 합친다.

가림캡처는 Windows의 주 모니터에서 선택한 영역이나 로컬 PNG를 받아 개인정보 후보를 표시하고, 선택된 영역의 픽셀을 가려 미리보기와 클립보드에 제공한다. 탐지 대상에는 이름·전화번호·이메일이 있고 RC1은 계정 후보도 처리한다.

## 작업 위치

개발 앱 진입점은 `experiments/gui-selection-v0/app.py`다. 영역 캡처는 팀원 1, 픽셀 마스킹은 팀원 2, GUI·클립보드는 팀원 3, 분석·통합·배포는 통합 담당자가 맡는다. 기존 소스와 시험을 날짜별로 이관하고 새로 수행한 변경·시험은 해당 날짜에 기록한다.

## 개발 및 실행 환경

RC1 유지보수 기록의 환경은 Windows x64, CPython 3.12.10이며 GUI·OCR·이름 모델은 각각의 Python 환경을 사용한다. 의존 패키지와 빌드 입력은 12/03에 이관하는 `distribution/rc1/README.md`와 `runtime/RUNTIME_MANIFEST.json`(같은 폴더 아래)을 참조한다. 실행판을 받은 팀원은 12/04의 `distribution/rc1/빠른 시작.txt`를 따른다. 소스 인계에는 모델·실행 파일이 없고 개인 경로가 있는 명세와 권리 미확인 SVG는 보류했다.

GUI-CHECK01 개발 수정본에서는 같은 후보를 해제하고 다시 선택하면 체크 표시·선택 수·미리보기 가림이 함께 복원된다. Windows 검증과 독립 검토가 끝난 기준이며, 팀원 PC 결과는 실제로 수행한 뒤 기록한다. 기존 RC1 실행판에는 수정 전 체크 표시가 남아 있다. 수정 동작은 개발본에서 확인한다. 개발본의 flow_view.py는 원래 RC1 잠금과 달라 해당 파일의 빌드 해시 검사가 실패한다.

## 통합 확인

12/02 첫 통합 때 아래에 대상 버전, 연결을 확인한 모듈, 실제로 실행한 검사와 미실행 사유를 적는다.

### 2026-12-02 · 첫 소스 통합 확인

- 대상은 본인 work/engine의 12/01 커밋 `e86adc37e86f655e146fb3fb91a826c4000aef5b`와 12/02 이관 예정인 `app.py`, `ocr-integration-v0/dependencies.py`, `ocr-integration-v0/integration.py`다.
- 팀원 원격 기준은 capture `0e705c6c7c7d3614df805b64d3398dc8dcba5936`, masking `8039d2a74a69e54facbc5673beedd17fc928c2ff`, gui `bb88f6f35c6fb6e1272f23890324ec819e3b6754`다. 세 브랜치 모두 12/02 배정까지 반영됐다.
- 별도 임시 로컬 클론에서 origin/main을 시작점으로 capture → masking → gui → engine을 합쳤으며 병합 충돌은 없었다. 여기에 본인의 12/02 파일 세 개를 복사해 확인했다.
- 소스에서 캡처 완료는 `FreshController.submit_capture`, 파일 열기는 `FreshController.submit`으로 연결되는 것을 확인했다. 이후 선택에 따른 `core.build_plan`과 `core.render`, 결과 게시의 `publish_rgb` 호출을 확인했다. 관련 GUI·입력·마스킹 소스 파일이 합친 트리에 존재했다.
- 합친 experiments 트리의 Python 파일 81개를 실행 없이 컴파일해 문법 오류가 없음을 확인했다. 이 결과의 검증 범위는 소스 병합·호출 경로 확인과 문법 검사다.
- 실제 OCR·NER, GUI 조작·미리보기, Windows 클립보드 붙여넣기 시험은 미실행이다. 공개 인계에서 보류한 models.json, METHOD_FREEZE.json, rapid-assets.json, ocr-run.json, 개발 catalog.json 및 tick.svg 등 아이콘이 합친 트리에 없다. 실제 실행은 필요한 자료와 환경을 확보한 후 별도로 확인한다.

## 팀 PC 확인

12/04 실제 시험 후 아래에 날짜, Windows 버전·배율, 합성 입력 종류, 결과와 `docs/qa/`의 관련 기록을 추가한다. 이름·연락처·원본 화면·OCR 원문은 적지 않는다.

### 2026-12-04 · 검사 도구 이관과 팀 PC 시험 상태

- 대상은 `work/engine`의 12/03 커밋 `6b9bb8408357e3a1866dd759c56e08b62f50bb4c`에 오늘 배정된 `distribution/rc1/verify_parity.py`, `distribution/rc1/audit_zip.py`, `distribution/rc1/빠른 시작.txt`, `research/capture-ux-audit/live-preview-notice/input-name-email.png`를 추가한 작업본이다. 네 파일의 SHA-256이 12/04 인계 원본과 일치함을 확인했다.
- 정적 검사 환경은 Windows 빌드 26300, CPython 3.12.10이다. 두 Python 파일을 실행 없이 `compile`로 검사해 문법 오류가 없었다. 합성 이름·이메일 PNG는 1120×540, 8비트 RGB이며 PNG 청크 CRC 검사를 통과했다. 화면 배율은 이번 정적 검사에서 측정하지 않았다.
- 이번 작업에서는 실제 GUI·OCR·NER 실행과 Windows 붙여넣기 시험을 수행하지 않았다. 현재 브랜치에는 실행에 필요한 `models.json`, `METHOD_FREEZE.json`, `ocr-run.json` 등이 없어 `verify_parity.py`의 실제 분석·동등성 검사는 미실행이다. `audit_zip.py`의 제품 ZIP 검사도 이번 소스 이관에서는 미실행이며, 인계용 ZIP에 적용하지 않았다.
- 팀 PC 사례별 판정은 보류한다. 합성 전화번호 캡처 후 빈 영역 재캡처·붙여넣기, 개별 승인에서 이메일 해제 후 이름 가림·이메일 표시, OFF에서 수동 원본 복사는 이번 작업에서 모두 미실행이다. 다른 팀원의 시험 결과를 이 기록으로 대신하지 않는다.
- 관련 기록 경로는 `docs/qa/windows-input.md`, `docs/qa/masking.md`, `docs/qa/gui-flow.md`다. 현재 `work/engine` 작업본에는 세 문서가 없으며, 팀원 브랜치 통합 후 실제 Windows 버전·배율·대상 버전과 사례별 관찰·판정을 확인해야 한다. 기존 RC1 검증 기록과 이번 소스 이관 확인은 별개다.
