# 가림캡처

메신저 화면이나 문서 이미지를 공유하기 전에 이름·전화번호·이메일·계정 ID 후보를 찾아 가리는 Windows 데스크톱 앱입니다. 화면을 직접 캡처하거나 로컬 PNG를 열어 결과를 확인하고, 다른 앱에 이미지로 붙여넣을 수 있습니다. 이 작업본은 오픈소스기초설계 팀 프로젝트의 2026년 11월 23일 평가 소스에서 분리한 2026년 11월 25일 리팩터링 소스입니다.

아래 다운로드·ZIP 해시·`release/` 기록은 **원 평가본**을 가리킵니다. 이 작업본의 수정 코드를 담은 새 실행 ZIP은 만들지 않았습니다. `application.sha256`와 `release/source-runtime-map.json`도 당시 대응 증거로 보존했으므로 현재 수정 소스의 일치 증명이 아닙니다.

이 작업본에 복사된 번들 런타임으로 수정 코드를 여는 개발 진입 명령입니다. 작업본 루트에서 실행합니다. 최초 준비·새 PC 설치를 재검증했다는 의미는 아니며, 전후 Windows 동작 검증 결과는 별도 작업 보고에서 확인합니다.

```powershell
.\runtime\gui\python.exe -B -X utf8 start.py
```

