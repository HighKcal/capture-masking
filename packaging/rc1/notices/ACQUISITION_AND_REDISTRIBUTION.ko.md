# RC1 취득·재배포 조건과 확인 범위

확인일: 2026-11-19. 이 문서는 라이선스 출처 조사와 RC1 준비 기준이다. 실제 ZIP의 파일 목록·소스 아카이브·원문 고지 포함 검증과 Windows 실행 검증은 별도 배포 보고서에서 확인한다. 조사만으로 그 검증을 통과했다고 판단하지 않는다.

## 첫 실행 취득 정책

RC1은 **검증한 모델과 대부분의 CPU 런타임을 동봉**한다. 이름 모델 7개 파일, OCR ONNX 2개와 내장 문자 사전 1개가 패키지에 포함되므로 모델·토크나이저·사전·Python·Qt·Torch 전체·CUDA를 내려받을 필요가 없다. 단, 원 Intel OpenMP DLL 두 개는 동봉하지 않아 **새로 압축을 푼 PC의 최초 준비에는 사용자 동의와 인터넷 연결이 필요**하다. Microsoft VC 런타임은 누락 시에만 설치 취득한다. 준비 후 분석은 로컬로 수행하며 입력 이미지나 OCR 문자열을 외부로 보낼 필요가 없다. 학습 데이터셋과 모델 학습 도구는 실행 필수품이 아니다.

파일을 별도로 복구하거나 배포를 재현할 때는 `models-acquisition.json`의 정확한 URL·크기·SHA-256을 사용한다. HF URL은 커밋을 고정한다. ModelScope URL은 공식 `v3.10.0` 리비전과 예상 SHA-256을 함께 고정한다. 태그가 바뀌거나 내려받은 값이 다르면 실패로 처리하며 `main`/`latest`·다른 모델·새 버전으로 자동 대체하지 않는다. 사전은 별도 다운로드 URL이 없으며 동봉된 고정 파일을 보존하거나 정확히 같은 ONNX 메타데이터에서 생성한 뒤 고정 바이트·내용을 검증한다.

글꼴은 Windows가 제공하는 맑은 고딕을 이용한다. Noto 파일은 배포하지 않는다. **Microsoft Visual C++ x64 런타임은 시스템 필수 조건**이다. RC1 ZIP에 Microsoft 재배포 DLL이나 설치 프로그램을 동봉하지 않는다. 이미 호환 런타임이 있으면 외부 취득은 없다. 누락된 PC에서는 사용자가 동의한 경우에만 별도 설치 보조가 Microsoft 공식 서버의 고정 설치 프로그램을 내려받고 SHA-256·Microsoft 서명을 검증한 뒤 설치한다. 고정 취득 조건은 다음과 같다.

