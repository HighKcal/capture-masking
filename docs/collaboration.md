# 팀 역할과 Git 기록

3분반(재수강반), 12팀. 공개 문서는 이름과 역할을 표시하며 학번은 별도 제출용 보고서에만 넣는다.

| 팀원 | 담당 | 통합 PR |
|---|---|---|
| 김지우 | 주 모니터 영역 캡처·PNG 입력 | [#1](https://github.com/HighKcal/capture-masking/pull/1), `work/capture` |
| 김민서 | 원본 좌표·실제 픽셀 마스킹·유형 라벨 | [#2](https://github.com/HighKcal/capture-masking/pull/2), `work/masking` |
| 김현서 | GUI 선택·출력 상태·클립보드 | [#3](https://github.com/HighKcal/capture-masking/pull/3), `work/gui` |
| 김응재 | OCR·개인정보 탐지 연결·최종 통합·배포 | [#4](https://github.com/HighKcal/capture-masking/pull/4), `work/engine` |

위 표는 팀의 담당 구분과 반영 경로다. PR 개설·최종 병합은 대표 계정 HighKcal이 수행했다. PR 개설자를 각 파일의 단독 구현자로 해석하지 않는다. 실제 commit author와 변경 파일은 각 브랜치/PR의 Commits·Files changed에서 확인한다.

이후 #5는 인계본 구조 정리, #6은 로컬 AGENTS.md 공개 제외다. #7~#12는 [실제 보관된 리팩터링 단계](history/refactoring/README.md)의 순차 공개이며 새로 여러 날짜에 개발한 기록을 만들기 위한 날짜 조작을 하지 않았다. #13은 최종 Windows·Linux 소스 구조, #14는 최종 검증 중 발견한 Windows 클립보드 경합 보완이다.

현재 수정은 새 작업 브랜치에서 수행하고, 관련 검증·한계를 PR 본문에 적고 main에 통합한다. 이미 기록된 결과는 당시 버전을 유지한다. 새 파일 구조가 예전 커밋의 원본 작성일이나 당시 검증 범위를 바꾸지는 않는다.

[#20](https://github.com/HighKcal/capture-masking/pull/20)에서 Windows와 Linux 파일을 각각 기능별 폴더로 정리했다. [#21](https://github.com/HighKcal/capture-masking/pull/21)에서는 이 구조를 실행판에도 적용하고 0.1.2의 실행·배포 연결을 확인했다. 두 플랫폼의 구현과 모델은 각각 유지한다.
