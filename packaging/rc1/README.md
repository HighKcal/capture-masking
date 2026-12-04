# 기존 Windows RC1 조립·검사 도구

기존 RC1의 빌드 도구, 라이선스 고지, 모델·런타임·소스 고정 명세를 보관한다. 개발 소스는 저장소 src에서 읽는다. gui-selection-v0 잠금 키는 src/gui로 대응하며, 기존 ZIP 내부의 experiments 이름과 모델·파일 해시는 유지한다. 코드의 ZIP 내부 경로는 현재 체크아웃의 경로와 구분한다.

## 재빌드 조건

CPython 3.12.10 x64, 기존 GUI/OCR/NER 패키지 캐시, 고정 모델·동결 명세·아이콘, 대응 소스 아카이브와 Windows C# 컴파일러가 필요하다. [런타임 명세](runtime/RUNTIME_MANIFEST.json), [모델 출처](notices/models-acquisition.json), [소스 잠금](source-lock.json)을 따른다.

공개 저장소는 원래 잠금의 모든 입력을 포함하지 않는다. 현재 src/gui/flow_view.py도 수정본이어서 기존 RC1 잠금과 다르다. 불일치를 차단하는 기존 동작을 유지했으며 새 RC1 ZIP을 생성했다고 보고하지 않는다.

빌드 입력을 갖춘 환경에서 저장소 루트를 기준으로 실행하는 진입점이다. **구조 개편 후 전체 빌드는 미실행**이며 새 출력 경로가 필요하다.

```powershell
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File packaging/rc1/build-rc1.ps1 -OutputZip "$env:TEMP/가림캡처-RC1-rebuild.zip"
```

## 검사 도구

audit_zip.py는 제품 배포 ZIP의 CRC·해시·고정 자산·금지 파일을 검사하며 소스 인계 ZIP에는 적용하지 않는다. verify_parity.py의 --gui에는 시험할 GUI 소스 위치, --reference에는 assets/fixtures를 포함하는 이 저장소 루트를 지정한다. 실제 분석에는 준비된 런타임·모델·명세가 필요하다. --help는 입력을 실행하지 않고 옵션을 보여 준다.

```powershell
python -B packaging/rc1/audit_zip.py --help
python -B packaging/rc1/verify_parity.py --help
```

기존 RC1의 실제 검증은 [GUI QA](../../docs/qa/gui-flow.md)와 [마스킹 QA](../../docs/qa/masking.md)에 출처를 구분해 요약했다. 라이선스는 [한국어 고지](notices/THIRD_PARTY_NOTICES.ko.md)를 따른다.
