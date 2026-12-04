# 실제 리팩터링 이력과 공개 통합

기존 보관본의 원본→1차→2차→3차→4차→UI 보완을 파일별 SHA-256으로 복원하고 순서대로 공개 저장소에 적용했다. 아래 PR은 2026-12-04의 통합 기록이다. 원 작업의 날짜로 Git 이력을 소급하거나 이번에 새로 수행한 작업으로 바꾸지 않았다.

| 단계 | 실제 변경 | 공개 PR |
|---|---|---|
| 기준 | Windows 평가 소스와 설정·자산 복원 | [#7](https://github.com/HighKcal/capture-masking/pull/7) |
| 1차 | GUI 완료 처리, 후보별 마스크·표시 책임 정리 | [#8](https://github.com/HighKcal/capture-masking/pull/8) |
| 2차 | 입력·소비자 재계산·OCR 원문 대응·좌표 경계 | [#9](https://github.com/HighKcal/capture-masking/pull/9) |
| 3차 | Session 상태 전이와 FlowView 위젯 소유권 | [#10](https://github.com/HighKcal/capture-masking/pull/10) |
| 4차 | 빈 저장본 결함, 렌더 요청·소스 선언·계산 의존 보완 | [#11](https://github.com/HighKcal/capture-masking/pull/11) |
| UI 보완 | 버튼·보조문구·안내 가독성, 4개 파일 | [#12](https://github.com/HighKcal/capture-masking/pull/12) |

각 단계의 JSON은 원 보관 manifest다. 현재 [Windows 소스 맵](../../../packaging/windows/source-map.json)은 이 파일 목록의 실행용 경로와 저장소 경로를 연결한다. `scripts/assemble.py`는 제품 파일의 바이트와 동결 해시를 보존해 실행용 배치를 복원한다.

과거 GUI·모델·클립보드 시험과 이번 저장소 복원·회귀 검증은 서로 다른 실행이다. 4차 경계 회귀는 이번에 Git의 original/round3 기준본을 읽어 다시 실행한다. 모델 추론을 생략해도 실제 모델 파일의 핀 검사는 유지한다.

`windows-source-notes.md`, `windows-evaluation-quickstart.txt`와 플랫폼 소스의 `release/` 대응 자료는 당시 실행용 폴더를 기준으로 작성한 기록이다. 현재 저장소 경로와 사용자 실행 안내는 루트 README와 개발 안내를 따른다.
