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

`app.py`는 Qt 이벤트·비동기 작업·모달 승인·OS 게시를 조정합니다. `core.Session`은 현재 입력/선택/출력 상태와 그 전이, 정상 0개·실제 가림 사실을, `core.CaptureCopyIntent`는 한 캡처의 복사 예약 소속을 맡습니다. `FlowView(QWidget)`는 검토 화면의 위젯 생성·배치·후보 행·편집 중 재진입 방지·확대/포커스를 소유합니다. Window는 Qt signals를 구독하고 상태/활성화/표시값을 전달하며, FlowView는 Qt parent의 Window 필드나 Session을 읽지 않습니다. `flow_view.py`의 `describe_input`, `describe_interruption`, `describe_progress`, `describe_result`는 명시적으로 받은 입력만 읽어 문구를 만듭니다. Window 전체를 전달해 내부 필드를 읽던 계산은 제거했습니다. `Window.flow_state`에는 정리 실패→입력 차단→취소→분석 실패의 화면 우선순위와 Qt 작업 상태 조회가 남습니다. 문구 계산은 상태를 바꾸거나 복사 허가를 내리지 않습니다.

기존 `app.ImageView`, `app.qimage`, `app.CaptureCopyIntent`, `Window.flow_state()` 이름을 유지합니다. 기존 검증/호출 참조가 확인된 Window의 `tree`, `source_view`, `result_view`, `tabs`, `masking_on`, `mode_combo`, `none_button`, `retry_button`, `status`, `prepare_button`, `copy_button`은 읽기 property로 실제 FlowView 위젯을 반환합니다. 임의 속성 자동 위임이나 위젯의 두 번째 저장소는 두지 않습니다. `flow_view.describe_flow_state(window)`는 이전 호출자용 위임 함수이고 실제 문구 함수에서는 Window/위젯을 읽지 않습니다. 표시 모듈은 `app`를 역으로 import하지 않습니다.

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

상태를 바꾸려면 Window에서 필드를 직접 조합하지 않고 다음 Session 연산을 사용합니다. process/Qt/클립보드 객체는 Session으로 넘기지 않습니다.

| 상태 전이 | 남는 값과 무효화 시점 |
|---|---|
| `begin_input(preserve_input=...)` | 세대를 올리고 revision을 0으로 시작합니다. 새 입력은 기존 입력/차단을 지우고, 재시도는 검증 입력/차단을 보존합니다. 분석·선택 기억·계획·결과·승인은 지웁니다. |
| `set_enabled` → `prepare_reanalysis_after_toggle` | 먼저 ON/OFF와 선택을 적용하고 revision을 한 번 올립니다. Window의 복사 의도/표시 정리 뒤, ON에서 정상 분석을 재사용할 수 없을 때만 분석·선택 기억을 지웁니다. 두 연산을 합치면 중간 UI 예외 때 기존 분석이 남는 순서가 달라지므로 나눴습니다. 후자는 revision을 다시 올리지 않습니다. |
| `analysis_requested`, `reject_analysis_request` | 전자는 ON이고 Document가 없는 분석을 running으로 표시합니다. 제출 거부는 입력 차단+failed로 남기되 이미 무효화한 revision을 다시 바꾸거나 기존 Document/입력을 지우지 않습니다. |
| `fail_analysis(has_snapshot=...)` | Document·현재 선택·파생 출력을 폐기하고 revision을 올립니다. 개별 선택 기억·원본 객체는 남기며, 검증 스냅샷이 없으면 입력을 차단합니다. 이미 차단된 입력의 controller snapshot 조회는 생략합니다. |
| `cancel_analysis`, `finish_analysis_cancellation` | 취소 의도는 개별 선택 기억까지 지우고 revision을 올리지만 입력은 남깁니다. 종료 알림은 이미 complete인 분석을 덮지 않고 추가 revision을 올리지 않습니다. 취소 요청 자체가 거부되면 `block_input`으로 복사 허가만 잠급니다. |
| `block_cleanup`, `reject_input_result` | 정리 실패는 입력 차단+revision 증가입니다. 로컬 표시/결합 실패는 입력 차단→오류 문자열 변환→출력 무효화 순서이며 revision은 유지합니다. 둘 다 원본·Document 객체를 임의로 없애지 않습니다. |
| `validate_analysis_provenance`, `accept_document` | worker 결과의 input_info 결합과 Document/원본 전체 검증은 별개 시점입니다. 앞 검증이 실패하면 Document를 채택하지 않습니다. 이후 현재 세대만 받아 선택을 초기화/복원합니다. |
| `confirm_fallback`, `confirm_incomplete` | Window가 모달 반환 뒤 현재성을 확인한 Plan token의 승인을 저장합니다. 선택/모드 변경으로 계획이 무효화되면 승인도 지웁니다. |

