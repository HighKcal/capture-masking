# 실제 실행 시연

[약 3분 30초 MP4](https://github.com/HighKcal/capture-masking/releases/download/final-2026-12-04/garim-capture-demo.mp4)

Ubuntu 24.04, X11 가상 화면에서 실제 Linux 앱과 고정 OCR·이름 모델을 실행했다. 시연 조작은 자동화했고 입력은 공개 합성 PNG다. 미리 만든 성공 화면을 순서대로 재생한 영상이 아니다. [시연 코드](../scripts/record_demo.py), [단계별 기록](qa/demo-record.json)을 함께 제공한다.

| 구간 | 내용 |
|---|---|
| 0:00~0:30 | 프로젝트·설치된 실행 환경 |
| 0:30~1:30 | PNG 입력, 실제 분석, 5후보와 전체 가림 |
| 1:30~2:20 | 개별 승인, 이름 해제, 결과와 PNG 저장 |
| 2:20~3:00 | 별도 프로세스의 실제 이미지 붙여넣기, OFF/ON |
| 3:00~끝 | 잘못된 입력 차단, 한계와 자료 위치 |

정확한 시각은 실행 기록을 따른다. 이 영상은 PNG 경로의 실제 실행 시연이다. 운영체제 영역 캡처·설치 버튼을 시연한 영상으로 표시하지 않으며 해당 항목은 별도 검증 기록에 연결한다. 자동 조작과 일부 파일 선택창의 경로 지정은 시연 편의를 위한 것으로 모델·가림·출력 결과를 대역으로 바꾸지 않았다.

재현하려면 준비된 Linux 앱 폴더, GUI 환경, ffmpeg와 Xvfb가 필요하다. 저장소 루트에서 해당 GUI Python으로 다음을 실행한다.

```bash
xvfb-run -a -s '-screen 0 1800x1100x24' \
  /opt/garim-capture/runtime/gui/bin/python -B scripts/record_demo.py \
  --app-root /opt/garim-capture --output /tmp/garim-demo-new
```

출력 폴더는 새 경로를 사용한다. 화면 캡처·클립보드는 시연용 X11 화면에 한정된다.
