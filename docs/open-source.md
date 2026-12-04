# 오픈소스 조사와 원본 기능 재현

확인일 2026-12-04. 사용한 고정 패키지·모델 조건과 현재 upstream의 구조 설명을 구분한다.

## 선택한 구성

| 구성 | 역할·선택 근거 | 프로젝트가 추가한 부분 |
|---|---|---|
| RapidOCR 3.10.0 / ONNX Runtime 1.31.1 | 로컬 CPU의 텍스트·사각형 추론. PaddleOCR 계열 ONNX 모델을 한국어 인식 모델과 연결 | 정상 빈 결과와 관측 불충분 실패 구분, 입력·좌표·source pin 검증 |
| seongyeon1/ko-pii-ner-roberta-base | 한국어 PERSON_NAME 라벨을 갖춘 token classifier | 원문 offset·긴 입력 창·BIO 대응, 이름 후처리와 연락처 규칙 연결 |
| PySide6 / Qt 6.12.0 | 후보 선택, 미리보기, 운영체제 화면·클립보드 API 연결 | 입력·승인 상태, 오래된 비동기 결과 차단, 결과 확인 흐름 |
| NumPy / Pillow / OpenCV | RGB 버퍼·PNG·마스크 래스터 처리 | 원본 픽셀 대응과 선택 영역 가림, 저장·복사 결과 일치 검사 |

PaddleOCR는 OCR 모델의 상류 출처다. 이 앱은 Python의 PaddlePaddle 런타임 전체를 사용한다고 표시하지 않고 RapidOCR의 ONNX CPU 경로를 사용한다. [RapidOCR 소개](https://github.com/RapidAI/RapidOCR#readme)는 PaddleOCR 모델의 ONNX 변환과 다중 추론 엔진을 설명한다. API·패키지는 [Linux 고정 requirements](../requirements/linux/)와 [Windows 런타임 명세](../config/windows/runtime/)에 연결된다.

이름 모델 A의 revision은 `95a3af685dccf4bb3f7fff6fc81146fed71500bb`, 가중치 SHA-256은 `ca27622d097f3101f00ddee725959bdb49a68303c76c58ae579461bb54a20f35`다. 대안 B `soddokayo/koelectra-base-klue-ner`와 같은 합성 텍스트·정책에서 비교한 근거는 [평가](evaluation.md)에 있다. A의 작은 표본 결과를 모든 한국어 문맥의 우월성으로 일반화하지 않는다. `klue/bert-base` 자체를 완성된 이름 탐지 모델로 사용한 것은 아니다.

## 원 저장소의 구조와 호출 흐름

2026-12-04 [RapidAI/RapidOCR](https://github.com/RapidAI/RapidOCR) 디렉터리를 확인했다. 이 표는 프로젝트 저장소 구조가 아니라 upstream 구조 분석이다.

| upstream 경로 | 책임 | 이 앱과의 연결 |
|---|---|---|
| `python/rapidocr/main.py` | RapidOCR 공개 진입점과 처리 조합 | `Adapter`가 고정 params로 생성 |
| `ch_ppocr_det/` | 문자 영역 탐지 | 원본 좌표로 반환되는 검출 사각형 |
| `ch_ppocr_rec/` | 잘라낸 영역의 문자 인식 | 한국어 ONNX와 그 문자 사전 |
| `ch_ppocr_cls/` | 방향 분류 | 현재 동결 경로에서는 비활성 |
| `inference_engine/` | ONNX 등 추론 엔진 | CPUExecutionProvider 고정 |
| `cal_rec_boxes/`, `utils/` | 세부 위치·입출력·설정 보조 | 반환 구조·좌표 복원 경계를 확인 |
| `python/tests/`, `demo.py` | 원본 시험과 사용 예제 | 팀 재현 스크립트의 비교 기준 |
| `python/pyproject.toml`, `config.yaml` | 설치 및 기본 설정 | 실제 설치 버전·고정 설정과 대조 |

핵심은 이미지 전처리, 문자 영역 검출, 잘라낸 영역 인식, 좌표 복원·출력이다. 단어 상자나 줄 박스를 이름의 정밀 문자 좌표와 동일하게 취급하지 않는다. 팀은 OCR 결과 이후 후보 구간을 원본 픽셀과 다시 연결한다. upstream의 main 브랜치 구조는 바뀔 수 있으며 실제 재현은 고정 설치 버전으로 수행했다.

## 원본 API 재현

[원 README 예제](https://github.com/RapidAI/RapidOCR/blob/main/README.md)의 생성·호출 API를 사용한다. 원격 예제 대신 저장소의 합성 PNG, 기본 언어 대신 고정 한국어 모델을 지정한다. 팀 `Adapter`, 탐지 후처리, 승인·마스킹 코드를 가져오지 않는다. 따라서 이 실행은 OCR 기능 재현이고 앱 전체의 정확도 시험은 아니다.

설치 패키지나 준비된 Linux 폴더를 사용한다. 예:

```bash
/opt/garim-capture/runtime/ocr/bin/python -B scripts/reproduce_oss.py \
  --app-root /opt/garim-capture --output /tmp/garim-upstream-result.json
```

실제 이번 실행은 Ubuntu 24.04의 기존 고정 OCR 환경과 새로 조립한 동일 소스를 사용했다. [JSON 기록](qa/upstream-ocr.json)에 7개 텍스트, 원본 상자, 점수, 패키지·입력·모델 해시가 있다. 공개 합성 입력의 문자열만 기록했다. 생성자 약 0.009초, 최초 호출 약 2.302초였으며 지연 로딩을 포함하는 한 번의 관찰로 처리 성능의 일반값은 아니다.

## 출처·라이선스 구분

RapidOCR/PaddleOCR 코드는 Apache-2.0 계열 고지, 이름 모델은 해당 [모델 카드](https://huggingface.co/seongyeon1/ko-pii-ner-roberta-base)의 CC-BY-SA-4.0, Noto는 SIL OFL을 확인했다. Qt는 모듈별 조건이 다르므로 Addons 전체를 LGPL 하나로 표시하지 않는다. 가중치·학습 데이터·라이브러리·팀 작성 코드의 조건은 [NOTICE](../NOTICE.md)와 실제 [Linux 패키지 고지](../packaging/linux/installer/SOURCE_AND_LICENSE.md)를 따른다.