`fresh_completed`에는 controller의 전역 정리 실패 우선 처리, envelope의 intent/generation 폐기, idle 예외, 다음 작업 예약과 사용자 알림이 남습니다. 이 함수는 Session 필드에 직접 대입하지 않습니다. 이 조정 책임을 Session에 옮기면 프로세스·Qt 수명과 분석 데이터가 다시 결합되므로 유지합니다.

취소는 계산 결과를 폐기하는 일과 프로세스 종료를 기다리는 일이 나뉩니다. 로컬 `Future.cancel()`은 이미 실행 중인 작업을 멈추지 못하므로 완료 태그를 다시 검사합니다. 외부 worker 취소는 소유 Job 전체 종료 후 파일을 정리합니다. 정리 실패는 ON/OFF 모두 복사를 차단합니다. 일부 분석 오류는 검증 원본을 남겨 재시도할 수 있지만, 입력 소속 오류는 원본도 차단합니다. 취소 자체는 OFF 전환이 아니므로 자동으로 원본 복사 권한을 주지 않습니다. 오류를 정상 후보 0개로 바꾸지 않습니다.

`timing`의 `*_seconds`는 `perf_counter`로 측정한 경과 초이고 `*_ms`는 밀리초입니다. controller의 `total_seconds`는 worker 시작 직전부터 결과 채택까지, `controller_ready_seconds`는 큐 대기·입력 준비·요청 정리·NER 응답 확인까지 포함합니다. 모델 준비와 추론 시간은 별도 필드로 남습니다. 독립 재계산 비교에서 측정 시간만 제외하는 코드는 중복 검증의 예외 조건이며 제거하면 안 됩니다.

변경하려는 정책별 확인 위치는 다음과 같습니다.

| 변경 대상 | 먼저 확인할 코드와 경계 |
|---|---|
| 기본 ON/자동·개별 선택 기억 | `core.Session.__init__`, `_apply_selection`, `app.Window`의 대기창 설정. 개별 승인 최초 상태는 전체 선택입니다. |
| 자동 복사·후보 0개·넓은 대체/미해결 승인 | `core.CaptureCopyIntent`, `Session.normal_zero_capture`, `Window.normal_zero_capture`, `automatic_prepare`, `confirm_plan`, `publish_result`, `Session.ready_to_publish`. 빈 선택과 정상 후보 0개의 자동 원본 복사를 합치지 않습니다. |
| PNG/크기/메모리 한도·임시 입력 수명 | `fresh_storage._decode_rgb8_png`, `fresh_protocol.MAX_*`, `Storage`와 `FreshController._loop`. |
| OCR/이름 모델·후처리 순서 | `fresh_engine.analyze`, `cpu_model_adapter`, `resident_protocol.MODEL_PIN`, 동결 알고리즘 파일. producer와 consumer가 함께 확인해야 합니다. |
| 좌표·마스크 모양 | 동결된 `ocr-coordinate-refinement-v0/refine.py`, `ocr-coordinate-refinement-v1/mask_method.py`, `contact-coordinate-fix-v0/tail_boundary.py`, 그 호출자인 `core._build_candidate_mask`. |
| 유형 라벨·화면 유형명 | 실제 픽셀은 `type_labels.py`, 화면 명칭은 `flow_view.TYPE_NAMES`. 화면 명칭과 출력 라벨은 서로 다른 표현 정책입니다. |

