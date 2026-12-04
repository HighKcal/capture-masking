"""배포 작업본의 GUI 진입점. 현재 작업 폴더가 아닌 이 파일 위치를 기준으로 찾는다.

번들 runtime/gui/python.exe로 실행한다. experiments/gui-selection-v0는 실제
제품 코드이며, -I 격리 실행에서도 app.py의 형제 모듈을 찾도록 경로를 추가한다.
런처 무결성 검사와 원 평가 ZIP 재조립은 release/BUILD.md의 별도 배포 절차다.
"""
import runpy
import sys
from pathlib import Path

directory = Path(__file__).resolve().parent / 'experiments' / 'gui-selection-v0'
sys.path.insert(0, str(directory))
runpy.run_path(str(directory / 'app.py'), run_name='__main__')
