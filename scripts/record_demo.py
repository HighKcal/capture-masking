"""Record an automated, real Linux GUI demonstration on an isolated X11 display.

Requires the prepared Linux GUI Python, ffmpeg and an X11 display. Uses only the
repository's synthetic example, real models and the real clipboard. No mock output.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

import numpy as np
from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtGui import QFontDatabase, QFont
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QFileDialog

import assemble


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--app-root', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    root = args.app_root.resolve()
    args.output.mkdir(parents=True, exist_ok=False)
    manifest, source = assemble.verified_files('linux')
    for name, expected in source.items():
        assert (root / name).read_bytes() == expected, str(name)
    sys.path.insert(0, str(root / 'experiments/gui-selection-v0'))
    from app import Window
    # Match the GUI surface to the Xvfb display recorded by ffmpeg, even on WSLg.
    os.environ['QT_QPA_PLATFORM'] = 'xcb'
    qt = QApplication([])
    assert qt.platformName() == 'xcb'
    qt.setQuitOnLastWindowClosed(False)
    font = QFontDatabase.addApplicationFont(str(root / 'assets/fonts/NotoSansCJKkr-Regular.otf'))
    qt.setFont(QFont(QFontDatabase.applicationFontFamilies(font)[0], 11))
    caption = QLabel()
    caption.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint)
    caption.setGeometry(0, 0, 1800, 130)
    caption.setAlignment(Qt.AlignmentFlag.AlignCenter)
    caption.setStyleSheet('background:#13263b;color:white;padding:15px;font-size:25px;')
    caption.show()
    window = Window()
    window.setGeometry(20, 145, 1760, 920)
    window.show()
    qt.processEvents()
    events = []
    started = time.monotonic()
    movie = args.output / 'garim-capture-demo.mp4'
    log = (args.output / 'ffmpeg.log').open('w')
    recorder = subprocess.Popen(['ffmpeg', '-hide_banner', '-loglevel', 'warning', '-f', 'x11grab',
        '-framerate', '12', '-video_size', '1800x1100', '-i', os.environ['DISPLAY'],
        '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '22', '-pix_fmt', 'yuv420p',
        '-movflags', '+faststart', str(movie)], stdin=subprocess.PIPE, stdout=log, stderr=log)

    def pump(seconds):
        until = time.monotonic() + seconds
        while time.monotonic() < until:
            qt.processEvents()
            time.sleep(.02)

    def say(title, detail, seconds=0):
        caption.setText(title + '\n' + detail)
        events.append({'seconds': round(time.monotonic()-started, 2), 'title': title, 'detail': detail})
        print(json.dumps(events[-1], ensure_ascii=False), flush=True)
        pump(seconds)

    def ready():
        until = time.monotonic() + 120
        while time.monotonic() < until:
            if window.last_error:
                raise AssertionError(window.last_error)
            if window.session.result is not None and window.session.result_token == window.session.output_token():
                pump(.5)
                return
            pump(.05)
        raise TimeoutError(window.flow.status.text())

    try:
        say('가림캡처 실제 실행 시연', '3분반(재수강반) 12팀 | Ubuntu 24.04 X11 | 합성 입력으로 자동 조작한 실제 GUI', 15)
        say('실행 환경', 'Python 3.12 / PySide6 6.12 / RapidOCR 3.10 / 로컬 CPU 이름 모델', 15)
        say('1. PNG 이미지를 열고 후보를 찾습니다', '개인 원본 대신 저장소에 공개한 합성 예제를 사용합니다. 분석은 실제 모델로 수행합니다.')
        window.open_image(str(root / 'examples/synthetic.png'))
        ready()
        assert len(window.session.doc.candidates) == 5
        window.setGeometry(20, 145, 1760, 920)
        window.flow.tabs.setCurrentIndex(0)
        say('2. 다섯 후보와 연결된 이미지 영역을 확인합니다', '이름 2개, 이메일, 전화번호, 계정 ID 후보를 찾았습니다. 누락 여부는 사용자가 확인합니다.', 20)
        window.flow.tabs.setCurrentIndex(1)
        all_pixels = window.session.result.copy()
        say('3. 완전 자동의 실제 픽셀 결과', '모든 후보를 가린 결과입니다. Linux에서는 자동 복사하지 않고 복사 버튼을 사용합니다.', 20)
        qt.primaryScreen().grabWindow(0).save(str(args.output / 'desktop-analysis.png'))
        window.flow.mode_combo.setCurrentIndex(window.flow.mode_combo.findData('individual'))
        ready()
        assert len(window.session.selected) == 5
        window.flow.tabs.setCurrentIndex(0)
        say('4. 개별 승인은 모두 선택된 상태에서 시작합니다', '이름 항목만 해제해 선택과 출력이 함께 바뀌는지 확인합니다.', 12)
        for i in range(window.flow.tree.topLevelItemCount()):
            item = window.flow.tree.topLevelItem(i)
            cid = item.data(0, Qt.ItemDataRole.UserRole)
            if any(c['id'] == cid and c['type'] == 'NAME' for c in window.session.doc.candidates):
                item.setCheckState(0, Qt.CheckState.Unchecked)
                ready()
                pump(3)
        assert len(window.session.selected) == 3
        window.flow.tabs.setCurrentIndex(1)
        selected_pixels = window.session.result.copy()
        assert not np.array_equal(all_pixels, selected_pixels)
        say('5. 선택을 바꾼 결과를 확인합니다', '이름은 보이고 선택된 연락처와 계정 영역은 가려집니다.', 15)
        target = args.output / 'saved.png'
        original_dialog = QFileDialog.getSaveFileName
        QFileDialog.getSaveFileName = lambda *a, **k: (str(target), 'PNG image (*.png)')
        try:
            QTest.mouseClick(window.flow.save_button, Qt.MouseButton.LeftButton)
        finally:
            QFileDialog.getSaveFileName = original_dialog
        assert np.array_equal(np.asarray(Image.open(target).convert('RGB')), selected_pixels)
        say('6. PNG 저장 결과와 미리보기 픽셀이 같습니다', '저장 버튼의 실제 파일을 읽어 RGB 전체가 일치하는지 확인했습니다.', 12)
        QTest.mouseClick(window.flow.copy_button, Qt.MouseButton.LeftButton)
        assert window.receipt is not None
        received = args.output / 'pasted.png'
        code = """import sys\nfrom PySide6.QtCore import QTimer,Qt\nfrom PySide6.QtGui import QPixmap\nfrom PySide6.QtWidgets import QApplication,QLabel\na=QApplication([]);w=QLabel('Independent clipboard receiver');w.setWindowTitle('Actual clipboard image in another process');w.setGeometry(240,240,1320,650);w.show()\ndef paste():\n i=a.clipboard().image();assert not i.isNull();i.save(sys.argv[1]);w.setPixmap(QPixmap.fromImage(i).scaled(w.size(),Qt.KeepAspectRatio))\nQTimer.singleShot(500,paste);QTimer.singleShot(18000,a.quit);a.exec()\n"""
        receiver = subprocess.Popen([sys.executable, '-B', '-c', code, str(received)])
        say('7. 다른 프로세스에서 클립보드 이미지를 받습니다', '화면 덮개가 아닌 실제로 가린 픽셀을 전달합니다. 앱은 켜 둡니다.', 20)
        assert receiver.wait(timeout=5) == 0
        assert np.array_equal(np.asarray(Image.open(received).convert('RGB')), selected_pixels)
        window.raise_()
        window.flow.masking_on.setChecked(False)
        ready()
        assert np.array_equal(window.session.result, np.asarray(Image.open(root / 'examples/synthetic.png').convert('RGB')))
        say('8. OFF에서는 원본을 확인합니다', 'OFF 결과는 분석·자동 복사하지 않습니다. 공유할 이미지인지 먼저 확인하세요.', 12)
        window.flow.masking_on.setChecked(True)
        ready()
        say('9. ON으로 돌아와 선택한 가림 결과를 확인합니다', '개별 선택을 유지하고 현재 결과만 출력합니다.', 10)
        bad = args.output / 'invalid.png'
        bad.write_bytes(b'not a PNG')
        window.open_image(str(bad))
        until = time.monotonic()+20
        while window.last_error is None and time.monotonic() < until:
            pump(.1)
        assert window.last_error and window.session.result is None
        assert not window.flow.copy_button.isEnabled()
        say('10. 잘못된 입력은 실패로 표시하고 이전 출력을 막습니다', '정상 후보 0개, 실패, 취소를 구분합니다. 모든 개인정보 탐지는 보장하지 않습니다.', 15)
        say('실행 파일과 근거는 GitHub에서 확인할 수 있습니다', 'HighKcal/capture-masking | Windows ZIP / Ubuntu deb | README, 검증 기록, 라이선스', max(10, 210-(time.monotonic()-started)))
        assert time.monotonic()-started < 300
        report = {'status':'PASS','source_version':manifest['version'],'scope':'Real Linux GUI automation; real models, PNG save and separate-process clipboard; synthetic input; no screen ROI in this video',
                  'seconds':round(time.monotonic()-started,2),'events':events,
                  'input_sha256':hashlib.sha256((root/'examples/synthetic.png').read_bytes()).hexdigest(),
                  'saved_and_pasted_rgb_equal':True}
        (args.output/'record.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n','utf-8')
    finally:
        recorder.communicate(b'q\n', timeout=30)
        log.close()
        window.close()
        until = time.monotonic()+20
        while not window.fresh.finished.is_set() and time.monotonic()<until:
            pump(.1)
        caption.close()
        assert recorder.returncode == 0


if __name__ == '__main__':
    main()