이번 리팩터링은 위 정책·프로토콜·모델·처리 순서를 변경하지 않습니다. 첫 검토에서는 후보별 마스크 계산·GUI 완료 처리·표시 코드를 분리하고 유형명 사전 3곳을 합쳤습니다. 두 번째 검토에서는 GUI에서 처리 계층까지 전체 흐름을 확인했습니다. 세 번째 검토에서는 남아 있던 Window의 Session 직접 변경과 위젯 공유 소유권을 위 전이/FlowView 경계로 정리했습니다. 아래 표는 현재 구현을 기준으로 한 개선·유지·보류 판단입니다. “유지”는 검토 제외라는 뜻이 아니라 현재 책임이 응집돼 있거나 검사 시점/실패 의미가 달라 합치지 않았다는 뜻입니다.

| 책임과 실제 파일·함수 | 판단과 구현 결과 / 남긴 이유 |
|---|---|
| 시작·배포 경로: `start.py`, `release/BUILD.md`, 개발본 `distribution/rc1/build.py` | **유지.** 시작 코드는 작업본의 GUI 경로를 실행합니다. 원 평가 소스에는 빌드 당시 경로 치환이 이미 반영됐습니다. experiments 버전명은 제품 import 경로이므로 정리 대상 이름으로 취급하지 않습니다. |
| 캡처 좌표·버퍼: `capture_backend.RasterTransform/_read_screen`, `capture_ui.CaptureFlow/SelectionOverlay` | **유지+설명.** native 화면·Qt 논리 좌표·원본 픽셀 사이 변환과 숨김/future/overlay 수명이 이미 한 책임으로 묶여 있습니다. 반개구간 ROI, RGB 사본, 취소 후 큐 회수 전 창 복원 금지를 한국어로 명시했습니다. 임의 DPI/다중 모니터 확장은 별도 정책입니다. |
| 파일·원본: `fresh_storage._decode_rgb8_png/Storage`, `capture_input.CapturedInput`, `verified_input.ValidatedInput` | **유지.** 두 입력을 RGB8 스냅샷/불변 pixels로 합치되 파일 해시와 RGB 해시는 구별합니다. 경로/소유 잠금/재검사/정리 검사는 대상 시점이 달라 제거하지 않습니다. 입력 소속 실패는 현재 입력을 차단하고 새 입력은 허용합니다. |
| 작업·취소·정리: `FreshController._loop/_run`, `fresh_worker.main`, `win_job.ManagedProcess` | **유지+설명.** 소유 스레드가 Work·Storage·프로세스를 함께 관리해야 오류 뒤 무엇을 정리할지 알 수 있습니다. 별도 controller/mixin으로 분산하지 않았습니다. root 종료와 Job 자손 종료를 구별하며 정리 실패는 전체 복사를 잠급니다. |
| OCR 표준화: `ocr-adapters-v0/common.finalize/_normalize_unit`, `adapters/rapid.Adapter.infer` | **개선.** 닫힌 지역 함수에 섞여 있던 unit 정규화를 명시 입력/이슈 반환 helper로 분리했습니다. caller unit은 먼저 복사하며 전체 상태/부모 연결은 finalize가 집계합니다. 정상 빈 결과·실패·indeterminate와 오류 검사 순서를 유지합니다. |
| 이름·연락처: `cpu_model_adapter.NameModel/assemble`, `text-detection-ab-v0/pipeline.accept_raw/single_path`, `improved` | **유지+설명.** RAW→N1, 독립 C1→FULL과 block 단위 실패 의미를 한국어로 밝혔습니다. 빈 block의 모델 예외는 RAW 상태 재집계에서 ok가 될 수 있으나 오류 기록을 지우지 않고 resident_ner.require_model_success가 채택을 거부합니다. 이름·정규식/BIO 정책은 변경하지 않았습니다. |
| 판단 문자열→원문: `detectors.views/mapped_segments`, `pii-recall/improvement.normalize_view/mapped_segments`, `spaced-email/email_rule.normalize/_segments` | **유지+설명.** 일반 Unicode 정규화가 아니라 허용한 구분자/공백만 변환합니다. recall의 None mapping은 후보 포함 시 거부, spaced-email의 None은 OCR 조각 사이 가상 문자이므로 생략합니다. 비슷한 코드를 합치면 의미가 달라져 유지했습니다. |
| 후처리 순서: `fresh_engine.build_postprocess_baseline/apply_*`, FIELD/RECALL/ACCOUNT 규칙 | **유지.** FIELD→RECALL→ACCOUNT1→ACCOUNT2→이름/실제사례/공백 이메일의 순서를 보존합니다. 후보 중복 제거·보정도 단계별 감사/실패 의미가 달라 공통화하지 않았습니다. 변경 시 consumer의 독립 재생도 함께 검토해야 합니다. |
| 상세 OCR·좌표: `detail_adapter.extract`, `refine.refine_candidates/_detail_correspondence`, `detail_geometry.repair` | **개선.** segment의 상세 추출/부모·자식/토큰 정렬을 helper로 나눴습니다. 입력 소속·원문/coarse 검증과 전체 상태 집계는 호출자에 남습니다. 실패 polygon은 비우되 이미 확인한 token_mapping 진단은 보존합니다. native trace lock·finally 복원·원본 pixel 계약을 명시했습니다. |
| 좌표→mask: `mask_method.geometry/_envelope_geometry/candidate_mask`, `core._build_candidate_mask` | **개선.** 검증된 quad의 읽기 방향·끝 확장·볼록 외곽선 계산을 상태/fallback/계획 행 구성에서 분리했습니다. 수식/연산 순서/상수/픽셀 중심 포함 규칙은 유지합니다. GUI 후보별 검증·선택별 mask 합성도 분리했습니다. |
| 결과 채택: `fresh_consumer._read_bound_result/_verify_ocr_binding/_verify_postprocessing/_verify_ner_result/_adopt` | **개선.** 요청/부모 원본/파일 바이트→OCR binding→후처리/구간/좌표 재생→NER 영수증의 명시 단계로 분리했습니다. 검증 순서·오류 코드·마지막 deepcopy를 보존하며 모델을 재추론하지 않습니다. |
| 선택·무효화: `Session.begin_input/changed/discard_analysis/accept_*`, `Window._completed/fresh_completed` | **개선.** 새 입력·ON 재분석·제출 거부·분석 오류·취소·정리 실패·출력 검증 실패를 위 Session 명시 전이로 모았습니다. app의 Session 직접 대입을 제거했고 실패/취소의 선택 기억 차이와 원본 보존·차단·revision 횟수를 유지합니다. `prepare_reanalysis_after_toggle`은 set_enabled 뒤의 UI 정리 순서를 명시하며 추가 무효화를 하지 않습니다. |
| 표시·검토: `flow_view.FlowView/describe_*`, `ImageView`, `Window.flow_state` | **개선.** 문구 계산은 필요한 값/Session을 받고, 실제 `FlowView(QWidget)`는 위젯·행 편집·확대/포커스를 직접 소유합니다. Window의 20여 위젯 생성과 FlowView의 Window 필드 읽기를 제거하고 Qt signals/명시 표시값으로 연결했습니다. 배치·문구·키보드 동작을 바꾸는 화면 재설계는 하지 않았습니다. |
| 자동 복사·OS 게시: `CaptureCopyIntent.automatic_for/current_for`, `Session.normal_zero_capture/has_applied_mask`, `Window.automatic_prepare/confirm_plan/publish_result`, `win_clipboard.publish_rgb` | **개선+유지.** 예약은 캡처 확정 후 검증/분석 요청 전 sequence·세대·의도·revision·모드를 묶습니다. 값 판정은 core로 옮겼고 모달 후 현재성 확인, 게시 전후 픽셀 재검사, OS 영수증·오류 처리는 Window에 남겼습니다. CF_DIB 잠금·소유권 이전·부분 게시물 회수는 단일 트랜잭션이므로 쪼개지 않았습니다. |
| 최종 라벨: `type_labels.settings/layout/_best_rectangle`, `core.render/validate_pixels` | **유지+설명.** 유형명만 받는 독립 픽셀 renderer이며 원문/RGB/Qt를 받지 않습니다. 전체 union을 지운 뒤 patch를 쓰고 공간이 없으면 검정 가림을 유지합니다. 원본과 mask 밖 픽셀 및 최종 재현 결과 검사는 시점이 달라 유지합니다. |
| 상주/isolated NER: `resident_broker.NerBroker`, `resident_ner.Runtime/RequestGuard`, `ner_bootstrap` | **유지+설명.** 모델만 유지하고 case/result는 요청 수명으로 한정합니다. complete→release→부모 정리→ACK 순서를 유지합니다. Python audit 범위와 native I/O 격리의 한계를 명확히 했습니다. |
| 저장본·옛 CLI: `core.load_document`, `Window.open_key`, `runtime/run.py`, `integration.reused_inputs`, `coord_common.verify_freeze` | **보류.** 빈 catalog라도 `--case`/검증 API 참조가 있어 삭제하지 않았습니다. 옛 CLI 일부는 배포에 없는 freeze_guard/ner_worker/gallery에 의존하지만 동일 모듈의 apply_joint/validate_joint/api/load는 현재 GUI에서 사용합니다. CLI 재지원이나 모듈 API 분리는 별도 범위입니다. |

