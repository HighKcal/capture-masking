# 가림캡처

화면과 문서 이미지를 공유하는 사용자가 개인정보를 하나씩 찾아 가리는 부담을 줄이는 데스크톱 앱입니다. RapidOCR·한국어 이름 모델·OpenCV·PySide6를 연결해 이름·전화번호·이메일·계정 ID 후보를 찾고, 선택한 영역의 실제 픽셀을 가립니다. 모든 개인정보 탐지나 운영체제 전체의 공유 차단을 보장하지 않습니다.

오픈소스기초설계 **3분반(재수강반) · 12팀** 프로젝트입니다.

![공개 합성 입력을 실제 Linux GUI에서 분석해 다섯 후보를 가린 화면](docs/images/linux-gui.png)

2026-12-04 공개 저장소 소스를 새 폴더로 조립해 실제 OCR·이름 모델로 실행한 화면입니다. 단일 합성 사례의 성공을 일반적인 탐지 정확도로 확대하지 않습니다.

## 플랫폼과 사용 흐름

| | Windows | Linux |
|---|---|---|
| 소스 | [Windows 코드](src/windows/), [앱](src/windows/gui/app.py) | [Linux 코드](src/linux/), [앱](src/linux/gui/app.py) |
| 입력 | 주 모니터 영역 캡처·PNG | X11/Wayland 영역 캡처·PNG |
| 가림 | ON/OFF·완전 자동·개별 승인 | ON/OFF·완전 자동·개별 승인 |
| 결과 | 미리보기·이미지 복사 | 미리보기·이미지 복사·PNG 저장 |
| 자동 복사 | ON·완전 자동의 정상 직접 캡처 | 자동 복사 없음, 결과 확인 후 버튼 사용 |

PNG는 8비트 RGB 또는 완전히 불투명한 RGBA를 사용합니다. 개별 승인에서는 모든 후보가 선택된 상태에서 시작하며 항목별·전체 선택과 해제가 가능합니다. 정상 후보 0개와 분석 실패·취소는 구분합니다. 공유 전 결과를 확인하세요.

Linux 소스는 Ubuntu 24.04의 X11과 nested GNOME Wayland에서 검증했고, 별도 설치 패키지는 Ubuntu 26.04 격리 환경에서 설치·실행·X11 캡처를 확인했습니다. 모든 물리 PC·GPU·다중 모니터·분수 배율에 대한 보장은 아닙니다.

최종 실행 파일은 [Releases](https://github.com/HighKcal/capture-masking/releases)에 게시합니다. 현재 저장소 통합에 맞춘 최종 배포 검증과 게시를 진행 중입니다. 이전 RC1 ZIP을 현재 리팩터링 소스의 실행판으로 취급하지 않습니다.

## 저장소 구조

```text
src/windows/       Windows 최종 리팩터링 코드
src/linux/         Linux GUI·캡처·프로세스·파일·출력 코드
config/            플랫폼별 동결 설정과 모델 명세
assets/            아이콘·사전·토크나이저·공개 합성 예제
tests/             플랫폼 시험과 저장소 재현 검사
requirements/linux/ Linux GUI/OCR/NER 의존성
packaging/         소스 대응표와 플랫폼 배포 도구
licenses/          외부 구성요소 고지
docs/              개발 안내·QA·실제 변경 이력
```

Windows와 Linux는 서로 다른 OS 계약을 갖는 소스 트리입니다. 분석 단계의 버전 이름은 고정 명세·동적 로더와 연결되어 유지합니다. `scripts/assemble.py`가 소스·설정·자산·시험을 검증된 실행용 배치로 조립하므로 GitHub의 보기 좋은 경로와 실행판의 고정 경로를 혼동하지 않습니다.

## 개발과 확인

Python 3.12에서 모델이나 GUI 없이 저장소의 소스 대응을 검사합니다.

```bash
python -B scripts/assemble.py --platform windows --check
python -B scripts/assemble.py --platform linux --check
python -B scripts/test.py
```

설치와 플랫폼 시험은 [개발 안내](docs/development.md)를 확인하세요. 가중치·대용량 런타임은 Git에 중복 저장하지 않습니다. 모델/폰트/런타임을 갖추지 않은 소스 폴더만으로 전체 앱이 실행된다고 주장하지 않습니다.

## 실제 변경과 검증

- 네 역할의 팀 인계 PR #1~#4 이후, 원 평가본과 **실제 1~4차 리팩터링·UI 보완**을 [단계별 PR과 manifest](docs/history/refactoring/README.md)로 연결했습니다.
- Windows 제품 소스는 `ui-final` 152개 파일을 기준으로 하며, 이후 확인한 클립보드 경합 보완 1개 파일을 별도 변경 이력에 명시합니다. Linux는 실제 검증된 소스 183개 중 179개를 Git에 보존하고 대용량 모델·폰트 4개를 별도 해시로 연결합니다.
- 이전 인계본의 QA·139개 통과 기록은 [기존 검증 요약](docs/qa/verification-summary.json)에 대상 버전과 함께 보존합니다. 이를 새 플랫폼 통합본의 전체 실행 검증으로 표시하지 않습니다.

## 팀과 라이선스

| 이름 | 담당 |
|---|---|
| 김응재 | 분석·통합·배포 |
| 김지우 | 영역 캡처·PNG 입력 |
| 김현서 | GUI·선택·클립보드 |
| 김민서 | 좌표·픽셀 마스킹·유형 라벨 |

프로젝트 자체 코드·문서는 [MIT](LICENSE), 모델·폰트·라이브러리는 각 원래 조건을 따릅니다. [라이선스 범위와 출처](NOTICE.md)를 확인하세요.
