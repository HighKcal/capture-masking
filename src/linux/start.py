"""Linux GUI entry point; normally invoked by python3 launch_linux.py.

The source under experiments/gui-selection-v0 is the active product code.
Relative module paths are bound to this extraction, not the working directory.
"""
import runpy
import sys
from pathlib import Path

directory = Path(__file__).resolve().parent / 'experiments' / 'gui-selection-v0'
sys.path.insert(0, str(directory))
runpy.run_path(str(directory / 'app.py'), run_name='__main__')