실제로 제거한 것은 중복 후보 tree 구성, 화면 유형명 사전, 읽히지 않는 import와 이동 뒤 불필요한 Qt import, 기존 큰 함수 안에 중복돼 있던 책임 경계입니다. 제품 API/파일을 “미사용처럼 보인다”는 이유로 삭제하지 않았습니다. `Document/Plan` 재검사, producer와 consumer의 독립 검증, 렌더 후/복사 전후 검사는 서로 다른 시점의 변조·불일치를 검출합니다.

해시 경계는 세 종류입니다.

1. **현재 작업 소스의 고정 핀:** 첫 검토에서는 원 알고리즘 바이트를 보존했습니다. 두 번째 검토에서는 필요한 구조/계약 주석을 바꾼 7개 파일의 `account-field-link-v1/METHOD_FREEZE.json.files`와 그 manifest의 `METHOD_SHA` 3곳, `resident_protocol.SPACED_EMAIL_SHA`를 실제 바이트로 갱신했습니다. 40개 파일 검증과 producer/consumer 양쪽 검증은 계속 활성입니다. manifest의 `baseline_method_sha256`는 과거 기준 식별자라 유지합니다. 세 번째 검토에서는 refine_candidates의 이름/분기 가독성 변경에 맞춰 해당 파일과 METHOD_SHA를 다시 갱신했습니다. 모델/가중치 핀은 바꾸지 않았습니다.
2. **시작/요청 소스 핀:** GUI/worker 생산 파일은 시작 당시 해시를 요청/epoch에 묶어 실행 중 변경을 거부합니다. 첫 검토 때 `app.py`에서 이동한 표시 코드의 보호를 유지하려고 `GUI_SOURCES`에 `flow_view.py`를 추가했습니다. 이번에는 새 제품 모듈을 만들지 않았습니다. 수정 뒤에는 새 프로세스로 실행해야 합니다.
3. **역사적 배포·캐시 기록:** `application.sha256`, 런처, `release/source-runtime-map.json`과 원 평가 ZIP은 변경하지 않았습니다. `account2_inputs.PRIOR_METHOD`는 옛 run.py CLI의 prior_method 경로, `integration.reused_inputs`는 과거 캐시 재사용, `coord_common.verify_freeze`는 옛 검증 API의 핀입니다. 현재 fresh_engine/consumer는 이 세 함수를 호출하지 않고 working METHOD 핀으로 검증합니다. 이들을 최신 GUI 성공처럼 재작성하거나 과거 캐시를 새 방법과 같다고 인정하지 않습니다. 이 작업본은 원 평가 ZIP 재조립의 대체 증거가 아닙니다.

