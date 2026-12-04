# 가림캡처

화면 캡처나 문서 이미지를 공유하기 전에 이름, 전화번호, 이메일, 계정 ID를 가리는 데스크톱 앱입니다. 한국어 OCR과 이름 인식 모델로 개인정보 후보를 찾고, 선택한 영역의 픽셀을 바꿉니다. 미리보기에서 결과를 확인한 뒤 다른 앱에 복사할 수 있습니다.

오픈소스기초설계 3분반(재수강반) 12팀 프로젝트입니다.

[Windows 다운로드](https://github.com/HighKcal/capture-masking/releases/tag/windows-v0.1.2) | [Ubuntu 다운로드](https://github.com/HighKcal/capture-masking/releases/tag/ubuntu-v0.1.2) | [설치 안내](docs/installation.md) | [소스 실행과 개발](docs/development.md) | [오픈소스 조사](docs/open-source.md) | [평가와 한계](docs/evaluation.md)

![테스트용 합성 PNG에서 후보 다섯 개를 찾아 가린 Linux 앱 화면](docs/images/source-reproduction-linux.png)

공개 예제 이미지에서 개인정보 후보 5개를 찾아 가린 Linux 실행 화면입니다. [Windows 실행 화면](docs/images/source-reproduction-windows.png)도 확인할 수 있습니다.

## 사용 방법

1. **영역 캡처**로 화면 일부를 가져오거나 **PNG 이미지 열기**로 파일을 불러옵니다.
2. 기본 설정은 **ON, 완전 자동**입니다. 앱이 찾은 후보를 모두 가립니다. **OFF**로 바꾸면 분석을 건너뜁니다.
3. 가릴 항목을 직접 고르려면 **개별 승인**을 선택합니다. 처음에는 모든 후보가 선택되어 있으며, 항목별로 또는 한꺼번에 선택하거나 해제할 수 있습니다.
4. 미리보기에서 결과를 확인하고 복사 버튼으로 다른 앱에 붙여넣습니다. Linux에서는 PNG 파일로 저장할 수도 있습니다.

후보가 하나도 없는 경우와 분석이 실패하거나 취소된 경우는 화면에서 따로 안내합니다. 파일 입력은 8비트 RGB 또는 완전히 불투명한 RGBA PNG를 지원합니다. JPEG와 투명 PNG는 지원하지 않습니다. 이미지 분석은 컴퓨터의 CPU에서 진행합니다.

## 지원 환경과 플랫폼 차이

| 항목 | Windows | Linux |
|---|---|---|
| 대상 환경 | Windows 10 이상 x64 | Ubuntu amd64 데스크톱 |
| 입력 | 주 모니터 영역 캡처, PNG | X11/Wayland 영역 캡처, PNG |
| 결과 | 미리보기, 이미지 복사 | 미리보기, 이미지 복사, PNG 저장 |
| 자동 복사 | ON, 완전 자동에서 직접 캡처가 정상 완료되면 한 번 복사 | 결과 확인 후 복사 버튼 사용 |
| 실행판 | ZIP을 풀어 EXE 실행 | DEB 패키지를 APT로 설치 |

Windows에서도 파일을 불러오거나 OFF, 개별 승인 모드를 사용할 때는 복사 버튼을 직접 눌러야 합니다. Linux에서는 다른 앱에 붙여넣을 때까지 가림캡처를 켜 두세요. Wayland에서 캡처할 때는 화면 공유 권한 창에서 대상 화면을 선택합니다.

소스 실행 절차는 2026-12-04에 Windows 11과 WSL2 Ubuntu 24.04.4의 가상 X11 화면(Xvfb)에서 확인했습니다. Ubuntu 24.04의 X11 및 중첩 GNOME Wayland 세션 테스트, Ubuntu 26.04.1 설치판 테스트는 아래 검증 기록에서 볼 수 있습니다.

## 실행판 다운로드

[Windows 0.1.2](https://github.com/HighKcal/capture-masking/releases/tag/windows-v0.1.2)와 [Ubuntu 0.1.2-1](https://github.com/HighKcal/capture-masking/releases/tag/ubuntu-v0.1.2)을 제공합니다. 사용하는 운영체제의 실행판과 같은 릴리스에 있는 `SHA256SUMS.txt`를 받아 파일 해시를 확인한 뒤 설치하세요. GitHub의 자동 생성 **Source code ZIP**은 모델과 실행 환경이 빠진 소스 압축 파일입니다.

| 플랫폼 | 다운로드 파일 | 실행 방법 |
|---|---|---|
| Windows x64 | [garim-capture-windows-x64-0.1.2.zip](https://github.com/HighKcal/capture-masking/releases/download/windows-v0.1.2/garim-capture-windows-x64-0.1.2.zip) | `C:\Garim`처럼 짧은 경로에 모두 풀고 `가림캡처.exe`를 실행합니다. |
| Ubuntu amd64 | [garim-capture_0.1.2-1_amd64.deb](https://github.com/HighKcal/capture-masking/releases/download/ubuntu-v0.1.2/garim-capture_0.1.2-1_amd64.deb) | `sudo apt install ./garim-capture_0.1.2-1_amd64.deb`로 설치한 뒤 `garim-capture`를 실행합니다. |

실행판에는 Python과 GUI, OCR, 이름 인식 모델의 실행 환경이 들어 있습니다. Windows에서 처음 실행할 때 OpenMP 런타임을 다운로드하거나 Microsoft 런타임을 설치해야 할 수 있습니다. Linux의 시스템 라이브러리 설치에도 인터넷이 필요할 수 있습니다. 해시 확인, 예제 실행, 제거 방법은 [설치 안내](docs/installation.md)에 정리했습니다.

## 소스에서 실행하기

필요한 파일은 Git 저장소와 공개 릴리스에서 모두 받을 수 있습니다. 처음 환경을 준비한다면 개발 안내의 [Windows 절차](docs/development.md#windows-source) 또는 [Ubuntu 절차](docs/development.md#linux-source)를 순서대로 따라 주세요.

`scripts/setup_source.py`는 공개 릴리스의 모델, 폰트, 런타임에 로컬 저장소의 `src/`를 연결해 앱 실행 폴더를 만듭니다. 소스와 모델 파일의 크기 및 SHA-256을 확인하고, 운영체제에 맞게 런타임 경로와 필요한 라이브러리도 준비합니다. 준비가 끝나면 다음 명령으로 실행합니다.

```powershell
# Windows: 개발 안내에 따라 setup_source.py를 실행한 뒤
py -3.12 -B run.py --platform windows --app-root .local/windows
```

```bash
# Ubuntu: 개발 안내에 따라 setup_source.py를 실행한 뒤
python3.12 -B run.py --platform linux --app-root .local/linux
```

소스 파일과 실행 폴더 구성을 점검하려면 Python 3.12에서 `python -B scripts/test.py`를 실행합니다. 이 검사는 모델이나 GUI 없이도 실행할 수 있습니다. 앱을 구동하는 테스트 방법은 [개발 안내](docs/development.md#checks)에 있습니다.

코드를 수정한 뒤에는 [변경 기록과 재조립 절차](docs/development.md#edit-source)를 따릅니다. 원본 기록과 모델 파일의 기준 해시는 유지하고, 수정한 소스의 전후 해시와 변경 이유를 따로 남깁니다.

## 사용한 오픈소스와 팀 구현 내용

| 구성 요소 | 활용한 기능 | 팀에서 구현한 부분 |
|---|---|---|
| RapidOCR, PaddleOCR 계열 ONNX 모델, ONNX Runtime | 문자 인식과 글자 영역 추출 | 한국어 모델 연결, 인식 결과와 원본 좌표 검증, 빈 결과와 오류 처리 |
| 한국어 PII 이름 모델, Transformers, PyTorch | 이름에 해당하는 토큰 분류 | 이름을 원문 구간에 연결하고 후처리, 전화번호와 이메일 및 계정 규칙 결합 |
| PySide6, Qt | 창, 이미지 표시, 운영체제 API | 캡처와 파일 입력 화면, 후보 선택, 이전 이미지의 분석 결과 차단, 복사와 Linux 저장 |
| NumPy, Pillow, OpenCV | 이미지 버퍼와 픽셀 처리 | 선택한 영역 가리기, 미리보기와 출력 이미지의 픽셀 일치 확인 |

OCR과 이름 탐지에는 공개된 모델의 가중치를 추가 학습 없이 사용했습니다. 사용한 버전과 선정 이유, 원본 프로젝트의 구조와 API 실행 결과는 [오픈소스 조사](docs/open-source.md)에, 대안 모델과의 비교는 [평가 문서](docs/evaluation.md)에 정리했습니다. [구조 설명](docs/architecture.md)에서는 입력부터 분석, 후보 선택, 출력까지 각 단계가 맡는 일과 오류 처리 방식을 볼 수 있습니다.

## 저장소 구조

```text
src/windows/         Windows 앱 소스
src/linux/           Linux 앱 소스
  gui/               창, 화면 표시, 선택 상태
  engine/            OCR, 개인정보 탐지, 좌표와 영역 계산
  capture/           화면 캡처와 입력 전달
  output/            유형 라벨, 클립보드, Linux PNG 저장
  runtime/           분석 작업과 프로세스, 입력 임시 저장
config/              고정 설정과 모델, 런타임 명세
assets/              아이콘, 토크나이저, 공개 합성 예제
requirements/linux/  Linux 실행 환경의 패키지 버전 목록
packaging/           소스 파일 매핑표, 릴리스 해시, 배포 도구
scripts/             실행 준비, 소스 조립, 변경 기록, 테스트 도구
tests/               저장소 검사와 플랫폼별 테스트
licenses/            외부 구성요소의 라이선스 고지
docs/                사용법과 개발 문서, 검증 기록
```

Windows와 Linux는 각각 위 다섯 폴더로 나누어 관리합니다. 코드는 `src/`에서 수정하고, [개발 안내](docs/development.md)에 따라 `.local/` 실행 폴더를 조립합니다. 0.1.2부터 실행판도 같은 `src/windows/`, `src/linux/` 구조를 사용합니다. 소스 준비 도구는 코드와 설정의 경로 및 해시를 확인해 실행 폴더에 배치합니다. 파일별 이동 내역은 [구조 설명](docs/architecture.md)에서 볼 수 있습니다.

## 검증 결과와 한계

실행 환경과 테스트 대상 버전을 각 기록에 함께 적었습니다. 과거 기록의 이전 릴리스 URL은 당시 출처이며, 해당 배포 파일은 현재 삭제된 상태입니다. 설치와 소스 준비에는 위의 최신 실행판을 사용하세요.

| 구분 | 확인한 내용 |
|---|---|
| [0.1.2 기본 실행](docs/qa/runtime-layout.json) | Windows 11과 WSL2 Ubuntu 24.04(Xvfb/X11)에서 새 폴더 구조로 앱을 실행하고 합성 PNG의 후보 5개와 가림 결과를 확인했습니다. |
| [이전 구조의 소스 실행 절차](docs/qa/source-reproduction.json), 2026-12-04 | 공개 ZIP과 DEB의 해시를 확인하고 두 OS에서 앱을 실행했습니다. 합성 PNG의 후보 5개를 찾아 가렸으며, Windows OpenMP 다운로드도 확인했습니다. |
| 저장소 자동 검사 | 소스 파일 일치 여부, 실행 폴더 조립, 압축 해제, 모델 해시 유지와 코드 변경 기록을 검사하는 13개 테스트입니다. Windows와 Ubuntu CI에서 실행하며 모델 추론은 포함하지 않습니다. |
| [이전 Windows 앱 테스트](docs/qa/windows-native.json) | GUI, 분석, 이미지 복사를 다루는 7개 항목을 확인했습니다. 다른 프로세스가 클립보드를 사용 중인 상황도 3가지로 나누어 테스트했습니다. |
| [이전 Linux 앱 테스트](docs/qa/platform-integration.json), [출력 비교](docs/qa/demo-record.json) | 이미지 분석과 PNG 저장을 확인하고, 다른 앱에 붙여넣은 이미지의 픽셀이 결과와 일치하는지 비교했습니다. |
| [이전 Linux 설치판 테스트](docs/qa/linux-installer.json) | Ubuntu 26.04.1 격리 환경에서 설치부터 실행, X11 캡처, 붙여넣기, 제거까지 확인했습니다. |

OCR이 글자를 놓치거나 이름을 잘못 판단할 수 있고, 가릴 영역을 잡는 과정에서도 오차가 생길 수 있습니다. 개인정보가 남거나 필요 이상으로 가려질 수 있으니 공유 전에 결과를 확인해 주세요. 앱은 사용자가 가져온 이미지를 처리하며, 다른 앱이나 운영체제의 공유를 차단하는 기능은 없습니다.

2026-11-14에는 당시 버전으로 이미지 60장에 담긴 개인정보 149개를 평가했습니다. 탐지 F1은 79.86%, 완전 가림 비율은 78.52%였습니다. 현재 버전은 같은 데이터로 재평가하지 않았으며, 수동 편집 대비 시간 절감 효과도 아직 측정하지 않았습니다. 평가 방법과 실패 사례는 [평가 문서](docs/evaluation.md)에서 확인할 수 있습니다. 위 실행 화면과 후보 5개 결과는 별도의 합성 예제 한 장으로 확인한 내용입니다.

macOS와 ARM용 실행판은 제공하지 않습니다. 다중 모니터와 디스플레이 배율별 동작, Ubuntu 26.04의 Wayland 캡처, App Center 설치 버튼은 추가 검증이 필요합니다.

팀 인계 PR #1~#4와 [리팩터링 이력 및 파일 해시](docs/history/refactoring/README.md)는 버전별로 정리했습니다. [인계본의 139개 테스트 통과 기록](docs/qa/verification-summary.json)은 이전 버전의 결과입니다.

## 참여와 라이선스

버그 제보와 수정 방법은 [기여 안내](CONTRIBUTING.md), 팀원별 역할과 PR은 [협업 기록](docs/collaboration.md), 환경별 오류 대처법은 [문제 해결](docs/troubleshooting.md)을 참고하세요. 공개 이슈에는 개인 이미지나 OCR 원문 대신 합성 이미지와 재현 순서를 남겨 주세요.

| 팀원 | 담당 |
|---|---|
| 김응재 | 분석, 통합, 배포 |
| 김지우 | 영역 캡처, PNG 입력 |
| 김현서 | GUI, 후보 선택, 클립보드 |
| 김민서 | 좌표 처리, 픽셀 마스킹, 유형 라벨 |

팀이 작성한 코드와 문서는 [MIT](LICENSE)를 따릅니다. 모델, 폰트, 라이브러리는 각각의 라이선스를 적용하며, 출처와 조건은 [NOTICE](NOTICE.md)에 정리했습니다.
