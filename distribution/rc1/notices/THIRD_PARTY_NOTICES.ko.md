# 가림캡처 Windows x64 RC1 — 외부 구성요소 고지

확인일: 2026-11-19. 이 고지는 RC1에 사용하는 외부 코드, 모델, 사전과 글꼴의 출처를 설명한다. 구성요소별 원문 라이선스가 우선한다. 패키지별 정확한 버전·저작권·원문 고지는 배포물의 `runtime/<gui|ocr|ner>/Lib/site-packages/<패키지>.dist-info/` 아래 `licenses/` 또는 LICENSE/NOTICE 파일에 보존한다. 위치·메타데이터·공식 프로젝트 URL은 `runtime/RUNTIME_MANIFEST.json`의 각 패키지 `license_paths`와 `metadata_path`를 따른다. Python 자체 고지는 각 `runtime/<역할>/LICENSE.txt`다. 이 문서가 가림캡처 자체의 라이선스를 외부 구성요소에 적용하거나 외부 저작자의 보증·후원을 뜻하지 않는다.

## 이름 탐지 모델과 토크나이저

- 배포자: **seongyeon1**, 작품: **ko-pii-ner-roberta-base**.
- 원본: [고정 모델 카드](https://huggingface.co/seongyeon1/ko-pii-ner-roberta-base/blob/95a3af685dccf4bb3f7fff6fc81146fed71500bb/README.md).
- 리비전: `95a3af685dccf4bb3f7fff6fc81146fed71500bb`.
- 라이선스: **Creative Commons Attribution-ShareAlike 4.0 International (CC BY-SA 4.0)**. [원문](https://creativecommons.org/licenses/by-sa/4.0/), 로컬 사본: `upstream/CC-BY-SA-4.0.txt`.
- `models/name/`의 가중치, 설정, 토크나이저·어휘·특수 토큰 파일 7개를 고정 원본 그대로 사용한다. 가림캡처에서 추가 학습·양자화·가중치 변경을 하지 않았다. 파일별 출처 URL·크기·SHA-256은 `models-acquisition.json`에 있다. 원본 모델 카드도 `models/name/README.md`와 `upstream/model-card.ko-pii-ner-roberta-base.md`에 보존한다.

모델 카드가 명시한 귀속을 유지한다.

- **KLUE** — *KLUE: Korean Language Understanding Evaluation*, Sungjoon Park 외, 2021. [논문](https://arxiv.org/abs/2105.09680), [프로젝트](https://github.com/KLUE-benchmark/KLUE), [기반 모델 klue/roberta-base](https://huggingface.co/klue/roberta-base). 모델 카드가 밝힌 기반 모델 조건: CC BY-SA 4.0.
- **KDPII** — *KDPII: A New Korean Dialogic Dataset for the Deidentification of Personally Identifiable Information*, IEEE Access, 2024. [데이터 출처 DOI](https://doi.org/10.5281/zenodo.10968609). 모델 카드가 밝힌 조건: CC BY 4.0.
- **ai4privacy** — *pii-masking-openpii-1.5m*, Copyright (c) 2026 Ai Suisse SA. [데이터 출처](https://huggingface.co/datasets/ai4privacy/pii-masking-openpii-1.5m). 모델 카드가 밝힌 조건: CC BY 4.0. 원문 사본: `upstream/CC-BY-4.0.txt`.
- 직접 사용한 학습 모델의 데이터 안내: [seongyeon1/ko-pii-ner-100k](https://huggingface.co/datasets/seongyeon1/ko-pii-ner-100k). 학습 데이터셋 자체는 RC1에 포함하지 않으며 RC1 실행에 취득할 필요가 없다.

모델을 재배포할 때 귀속·출처·라이선스와 변경 표시를 유지한다. 모델을 수정해 공유하면 해당 수정 모델에 CC BY-SA 4.0 또는 허용되는 호환 라이선스를 적용하고, 수령자의 라이선스상 이용을 제한하는 추가 조건이나 기술적 제한을 부과하지 않는다. 단순히 모델과 함께 배포했다는 이유로 별도 앱 코드 전부의 라이선스가 자동 결정된다고 해석하지 않는다. 모델 카드의 성능 수치는 원 저작자의 평가이며 가림캡처의 OCR·최종 가림 정확도 측정치가 아니다.

## OCR 모델·사전·런타임

**RapidOCR** — Copyright (c) 2021 RapidOCR Authors / RapidAI. [프로젝트](https://github.com/RapidAI/RapidOCR), [검토한 고정 라이선스](https://github.com/RapidAI/RapidOCR/blob/bd941dae09da793e76c6ba15c7aaf40f8424232a/LICENSE). Apache License 2.0. 원문은 `upstream/RapidOCR-LICENSE.txt`에 있다. 패키지 버전은 3.10.0이며 원래 런타임 코드는 변경하지 않았다. 가림캡처의 별도 어댑터는 엔진 호출과 단계 관찰·오류 검증을 수행한다.

사용 모델은 RapidAI의 [RapidOCR 모델 저장소](https://www.modelscope.cn/models/RapidAI/RapidOCR)의 `v3.10.0`에 있는 **ch_PP-OCRv5_det_server.onnx**와 **korean_PP-OCRv5_rec_mobile.onnx**다. 해당 리비전의 공식 모델 카드는 Apache License 2.0을 명시한다. 카드 사본은 `upstream/RapidOCR-model-card.md`다. 원 모델 계열은 **PaddlePaddle/PaddleOCR PP-OCRv5**이며, [PaddleOCR v3.0.0 출처](https://github.com/PaddlePaddle/PaddleOCR/tree/a8474288ad53c0f439c272b786c5fa6240f0cf27)와 원문 `upstream/PaddleOCR-LICENSE.txt`를 함께 제공한다. 이는 ONNX 변환본과 Paddle 원본의 바이트 동일성을 주장하지 않는다.

**embedded-character.txt**는 위 한국어 인식 ONNX 모델의 `custom_metadata_map.character`에서 추출한 11,945개 항목의 문자 사전이다. 독립 외부 사전을 내려받은 것이 아니다. 기존 고정 파일의 줄바꿈을 포함한 바이트를 보존하며, 어댑터는 모델 내 메타데이터와 유니코드 내용도 대조한다. 모델·사전의 정확한 크기·SHA-256·URL은 `models-acquisition.json`을 따른다. 별도 방향 분류 모델은 사용하지 않는다.

Apache-2.0 재배포 시 라이선스·저작권과 적용되는 NOTICE를 유지하고, 수정한 파일은 변경 사실을 표시한다. 모델 호스팅 저장소에서 확인한 조건과 별개로 상표 사용·후원 관계를 주장하지 않는다.

**ONNX Runtime**, **PyTorch CPU**, **Transformers**, **tokenizers**, **safetensors**, **NumPy**, **Pillow**, **OpenCV headless** 및 기타 의존 패키지는 각각 별도 라이선스다. 배포물의 패키지별 원문 고지와 메타데이터 목록을 확인한다. PyTorch CPU를 사용하며 CUDA·cuDNN·GPU 드라이버를 배포하지 않는다. OpenCV의 선택적 FFmpeg 영상 DLL은 RC1의 PNG 처리에 필요하지 않아 제외한다.

최종 wheel 메타데이터에 원문 파일이 없었던 **FlatBuffers 25.12.19**(Google), **tokenizers 0.20.3**(Hugging Face), **safetensors 0.5.3**(Hugging Face)의 Apache-2.0 원문은 이 폴더의 `upstream/flatbuffers-25.12.19-LICENSE.txt`, `upstream/tokenizers-0.20.3-LICENSE.txt`, `upstream/safetensors-0.5.3-LICENSE.txt`로 보완했다. 버전 태그가 가리킨 공식 커밋 URL은 `upstream-receipts.json`에 보존한다. 원 패키지의 소스 헤더·저작권은 그대로 유지한다.

PyTorch CPU에 정적으로 연결된 **Intel oneAPI Math Kernel Library 2025.1, Product Build 20250306**은 Intel Simplified Software License(October 2022)를 따른다. 정확한 `mkl_static 2025.1.0` 공식 wheel의 LICENSE를 `upstream/oneMKL-static2025.1.0-LICENSE.txt`로 보존했다. 같은 버전의 `mkl_include` 공식 wheel에서 얻은 `upstream/oneMKL2025.1.0-third-party-programs*.txt`도 제공한다. 이는 원문 저작권·조건을 유지하고 Intel의 보증이나 후원을 주장하지 않는 조건이다. Intel 구성요소에 적용되는 제한은 Qt·GEOS 등 다른 라이브러리의 LGPL 권리를 제한하지 않는다.

**Intel OpenMP**의 `libiomp5md.dll`·`libiompstubs5md.dll`은 ZIP에 동봉하지 않는다. 최초 준비 때 사용자 동의 후 공식 PyTorch 2.7.1+cpu wheel에서 원래 두 파일만 취득하고 고정 SHA-256을 검증한다. 로컬 취득 후 분석은 이 두 파일을 사용한다. 관련 Intel Developer Tools EULA(August 2024)는 `upstream/IntelOpenMP2025.1.0-LICENSE.txt`, 관련 외부 코드 고지는 `upstream/oneMKL2025.1.0-third-party-programs-openmp.txt`에 보존한다. 정확한 기존 DLL과 Intel PyPI wheel의 실행 코드 영역이 일치하지만 서명 인증서 영역이 다른 점, 원 두 파일의 재배포 지정 목록을 확인하지 못해 동봉을 피한 결정은 취득 문서에 명시한다.

## Qt·PySide·Shiboken과 GEOS

이 앱은 **Qt 6.12.0**, **PySide6-Essentials 6.12.0**, **Shiboken6 6.12.0**을 사용한다. Copyright The Qt Company Ltd. 및 각 기여자. Qt/PySide/Shiboken 라이브러리에 대해 LGPL v3 선택지를 이용하며, Qt 내부 외부 코드는 각 원문 라이선스가 적용된다. QtBase의 Core·Gui·Widgets·Test 및 QtSvg 범위에 대응하는 소스와 PySide/Shiboken 소스를 제공한다. `upstream/LGPL-3.0-only.txt`, `upstream/GPL-3.0-only.txt` 및 패키지에 보존한 개별 고지를 확인한다.

**Shapely 2.2.0**은 BSD 3-Clause이고, 함께 들어 있는 **GEOS 3.14.1 / CAPI 1.20.5** 라이브러리는 LGPL 2.1 계열이다. 원문은 Shapely 배포 메타데이터의 `LICENSE_GEOS`와 `LICENSE.txt`에 보존한다. 라이선스상 허용된 수정·교체·재연결 및 이를 디버깅하기 위한 역공학 권리를 제한하지 않는다.

대응 소스 아카이브는 `notices/sources/`에 함께 제공하며 URL·SHA-256은 `corresponding-sources.json`에 있다. 가림캡처는 이 라이브러리들 자체를 수정하지 않았다. 동적 라이브러리는 별도 파일로 남아 있으며, 교체에 필요한 주의점과 권리·소스 범위는 `ACQUISITION_AND_REDISTRIBUTION.ko.md`에 설명한다. 원 저작자에게 가림캡처 지원 의무가 생기지 않는다.

## CPython과 Microsoft 런타임

**CPython 3.12.10 Windows x64**, Copyright Python Software Foundation 및 이전 저작권자. [공식 릴리스](https://www.python.org/downloads/release/python-31210/), [고정 소스 라이선스](https://github.com/python/cpython/blob/v3.12.10/LICENSE). Python의 `LICENSE.txt`와 포함 라이브러리의 고지는 배포물에 보존한다. Python 소프트웨어 라이선스와 OpenSSL 등 포함 라이브러리 조건은 서로 구별한다.

실제 이 Python에서 확인한 **OpenSSL 3.0.16**(11 Feb 2025)은 Apache-2.0이며 추가 원문·출처 헤더를 `upstream/OpenSSL-3.0.16-LICENSE.txt`와 `upstream/OpenSSL-3.0.16-crypto-info.c`에 제공한다. OpenSSL Project Authors의 저작권을 유지한다. **libffi**의 MIT 고지(Copyright 1996–2022 Anthony Green, Red Hat, Inc and others)는 각 Python `LICENSE.txt`에 이미 포함돼 있다. **SQLite 3.49.1**은 저작자가 public domain으로 제공하며, 공식 설명 사본은 `upstream/SQLite-copyright.html`이다. Python LICENSE에 포함된 bzip2 등 나머지 고지도 유지한다.

Microsoft Visual C++ 런타임은 Microsoft의 별도 조건을 따른다. RC1 ZIP에는 이 재배포 DLL이나 설치 프로그램을 동봉하지 않고, 사용자 PC에 설치된 x64 런타임을 사용한다. 누락된 PC의 설치 보조는 사용자 동의 후 Microsoft 공식 서버에서 고정 설치 프로그램을 취득하는 별도 경로다. 이 런타임의 라이선스는 Python·Qt·Torch의 오픈소스 라이선스로 대체되지 않는다. [Microsoft 재배포 안내](https://learn.microsoft.com/en-us/cpp/windows/redistributing-visual-cpp-files?view=msvc-170)를 확인한다.

## 글꼴·아이콘·프로젝트 출처

유형 라벨은 사용자 Windows의 `Fonts/malgun.ttf`(맑은 고딕)를 사용한다. Microsoft 글꼴 파일을 RC1에 복사하거나 동봉하지 않는다. Windows의 적법한 설치에서 사용 가능한 글꼴을 읽어 비트맵 이미지에 렌더링한다. [Microsoft 글꼴 FAQ](https://learn.microsoft.com/en-us/typography/fonts/font-faq)는 비트맵 그래픽 사용과 글꼴 파일 재배포를 구별한다. 글꼴이 없거나 읽을 수 없으면 제품의 기존 오류 처리가 적용된다.

UI의 `Noto Sans KR` 표기는 글꼴 패밀리 요청이다. RC1은 해당 글꼴 파일을 포함·다운로드하지 않는다. 실제 글꼴 대체는 Qt/Windows의 사용 가능한 글꼴에 따른다. 향후 Noto 파일을 동봉하려면 해당 파일의 SIL OFL 원문·저작권·정확한 출처를 별도로 추가해야 한다.

`compact_icons/`와 `flow_icons/`의 SVG는 프로젝트에서 공급한 로컬 제품 UI 자산이다. 기존 작업 기록은 [Windows-v1 Figma 시안](https://www.figma.com/design/FS77xC1iNhyKg8t00hEPsl/Windows-v1)과의 연결만 남겼다. **이번 RC1은 팀 내부 시험 범위로 사용하며, 기존 SVG의 원 저작자·라이선스는 공개 재배포에 앞서 확인해야 할 미해결 항목이다.** 불명확한 자산에 임의의 MIT·Apache 라이선스를 붙이지 않는다. 팀 내부 시험이라는 범위 자체를 원 저작권자의 허가 증거로 제시하지 않는다.

가림캡처 자체 코드·문서는 `C:/capture-masking`의 프로젝트 작업본에서 준비한 RC1 패키지다. 기존 작업본에 Git 메타데이터와 프로젝트 LICENSE가 없으므로 존재하지 않는 커밋이나 전체 공개 라이선스를 부여하지 않는다. RC1 소스 및 배포 파일 목록의 SHA-256이 실제 배포 대상 식별 기준이다. 제3자 고지의 라이선스를 프로젝트 전체에 적용하지 않는다.