첫·두 번째 검토의 증거는 작업본 밖 기존 evidence와 `../evidence/round2`에 보존했고, 세 번째 검토의 제품/검증 기록은 `../evidence/round3`에 보존했습니다. 처리 계층의 같은 합성/저장된 좌표 79건은 원 평가본·두 번째 스냅샷·이번 코드에서 의미 결과가 같았습니다(`processing-comparison.json`). 저장 좌표 재적용은 새로운 OCR/NER 추론 검증과 구별합니다. 실제 Windows 시작·OCR/NER worker·CF_DIB와 합성 CapturedInput 이후 캡처 처리 경로 및 전체 결과 비교는 해당 동결본의 별도 `test-*` 기록을 확인해야 합니다. 운영체제의 새 화면 영역 획득과 외부 앱 붙여넣기를 이번 검증에서 재실행했다는 뜻은 아닙니다. 기존 그림판 픽셀 차이와 긴 임시 경로의 worker 실패도 이번 리팩터링이 해결했다고 보지 않습니다.

별도 AGY 작업본은 읽기 참고만 했습니다. 핀 수집의 OSError를 다른 예외로 바꾸는 공통화와 controller의 지역 소유 상태를 함수 반환으로 옮기는 단계화는 실패/정리 계약을 바꿀 수 있어 가져오지 않았습니다. 1~3차 변경에는 새 정책이나 재현된 버그 수정을 포함하지 않았습니다. 아래 4차의 A1은 별도로 승인된 결함 수정이며, 지원 입력/DPI 확대·옛 CLI 재지원은 계속 별도 판단으로 남깁니다.


