# 평가본 소스와 Windows ZIP의 대응

이 저장소의 `experiments/`는 개발용 실험 전체가 아니라 Windows 배포에 실제 사용하는 제품 소스다. 배포 위치를 기준으로 경로를 변환한 뒤의 바이트를 보존했다. `start.py`, QSS, 17개 SVG, 모델 명세, 개인정보 판단 규칙, OCR 설정과 `application.sha256`는 평가 ZIP과 같다. `release/source-runtime-map.json`의 파일별 SHA-256이 대응표다. 이 문서와 `release/`, `validation/`은 배포 도구이며 애플리케이션 실행 파일 목록에 포함되지 않는다.

EVAL-20261123은 검증된 RC1 런타임과 같은 모델·동결 방법을 사용한다. 83개 개발 소스 잠금과 최신 개발 파일을 대조했을 때 제품 차이는 `gui-selection-v0/flow_view.py` 하나였다. GUI-CHECK01의 체크 역할 정수 저장 수정(해시 `40f30becb41969a114c69d92f64253c8a7e3dccc7658f9982423657d74f59e92`)을 반영했다. 기존 source-lock과 모델/동결 검증은 변경하거나 해제하지 않았다. 앱 목록을 갱신하고 공식 런처 소스의 `__INDEX_SHA__`를 그 목록의 SHA-256으로 치환해 다시 컴파일했다. 빠른 시작의 제목은 평가판으로 표시했다.

대용량 제3자 런타임, 이름 가중치, OCR ONNX와 LGPL 대응 소스 압축 파일은 실행 ZIP에 보존하며 Git 소스 트리에 중복 포함하지 않는다. 모델 카드·토크나이저·사전·설정과 원문 고지는 함께 제공한다. 코드 전체에 임의의 공개 라이선스를 부여하지 않는다. SVG의 이번 추가 확인 근거와 과거 고지의 기록 시점은 [평가판 기록](EVALUATION.md)을 따른다. 기존 제3자 고지는 `notices/THIRD_PARTY_NOTICES.ko.md`에 원문대로 보존했다.

## 원본 런타임을 이용한 재조립

Windows x64의 CPython 3.12.10과 시스템 .NET Framework x64 컴파일러로 확인했다. 공개 릴리스의 평가 ZIP을 런타임 제공 입력으로 사용할 수 있다. 최초 조립에 사용한 검증된 RC1 ZIP도 허용하며 그 SHA-256은 `2575abfe5d6b1a6bc3e49fa0c038b605020e82a2930d0ad99f61a88299de0adb`다. 도구는 이 두 해시만 허용한다. 저장소 루트에서 다음 명령을 실행하고 새 출력·작업 경로를 지정한다.

```powershell
python -B -X utf8 release/rebuild_eval.py --base-zip '<배포 평가 ZIP 경로>' --output '<새 평가 ZIP 경로>' --work '<새 컴파일 폴더>'
```

도구는 원본 ZIP 해시, 대응표의 제품 파일 해시, 앱 목록과 바인딩된 런처 소스를 먼저 검증한다. 설정·소스 경로를 다시 변환하지 않고 저장소의 배포용 바이트를 쓴다. 다른 런타임 멤버는 압축 바이트까지 그대로 재사용한다. 제3자 패키지나 모델을 새로 설치·다운로드하지 않는다. 런처의 PE 컴파일 시각/MVID 때문에 재조립 EXE와 ZIP 전체의 해시는 달라질 수 있다. 버전 동일성은 `application.sha256`의 해시와 모든 제품 파일의 대응, 런처 소스 치환 일치, 나머지 ZIP 멤버 바이트로 확인한다. 최초 배포 ZIP의 해시는 대응표에 따로 고정돼 있다.

```powershell
python -B -X utf8 validation/verify_release.py --zip '<최초 배포 평가 ZIP 경로>'
```

검증 도구는 최초 배포 ZIP 전체의 SHA-256·CRC, 소스 대응표, 84개 앱 파일, 모델·방법 동결 파일, 런처의 바인딩 해시와 준비 전용 DLL 미포함을 검사한다. 개발용 `test_flow_state.py`는 저장된 합성 사례 5개와 별도 테스트 모듈에 의존하고 배포 catalog는 비어 있어 그대로 옮기지 않았다. 해당 원본의 해시와 제외 사유는 대응표에 남겼다. 평가 저장소에는 그 사례·OCR 원문·과거 화면 증거를 포함하지 않는다.

## 제품 선택·복사 검사

새 압축 해제본에서 빠른 시작의 최초 준비를 마친 뒤 아래 검사를 실행할 수 있다. 앱이 생성하는 임시 세션을 시험 경로로 한정하려면 해당 PowerShell 프로세스에서 `LOCALAPPDATA`를 별도의 빈 시험 경로로 지정한다. 명령은 Windows 화면과 클립보드를 사용하며 합성 이름·example.net 이메일 PNG만 생성한다. 결과와 입력은 지정한 새 작업 폴더에 저장한다.

```powershell
$env:QT_QPA_PLATFORM = 'windows'
& '<압축 해제 폴더>/runtime/gui/python.exe' -B -X utf8 validation/check_selection.py --app-root '<압축 해제 폴더>' --work '<새 검사 폴더>'
python -B -X utf8 validation/check_launcher_guard.py --exe '<압축 해제 폴더>/가림캡처.exe' --work '<새 무결성 검사 폴더>'
```

이 검사는 실제 번들 엔진으로 파일을 분석하고 체크박스 해제·행 재선택·행 해제·체크박스 재선택의 기호·선택·결과 픽셀, 갱신 중 복사 잠금과 클립보드 유지, 이름만 가린 결과의 실제 Windows CF_DIB 픽셀을 확인한다. 무결성 검사는 원본 EXE 사본에 잘못된 앱 목록을 주어 준비 단계 전 거부를 확인한다. 60장 정확도 재평가, 모든 Windows/DPI 조합이나 새 PC의 설치 검증을 대신하지 않는다.