**[Windows x64 실행 ZIP 다운로드](https://github.com/HighKcal/capture-masking-private/releases/download/eval-20261123/capture-masking-eval-20261123-windows-x64.zip)** · [평가 버전 릴리스](https://github.com/HighKcal/capture-masking-private/releases/tag/eval-20261123)

## 원 평가 ZIP 실행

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

## 유지보수: 실행 흐름과 변경 경계

처음 읽을 때는 [start.py](start.py) → [app.Window](experiments/gui-selection-v0/app.py) → [core.Session](experiments/gui-selection-v0/core.py) 순서로 시작하세요. `experiments/*-v0`, `*-v1`은 평가 당시 이름을 유지한 제품 코드입니다. 일반 import 외에 `dependencies.load`, `spec_from_file_location`, 검사한 소스의 `exec(compile(...))`가 있으므로 정적 참조가 적다는 이유로 삭제하거나 옮기면 안 됩니다. 빈 `catalog.json`의 저장본 입력도 `--case`/검증 API와 연결된 경로로 보존했습니다.

`app.py`는 입력·완료 이벤트·승인·복사를 조정하고, `flow_view.py`는 `ImageView`/RGB→Qt 변환과 `describe_flow_state`의 표시 문구 계산·배치를 맡습니다. 표시 코드에서 `app`를 역으로 import하지 않습니다. 기존 호출자는 `app.ImageView`, `app.qimage`, `Window.flow_state()` 등 같은 이름을 계속 사용할 수 있습니다. 화면 문구 계산은 기존 상태/버튼 조회 순서 그대로이며 상태를 바꾸거나 복사 허가를 내리지 않습니다.

| 단계와 진입점 | 받는 것 → 넘기는 것 / 소유권 |
|---|---|
| `Window.start_capture` → `capture_ui.CaptureFlow` | 주 모니터 한 번의 RGB 캡처에서 영역 확정 → `CapturedInput`. 오버레이 좌표는 `capture_backend.RasterTransform`이 실측 화면/이미지 크기로 픽셀 경계에 대응시킵니다. |
| `Window.open_image` / `capture_finished` → `FreshController` | 파일 경로 또는 분리된 RGB bytes → 교체 가능한 다음 `Work` 하나. 새 입력은 이전 결과를 무효화합니다. |
| `fresh_storage.Storage` → `ValidatedInput` | 파일/캡처를 공통 RGB8 `input.png` 스냅샷으로 검증·잠금 → 원본 pixels/출처를 복사한 불변 객체. 원본 유효성과 분석 성공은 별개입니다. |
| `FreshController._run` → `fresh_worker.main` | 새 `request_id`/입력 해시/세대 → Job 안에서 실행하는 요청별 OCR worker. `GO` 후 격리 설정을 설치하고 진행/결과 JSON을 씁니다. |
| `fresh_engine.analyze` | RGB → RapidOCR 원문/좌표 → `cpu_model_adapter.NameModel` 및 규칙 → FIELD/RECALL/ACCOUNT와 추가 보정 → 상세좌표 연결. 기본 `resident-ner`는 NER 모델만 유지하고 각 입력의 추론·OCR·후처리는 새로 수행합니다. |
| `fresh_consumer.adopt` | Job 종료/NER 쓰기권 반납 후 산출물 → 부모 Snapshot과 대조, 소스 핀 검사, 후처리·좌표 독립 재계산 → `Document`. 모델 추론은 다시 실행하지 않습니다. |
| `Window.fresh_completed` / `_completed` | 세대·의도가 맞는 완료만 `Session`에 반영 → 후보 행과 계획 예약. 로컬 완료는 `_complete_load`, `_complete_plan`, `_complete_render`가 각각 담당합니다. |
| `core.build_plan` → `_build_candidate_mask` | 현재 선택과 Document → 원본 좌표 bool 마스크/미해결/넓은 대체/해제 후보 겹침. 해제 후보도 계산해 겹침을 알립니다. |
| `core.render` → `Session.accept_result` | 승인된 Plan → 원본 복사본에 검정+유형 라벨을 적용한 실제 RGB → 전 픽셀 검증 후 미리보기. 화면의 반투명 예상 영역 자체를 복사하지 않습니다. |
| `Window.publish_result` → `win_clipboard.publish_rgb` | 현재 출력 token/RGB 재검사 → CF_DIB 게시 및 다시 읽기 검증 → 영수증. 자동 복사는 예약 후 다른 클립보드 내용이 생기면 중단합니다. |

좌표와 문자열은 다음 기준을 유지합니다. RGB는 `uint8[height,width,3]`, 마스크는 `bool[height,width]`이며 라이브러리에 넘기는 `size`는 반대 순서인 `(width,height)`입니다. 후보 다각형과 마스크는 잘라낸 입력의 왼쪽 위 `(0,0)` 기준 원본 픽셀입니다. Qt scene도 같은 좌표를 사용하고 화면 맞춤·확대는 view 변환으로만 처리합니다. 캡처의 화면 원점/DPI를 탐지 좌표에 다시 더하지 않습니다. OCR 후보 `segments`는 `block_id`가 가리키는 원문에 대한 Python 코드 포인트 `[start,end)`이며 바이트/UTF-16 단위가 아닙니다. 정규화·결합 규칙은 원문 위치 대응을 유지하고 consumer가 원문 슬라이스를 다시 검사합니다. `possible`은 대응이 가능하다는 뜻이며 글자 전체 가림을 보장하지 않습니다.

상태의 소유자와 수명도 분리돼 있습니다.

| 값 | 변경 시점 / 폐기 기준 |
|---|---|
| `Session.generation` | 새 입력과 같은 입력 재분석마다 증가합니다. 이전 세대의 분석/계획/렌더는 채택하지 않습니다. |
| `Session.revision` | 선택·모드·ON/OFF·가림 옵션 등 출력 조건 변경 시 증가합니다. 계획, 표현 설정, 결과와 경고 승인을 무효화합니다. |
| `Window.intent` | 입력 교체·분석 재시도·ON/OFF·취소 의도를 구별합니다. controller의 입력/분석 결과 채택은 generation과 intent 모두 맞아야 합니다. 일부 `fresh_idle` 경로는 결과 채택 없이 작업 종료에 따른 현재 화면·준비를 갱신할 수 있습니다. |
| `Window.copy_attempt` | 모달 경고 확인/복사 시도를 구별합니다. 확인창 안에서 다른 입력 이벤트가 처리돼도 옛 복사를 이어가지 않습니다. |
| `Plan.token` / `Session.output_token()` | 계획 전체 해시 / 그 계획에 고정한 폰트·라벨 설정까지 포함한 출력 해시. OFF는 검증 원본용 별도 token입니다. |
| `request_id` / NER `epoch` | 파일 기반 분석 요청 / 상주 NER 프로세스 수명을 구별합니다. 입력 세대와 같지 않습니다. |

취소는 계산 결과를 폐기하는 일과 프로세스 종료를 기다리는 일이 나뉩니다. 로컬 `Future.cancel()`은 이미 실행 중인 작업을 멈추지 못하므로 완료 태그를 다시 검사합니다. 외부 worker 취소는 소유 Job 전체 종료 후 파일을 정리합니다. 정리 실패는 ON/OFF 모두 복사를 차단합니다. 일부 분석 오류는 검증 원본을 남겨 재시도할 수 있지만, 입력 소속 오류는 원본도 차단합니다. 취소 자체는 OFF 전환이 아니므로 자동으로 원본 복사 권한을 주지 않습니다. 오류를 정상 후보 0개로 바꾸지 않습니다.

`timing`의 `*_seconds`는 `perf_counter`로 측정한 경과 초이고 `*_ms`는 밀리초입니다. controller의 `total_seconds`는 worker 시작 직전부터 결과 채택까지, `controller_ready_seconds`는 큐 대기·입력 준비·요청 정리·NER 응답 확인까지 포함합니다. 모델 준비와 추론 시간은 별도 필드로 남습니다. 독립 재계산 비교에서 측정 시간만 제외하는 코드는 중복 검증의 예외 조건이며 제거하면 안 됩니다.

변경하려는 정책별 확인 위치는 다음과 같습니다.

| 변경 대상 | 먼저 확인할 코드와 경계 |
|---|---|
| 기본 ON/자동·개별 선택 기억 | `core.Session.__init__`, `_apply_selection`, `app.Window`의 대기창 설정. 개별 승인 최초 상태는 전체 선택입니다. |
| 자동 복사·후보 0개·넓은 대체/미해결 승인 | `Window.normal_zero_capture`, `automatic_prepare`, `confirm_plan`, `publish_result`, `Session.ready_to_publish`. 빈 선택과 정상 후보 0개의 자동 원본 복사를 합치지 않습니다. |
| PNG/크기/메모리 한도·임시 입력 수명 | `fresh_storage._decode_rgb8_png`, `fresh_protocol.MAX_*`, `Storage`와 `FreshController._loop`. |
| OCR/이름 모델·후처리 순서 | `fresh_engine.analyze`, `cpu_model_adapter`, `resident_protocol.MODEL_PIN`, 동결 알고리즘 파일. producer와 consumer가 함께 확인해야 합니다. |
| 좌표·마스크 모양 | 동결된 `ocr-coordinate-refinement-v0/refine.py`, `ocr-coordinate-refinement-v1/mask_method.py`, `contact-coordinate-fix-v0/tail_boundary.py`, 그 호출자인 `core._build_candidate_mask`. |
| 유형 라벨·화면 유형명 | 실제 픽셀은 `type_labels.py`, 화면 명칭은 `flow_view.TYPE_NAMES`. 화면 명칭과 출력 라벨은 서로 다른 표현 정책입니다. |

이번 리팩터링은 위 정책·프로토콜·모델·처리 순서를 변경하지 않습니다. 후보별 마스크 계산과 GUI 완료 처리를 작은 함수로 나누고, 표시 책임은 기존 `flow_view.py`로 모았으며 같은 화면 유형명 사전 3곳을 하나로 합쳤습니다. AST에서 읽히지 않고 제품/검증 코드의 외부 참조도 없는 import 및 이동 후 불필요한 Qt import를 제거했습니다. `Document/Plan` 재검사, consumer의 독립 재계산, 렌더 후와 복사 전후 픽셀 검증은 서로 다른 시점의 변경을 검출하므로 유지했습니다.

해시 경계는 세 종류입니다. `METHOD_FREEZE.json`의 40개 파일 및 `resident_protocol`의 개별 알고리즘 `*_SHA`는 고정돼 있어 **주석만 바꿔도** 실행이 거부됩니다. 이 파일들은 원 바이트로 보존했고 위 표와 호출부 주석에서 설명합니다. 반면 GUI/worker 생산 파일은 시작 당시 해시를 요청/epoch에 결합해 **실행 중 변경**을 막습니다. 기존 `app.py` 검사 범위에서 이동한 표시 코드도 계속 보호하려고 `resident_protocol.GUI_SOURCES`에 `flow_view.py`를 추가했습니다. 검사 해제나 고정 방법 핀 갱신은 하지 않았습니다. 수정 후 새 프로세스로 실행해야 합니다. 마지막으로 `application.sha256`·런처·`release/source-runtime-map.json`은 원 배포의 고정 기록입니다. 개발용 `distribution/rc1/build.py`가 수행했던 경로 치환은 이미 이 소스에 반영돼 있으며, 수정 작업본을 원 평가 ZIP처럼 재조립하려고 과거 대응표를 덮어쓰면 안 됩니다.
