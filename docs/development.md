# 개발·시험 안내

## 구조와 실행

run.py는 현재 저장소의 src/gui/app.py를 실행한다. 입력·출력 정책과 모델 선택은 기존 구현을 유지한다. src의 버전별 폴더는 분석 단계 식별자이며 설치형 Python 배포 패키지 구조는 아니다.

이전 experiments/distribution/research의 추적 파일 137개를 이동했다. [대응 목록](project-layout.json)에 파일별 경로와 추가 의존 파일을 기록한다. 시험 화면 생성기는 tests/support, 합성 이미지는 assets/fixtures에 있다. QSS는 참조하는 GUI 코드 옆에 둔다.

기존 확인 환경은 Windows 11 빌드 26300, CPython 3.12.10, PySide6 6.12.0이다. GUI·OCR·NER는 각각 준비된 Python을 사용한다. 고정 패키지는 [런타임 명세](../packaging/rc1/runtime/RUNTIME_MANIFEST.json)에 있다. 기존 개발 환경이 있는 PC에서 저장소 루트를 기준으로 실행한다.

```powershell
$guiPython = "$env:LOCALAPPDATA/capture-masking/gui-selection-v0/venv/Scripts/python.exe"
& $guiPython -B -X utf8 run.py --check
& $guiPython -B -X utf8 run.py
```

공개 클론에서 누락으로 보고되는 자료는 GUI 카탈로그, 모델·동결·OCR 명세, 런타임 모델, 아이콘 등이다. 원래 개발 PC의 절대경로가 있는 자료를 그대로 공개하거나 다른 체크아웃으로 복사해 실행 가능하다고 간주하지 않는다. 경로에 결합된 동결 명세는 새 대상에 맞춰 별도 검증해야 한다. 무결성 검사를 끄거나 기존 해시를 임의로 덮어쓰지 않는다.

기존 RC1 시험은 해당 ZIP에 대한 결과다. 현재 flow_view.py는 GUI-CHECK01 수정본이며 기존 RC1 잠금과 다르다. 구조 개편은 새 실행판 배포를 포함하지 않는다.

## 공개 합성 시험

```powershell
$guiPython = "$env:LOCALAPPDATA/capture-masking/gui-selection-v0/venv/Scripts/python.exe"
& $guiPython -B -X utf8 scripts/test.py
```

그룹별 프로세스에서 이동된 소스를 읽고 Qt를 offscreen으로 설정한다. 기존 GUI 환경의 NumPy·Pillow·OpenCV·PySide6와 Windows 맑은 고딕을 사용하며 모델 추론·다운로드를 수행하지 않는다. 실제 데스크톱 클립보드 시험 2개는 기존 opt-in 조건에 따라 생략된다.

그룹 하나는 --suite gui, coordinates, masks, labels, layout으로 선택한다. 합성 라벨 시험은 Document를 직접 구성하며 개인 카탈로그를 읽지 않는다. 좌표 평가의 누락 의존 파일 score.py는 기존 개발본의 동일 바이트로 복원했다.

과거 저장 사례 GUI 시험은 --suite saved, 비공개 원본·분석 기록을 요구하는 좌표 시험은 --suite private-geometry로 분리한다. 해당 자료 없이 실행한 실패를 통과로 세지 않는다. 비공개 좌표 자료는 tests/private/email-tail-fix-v0, 세부 좌표 추적은 tests/contact_geometry/evidence에 별도로 준비하며 Git에서 제외한다.

## 2026-12-04 검증

최종 시험 수·생략·소스 동일성은 [검증 요약](qa/verification-summary.json)의 current_checks를 따른다. 이동 대상, 원본 코드 보존, 합성 입력 해시, 진입점과 RC1 소스 경로 해석을 검사한다. 과거 Windows 직접 시험은 QA 문서에 별도 출처로 남긴다.
