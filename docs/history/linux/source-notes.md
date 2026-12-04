# 가림캡처 Linux — LINUX-01 v0.1

Ubuntu 24.04 x86-64에서 쓰는 CPU 버전입니다. 기존 GUI 디자인, 한국어 이름·전화번호·이메일·계정 ID 탐지, 개별 선택과 라벨을 포함한 실제 픽셀 가림을 유지했습니다. 직접 영역 캡처와 PNG 입력을 지원하며, 결과는 **버튼으로 이미지 복사 또는 PNG 저장**합니다. 자동 가림과 자동 복사는 다릅니다. Linux판은 자동으로 클립보드에 쓰지 않습니다.

캡처만 교체해서 끝나는 이식은 아니었습니다. Windows 전용 프로세스·임시 파일 관리, 폰트/실행 경로, 클립보드 게시를 함께 교체했습니다. Windows 원본 `refactoring-history-20261126/final-source`와 `output/REFACTOR-20261125/source`는 수정하지 않았습니다. 기준은 2026-11-26 최종 리팩터링 소스이며, Linux 분석 모드는 `isolated` 하나입니다.

## Ubuntu에서 실행하기

전달용 압축은 상위 폴더의 `garim-capture-ubuntu24.04-x86_64-v0.1.tar.gz`입니다. 소스·모델·폰트·합성 예제를 포함하며, Python 패키지는 첫 준비 때 설치합니다. 압축을 받았다면 전체를 풀고 **이 README가 있는 폴더**에서 터미널을 엽니다. `models`, `assets`, `experiments`도 함께 있어야 합니다. 아래 명령은 Ubuntu 24.04의 Python 3.12 기준입니다.

```bash
sudo apt-get install python3-venv libxcb-cursor0 libxcb-icccm4 libxcb-keysyms1 libxcb-xinerama0 libxkbcommon-x11-0 libopengl0 libegl1 libpipewire-0.3-0t64
python3 setup_linux.py
python3 launch_linux.py
```

첫 준비에서 Python 패키지를 내려받아 사용자 전용 실행 환경 3개를 만듭니다. CUDA/GPU는 필요하지 않습니다. 모델과 한글 폰트는 이 작업본에 들어 있으며, 이미지 분석 중 모델을 다운로드하지 않습니다. 실행 환경은 기본적으로 `~/.local/share/capture-masking/runtimes/linux-v0`에 있고, 설정은 `runtime/linux-paths.json`에 기록됩니다. 다른 PC나 폴더로 옮긴 뒤에는 `setup_linux.py`를 다시 실행합니다. 시스템 Python의 패키지를 바꾸지 않습니다.

이후에는 `python3 launch_linux.py` 또는 `sh start-linux.sh`로 실행합니다. 동봉한 합성 예제로 확인하려면 `python3 launch_linux.py --image examples/synthetic.png`를 사용합니다. 특정 파일로 시작하려면 `python3 launch_linux.py --image /절대/경로/합성입력.png`를 사용합니다. 런처는 GUI/OCR/NER 각각의 Python·패키지 버전을 확인합니다. `python3 verify_linux.py`로 확인 결과만 볼 수도 있습니다.

실행 명령과 설치 스크립트는 이 PC의 Ubuntu 24.04.4에서 실제 실행했습니다. 완전히 새로 설치한 별도 Ubuntu PC에서의 설치 검증까지 뜻하지는 않습니다. 기본 Ubuntu Desktop에는 화면 공유에 쓰는 GNOME·PipeWire·데스크톱 포털이 보통 포함됩니다. 이 서비스가 없는 Ubuntu Server/터미널 환경에서는 데스크톱을 준비해야 직접 캡처할 수 있습니다.

## 사용 순서

