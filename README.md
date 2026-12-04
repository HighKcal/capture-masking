# 가림캡처

화면 캡처나 문서 이미지를 공유하기 전에 **이름·전화번호·이메일·계정 ID 후보를 찾아 가리는 데스크톱 앱**입니다. 개인정보를 하나씩 찾아 편집하는 부담을 줄이고, 사용자가 결과를 확인한 뒤 공유하도록 돕습니다. OCR과 한국어 이름 모델을 사용하며 선택한 영역의 실제 픽셀을 바꿉니다.

오픈소스기초설계 **3분반(재수강반) · 12팀** 프로젝트입니다. 모든 개인정보의 탐지나 운영체제 전체의 공유 차단을 보장하지 않습니다.

[실행판 다운로드](https://github.com/HighKcal/capture-masking/releases/tag/final-2026-12-04) · [설치 안내](docs/installation.md) · [소스 실행·개발](docs/development.md) · [오픈소스 조사](docs/open-source.md) · [평가와 한계](docs/evaluation.md)

![공개 합성 PNG에서 후보 다섯 개를 찾고 가린 Linux 앱 화면](docs/images/source-reproduction-linux.png)

공개 릴리스 파일과 새 클론으로 구성한 Linux 소스 실행 화면입니다. [Windows 실행 화면](docs/images/source-reproduction-windows.png)도 제공합니다. 실제 GUI·OCR·이름 모델로 확인한 단일 합성 사례이며 일반적인 탐지 정확도를 뜻하지는 않습니다.

## 무엇을 할 수 있나요?

1. **영역 캡처**로 화면 일부를 가져오거나 **PNG 이미지 열기**로 파일을 불러옵니다.
2. 기본값인 **ON·완전 자동**에서는 탐지한 후보를 모두 가립니다. **개별 승인**은 모든 후보가 선택된 상태에서 시작해 항목별·전체 선택과 해제를 제공합니다. **OFF**는 분석을 생략합니다.
3. 미리보기에서 가려진 영역과 남아 있는 글자를 확인합니다. 정상 후보 0개와 분석 실패·취소는 다른 상태로 처리합니다.
4. 결과 이미지를 복사해 공유할 앱에 붙여넣습니다. Linux는 PNG 저장도 지원합니다. 공유 전 최종 이미지에 개인정보가 남았는지 확인하세요.

파일 입력은 **8비트 RGB 또는 완전히 불투명한 RGBA PNG**를 사용합니다. JPEG·투명 PNG·다중 모니터 등의 조건을 임의로 지원한다고 가정하지 않습니다. 모델 준비를 위한 다운로드와 이미지 분석은 구분되며, 준비된 모델의 추론은 로컬 CPU에서 수행합니다.

## 지원 환경과 플랫폼 차이

| 항목 | Windows | Linux |
|---|---|---|
| 대상 | Windows 10 이상 x64, 실제 소스 실행 확인은 Windows 11 | Ubuntu amd64 데스크톱, 소스 절차는 24.04 기준 |
| 입력 | 주 모니터 영역 캡처·PNG | X11/Wayland 영역 캡처·PNG |
| 결과 | 미리보기·이미지 복사 | 미리보기·이미지 복사·PNG 저장 |
| 자동 복사 | ON·완전 자동의 정상 직접 캡처에서 한 번 | 없음. 결과 확인 후 복사 버튼 사용 |
| 실행판 | ZIP 압축 해제 후 EXE | DEB를 APT로 설치 |

Windows의 파일 입력·OFF·개별 승인은 직접 복사합니다. Linux에서는 다른 앱에 붙여넣는 동안 가림캡처를 켜 두세요. Wayland 캡처는 데스크톱 포털의 화면 선택·공유 권한을 사용합니다.

Linux 소스의 기존 X11·nested GNOME Wayland 시험과 Ubuntu 26.04.1 격리 환경의 설치판 시험을 보존합니다. 이번 소스 재현은 Windows 11과 **WSL2 Ubuntu 24.04.4의 Xvfb/X11**에서 확인했습니다. macOS·ARM, 모든 물리 PC·GPU·다중 모니터·분수 배율은 검증 범위가 아닙니다.

## 앱을 바로 사용하기

[릴리스 `final-2026-12-04`](https://github.com/HighKcal/capture-masking/releases/tag/final-2026-12-04)의 아래 파일과 `SHA256SUMS.txt`를 받습니다. GitHub가 자동으로 제공하는 **Source code ZIP은 실행판이 아닙니다**.

| 플랫폼 | 받을 파일 | 실행 방법 |
|---|---|---|
| Windows x64 | [garim-capture-windows-x64-final-20261204-r1.zip](https://github.com/HighKcal/capture-masking/releases/download/final-2026-12-04/garim-capture-windows-x64-final-20261204-r1.zip) | 해시 확인 → `C:\Garim` 같은 짧은 경로에 전부 압축 해제 → `가림캡처.exe` |
| Ubuntu amd64 | [garim-capture_0.1.1-2_amd64.deb](https://github.com/HighKcal/capture-masking/releases/download/final-2026-12-04/garim-capture_0.1.1-2_amd64.deb) | 해시 확인 → `sudo apt install ./garim-capture_0.1.1-2_amd64.deb` → `garim-capture` |

실행판에는 Python과 GUI/OCR/이름 모델 환경이 포함됩니다. Windows의 최초 OpenMP 취득·Microsoft 런타임 준비, Linux의 시스템 라이브러리 설치에는 인터넷이 필요할 수 있습니다. [설치 안내](docs/installation.md)에 다운로드 검증, 실제 경로, 예제 실행, 제거 방법을 정리했습니다.

## 저장소 소스를 수정하며 실행하기

**Git 소스 + 공개 릴리스의 고정 모델·폰트·런타임**을 새 작업 폴더에 조립합니다. 개인 PC에 보관된 파일이나 비공개 번들이 필요하지 않습니다. 처음 실행하는 경우 [개발 안내의 Windows 절차](docs/development.md#windows-source) 또는 [Linux 절차](docs/development.md#linux-source)를 순서대로 따르세요.

`scripts/setup_source.py`는 공개 아카이브의 크기·SHA-256, 저장소 소스 대응, 모델·폰트 해시, 실행 환경 버전을 검사합니다. **현재 체크아웃의 `src/`**를 조립하며 Linux의 생성된 런타임 경로와 Windows 최초 실행 의존성도 준비합니다. 준비가 끝나면 다음 명령으로 실행합니다.

```powershell
# Windows: 개발 안내의 도구·런타임 준비 및 setup_source.py 실행 후
py -3.12 -B run.py --platform windows --app-root .local/windows
```

```bash
# Ubuntu: 개발 안내의 시스템 의존성 및 setup_source.py 실행 후
python3.12 -B run.py --platform linux --app-root .local/linux
```

소스만 검사하려면 Python 3.12에서 `python -B scripts/test.py`를 실행합니다. 모델·GUI가 없는 CI에서도 가능한 검사이며 앱 전체의 실행 시험을 대체하지 않습니다. 의도적인 코드 수정은 원본·모델 해시를 보존하면서 전후 해시와 이유를 기록하는 [변경·재조립 절차](docs/development.md#edit-source)를 따릅니다.

## 활용한 오픈소스와 팀이 구현한 부분

| 구성 | 활용한 기능 | 팀이 추가한 부분 |
|---|---|---|
| RapidOCR·PaddleOCR 계열 ONNX·ONNX Runtime | 문자 인식과 글자 영역, CPU 추론 | 한국어 고정 모델 연결, 빈 결과와 실패 구분, 원문·좌표 검증 |
| 한국어 PII 이름 모델·Transformers·PyTorch | PERSON_NAME 토큰 분류 | 문자열 구간 대응, 이름 후처리, 전화번호·이메일·계정 규칙과 결합 |
| PySide6·Qt | 창·입력·이미지·OS API | 캡처/파일 공통 흐름, 승인 상태, 오래된 비동기 결과 차단, 복사·Linux 저장 |
| NumPy·Pillow·OpenCV | 이미지 버퍼와 픽셀 처리 | 후보를 원본 픽셀에 연결하고 선택 영역을 가리는 처리·출력 일치 검증 |

모델을 자체 학습했다고 주장하지 않습니다. 이름 모델의 고정 revision, upstream 구조·API 재현, 선택 근거와 대안 비교는 [오픈소스 조사](docs/open-source.md)와 [평가](docs/evaluation.md)에 있습니다. [구조 설명](docs/architecture.md)은 입력 → OCR → 탐지 → 영역 연결 → 승인 → 출력의 책임과 실패 경계를 다룹니다.

```text
src/windows/         Windows 제품 소스
src/linux/           Linux 제품 소스·플랫폼 진입점
config/              동결 설정·모델·런타임 명세
assets/              작은 자산·토크나이저·공개 합성 PNG
requirements/linux/  Linux GUI/OCR/이름 모델 환경의 고정 패키지
packaging/           소스 대응표·공개 릴리스 해시·배포 도구
scripts/             소스 준비·조립·변경 기록·시험 도구
tests/               저장소 검사와 플랫폼별 시험
licenses/            외부 구성요소의 원문 고지
docs/                사용·개발·구조·평가·검증 근거
```

Windows와 Linux는 OS 계약이 다른 소스 트리입니다. 조립 결과의 `experiments/` 경로는 기존 동적 로더·고정 명세와 연결된 실행 배치 이름입니다. 편집은 `src/`에서 하고, `.local/`은 재생성 가능한 실행 작업본으로 사용합니다.

## 확인한 결과와 알려진 한계

| 근거 | 결과와 해석 |
|---|---|
| [이번 공개 소스 재현](docs/qa/source-reproduction.json) | 새 클론·공개 ZIP/DEB 해시 확인, 두 OS의 소스 조립·실제 GUI/OCR/이름 추론·합성 후보 5개·픽셀 변화 확인. Windows OpenMP 공개 취득도 확인 |
| 저장소 자동 검사 | 현재 13개 검사. 소스 대응·조립·안전한 압축 해제·모델 핀 유지·명시적 코드 변경 기록. Windows·Ubuntu CI는 모델 추론을 수행하지 않음 |
| [기존 Windows native 시험](docs/qa/windows-native.json) | 실제 GUI·추론·픽셀 복사 7항목, 별도 프로세스의 클립보드 경합 3경우. 해당 제품 버전의 기록 |
| [기존 Linux 소스 시험](docs/qa/platform-integration.json), [출력 일치](docs/qa/demo-record.json) | 실제 추론, PNG 저장·별도 수신기의 픽셀 일치. 이번 재현과 별개 기록 |
| [기존 Linux 설치판 시험](docs/qa/linux-installer.json) | Ubuntu 26.04.1 격리 환경의 설치·실행·X11 캡처·붙여넣기·제거. App Center 버튼·26.04 Wayland는 미검증 |

이번 재현은 **새 작업 폴더**에서 수행했으며 OS 신규 설치 시험은 아닙니다. Windows의 Visual C++ 런타임과 Linux 시스템 라이브러리는 이미 설치되어 있었습니다. 물리 화면 캡처·클립보드 전체 흐름을 이번 작업에서 다시 시험한 것은 아닙니다.

OCR 누락·오인식, 문맥상 이름 판단, 문자열과 이미지 영역의 대응 때문에 개인정보가 남거나 필요 이상으로 가려질 수 있습니다. 과거 GUI07의 탐지 F1 **79.86%**, 완전 가림 **78.52%**는 **2026-11-14 동결 표본**의 결과입니다. 이를 현재 최종본의 새 정확도나 수동 가림 대비 시간 절감으로 제시하지 않습니다. 비교군·분모·실패 사례와 미측정 항목은 [평가 문서](docs/evaluation.md)를 확인하세요.

팀 인계 PR #1~#4, [실제 리팩터링 단계와 원본 manifest](docs/history/refactoring/README.md), [과거 인계본 검증](docs/qa/verification-summary.json)은 대상 버전별로 보존합니다. 예전 139개 시험 통과를 현재 플랫폼 전체의 실행 검증으로 합산하지 않습니다.

## 참여와 라이선스

문제 보고·수정 절차는 [CONTRIBUTING](CONTRIBUTING.md), 실제 역할·PR은 [협업 기록](docs/collaboration.md), 환경별 오류는 [문제 해결](docs/troubleshooting.md)에 있습니다. 공개 이슈에는 개인 이미지·OCR 원문 대신 합성 사례와 재현 순서를 남겨 주세요.

| 팀원 | 담당 |
|---|---|
| 김응재 | 분석·통합·배포 |
| 김지우 | 영역 캡처·PNG 입력 |
| 김현서 | GUI·선택·클립보드 |
| 김민서 | 좌표·픽셀 마스킹·유형 라벨 |

팀 작성 코드·문서는 [MIT](LICENSE)를 따릅니다. 모델·폰트·라이브러리의 조건은 별개이며 [NOTICE와 원문 고지](NOTICE.md)에 연결했습니다.
