# 과제 요구사항과 증거

사용자 제공 「00_팀프로젝트.pdf」의 p19 최소 요구사항과 p22 산출물, p25~26 발표 형식에 대응한다. Docker·Web/DB·이슈 관리는 권장 확장이며 데스크톱 앱에 불필요한 서버를 추가하지 않았다. p24 비중은 문서에 제시한 예시로 취급한다.

| 요구 항목 | 확인할 자료 | 범위 |
|---|---|---|
| 문제 정의·사용자 시나리오 | [보고서 1절](project-report.md) | 대상과 수동 확인 부담, 보장하지 않는 범위 |
| 관련 OSS 1개 이상 조사 | [OSS 선택·대안](open-source.md) | RapidOCR, 이름 모델, Qt 등 |
| 원 저장소 구조 분석 | [upstream 경로·호출 흐름](open-source.md) | 팀 저장소 폴더 표와 구분 |
| Linux 설치 또는 실행 | [설치 안내](installation.md), [실제 설치 검증](qa/linux-installer.json) | 26.04.1 격리 환경과 X11 |
| 원본 기능·예제 재현 | [RapidOCR API 실행](qa/upstream-ocr.json), [코드](../scripts/reproduce_oss.py) | 팀 어댑터 없는 실제 OCR |
| 팀 고유 수정·추가·통합 | [구조](architecture.md), [실제 리팩터링 PR](history/refactoring/README.md) | 입력·선택·좌표·픽셀·플랫폼 통합 |
| Git 협업 기록 | [역할과 PR](collaboration.md) | 원 기록과 실제 통합일 명시 |
| 실행 결과·검증 지표 | [평가](evaluation.md), [현재 검증](qa/platform-integration.json) | 과거 정확도와 현재 실행 결과 구분 |
| 라이선스·출처 | [LICENSE](../LICENSE), [NOTICE](../NOTICE.md) | 코드·모델·폰트·런타임 구분 |
| README·실행법 | [README](../README.md), [설치](installation.md), [개발](development.md) | 실행판과 소스-only 검사 구분 |
| 한눈에 보는 그림 | [보고서 그림 1](project-report.md), [흐름도](architecture.md) | 실제 합성 예제 화면 |
| 최종보고서 | [공개 본문](project-report.md), [공개 PDF](deliverables/final-report.pdf) | 학번 포함 제출본은 로컬 별도 보관 |
| 3~5분 실제 Demo | [시연 영상·기록](demo.md) | 자동 조작한 실제 GUI와 모델 |
| 발표자료 | [발표 자료 안내](presentation.md) | 5장 본문, 부록·출처, 10~15분 진행안 |
| 오류 해결 과정 | [문제와 해결 기록](troubleshooting.md) | 실패를 통과로 덮어쓰지 않음 |

이 표는 제출 자료의 위치와 근거를 설명한다. 평가 점수·전 환경 호환·탐지 완벽성을 보장하지 않는다. 실제 수업 발표·보고서 제출은 팀이 지정된 제출처에서 수행해야 한다.