1. **영역 캡처**를 누릅니다. Ubuntu 기본 화면 환경에서는 시스템의 화면 공유 창에서 사용할 화면을 허용합니다. 앱의 정지 화면에서 영역을 드래그해 놓으면 선택됩니다. 전체 화면은 Ctrl+A → Enter, 취소는 Esc입니다. X11 환경에서는 시스템 공유창 없이 앱의 영역 선택창이 열립니다. 사용자가 환경 종류를 고를 필요는 없습니다.
2. **PNG 이미지 열기**로 파일을 분석할 수도 있습니다. 두 입력은 동일한 OCR·탐지·좌표·가림 흐름을 사용합니다.
3. **완전 자동**은 모든 후보를 가립니다. **개별 승인**은 모두 선택된 상태에서 시작하며, 항목별/전체 선택·해제가 가능합니다. OFF는 분석을 생략하고 검증한 원본을 준비합니다.
4. 미리보기를 확인하고 **이 이미지 복사**를 누른 뒤 다른 앱에서 Ctrl+V를 누릅니다. 앱을 켜 둔 상태에서 붙여넣으세요. **PNG 저장**은 현재 미리보기의 같은 픽셀을 저장합니다.

위치가 불확실하거나 가리지 못한 구간이 있으면 기존 확인 절차를 유지합니다. 실패·취소는 후보 0개 성공과 구별하며, 이전 입력의 결과를 현재 결과로 복사/저장하지 않습니다. 새 입력, 선택 변경, ON/OFF 전환 시 현재 출력의 세대/선택 토큰을 다시 확인합니다.

입력은 8비트 RGB 또는 완전히 불투명한 RGBA PNG입니다. 최대 파일 32 MiB, 한 변 8192px, 전체 8,388,608px이며 후보·마스크 메모리 제한도 적용됩니다. 투명/팔레트/16비트/APNG, 심볼릭 링크·하드링크 입력은 기존 보호 조건에 따라 거부합니다. 이름 탐지는 모든 이름·OCR 오류를 잡는 보장이 아니므로 최종 이미지를 확인해야 합니다.

## 캡처·출력과 데이터 처리

