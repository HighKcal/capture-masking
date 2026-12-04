# 소스 실행·개발 안내

일반 사용자의 ZIP/DEB 설치는 [설치 안내](installation.md)를 따릅니다. 이 문서는 **새로 복제한 Git 소스를 편집하고 실행**하는 절차입니다. 팀 소스는 Git에서, 고정된 대용량 모델·폰트·Python 패키지는 공개 릴리스에서 가져옵니다. Qt·PyTorch 자체를 처음부터 빌드하는 절차는 아닙니다.

[Windows](#windows-source) · [Ubuntu](#linux-source) · [취득 경로·검증](#assets) · [소스 수정](#edit-source) · [시험·한계](#checks)

## 준비 조건

| 항목 | Windows | Linux |
|---|---|---|
| 아키텍처·OS | Windows 10 이상 x64, 소스 실행 확인: Windows 11 | Ubuntu 24.04 amd64 데스크톱, X11 또는 GNOME Wayland |
| 준비 도구 | Git 2.x, CPython **3.12 x64**, PowerShell | Git 2.x, Python **3.12**, curl, dpkg-deb, APT |
| 앱 Python | 공개 ZIP의 **3.12.10**, GUI/OCR/NER 3환경 | 공개 DEB의 portable **3.12.16**, GUI/OCR/NER 3환경 |
| OS 의존성 | Visual C++ v14 x64 **14.44.35229.0 이상**, Windows 글꼴 | DEB의 `Depends`에 선언된 Qt/X11/Wayland·시스템 라이브러리, 화면 공유 포털 |
| 저장 공간 | 아카이브·압축 해제본·조립본을 합쳐 **약 8 GB 여유 공간 권장** | 동일 |

대상 OS에서 준비 도구를 실행합니다. Windows에서 Linux 환경을 조립하거나 ARM Python으로 x64 런타임을 준비하지 않습니다. 모델 추론은 CPU 경로이며 GPU/CUDA 설치를 요구하지 않습니다. 다운로드에는 인터넷이 필요합니다.

아래 명령은 저장소 루트에서 실행합니다. `.local/`은 Git 제외 대상이며 **출력 폴더가 이미 있으면 덮어쓰지 않고 중단**합니다. 완성된 폴더를 옮긴 경우 [런타임 재연결](#retry)을 수행하세요.

<a id="windows-source"></a>
## Windows: 복제부터 실행까지

### 1. 도구와 Microsoft 런타임

[Git for Windows](https://git-scm.com/downloads/win)와 [Python 3.12.10 Windows installer (64-bit)](https://www.python.org/ftp/python/3.12.10/python-3.12.10-amd64.exe)를 설치합니다. 준비용 Python은 다른 3.12 패치 버전도 사용할 수 있으며 앱은 ZIP에 고정된 Python을 사용합니다. Python Launcher의 `py -3.12`가 동작하는 새 PowerShell을 엽니다.

```powershell
git --version
py -3.12 --version
py -3.12 -c "import platform; print(platform.machine())"
```

Visual C++ x64 런타임이 없거나 위 최소 버전보다 오래되었다면 공개 실행판이 지정한 **Microsoft 원본 설치 파일**을 사용합니다. 아래는 다운로드·해시 확인 후 설치 창을 여는 명령입니다. 설치 창에서 설치를 완료한 다음 진행합니다. 이미 충족하는 PC에는 다시 설치할 필요가 없습니다.

```powershell
$Vc = Join-Path $env:TEMP 'garim-VC_redist.x64.exe'
$VcUrl = 'https://download.visualstudio.microsoft.com/download/pr/78d061c5-9ef3-42ab-98ed-3309d1095dc4/9C02C9ED120F671B900E6B9471D890E3B2414117A7E53F4AE2E855466FA2B7C9/VC_redist.x64.exe'
Invoke-WebRequest -UseBasicParsing -Uri $VcUrl -OutFile $Vc
if ((Get-FileHash -LiteralPath $Vc -Algorithm SHA256).Hash.ToLowerInvariant() -ne '9c02c9ed120f671b900e6b9471d890e3b2414117a7e53f4ae2e855466fa2b7c9') { throw 'Microsoft installer hash mismatch' }
Start-Process -FilePath $Vc -Wait
```

소스 준비 도구는 시스템 DLL 검사와 필요한 alias 복사만 수행하며 관리자 설치를 자동 실행하지 않습니다. 실제 새 Windows의 UAC·설치·재시작 흐름은 이번에 재검증하지 않았습니다.

### 2. 새 폴더로 복제하고 소스 준비

아래 `C:\GarimDev`가 없는 상태에서 시작합니다. 다른 위치를 쓸 때도 짧은 로컬 경로를 권장합니다.

```powershell
git clone https://github.com/HighKcal/capture-masking.git C:\GarimDev
Set-Location C:\GarimDev
py -3.12 -B scripts/test.py
py -3.12 -B scripts/setup_source.py --platform windows
```

마지막 명령은 [고정 공개 ZIP](https://github.com/HighKcal/capture-masking/releases/download/windows-v0.1.2/garim-capture-windows-x64-0.1.2.zip)을 `.local/downloads/`에 다운로드하고 크기·SHA-256을 확인합니다. ZIP 루트가 앱 루트이며, 압축 해제 후 별도의 동일 이름 하위 폴더가 생기는 구조가 아닙니다.

```text
.local/downloads/garim-capture-windows-x64-0.1.2.zip
.local/windows-release/          공개 ZIP 압축 해제본
.local/windows/                  현재 Git 소스를 조립한 실행 작업본
  src/windows/start.py           Windows 진입점
  src/windows/                   gui, engine, capture, output, runtime
  config/windows/                분석 설정과 소스 검사 명세
  models/                        해시를 검증한 외부 모델
  runtime/gui/python.exe
  runtime/ocr/python.exe
  runtime/ner/python.exe
  runtime/SOURCE_SETUP.json       준비 결과·버전·공개 파일 해시
```

Windows 시스템의 Microsoft CRT를 검사하고 필요한 alias를 연결합니다. 공개 ZIP에 없는 Intel OpenMP DLL 두 개는 기존 런처와 같은 **고정 PyTorch wheel의 고정 byte range**에서 받으며 응답 범위·길이·각 DLL SHA-256을 검사합니다. DLL 출처와 범위는 [`setup_source.py`](../scripts/setup_source.py) 및 [취득 고지](../licenses/third-party/windows/ACQUISITION_AND_REDISTRIBUTION.ko.md)에 있습니다.

브라우저에서 ZIP을 먼저 받았다면 다음처럼 **아카이브 파일 자체**를 지정할 수도 있습니다. 기본 명령과 이 명령 중 하나만 실행합니다. 같은 크기·해시 검사를 적용합니다.

```powershell
py -3.12 -B scripts/setup_source.py --platform windows --archive "$env:USERPROFILE\Downloads\garim-capture-windows-x64-0.1.2.zip"
```

### 3. 앱 실행과 합성 예제 확인

```powershell
py -3.12 -B run.py --platform windows --app-root .local/windows --check
$Example = (Resolve-Path .\assets\linux\examples\synthetic.png).Path
py -3.12 -B run.py --platform windows --app-root .local/windows --image $Example
```

`--check`의 `missing`·`changed`가 빈 배열이고 `host_supported`가 `true`여야 합니다. 파일명에 `linux`가 있지만 이 PNG는 양쪽 OS에 공통으로 쓰는 공개 합성 입력입니다. 기본 ON·완전 자동에서 **이름 2개·전화번호 1개·이메일 1개·계정 1개, 총 5개**의 후보와 가림 결과를 확인합니다. 파일 입력이므로 자동 복사하지 않습니다.

창을 닫은 다음 같은 입력의 자동 smoke 검사를 실행할 수 있습니다.

```powershell
& .\.local\windows\runtime\gui\python.exe -B -X utf8 scripts/smoke_source.py --app-root .local/windows --output .local/windows-smoke
```

`result.json`·`gui.png`·`masked.png`가 출력 폴더에 생성됩니다. 이 검사는 실제 GUI/OCR/이름 모델, 후보 수, 원본과 결과의 픽셀 차이, worker 종료를 확인합니다. 캡처나 클립보드는 변경하지 않습니다.

<a id="linux-source"></a>
## Ubuntu: 복제부터 실행까지

### 1. 도구 설치와 저장소 복제

Ubuntu 24.04 amd64의 데스크톱 터미널에서 시작합니다. 아래 `~/garim-dev`가 없는 상태를 전제로 합니다.

```bash
sudo apt-get update
sudo apt-get install git python3.12 curl ca-certificates dpkg
git clone https://github.com/HighKcal/capture-masking.git ~/garim-dev
cd ~/garim-dev
python3.12 --version
uname -m
python3.12 -B scripts/test.py
```

`uname -m`은 `x86_64`여야 합니다. 서버·SSH 터미널에서는 준비만 가능하며 실제 창을 띄우려면 그래픽 세션이 필요합니다.

### 2. 공개 DEB 다운로드·검증과 OS 라이브러리

```bash
mkdir -p .local/downloads
curl --fail --location --retry 3 \
  --output .local/downloads/garim-capture_0.1.2-1_amd64.deb \
  https://github.com/HighKcal/capture-masking/releases/download/ubuntu-v0.1.2/garim-capture_0.1.2-1_amd64.deb
echo 'e46753b54d339c82a4e24d54dbf07bd224ddc1567f02c15df1cf0d61082921c9  .local/downloads/garim-capture_0.1.2-1_amd64.deb' | sha256sum --check
```

`OK`를 확인한 뒤 다음 단계로 갑니다. `Depends`는 해당 공개 패키지가 선언한 실제 시스템 라이브러리 목록입니다. 아래 명령은 **의존 패키지만 설치**하며 가림캡처를 `/opt`에 설치하지 않습니다. Qt의 xcb·Wayland·fontconfig·OpenGL, glibc/libstdc++, 화면 공유 포털 등을 포함합니다.

```bash
dpkg-deb --field .local/downloads/garim-capture_0.1.2-1_amd64.deb Depends
sudo apt-get satisfy "$(dpkg-deb --field .local/downloads/garim-capture_0.1.2-1_amd64.deb Depends)"
```

Ubuntu GNOME Wayland에서 직접 캡처하려면 데스크톱에 맞는 포털 backend도 필요합니다. 기본 Ubuntu Desktop에서 제공되는 `xdg-desktop-portal-gnome`이 없다면 `sudo apt-get install xdg-desktop-portal-gnome`으로 설치합니다. 다른 데스크톱의 포털 동작은 별도 확인이 필요합니다.

### 3. 압축 해제·소스 조립·런타임 연결

```bash
python3.12 -B scripts/setup_source.py --platform linux \
  --archive .local/downloads/garim-capture_0.1.2-1_amd64.deb
```

이 명령은 해시를 다시 검사한 뒤 `dpkg-deb --extract`로 풉니다. DEB 설치 스크립트를 실행하지 않습니다. 모델 3개와 Noto 폰트 1개의 원래 해시를 확인하고 소스와 설정 등 145개 파일을 새 실행 폴더로 조립합니다.

```text
.local/downloads/garim-capture_0.1.2-1_amd64.deb
.local/linux-release/opt/garim-capture/    공개 DEB의 실제 앱 루트
.local/linux/                            현재 소스 실행 작업본
  src/linux/runtime/launcher.py   Ubuntu 진입점
  src/linux/                     gui, engine, capture, output, runtime
  config/linux/
  models/
  assets/fonts/NotoSansCJKkr-Regular.otf
  runtime/python/bin/python3.12           portable Python 3.12.16
  runtime/{gui,ocr,ner}/bin/python        위 Python을 가리키는 상대 symlink
  runtime/linux-paths.json                현재 작업 폴더의 환경 경로
  runtime/SOURCE_SETUP.json
```

공개 패키지에 있는 GUI/OCR/NER 환경을 사용하므로 `pip install`을 다시 할 필요가 없습니다. 설치판의 `/opt/garim-capture` 경로가 남지 않도록 **생성 파일인 `pyvenv.cfg`와 `linux-paths.json`만 현재 위치에 맞춥니다**. 제품 코드·모델·폰트 해시는 그대로 검사합니다. 이미 OS 의존성이 준비된 경우 `--archive`를 생략하면 고정 DEB도 도구가 다운로드합니다.

### 4. 실행과 합성 예제

```bash
python3.12 -B run.py --platform linux --app-root .local/linux --check
python3.12 -B run.py --platform linux --app-root .local/linux \
  --image "$PWD/assets/linux/examples/synthetic.png"
```

정상 준비 결과는 `missing: []`, `changed: []`, `host_supported: true`입니다. 총 5개 후보와 가림 결과를 확인합니다. 복사 또는 PNG 저장은 직접 버튼을 누릅니다. 클립보드로 다른 앱에 붙여넣는 동안 창을 켜 두세요.

창을 닫고 실제 모델 smoke 검사를 실행합니다. 출력 폴더는 새 경로여야 합니다.

```bash
.local/linux/runtime/gui/bin/python -B scripts/smoke_source.py \
  --app-root .local/linux --output .local/linux-smoke
```

그래픽 데스크톱이 없는 시험 환경에서는 `sudo apt-get install xvfb xauth` 후 위 명령 앞에 `QT_QPA_PLATFORM=xcb xvfb-run -a -s '-screen 0 1600x1000x24'`를 붙일 수 있습니다. 이것은 가상 X11의 PNG 분석 검사이며 물리 화면·Wayland 캡처 검증이 아닙니다.

<a id="assets"></a>
## 공개 취득 경로와 검증 기준

| 파일 | 크기(bytes) | SHA-256 |
|---|---:|---|
| `garim-capture-windows-x64-0.1.2.zip` | 855875735 | `a807fef85c562fa41a402712fe670b6c651652f38bb406b9f885184486dbc077` |
| `garim-capture_0.1.2-1_amd64.deb` | 1059709756 | `e46753b54d339c82a4e24d54dbf07bd224ddc1567f02c15df1cf0d61082921c9` |

파일은 [Windows 0.1.2](https://github.com/HighKcal/capture-masking/releases/tag/windows-v0.1.2)와 [Ubuntu 0.1.2-1](https://github.com/HighKcal/capture-masking/releases/tag/ubuntu-v0.1.2)에서 각각 받습니다. 현재 다운로드 주소, 크기, 해시의 기준은 [`packaging/source-releases.json`](../packaging/source-releases.json)입니다. 모델과 폰트는 이 아카이브에 포함되어 있어 Hugging Face의 최신 파일을 따로 받을 필요가 없습니다.

이전 릴리스는 삭제했습니다. 과거 검증 JSON과 빌드 출처 기록의 이전 URL·파일명·해시는 당시 결과를 추적하기 위한 정보입니다. 새 환경을 준비할 때는 위 두 파일을 사용하세요.

- 코드·작은 자산·설정: 현재 Git 체크아웃과 `packaging/{windows,linux}/source-map.json`의 파일별 크기·해시를 비교합니다.
- 대용량 OCR ONNX 2개·이름 모델 가중치 1개: 같은 대응표의 `external_files`로 검증합니다. 원 모델 저장소·revision·원 취득 경로는 [Windows 모델 취득 기록](../licenses/third-party/windows/models-acquisition.json)과 [Linux 모델 취득 기록](../licenses/third-party/linux/models-acquisition.json)에 있습니다.
- Linux Noto 폰트: DEB 안의 `assets/fonts/NotoSansCJKkr-Regular.otf`와 별도 SHA-256, [OFL 고지](../assets/linux/fonts/Noto-LICENSE.txt)를 사용합니다. Windows는 시스템 글꼴을 사용하며 맑은 고딕을 재배포하지 않습니다.
- GUI/OCR/NER: Windows는 [`RUNTIME_MANIFEST`](../config/windows/runtime/RUNTIME_MANIFEST.json), Linux는 [고정 requirements](../requirements/linux/)와 실제 설치 버전을 비교합니다. 준비 결과는 `runtime/SOURCE_SETUP.json`에 기록합니다.
- 원본 이력: Windows의 `original_manifest_sha256`은 원 ui-final 기록을 가리킵니다. Linux의 `origin_manifest_sha256`은 당시 전체 기록, `repository_manifest_sha256`은 개인 경로 등 메타데이터를 제외해 기존에 공개한 기록을 가리킵니다. 두 Linux 기록의 **183개 파일별 크기·해시는 동일**하며 원 해시를 교체하지 않습니다.

`--assets-from`은 저수준 조립 도구의 옵션입니다. 위 절차에서 얻는 정확한 입력 경로는 Windows `.local/windows-release`, Linux **`.local/linux-release/opt/garim-capture`**입니다. `assemble.py`만 실행하면 런타임 준비가 끝나지 않으므로 처음에는 `setup_source.py`를 사용하세요.

<a id="edit-source"></a>
## 소스를 수정하고 다시 실행하기

1. `git switch -c work/my-change`로 브랜치를 만들고 `src/windows/` 또는 `src/linux/`의 기능별 폴더를 수정합니다. 예를 들어 화면은 `gui/window.py`, 선택 상태는 `gui/session.py`, OCR은 `engine/ocr/`에 있습니다. 소스 준비 도구는 `packaging/{platform}/source-map.json`에 따라 같은 `src/<platform>/` 구조로 배치합니다. 조립된 `.local/` 파일을 직접 고치면 다음 소스 검사에서 불일치가 발생합니다.
2. 변경 파일을 명시해 전후 해시·이유·새 소스 버전을 기록합니다. 아래 `gui/session.py`는 예시이므로 수정한 파일에 맞춰 `--file`을 바꿉니다. 여러 파일이면 `--file`을 반복합니다.

```powershell
# Windows: 실제 코드 변경 후
py -3.12 -B scripts/record_source_change.py --platform windows --file src/windows/gui/session.py --version dev-1 --reason "변경 목적과 동작 설명"
py -3.12 -B scripts/test.py
py -3.12 -B scripts/setup_source.py --platform windows --archive .local/downloads/garim-capture-windows-x64-0.1.2.zip --output .local/windows-dev1
py -3.12 -B run.py --platform windows --app-root .local/windows-dev1
```

```bash
# Ubuntu: 실제 코드 변경 후
python3.12 -B scripts/record_source_change.py --platform linux \
  --file src/linux/gui/session.py --version dev-1 --reason '변경 목적과 동작 설명'
python3.12 -B scripts/test.py
python3.12 -B scripts/setup_source.py --platform linux \
  --archive .local/downloads/garim-capture_0.1.2-1_amd64.deb --output .local/linux-dev1
python3.12 -B run.py --platform linux --app-root .local/linux-dev1
```

브라우저로 다운로드했다면 `--archive`에는 실제 다운로드 위치를 사용합니다.

3. 수정한 흐름의 플랫폼 시험과 공개 합성 smoke를 실행하고 코드·대응표·검증 결과를 함께 검토합니다. 이 도구는 **기존 `src/<platform>/` 파일의 명시적 변경만** 기록합니다. 미지정 파일의 변경, 모델/폰트 핀 변경, 원본 이력 변경은 거부합니다. 모델·새 파일·계약 변경은 이 도구로 자동 승인되지 않으며 별도 설계·대응표 검토가 필요합니다.

Windows에 이미 있던 클립보드 후속 변경처럼 원 manifest와 `post_import_changes`를 구분합니다. 전후 해시 기록은 행동의 정확성을 증명하지 않으므로 관련 시험을 생략하지 않습니다. 원본 파일·원본 manifest를 현재 내용에 맞춰 덮어쓰지 마세요.

`METHOD_FREEZE.json`이나 `runtime/model_protocol.py`에 소스 해시가 별도로 고정된 분석 모듈은 위 도구만으로 실행 기준이 갱신되지 않습니다. 해당 모듈을 수정할 때는 이전 명세를 이력으로 남기고 변경된 소스의 해시를 관련 명세와 매핑표에 함께 반영합니다. 모델과 폰트의 고정 해시는 유지합니다.

<a id="retry"></a>
## 중단·재시도

- **다운로드 실패:** 완성 아카이브는 해시가 맞을 때만 재사용합니다. 도구가 남긴 `.part`는 이어받지 않습니다. 본인이 만든 불완전 파일임을 확인해 정리하거나 다른 위치에 파일을 받아 `--archive`로 지정합니다.
- **이미 존재하는 출력:** 새 `--output .local/windows-dev2` 또는 `.local/linux-dev2`를 사용합니다. 기존 폴더와 `<output>-release`를 자동 삭제하지 않습니다.
- **CRT 미설치·OpenMP 취득 실패:** 안내된 조건을 해결한 뒤 `py -3.12 -B scripts/setup_source.py --platform windows --output .local/windows --runtime-only`로 이미 조립한 폴더의 런타임 준비만 재시도합니다.
- **Linux 폴더를 이동함:** 저장소 루트에서 `python3.12 -B scripts/setup_source.py --platform linux --output .local/linux --runtime-only`로 생성된 경로를 재연결합니다.
- **소스·모델 불일치:** 다운로드 파일과 Git diff를 먼저 확인합니다. `--runtime-only`도 소스와 모델 해시를 먼저 검사하며 검사 우회 옵션이 아닙니다.

Linux의 `src/linux/runtime/setup.py`는 requirements로 환경을 새로 설치하는 별도 경로입니다. 고정 모델을 다운로드하지 않으며, 이번 절차는 공개 DEB 런타임을 사용하므로 이를 실행할 필요가 없습니다. PyPI 패키지 전체 재설치는 검증하지 않았습니다. 실행판 빌드는 아래 절차처럼 공개 런타임을 재사용합니다.

<a id="checks"></a>
## 추가 시험과 검증 범위

| 명령 | 범위 |
|---|---|
| `python -B scripts/test.py` | 현재 13개 저장소 검사: 원 manifest/후속 변경 대응·조립 바이트·경로·구문·아카이브 검증·모델 핀 유지 |
| `.local/windows/runtime/gui/python.exe -B scripts/test.py --suite windows-boundaries --assets-from .local/windows` | 64511bc 시점의 Windows A1·R1~R4·B2 경계 재현. GUI 의존성과 실제 모델 파일 해시 필요. 추론·OS 캡처·클립보드는 대역 |
| `python3.12 -B scripts/test.py --suite linux-lifecycle` | 64511bc 시점의 Linux 프로세스 종료와 세션 회수 검사 재현 |

두 플랫폼의 과거 경계 시험은 Git의 64511bc 작업본을 별도로 펼쳐 실행하며, 0.1.2 앱 검증 결과와 구분합니다. Windows 경계 시험은 GUI 패키지가 있는 `.local/windows/runtime/gui/python.exe`로 실행합니다. 과거 평가본·round3의 고정 Git 커밋을 읽으므로 얕은 클론에서는 `git fetch --unshallow`로 이력을 보충해야 합니다. `--work <새 폴더>`로 결과를 보존할 수 있습니다.

이전 구조의 [재현 기록](qa/source-reproduction.json)은 공개 파일 신규 다운로드 → 새 클론 → 소스 조립 → 실제 GUI·합성 입력 분석을 확인했습니다. Windows는 Microsoft CRT가 이미 준비된 PC였고, Linux는 시스템 라이브러리가 있는 WSL2 Ubuntu 24.04.4의 Xvfb 환경이었습니다. Linux APT 의존성 명령은 해당 환경에서 설치 시뮬레이션을 통과했습니다. OS 신규 설치·새 Windows의 CRT 설치·이번 변경 후 물리 캡처/클립보드·실제 Wayland 재시험은 수행하지 않았습니다.

PR #5의 인계본 시험과 이후 원 리팩터링·플랫폼 시험은 [이력](history/refactoring/README.md)에 구분해 보존합니다. 0.1.2의 기본 실행 결과와 확인 범위는 [배포 구조 기록](qa/runtime-layout.json)에 있습니다.

## 실행판 빌드

앱 소스와 설정은 현재 저장소에서 가져오며, Python과 외부 라이브러리는 해시가 고정된 공개 실행판에서 가져옵니다. 빌드 결과와 작업 폴더는 새 경로를 사용하세요.

Windows에서는 위 개발 환경을 준비한 뒤 다음을 실행합니다. .NET Framework의 C# 컴파일러로 새 소스 검사 목록을 포함한 EXE를 만듭니다.

```powershell
py -3.12 -B scripts/build_windows.py --base-zip .local/downloads/garim-capture-windows-x64-0.1.2.zip --output .local/dist/garim-capture-windows-x64-0.1.2.zip --work .local/windows-build
```

Ubuntu amd64에서는 `dpkg-deb`와 Python 3.12를 사용합니다. 앱 소스와 모델을 확인하고 설치 항목을 구성한 뒤 DEB를 만듭니다.

```bash
python3.12 -B packaging/linux/installer/build_deb.py \
  --base-deb .local/downloads/garim-capture_0.1.2-1_amd64.deb \
  --work .local/linux-build --output-dir .local/dist
```

현재 빌드 입력은 위 명령의 Windows 0.1.2 ZIP과 Ubuntu 0.1.2-1 DEB입니다. [`runtime-donors.json`](../packaging/runtime-donors.json)은 0.1.2를 처음 빌드할 때 사용한 이전 런타임의 출처 기록입니다. 그 파일의 URL은 삭제된 릴리스를 가리키며, 빌드 도구의 이전 버전 허용 목록은 해당 파일을 이미 보관한 경우에만 사용할 수 있습니다.

Windows의 `release/FINAL_BUILD.json`, Ubuntu의 `runtime/PACKAGE_ORIGIN.json`에 소스 커밋과 런타임 출처를 기록합니다. 코드를 수정해 배포할 때는 새 버전과 파일명을 정하고 소스·모델 검사와 플랫폼 실행을 확인합니다.
