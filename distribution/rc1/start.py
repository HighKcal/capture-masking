"""Run the normal application from the extraction, including in isolated Python."""
import runpy
import sys
from pathlib import Path

directory = Path(__file__).resolve().parent / 'experiments' / 'gui-selection-v0'
sys.path.insert(0, str(directory))
runpy.run_path(str(directory / 'app.py'), run_name='__main__')
