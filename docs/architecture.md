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
| 입력·캡처 | `src/{platform}/gui/capture_*` | 원본 크기, PNG 검증, 취소 시 이전 입력 보존 |
| OCR 연결 | `ocr-adapters-v0`, `ocr-ner-link-v0` | 텍스트·박스·정상 빈 결과/실패 구분 |
| 이름·연락처 | `text-detection-ab-v0` 및 각 보정 단계 | 코드 포인트 `[start,end)`, 보정 전후 원문 대응 |
| 좌표·영역 | `ocr-coordinate-*`, `contact-coordinate-fix-v0`, `account-field-link-v1` | 원본 픽셀, 세부 위치와 넓은 대체 영역 구분 |
| 선택·출력 상태 | `gui/core.py` | generation, 후보·선택 버전, 출력 token |
| 처리 수명 | `gui/fresh_controller.py`, worker, storage | 취소·부모 종료·세션 회수·입력 소속 |
| 화면 | `gui/flow_view.py`, `app.py` | 표시와 상태 소유권 분리, UI 스레드 채택 |
| 복사 | `gui/win_clipboard.py` / `linux_clipboard.py` | 실제 RGB, 현재 출력만 전달 |

`src/windows`와 `src/linux`는 OS별 계약을 담은 제품 소스다. 공통 계산 단계도 독립 트리에 보존해 기존 동결 명세와 플랫폼 검증 대상이 섞이지 않게 했다. 무조건 공통 디렉터리로 합쳐 코드 줄 수를 줄이기보다 검증한 대상의 대응을 우선했다. 각 `v0/v1` 이름은 동적 로더·method freeze에서 사용하므로 디렉터리명만 바꾸지 않는다.

GitHub에서 읽는 구조와 실행용 폴더는 `scripts/assemble.py`로 연결한다. `source-map.json`은 양쪽 경로·크기·해시를 기록한다. 과거 manifest는 그대로 보존하며 이후 수정은 전후 해시를 별도로 명시한다.

## 상태와 개인정보 경계

입력 교체, 후보·선택 변경, 모드·ON/OFF 전이는 이전 결과를 무효화한다. worker의 늦은 결과나 취소 전 결과는 현재 request/generation과 맞지 않으면 채택하지 않는다. 정상 후보 0개는 성공한 처리에서만 인정한다.

처리 중 원본·OCR 결과는 로컬 세션 파일에 존재할 수 있다. 앱은 이 데이터를 외부 분석 서비스에 전송하지 않는다. Windows 최초 실행의 런타임 구성요소 취득과 Linux 설치 의존성 취득은 별도 네트워크 동작이다. [설치 안내](installation.md)에 이를 명시한다. 공개 시험은 합성 자료를 사용하며 개인 원본·OCR 문자열·미검토 로그를 Git에 올리지 않는다.

클립보드·PNG는 사용자가 공유할 실제 출력이다. Windows는 owner·sequence·제외 형식·DIB 픽셀을 확인하며 짧은 잠금 경합만 제한적으로 기다린다. 다른 앱이 중간에 복사한 항목을 자동 복사로 덮어쓰지 않는다. Linux의 클립보드 소유권을 유지하려면 붙여넣는 동안 앱을 켜 둔다.