## 4차 최종 전달 정리

계속 사용하는 제품 경로는 `C:\capture-masking\output\REFACTOR-20261125\source`입니다. 3차 소스·시험·설정은 `../snapshots/round3-source`, 4차의 단계별 diff/해시와 검증은 `../evidence/round4`에 구분했습니다. 실행 ZIP을 다시 만들거나 역사적 `application.sha256`/`release/source-runtime-map.json`을 갱신하지 않았습니다. 이 폴더는 기존 런타임·모델을 사용하는 작업본이며, 런처의 과거 배포 해시와 다른 현재 소스를 직접 확인하려면 다음 명령을 사용합니다.

```powershell
Set-Location C:\capture-masking\output\REFACTOR-20261125\source
.\runtime\gui\python.exe -B -X utf8 .\start.py
```

| 항목 / 수정 위치 | 줄어든 관계와 유지한 계약 |
|---|---|
| **A1 빈 저장본 결함** — `Window.choose_input/open_key` | 목록이 비면 열기 버튼을 비활성화합니다. 키가 문자열이고 catalog에 정확히 한 번 있어야 현재 분석을 종료하고 새 입력을 시작합니다. 잘못된 키·중복 키는 입력/세대/선택/미리보기를 바꾸지 않습니다. 다이얼로그 진입의 자동 복사 의도 철회와 취소 정책은 유지합니다. 이는 3차와 의도적으로 다른 결함 수정입니다. |
| **R2 재계산 시간 비교** — `fresh_engine.relations_without_replay_times` | producer의 두 입력 영수증과 consumer 비교가 한 순수 projection을 사용합니다. relation 최상위와 account_stage/account_joint의 seconds만 제외하며 입력과 나머지 의미 필드는 보존합니다. 다른 범위인 run._without_timing 및 재귀 좌표 semantic은 합치지 않습니다. |
| **R1 렌더 요청** — `app.RenderRequest`, `Window.start_render/_complete_render/revoke_copy` | 태그와 캡처 복사 의도가 한 요청에 속하고 busy_render는 요청 존재에서 계산합니다. 요청 폐기는 Future 종료를 뜻하지 않습니다. 복사 없는 미리보기는 복사 의도 철회 뒤에도 완료할 수 있고, 복사할 렌더는 폐기합니다. 태그 확인 전 값/오류를 읽지 않는 검사와 출력 token·복사 시도·게시 직전 확인은 남깁니다. busy_copy/preparing/plan_request/plan_pending은 수명이 달라 유지합니다. |
| **R3 소스 선언** — `resident_protocol.METHOD_SHA/additional_source_pins` | METHOD 기대값과 추가 고정 소스 구성원은 한 곳에 선언합니다. helper는 파일을 읽거나 현재 해시를 기대값으로 채택하지 않습니다. worker는 기본 소스를 모두 읽은 뒤 비교하고 consumer는 파일마다 비교하는 기존 차이, 추가 소스 읽기 순서와 각 경계의 오류 변환은 그대로입니다. GUI/producer 목록 및 epoch 자산/모델 목록은 서로 다른 소속 계약입니다. |
| **B2 실패 설명** — `pipeline`/`resident_ner.require_model_success` | 빈 block에서 모델 예외 후 상태가 ok로 재집계될 수 있는 사실과 model_case 오류를 보고 채택을 거부하는 책임을 한국어로 명시합니다. 상태 계산·실패 정책은 바꾸지 않았습니다. |
| **R4 계산과 저장본** — `core`/`integration.verify_relation_binding` | core는 계산 소유처 integration과 mask_method를 기존 동적 모듈 이름으로 직접 로드합니다. account2_output은 load_document 안에서 저장본 검증에만 사용합니다. 관계 결합 검증은 integration이 소유하고 consumer가 직접 호출합니다. 과거 artifacts.verify_relation_binding 이름은 같은 함수를 가리켜 저장본/worker 호출자를 보존합니다. 저장본 재수출 사슬 자체와 옛 CLI를 삭제하지는 않습니다. |

