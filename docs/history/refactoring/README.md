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

각 단계의 JSON은 원 보관 manifest다. 현재 [Windows 소스 맵](../../../packaging/windows/source-map.json)은 이전 파일 목록과 0.1.2의 경로·해시 변경 기록을 연결한다. `scripts/assemble.py`는 이 매핑표를 검사해 현재 제품 파일을 `src/windows/` 구조로 배치한다. 원 manifest와 모델·폰트의 해시는 별도로 유지한다.

과거 GUI·모델·클립보드 시험과 저장소 복원 검증은 대상 버전이 다르다. 4차 경계 시험은 Git의 original/round3와 64511bc 기준본을 읽어 당시 실행을 재현한다. 0.1.2의 기본 실행은 [별도 기록](../../qa/runtime-layout.json)에 있다.

`windows-source-notes.md`, `windows-evaluation-quickstart.txt`와 평가 배포 자료는 당시 실행용 폴더를 기준으로 작성한 기록이다. 그 안의 상대 경로와 이전 릴리스 URL은 현재 다운로드 안내가 아니다. 최신 파일과 실행 절차는 [README](../../../README.md), [설치 안내](../../installation.md), [개발 안내](../../development.md)를 따른다.
