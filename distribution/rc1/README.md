# DIST-01 · Windows x64 RC1 빌드

팀원에게는 `output/DIST-01/가림캡처-RC1-Windows-x64.zip` 하나를 전달한다. 실행 절차는 ZIP 루트의 [빠른 시작.txt](빠른%20시작.txt)에 있다. 공개 릴리스·서명·코드 설치 작업은 진행하지 않았다.

## 유지보수자 재빌드

Windows 11 Home x64 10.0.26300, PowerShell 7.6.9, CPython 3.12.10 x64에서 아래 진입점을 실행했다. 기존 ZIP을 보호하기 위해 재실행할 때는 새 출력 경로를 지정한다.

```powershell
Set-Location C:/capture-masking
./distribution/rc1/build-rc1.ps1 -OutputZip "$env:TEMP/가림캡처-RC1-rebuild.zip"
```

빌드 PC에는 프로젝트의 `experiments/`와 아래 입력이 필요하다. 팀원 PC에는 이 빌드 환경이 필요하지 않다.

| 입력 | 확인 방식 |
|---|---|
| 프로젝트 소스, QSS, SVG, 기존 모델 명세와 동결 설정 | `source-lock.json`과 SHA-256 대조. GUI `app.py` 전체 해시는 `ce5fa584d25628f42f8993e20df27baf524fd05e56b29ae633ec4fb1f6253c7a` |
| CPython 3.12.10 x64 본체 | `-Python`으로 표준 Windows 설치의 python.exe 지정 가능. 설치 아래 Lib, DLLs, 라이선스와 선택한 실행 파일 사용 |
| 세 역할의 설치 패키지 | `-Cache` 기본값은 `%LOCALAPPDATA%/capture-masking`. gui-selection-v0/venv, ocr-adapters-v0/env-rapid, TXT-01/venv의 site-packages에서 명시한 배포 패키지와 원래 wheel RECORD를 대조. 버전과 파일 선택은 `runtime_build.py`, 결과는 `runtime/RUNTIME_MANIFEST.json` |
| CPU PyTorch wheel | 로컬 uv의 압축 해제 캐시를 자동 검색. 없으면 `-CpuTorchTree`에 [공식 2.7.1+cpu wheel](https://download.pytorch.org/whl/cpu/torch-2.7.1%2Bcpu-cp312-cp312-win_amd64.whl)의 압축 해제 경로 지정. 파일 크기 215,985,616바이트, SHA-256 `0bc887068772233f532b51a3e8c8cfc682ae62bef74bf4e0c53526c8b9e4138f` |
| 이름 모델·토크나이저 7개, OCR 모델 2개·사전 1개 | 캐시의 TXT-01/model, ocr-adapters-v0/assets/rapid에서 명시한 파일만 복사. 바이트·출처는 [모델 명세](notices/models-acquisition.json)에 기록 |
| QtBase·QtSvg·PySide/Shiboken·GEOS 대응 소스 | `-Sources` 기본값은 `%TEMP%/capture-masking-dist01-sources`. 파일이 없으면 [고정 출처](notices/corresponding-sources.json)에서 총 78,787,750바이트를 내려받고 SHA-256 검증 |
| 런처 컴파일러 | Windows의 `Microsoft.NET/Framework64/v4.0.30319/csc.exe`로 x64 Windows 실행 파일 생성 |

빌드 과정은 새 임시 작업 폴더에서 역할별 import·CPU 추론을 검사한 뒤 ZIP을 만든다. 빌드 PC의 준비된 모델·상세 좌표·OCR 연산은 변경하지 않았다. 고정 입력·패키지로 같은 제품 버전을 재생성하며, 컴파일 시각 등으로 재빌드 ZIP 해시는 달라질 수 있다.

## 개발 실행과 배포 실행

개발 GUI 및 두 하위 프로세스의 기존 경로는 그대로 사용할 수 있다. 개발 작업본의 정상 진입점은 아래와 같다. [개발용 실행 안내](../../experiments/gui-selection-v0/README.md)

```powershell
Set-Location C:/capture-masking
& "$env:LOCALAPPDATA/capture-masking/gui-selection-v0/venv/Scripts/python.exe" -B -X utf8 experiments/gui-selection-v0/app.py
```

배포본에서는 `가림캡처.exe`가 코드·설정·아이콘의 SHA-256 목록을 검사하고 `runtime/gui/pythonw.exe`로 같은 `app.py`를 연다. 런처가 Windows 시스템 디렉터리로 PATH를 제한한다. OCR와 상세 좌표는 `runtime/ocr/python.exe`, 이름 탐지는 `runtime/ner/python.exe`를 사용한다. 하위 프로세스의 Job 소유권, GO 대기, `-I -S`, 취소·정리, 오프라인 모델 로딩, 원본·가림 결과 검증은 기존 흐름을 사용한다. 세 런타임은 역할마다 필요한 NumPy와 패키지 버전이 달라 분리했다.

배포 전용 경로 변환은 `build.py`와 `bindings.py`에서 수행한다. 원래 방법 명세의 SHA를 먼저 확인하고 실제 사용하는 소스의 기존 해시와 대조한다. 이어서 배포 위치 기준의 소스·모델 명세를 동결한다. OCR 설정 중 경로 필드만 실행 위치로 복원하며 모든 설정을 기존처럼 비교한다. 원래 평가 실행 기록에서는 엔진 설정만 취하고, 개발용 저장 사례 목록은 비운다. 사용자가 처리할 PNG와 실제 세션은 계속 `%LOCALAPPDATA%/capture-masking/gui-selection-v0/sessions`의 기존 수명·정리 규칙을 따른다.

Qt 플랫폼·SVG 아이콘 플러그인은 동봉한다. 가림 라벨에는 해당 PC의 Windows 맑은 고딕을 쓴다. 개발본의 2.7.1+cu128 대신 같은 기본 버전의 2.7.1+cpu를 사용하며 이름 모델은 고정 revision, FP32 eager, 6/1 스레드를 유지한다. 라이선스·대응 소스와 최초 실행 조건은 [한국어 고지](notices/THIRD_PARTY_NOTICES.ko.md)에 있다. 고지의 보충 라이선스 점검 해시는 조립 전 `runtime/RUNTIME_MANIFEST.json`을 가리킨다. ZIP 내부 명세에는 수령자가 받을 두 DLL의 목록과 검증 범위를 덧붙였다.

## 재검증

아래 명령은 ZIP 항목 전체의 CRC와 SHA-256, 패키지 RECORD, 모델·소스 고정값과 금지 파일을 확인하고 전체 목록을 보고서 옆의 .sha256 파일로 만든다. 보고서는 ZIP 밖에 둔다.

```powershell
python -B -X utf8 distribution/rc1/audit_zip.py 'output/DIST-01/가림캡처-RC1-Windows-x64.zip' --report "$env:TEMP/dist01-zip-audit.json"
```

`verify_parity.py`는 합성 A·B·이름/이메일 PNG를 실제 컨트롤러에 넣어 원본 구간, 후보별 마스크, 선택 마스크와 최종 RGB를 비교한다. `verify_guards.py`는 별도 시험용 압축 해제본의 합성 요청에서 두 파일의 변경을 잠시 주입하고 복구한다. 실행 중인 팀원의 앱 폴더에서는 이 시험을 수행하지 않는다. 실제 데스크톱 입력·클립보드·붙여넣기 검증은 [독립 QA](qa/README.md)에 있다. 최종 ZIP별 결과는 [배포 검증 보고](../../output/DIST-01/검증%20보고.md)에 기록한다.