고정 파일의 실제 바이트 변경은 METHOD_FREEZE의 해당 항목과 **한 곳의** resident_protocol.METHOD_SHA에 반영했습니다. 4차에서 pipeline은 설명만, integration과 ACCOUNT-01 artifacts는 관계 결합 검증의 위치만 바꿨습니다. 모델·가중치 핀과 검사 범위·횟수·실패 거부를 유지하며 실행 중 소스 변경은 계속 거부합니다. core의 직접 로더는 integration/mask_method의 기존 캐시 이름을 사용하고, 다른 경로의 동명 모듈은 거부합니다.

`validation/check_refactor_round4.py --stage a1|r2|r1|r3|r4|all`은 작은 경계 회귀입니다. 번들 GUI Python에 `-B -X utf8`을 주고 `--app-root`와 **새** `--work` 경로를 지정합니다. offscreen Qt·controller/게시/모델 대역을 사용하므로 실제 캡처나 OCR/NER/클립보드 검사라고 부르지 않습니다. R4는 원 평가본·3차·현재본을 별도 프로세스에서 로드해 두 import 순서와 계산 모듈 동일성을 비교합니다. 저장본 정상 fixture는 실제 catalog/run/PNG/Document 경계까지 통과하지만 account2_output.load_analysis 반환은 대역입니다. 실제 저장 loader의 경로 거부와 함수 불변은 별도로 확인하며, 빈 배포 catalog와 누락된 과거 CLI 생산 파일 때문에 완전한 과거 저장본의 정상 로딩은 확인하지 않았습니다.

최종 통합 검사는 기존 `check_refactor.py`, `check_refactor_transitions.py`, `check_refactor_state.py`, `check_refactor_guards.py`, `refactor_processing_cases.py` 및 새 round4 harness를 사용합니다. 4차의 core/view fixture는 private 렌더 필드 대입을 실제 start_render/clear_result 호출로 바꿨으므로 과거 시험 파일 해시와 다릅니다. 의미 결과·좌표·픽셀 비교와 이 시험 소스 차이는 별도로 보고합니다. 실제 실행 결과와 독립 리뷰 판정은 `../evidence/round4`의 최종 기록을 기준으로 하며, 과거 round3 결과를 현재 실행 결과로 대신하지 않습니다.

Window에는 Qt 이벤트·모달 반환 후 현재성 재검사·OS 게시 조정이 남습니다. controller의 작업/프로세스/파일 정리와 consumer의 독립 재계산도 각 소유권과 실패 의미 때문에 유지합니다. 기존 그림판 붙여넣기 색상 차이, 긴 작업 경로에서의 프로세스 시작 제약, 새 PC·실제 캡처/DPI 지원 확인은 이번 내부 정리로 해결됐다는 뜻이 아닙니다.
