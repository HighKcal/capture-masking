# 구조와 책임

```mermaid
flowchart LR
    A[영역 캡처 / PNG] --> B[검증된 원본 RGB]
    B --> C[RapidOCR 문자열과 위치]
    C --> D[이름 모델 / 연락처 규칙]
    D --> E[원문 구간과 원본 좌표 연결]
    E --> F[Session 후보와 선택]
    F --> G[계획 검증 / 실제 픽셀 가림]
    G --> H[미리보기]
    H --> I[복사 / Linux PNG 저장]
```

| 책임 | Windows / Linux의 경로 | 경계 |
|---|---|---|
| 입력·캡처 | `capture/`, `runtime/storage.py` | 원본 크기, PNG 검증, 취소 시 이전 입력 보존 |
| OCR 연결 | `engine/ocr/`, `engine/pipeline/` | 텍스트·박스·정상 빈 결과/실패 구분 |
| 이름·연락처 | `engine/detection/`, `engine/contacts/`, `engine/context/` | 코드 포인트 `[start,end)`, 보정 전후 원문 대응 |
| 좌표·영역 | `engine/geometry/`, `engine/fields/`, `engine/accounts/` | 원본 픽셀, 세부 위치와 넓은 대체 영역 구분 |
| 선택·출력 상태 | `gui/session.py` | generation, 후보·선택 버전, 출력 token |
| 처리 수명 | `runtime/controller.py`, `runtime/analysis_worker.py`, `runtime/storage.py` | 취소·부모 종료·세션 회수·입력 소속 |
| 화면 | `gui/view.py`, `gui/window.py` | 표시와 상태 소유권 분리, UI 스레드 채택 |
| 복사·저장 | `output/windows_clipboard.py`, `output/linux_clipboard.py`, `output/png.py` | 실제 RGB, 현재 출력만 전달; PNG 저장은 Linux |

표의 경로는 각각 `src/windows/`와 `src/linux/`를 기준으로 한다. 두 플랫폼은 독립된 소스 트리를 유지한다. 기존 파일을 역할별로 옮겼으며 함수나 클래스, 탐지 규칙, 화면 동작은 바꾸지 않았다. 한 파일에 여러 역할이 있는 경우에도 파일 전체를 그대로 옮겼다.

GitHub에서 읽는 구조와 실행용 폴더는 `scripts/assemble.py`로 연결한다. `packaging/{platform}/source-map.json`의 키는 릴리스 내부 경로이고 `repository_path`는 현재 저장소 경로다. 조립할 때 파일의 크기와 해시를 확인하고 릴리스와 같은 위치에 배치한다. 0.1.2에서는 import와 동적 로딩을 플랫폼별 모듈 이름으로 연결하고, 설정과 자산 참조도 새 실행 경로에 맞췄다. 함수와 탐지 규칙, GUI 처리 흐름은 유지했다. 실행은 저장소 루트의 `run.py`를 사용한다.

PR #20의 저장소 폴더 정리에서는 Windows 63개, Linux 72개 소스 파일의 바이트를 모두 유지했다. 이동 전후 경로와 SHA-256은 [파일 이동 기록](qa/source-layout.json)에 있다. 예전 `account-field-link-v0/v1`은 `engine/accounts/`에, 좌표 보정 단계는 `engine/geometry/`와 `engine/ocr/`에 모았다. 이전 단계의 파일도 삭제하거나 다른 구현으로 교체하지 않았다. 이 단계에서는 공개 ZIP/DEB를 변경하지 않았다. 이후 0.1.2 배포본부터 같은 폴더 구성을 적용했다. 이전 소스 매핑표와 고정 명세는 [runtime-layout](history/runtime-layout/)에 그대로 남겼고, 새 경로와 변경 전후 해시는 현재 source-map.json에 기록한다. 모델과 폰트 해시는 유지한다.

## 상태와 개인정보 경계

입력 교체, 후보·선택 변경, 모드·ON/OFF 전이는 이전 결과를 무효화한다. worker의 늦은 결과나 취소 전 결과는 현재 request/generation과 맞지 않으면 채택하지 않는다. 정상 후보 0개는 성공한 처리에서만 인정한다.

처리 중 원본·OCR 결과는 로컬 세션 파일에 존재할 수 있다. 앱은 이 데이터를 외부 분석 서비스에 전송하지 않는다. Windows 최초 실행의 런타임 구성요소 취득과 Linux 설치 의존성 취득은 별도 네트워크 동작이다. [설치 안내](installation.md)에 이를 명시한다. 공개 시험은 합성 자료를 사용하며 개인 원본·OCR 문자열·미검토 로그를 Git에 올리지 않는다.

클립보드·PNG는 사용자가 공유할 실제 출력이다. Windows는 owner·sequence·제외 형식·DIB 픽셀을 확인하며 짧은 잠금 경합만 제한적으로 기다린다. 다른 앱이 중간에 복사한 항목을 자동 복사로 덮어쓰지 않는다. Linux의 클립보드 소유권을 유지하려면 붙여넣는 동안 앱을 켜 둔다.