- 버전: `14.52.37029.0` (x64).
- [Microsoft 공식 고정 설치 프로그램](https://download.visualstudio.microsoft.com/download/pr/78d061c5-9ef3-42ab-98ed-3309d1095dc4/9C02C9ED120F671B900E6B9471D890E3B2414117A7E53F4AE2E855466FA2B7C9/VC_redist.x64.exe).
- 바이트 수: `18,863,624`.
- SHA-256: `9c02c9ed120f671b900e6b9471d890e3b2414117a7e53f4ae2e855466fa2b7c9`.
- 담당자가 공식 파일을 취득해 `Get-AuthenticodeSignature`의 `Valid`와 Microsoft 서명을 확인했다. 설치 실행·미설치 PC 복구는 별도 배포 보고서의 실제 시험 결과를 따른다. 이 고지 담당은 설치 보조를 실행하지 않았다.

프로그램의 고정 URL·해시와 다르면 설치를 거절한다. 원본 이미지나 OCR 문자열은 설치 취득 대상이 아니다. 일부 원래 wheel의 DLL 이름에는 공급자가 붙인 해시가 있으므로, 실행 보조는 수령자 PC의 적법한 `System32` 런타임에서 필요한 모듈 전용 별칭을 로컬 생성한다. 이는 해당 Microsoft DLL을 배포 ZIP에 넣는 것과 구별한다.

### Intel OpenMP 최초 준비

공식 [PyTorch CPU wheel](https://download.pytorch.org/whl/cpu/torch-2.7.1%2Bcpu-cp312-cp312-win_amd64.whl)의 고정 ZIP 항목에서 기존과 동일한 DLL 두 개만 HTTP Range로 취득한다. 전체 wheel은 215,985,616바이트이고 공식 색인의 전체 SHA-256은 `0bc887068772233f532b51a3e8c8cfc682ae62bef74bf4e0c53526c8b9e4138f`다. 최초 준비는 전체 wheel을 내려받거나 그 전체 해시를 재계산했다고 주장하지 않는다. 고정 구간의 ZIP 해제 결과를 아래 기존 파일 SHA-256과 직접 대조한다.

| 파일 | 해제 크기 | SHA-256 |
| --- | --- | --- |
| `torch/lib/libiomp5md.dll` | 1,602,416 | `15e6f874a53cb54a8e266099c8da92484c6f50301d117f9a5443846e9ece90b5` |
| `torch/lib/libiompstubs5md.dll` | 43,888 | `92be85f03b359588d69d68b090880551c222e4a3837b1d2dedede767c3b6be2f` |

담당자가 검증한 압축 구간은 681,901바이트와 19,148바이트, 합계 701,049바이트다. 서버가 정확한 Range 응답을 지원하지 않거나 해시가 다르면 실패로 멈추며 다른 바이너리·버전으로 바꾸지 않는다. 사용자가 네트워크 취득을 거절하면 준비를 중단한다. 실제 보조 스크립트의 수신·실패·재시도 검증은 최종 배포 보고서를 따른다.

Intel PyPI `intel-openmp 2025.1.0` 공식 wheel의 두 DLL과 비교했을 때 PE 실행 파일의 체크섬·보안 디렉터리·서명 인증서를 제외한 이미지 바이트는 기존 두 파일과 일치했다. 인증서 크기 때문에 원본 파일 해시는 달라 이 wheel의 DLL로 교체하지 않는다. 해당 배포의 EULA 및 같은 계열의 oneMKL 2025.1 OpenMP 외부 코드 고지를 보존한다. 원래 두 파일의 Intel 재배포 지정 목록을 독립 확인하지 못했으므로 이번 ZIP에 원 DLL을 재배포하지 않고, 수령자가 공식 PyTorch 공급원에서 직접 취득하는 방식을 택했다. 이 방식이 모든 추가 배포의 권한을 자동 확인한다는 뜻은 아니다.

PyTorch에 정적으로 포함된 oneMKL 2025.1의 ISSL은 그대로인 바이너리 재배포를 허용한다. [Intel 공식 oneMKL FAQ](https://www.intel.com/content/www/us/en/developer/articles/tool/onemkl-license-faq.html)와 정확한 `mkl_static 2025.1.0` LICENSE를 함께 확인했다. 해당 LICENSE는 wheel에서 4,305바이트의 HTTP Range 읽기와 ZIP CRC로 추출했으며 전체 193,621,938바이트 wheel의 SHA-256을 검증한 것으로 표시하지 않는다. 추출 원문 SHA는 `oneMKL-static-range-receipts.json`에 있다.

## 모델·사전 재배포 판정

| 대상 | 조사 근거 | RC1 조건부 판정 |
| --- | --- | --- |
| 이름 가중치·토크나이저·설정 | 고정 모델 카드가 CC BY-SA 4.0과 기반·데이터 귀속을 명시, 원문 카드 SHA가 기존 동결 manifest와 일치 | 변경 없이 동봉 가능. 모델 카드·귀속·CC 원문·정확한 리비전·해시를 함께 제공 |
| PP-OCRv5 ONNX 두 파일 | 공식 RapidAI ModelScope `v3.10.0` 카드가 Apache License 2.0 명시, 기존 고정 manifest와 출처 연결 | 변경 없이 동봉 가능. Apache 원문·RapidAI 및 PaddleOCR 출처·해시 유지 |
| OCR 문자 사전 | 고정 한국어 인식 ONNX의 character 메타데이터에서 추출 | 같은 출처·조건으로 동봉. 독립 사전이라고 표시하지 않음 |
| 학습 데이터 | 모델 카드의 참조 자료 | 동봉·다운로드 불필요. 모델 카드의 귀속 설명은 유지 |

모델의 전체 학습 데이터 권리 연쇄를 독립 실사하거나 원 가중치 생성 과정을 재현하지 않았다. 위 판정은 공개자가 고정 카드에 명시한 조건을 근거로 한 배포 준비 판단이다. 다운로드 가능성만을 허가 근거로 사용하지 않았다. 카드의 추론·평가 예시 텍스트는 사용자 개인정보 자료가 아니라 저작자가 공개한 카드의 일부다.

## LGPL 소스 제공과 라이브러리 교체

`corresponding-sources.json`의 네 아카이브를 ZIP의 `notices/sources/`에 포함하는 방식을 채택한다.

| 라이브러리 | 제공 소스 | 검증 |
| --- | --- | --- |
| PySide6 / Shiboken6 6.12.0 | `pyside-setup-everywhere-src-6.12.0.tar.xz` | 공식 SHA-256과 다운로드 실측 일치 |
| Qt 6.12.0 Core·Gui·Widgets·Test 및 관련 QtBase 플러그인 | `qtbase-everywhere-src-6.12.0.tar.xz` | 공식 SHA-256과 다운로드 실측 일치 |
| Qt 6.12.0 Svg 및 SVG 플러그인 | `qtsvg-everywhere-src-6.12.0.tar.xz` | 공식 SHA-256과 다운로드 실측 일치 |
| Shapely 2.2.0에 포함된 GEOS 3.14.1 | `geos-3.14.1.tar.bz2` | 공식 HTTPS 서버에서 취득해 실측 SHA 고정. 별도 공식 SHA 파일은 찾지 못함 |

세 Qt 아카이브 합계는 71,773,916바이트, GEOS는 7,013,834바이트다. 소스 원본과 라이선스를 함께 제공하므로 일반 홈페이지 링크만을 소스 제공의 대체물로 삼지 않는다. 해당 아카이브에는 각 프로젝트의 빌드 파일·헤더·포함 외부 소스가 있다. 가림캡처가 라이브러리 소스에 가한 패치는 없다.

설치된 공식 PySide 패키지의 메타데이터는 6.12.0과 빌드 날짜 `2026-10-05T13:28:34+00:00`을 표시한다. PySide/Shiboken 공급 소스는 같은 공개 버전의 공식 배포본이다. 공식 바이너리를 직접 재빌드해 비트 단위로 비교하지 않았으며, 배포자 내부의 미공개 수정 여부를 증명하지는 않았다. 검토한 라이브러리를 넘어 Qt 모듈·플러그인을 추가하면 소스 범위와 GPL 전용 모듈 여부를 다시 확인한다.

GEOS의 Windows 빌드 경로는 [Shapely 2.2.0 고정 커밋](https://github.com/shapely/shapely/tree/229c71f7128713b37201f3c77336d32b52467454)의 `ci/install_geos.cmd`와 `.github/workflows/release.yml`로 연결된다. 로컬 사본은 `upstream/Shapely-install_geos.cmd`, `upstream/Shapely-release.yml`이다. 해당 workflow는 GEOS_VERSION 3.14.1, MSVC toolset 14.44, CMake의 Release·BUILD_SHARED_LIBS=ON·BUILD_TESTING=OFF를 사용하며 GEOS 패치 적용은 기록하지 않는다. delvewheel의 DLL 이름 변경은 라이브러리 소스 변경과 구별한다. GEOS를 직접 빌드해 교체하는 절차를 실행 검증하지는 않았다.

수령자는 LGPL이 보장하는 범위에서 라이브러리를 수정·교체·재연결하고 이를 위해 역공학할 수 있다. RC1의 일반 무결성 검사는 승인된 원래 배포본의 정상 동작을 판정하는 기능이다. 수령자의 수정본·교체본을 만들 법적 권리를 제한하지 않는다. 수정본에서는 DLL 이름·아키텍처·Python ABI·Qt/PySide ABI와 패키지 경로를 맞추고, 배포 파일 해시 검사에 영향을 주는 경우 배포 소스의 manifest/검사 설정도 함께 갱신할 수 있다. 앱 원본 소스는 RC1에 포함한 프로젝트 소스에서 확인한다. 교체본의 안전성·호환성은 별도 검증해야 하며 원 배포본 시험 결과가 그대로 적용되지는 않는다.

LGPL 의무는 라이선스 원문과 함께 확인한다. 참고: [Qt의 LGPL 안내](https://www.qt.io/development/open-source-lgpl-obligations), [Qt for Python 라이선스 안내](https://doc.qt.io/qtforpython-6/licenses.html), [GEOS 공식 소스·빌드 안내](https://libgeos.org/usage/download/). 별도 서버로 소스 제공 방식을 바꾸면 대상 바이너리와 동등한 소스 취득 접근·지속적 가용성·적용 조항을 배포자가 책임지고 확인해야 한다.

## Windows 바이너리와 배포 전 남은 확인

CPython은 3.12.10 Windows x64의 기존 설치 파일을 선택적으로 포함한다. Python 원문 LICENSE, 표준 라이브러리 및 포함 외부 라이브러리 고지를 보존한다. 원래 설치 경로가 수령자 PC의 필수 경로가 되지 않도록 한 실행 검증은 별도 배포 보고서를 따른다.

Microsoft Visual C++ DLL은 오픈소스 라이선스로 일괄 허가되는 파일이 아니다. [Microsoft 공식 안내](https://learn.microsoft.com/en-us/cpp/windows/redistributing-visual-cpp-files?view=msvc-170)는 개별 DLL·재배포 패키지 배포를 적법한 Visual Studio 사용자 및 해당 Microsoft 조건으로 제한한다. PySide/Python/Torch/Shapely에 해당 DLL이 들어 있다는 사실만으로 가림캡처 배포자의 권한을 독립 확정하지 않는다. 이번 배포는 **MSVC DLL과 설치 프로그램을 ZIP에서 제외하고 사용자 PC의 시스템 런타임을 사용**하는 방식으로 정했다. 원래 wheel에 포함된 MSVC 고지는 출처 기록으로 보존하며 그 DLL이 실제 동봉됐다는 뜻은 아니다. 파일명에 해시가 붙은 Shapely의 private MSVC DLL도 제외 범위에 포함한다. 시스템 런타임 없는 깨끗한 Windows에서 의존성 안내·설치 보조·설치 후 재실행까지 확인했는지는 별도 배포 보고서를 따른다.

기존 로컬 SVG 아이콘은 프로젝트에서 공급한 Figma 시안의 자산과 연결되지만 원 아이콘 세트·저작자·라이선스를 확인하는 기록이 없다. 프로젝트 소유라고 단정할 근거도 부족하다. 이번 RC1은 프로젝트 공급 자산을 사용한 **팀 내부 시험 범위**로 준비한다. 공개 재배포하려면 출처/허가 확인 또는 새로 작성한 배포 가능 자산으로 교체한 사실을 기록해야 한다. **기존 SVG 자산의 공개 재배포 조건 미확인**이며, 내부 시험 한정이라는 이유만으로 허가가 확인됐다고 주장하지 않는다. 이 조사 문서는 제품 자산 파일을 변경하지 않았다.

프로젝트 전체 공개 라이선스는 기존 작업본에서 확인되지 않았다. RC1을 만드는 권한과 제3자가 소스·자산을 자유 재배포할 수 있는 공개 라이선스는 구별한다. 외부 공개 배포 시 배포자가 프로젝트 자체에 부여할 조건을 정해야 하며, 제3자 구성요소의 기존 권리는 유지한다.

패키지별 BSD/MIT/Apache 고지와 Qt 내부 외부 코드의 고지는 런타임 담당이 실제 포함 파일에서 수집한다. 최종 파일 목록에서 누락 고지·추가 LGPL/GPL 바이너리·FFmpeg DLL·동봉 글꼴이 없는지 확인한 결과가 배포 수용 근거다. 이 문서는 그 결과를 대신하지 않는다.
