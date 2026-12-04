# 개발·재현 안내

## 실행판과 소스

일반 사용자는 해당 OS의 릴리스 파일을 사용합니다. Git은 Windows 최종 리팩터링 소스와 Linux 이식 소스, 설정·작은 자산·검증 도구를 보존합니다. 모델 가중치·OCR ONNX·Linux 폰트·대용량 런타임은 별도 배포 입력입니다.

`packaging/{windows,linux}/source-map.json`은 실행판 내부 경로, 저장소 경로, 바이트 수, SHA-256을 연결합니다. Windows는 원 `ui-final` manifest, Linux는 원 183개 파일 manifest와 비교합니다. `experiments`라는 이름은 실행판 내부의 기존 동적 로더 경로이며 현재 저장소에서 제품 소스는 `src/windows`와 `src/linux`에 있습니다.

## 소스 확인과 조립

Python 3.12에서 실행합니다. 아래 검사는 다운로드·설치·모델 추론·클립보드 변경을 수행하지 않습니다.

```bash
python -B scripts/test.py
python -B scripts/assemble.py --platform windows --check
python -B scripts/assemble.py --platform linux --check
python -B scripts/assemble.py --platform windows --output .local/windows-source
python -B scripts/assemble.py --platform linux --output .local/linux-source
```

출력은 새 폴더여야 합니다. 존재하는 작업본을 덮어쓰지 않습니다. 실제 출력 파일의 바이트는 원 제품 소스와 같습니다. 출력 폴더는 소스만 포함하므로 이 단계는 전체 앱 설치 완료가 아닙니다.

검증된 압축 해제본에 모델·폰트가 있으면 `--assets-from`으로 복사할 수 있습니다. Windows는 모델 3개, Linux는 모델과 폰트 4개를 파일 크기·해시로 검증한 뒤 복사합니다.

```bash
python -B scripts/assemble.py --platform linux --output .local/linux --assets-from /path/to/verified-linux-bundle
```

Linux 소스 조립본에서 `python3 setup_linux.py`는 Ubuntu x86-64 Python 3.12와 시스템 GUI 라이브러리를 전제로, 사용자 전용 GUI/OCR/NER 환경을 만들고 고정 패키지를 설치합니다. 모델을 다운로드하는 도구는 아닙니다. `python3 launch_linux.py`가 준비된 환경으로 앱을 시작합니다. 설치형 `.deb`에는 이 준비가 포함되어 있습니다.

`run.py --platform windows|linux --app-root <준비된 앱 폴더> --check`는 현재 소스와 모델의 해시, 준비 상태를 확인합니다. `--check`를 빼면 해당 플랫폼 진입점을 실행합니다. Windows는 `runtime/gui/python.exe`, Linux는 `runtime/linux-paths.json`과 실제 준비된 환경이 필요합니다.

## 시험 범위

| 명령 | 범위 |
|---|---|
| `python -B scripts/test.py` | 두 플랫폼의 원 manifest 대응, 조립 결과 바이트, 경로 검증, Python 구문 |
| `python -B scripts/test.py --suite windows-boundaries --assets-from <검증된 Windows 앱 폴더>` | A1·R1~R4·B2 경계. Windows GUI 의존성, offscreen Qt, 실제 모델 파일 해시 확인. 추론·OS 캡처·클립보드는 대역 |
| `python -B scripts/test.py --suite linux-lifecycle` | Linux 실제 프로세스 그룹 취소·부모 종료·세션 회수·symlink/hardlink 거부 |

Windows 경계 시험은 원 평가본과 3차의 고정 Git 커밋을 읽습니다. 얕은 클론에는 해당 이력이 없을 수 있으므로 전체 이력을 받아야 합니다. `--work <새 폴더>`로 결과를 보존할 수 있으며 기본값은 OS 임시 폴더입니다.

실제 GUI·OCR·캡처·별도 수신기의 붙여넣기 시험은 플랫폼별 `tests/`에 있고 조립된 실행용 폴더에서 수행합니다. 공개 합성 입력만 사용합니다. 저장된 예전 시험 결과와 이번 실행 결과를 구분하며, 광범위한 탐지 정확도나 모든 PC 지원을 단위 시험으로 대신 판정하지 않습니다.

## 이전 인계본

PR #5의 `src/gui`와 공개 시험 141개는 당시 팀 인계본입니다. 최종 플랫폼 통합에서는 원 리팩터링본의 시험과 플랫폼 시험으로 교체했습니다. 이전 코드는 Git 이력에 남아 있으며 과거 QA 결과를 현재의 결과로 합산하지 않습니다.

## 문서 산출물

보고서의 원문은 `docs/project-report.md`, `open-source.md`, `architecture.md`, `evaluation.md`, `collaboration.md`입니다. 공개 PDF 생성에는 ReportLab과 사용 권한이 있는 로컬 한국어 TrueType 글꼴이 필요합니다. Windows에서 확인한 명령은 다음과 같습니다.

```powershell
python -B scripts/build_report.py --font C:/Windows/Fonts/malgun.ttf --bold-font C:/Windows/Fonts/malgunbd.ttf --output docs/deliverables/final-report.pdf
```

학번 포함 제출본을 만들 때는 공개 저장소 밖의 JSON 배열 `[{"student_id":"...","name":"..."}]`을 `--identity-file`로 전달하고 출력을 `submission-private/`에 둡니다. 글꼴 파일·학번 입력 파일은 커밋하지 않습니다. 보고서 생성은 앱 실행에 필요한 단계가 아닙니다. 발표자료는 [PPTX 원본](deliverables/final-presentation.pptx)을 편집할 수 있습니다.
