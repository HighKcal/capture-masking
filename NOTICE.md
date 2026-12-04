# 라이선스와 배포 범위

팀이 작성한 가림캡처 코드·문서에는 루트 [MIT License](LICENSE)를 적용한다. 이 공개 조건은 2026-12-04 저장소 정리에서 명시했다. 과거 보관 문서의 “프로젝트 라이선스 미정” 문장은 당시 상태다.

모델 가중치, 토크나이저, OCR 사전, 폰트, Python/Qt/PyTorch 등 외부 구성요소와 그 원문 고지는 프로젝트 MIT로 재라이선스하지 않는다. 파일별 원 저작권·조건과 라이선스 전문을 유지한다.

| 구성 | 출처와 조건을 확인할 곳 |
|---|---|
| Windows 외부 구성요소·모델 | [고지](licenses/third-party/windows/THIRD_PARTY_NOTICES.ko.md), [취득·배포 기록](licenses/third-party/windows/ACQUISITION_AND_REDISTRIBUTION.ko.md) |
| Linux 외부 구성요소·모델 | [고지](licenses/third-party/linux/THIRD_PARTY_NOTICES.ko.md), [설치 패키지의 실제 범위](packaging/linux/installer/SOURCE_AND_LICENSE.md) |
| Linux Noto 폰트 | [SIL OFL 전문](assets/linux/fonts/Noto-LICENSE.txt) |
| 프로젝트 UI SVG | [평가본에서 추가 확인한 제작 경로](packaging/windows/evaluation/release/EVALUATION.md) |

Windows 맑은 고딕 파일은 재배포하지 않는다. Linux에는 별도의 Noto 폰트와 OFL 고지가 사용된다. 이름 모델, OCR 모델, 모델의 학습 자료, 실행 라이브러리의 조건은 각각 구분한다.

실행 파일의 구성은 각 플랫폼 릴리스 설명과 해시에 연결한다. 과거 Windows의 소스 아카이브 동봉 설명을 Linux 패키지의 구성으로 읽지 않는다. Linux 설치 패키지의 별도 범위 문서는 이 차이를 설명한다.