- **X11:** `QScreen.grabWindow(0)`로 앱이 있던 화면의 실제 래스터를 가져옵니다. 앱을 숨긴 뒤 캡처하고, 선택한 원본 픽셀을 공통 입력으로 보냅니다.
- **Wayland:** Qt `QScreenCapture` → ScreenCast 포털 → PipeWire에서 한 프레임을 메모리로 받습니다. 스트림을 중지한 뒤 같은 영역 선택 UI를 사용합니다. 화면을 실제 선택하는 권한창은 Ubuntu가 제공합니다. [Qt 공식 제약](https://doc.qt.io/qt-6/qscreencapture.html).
- GNOME의 대화형 Screenshot API는 원본을 클립보드와 파일에 저장하는 경로여서 사용하지 않습니다. ScreenCast 경로에는 앱의 원본 이미지 자동 저장·클립보드 게시가 없습니다. [GNOME 46 원본 구현](https://github.com/GNOME/gnome-shell/blob/46.0/js/ui/screenshot.js#L2032).
- 입력·OCR·후보 산출물은 `~/.cache/capture-masking/linux-v0/sessions`의 사용자 전용 0700 세션 안에 잠시 둡니다. 요청은 worker 그룹 종료 후 삭제하고, 입력은 교체/종료 시 삭제합니다. 강제 종료의 잔여 세션은 다음 시작 때 소유자와 worker 그룹 종료를 확인한 뒤 회수합니다. 사용자 원본 파일은 읽기만 합니다.
- Linux 파일 핸들은 `O_NOFOLLOW`, inode/해시, 협력적 `flock`으로 확인합니다. Windows의 커널 deny-write 핸들과 같다고 주장하지 않습니다. Python audit hook은 감사 이벤트 범위의 쓰기/네트워크 검사이며 OS 전체 sandbox가 아닙니다.
- 복사는 Qt 이미지 클립보드로 게시하고 즉시 크기·RGB를 확인합니다. 다른 프로그램의 복사물로 바뀌면 영수증만 무효화하고 덮어쓰지 않습니다. 앱 종료 후 유지, OS 클립보드 관리자 기록/동기화 제외는 보장하지 않습니다. [Qt 클립보드 문서](https://doc.qt.io/qt-6/qclipboard.html).
- 저장은 현재 토큰 검사 → 0600 임시 PNG → 재디코딩 픽셀 검사 → 토큰 재검사 → 원자적 파일 교체 순서입니다. 원본·탐지 문자열을 외부 서비스로 전송하는 기능은 없습니다.

## 실제 확인한 결과 — 2026-12-03

환경: WSL2 안의 **Ubuntu 24.04.4 x86-64 / Python 3.12.3**, CPU. 실제 Linux X11 서버(Xvfb+Openbox)와 실제 **GNOME 46.0 / Mutter 46.2 / xdg-desktop-portal 1.18.4 / GNOME 포털 46.2 / PipeWire 1.0.5**를 띄워 시험했습니다. GNOME은 별도 Xvfb 안의 nested Wayland 세션입니다. 포털 대역이나 가짜 화면 캡처가 아니라 이 Ubuntu 데스크톱의 실제 프레임을 받았습니다. Windows 호스트 화면과 개인 클립보드는 시험 대상으로 사용하지 않았습니다.

| 확인 항목 | 결과와 증거 위치 (`../evidence/`) |
|---|---|
| 실제 GUI PNG 분석·전체 가림·개별 선택·ON/OFF·수동 복사·PNG 저장 | `gui-flow-01/result.json`, `automatic.png`, `individual.png` 통과 |
| Windows 동일 Noto 폰트 기준과 최종 출력 비교 | 전체 가림/이름 해제 각각 모든 RGB 픽셀 일치. 저장 PNG와 별도 Qt 앱이 클립보드에서 붙여넣은 이미지도 일치 |
| X11 직접 영역 캡처→실제 분석→별도 앱 붙여넣기 | `capture-x11-02/result.json` 통과. 1600×1000 화면의 ROI `[80,120,1360,840)`가 합성 원본 1280×720과 일치 |
| X11 배율 조건 | `capture-x11-scale125-01/result.json`: `QT_SCALE_FACTOR=1.25`, 2000×1250에서 같은 픽셀·출력·붙여넣기 확인 |
| Ubuntu 기본 GNOME Wayland 직접 캡처→분석→붙여넣기 | `capture-wayland-03/capture/result.json` 및 최종 `final-capture-wayland/capture/result.json` 통과. ScreenCast 권한창에서 화면 허용 후 원본 ROI와 Windows 기준 최종 RGB 일치 |
| 권한창 대기 중 취소·앱 종료 | `capture-cancel-wayland-01/capture/result.json`: 출력 없음, 각각 약 1초의 확인 대기 안에 종료/정리 확인 |
| OFF 새 입력·정상 후보 0개·실행 실패·실제 분석 취소·분석 중 종료 | `transitions-01/result.json` 통과. OFF는 worker 생성 없음. 오류는 후보 0개로 처리되지 않음. 취소 후 요청 삭제와 프로세스 종료 확인 |
| 오래된 캡처 프레임 이벤트 | 같은 전이 시험에서 새 캡처를 중지하지 않는 회귀 검사 통과 |
| 강제 종료·즉시 세션 회수·링크 경로 거부 | `lifecycle-01.json` 통과. 실제 root/child 프로세스 생성 후 취소와 부모 SIGKILL로 모두 종료, live 그룹은 회수 보류 |
| 실제 실행 런처와 창 닫기 | `launcher-01/result.json`: `launch_linux.py --image` 실행→네이티브 창 생성→Alt+F4→정상 종료·세션 정리 |
| 버전·최종 소스와 원본 보존 | `environment.json`, `final-verification.json`, `source-manifest.json` |

합성 입력 PNG는 이전 V1 비교 입력과 같습니다(SHA-256 `9bdbf7533720cf1fd583b6abc6c3a06ef17afd84e558ac07d533ead2015e7dcd`). 이름 2개·전화번호 1개·이메일 1개·계정 1개가 나옵니다. 전체 가림 결과 RGB SHA-256은 `fd6f61ef2dd661e3797a14a15362fa15709004992c82d837f765526f61d2571f`, 이름을 해제한 결과는 `efee409a3afe374614ec39c66b988e504f328d9df8735a128d4e3310a499e7e0`입니다. 새 탐지 정확도 평가나 모든 입력에 대한 동일성 증명은 아닙니다. 원래 Windows 맑은 고딕과 Noto의 라벨 글꼴 픽셀은 다릅니다. 후보·좌표는 실행마다 바뀌는 unit 식별자 접두사를 정규화해 비교했습니다. 이름 모델 점수 한 곳의 약 4.2e-7 차이 외에는 같았습니다. 선택된 마스크를 재계산해 비교하고 같은 Noto 조건에서 출력까지 비교했습니다(`saved-parity.json`).

초기 실패 기록도 보존했습니다. `smoke-01`의 시작 모듈 해시 추적 누락과 `smoke-02`의 Linux `platform.platform()` 내부 subprocess 호출에 의한 audit 거부를 수정했습니다. `smoke-03`은 실제 결과 생성 후 시험 집계 키 오류였습니다. `capture-wayland-02`는 GNOME 초기 Overview에서 활성 창 확인 없이 클립보드 sentinel을 게시한 시험 문제였고, 활성 창을 확인한 `-03`에서 기존 텍스트 유지와 실제 붙여넣기를 재검증했습니다. 실제 코드 검토에서 발견된 오래된 프레임 콜백의 새 캡처 중지 순서와 강제 종료 직후 세션 회수 경계도 수정·시험했습니다.

검토 역할은 작성자와 분리된 `gpt-6.1-sol / xhigh`를 명시해 요청했습니다. 정적 리뷰는 수정 후 확정 결함 없음으로 반환됐고, 실행 증거와 구별해 반영했습니다. 이 채팅의 총괄 코드 추적·구현·최종 판단은 main이 유지했습니다. main의 실제 적용 모델/추론 설정은 이 실행 도구에서 확인할 수 없어 미확인으로 남깁니다.

## 구현 위치와 버전

| 책임 | 파일 |
|---|---|
| 준비·시작·설치 버전 검사 | `setup_linux.py`, `launch_linux.py`, `verify_linux.py`, `start.py`, `requirements/*.txt` |
| 기존 GUI/선택과 수동 출력 연결 | `experiments/gui-selection-v0/app.py`, `flow_view.py`, `compact_waiting.py`, `flow_view.qss` |
| X11/Wayland 캡처·픽셀 선택·늦은 이벤트 차단 | 같은 폴더의 `capture_ui.py`, `capture_backend.py`, 기존 `capture_input.py` |
| 프로세스·부모 사망·소유표식과 세션 회수 | `process_group.py`, `linux_files.py`, `fresh_storage.py`, `fresh_controller.py`, `fresh_worker.py`, `ner_bootstrap.py` |
| 수동 이미지 복사 / PNG 저장 | `linux_clipboard.py` / `png_output.py` |
| 기존 실제 분석 / 검증 / 라벨 픽셀 | `fresh_engine.py`, 기존 `fresh_consumer.py`, 기존 `core.py`, `type_labels.py` |
| 실행 경로·CPU 메모리·폰트 설정·핀 | `runtime_paths.py`, `resident_ner.py`, `resident_protocol.py`, `fresh_protocol.py`, `ocr-ner-link-v0/support.py`, `ocr-settings.json`, `ocr-adapters-v0/adapters/rapid.py`, `account-field-link-v1/METHOD_FREEZE.json` |

RapidOCR **3.10.0**, ONNX Runtime **1.31.1**; PyTorch **2.7.1+cpu**, Transformers **4.46.3**, tokenizers **0.20.3**, safetensors **0.5.3**; PySide6 Essentials/Addons/Shiboken **6.12.0**, Pillow **12.2.0**를 사용합니다. GUI/OCR NumPy는 **2.5.4**, NER는 **2.2.6**으로 분리합니다. 전체 버전은 `requirements/`와 환경 증거에 있습니다. 현재 프로토콜의 엔진 식별자는 `LINUX-01-v0.1`입니다.

이름 모델은 기존 `seongyeon1/ko-pii-ner-roberta-base`, revision `95a3af685dccf4bb3f7fff6fc81146fed71500bb`이며 학습·가중치를 변경하지 않았습니다. OCR ONNX/사전·모델 파일 해시는 기존 고정 핀을 유지합니다. 변경한 동결 소스는 실행 경로·OCR 폰트·설정 3개뿐이고, 새 Noto 폰트 핀을 추가했습니다. `tests/seal_sources.py`는 개발자가 이 복사본의 명시적 핀을 갱신할 때만 쓰는 도구이며 실행 시 자동으로 핀을 덮어쓰지 않습니다.

Noto Sans CJK KR Regular 2.004 및 OFL은 `assets/fonts/`에 있습니다. 폰트 SHA-256은 `6bcb2a0703aa137e874fc2dffa85f6c21ba9a67fa329e81b8c801663af7e992a`로 확인합니다. 기존 모델·OSS 출처 기록은 `notices/`에 보존했습니다. 이름 모델의 CC-BY-SA-4.0 조건과 Qt/런타임/모델의 각각의 조건은 구분해야 합니다. Python 바이너리·PySide 휠을 이 소스 압축에 다시 묶는 방식은 사용하지 않습니다.

`release/`, `validation/`, `application.sha256`, `runtime/RUNTIME_MANIFEST.json`은 **원 Windows 평가/리팩터링 기록**입니다. Linux 실행/무결성/시험 증거로 사용하지 않습니다. 디렉터리명이 `experiments`여도 위 표에 연결된 것은 실제 제품 코드이며 이전 실험 전체를 새로 이식한 것은 아닙니다.

## 재현과 남은 범위

`tests/`의 시험은 합성 입력만 받으며 실제 모델을 실행합니다. 저장/붙여넣기 시험의 파일 선택기는 고정 테스트 경로로 대체하고, 실제 저장 파일·네이티브 클립보드·다른 프로세스의 픽셀을 검사합니다. Windows 기준 파일과 합성 입력은 작업공간의 `research/linux-png-parity-v1`에 보존돼 있습니다. 자세한 실행 인자는 `../evidence/commands.json`에 기록합니다. nested 시험의 권한창 자동 클릭 옵션은 별도 Xvfb 시험 데스크톱용이며 일반 사용자 화면에서 실행하지 않습니다.

지원 판정은 **Ubuntu 24.04 x86-64 CPU, 한 화면, 위의 실제 Linux 테스트 환경**입니다. 물리 PC의 GPU/드라이버별 동작, 실제 GNOME 분수 배율·다중 모니터, 다른 배포판, 독립 실행 바이너리는 추가 범위입니다. 기존 Windows ZIP은 Linux 실행 파일이 아닙니다. WSL에서 분석하기, WSLg로 앱 창 띄우기, 이 시험처럼 Ubuntu 데스크톱 자체를 캡처하기는 서로 다릅니다. Windows 호스트 화면 캡처 기능은 이 Linux판에 없습니다.

12월 8일 발표에는 **같은 Ubuntu 24.04 데스크톱에서 합성 화면 영역 캡처→이름 하나 선택 해제→PNG 저장/붙여넣기**를 시연하는 것을 권합니다. 발표 PC에서는 먼저 `verify_linux.py`와 합성 PNG 흐름을 한 번 실행해 환경을 확인하세요. 화면 공유 서비스가 준비되지 않은 PC에서는 동일 GUI의 합성 PNG 입력→가림→저장을 대안으로 쓸 수 있습니다. 교수님의 과제 인정 범위는 기존 조사 보고서의 문서 근거와 별개이며 기술 시험으로 대신 판정하지 않았습니다.
