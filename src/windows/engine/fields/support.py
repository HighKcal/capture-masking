"""Read-only dependencies and file helpers for OCR-FIELD01."""

from pathlib import Path as _Path
_APP_ROOT = _Path(__file__).resolve().parents[4]
import importlib.util
from pathlib import Path
import sys

HERE=_APP_ROOT / 'src/windows/engine/fields'
OLD=_APP_ROOT / 'src/windows/engine/pipeline'
TXT=_APP_ROOT / 'src/windows/engine/detection'
sys.path.insert(0,str(OLD))
from windows.engine.pipeline.support import read,write,sha,digest,jsonl,decode,finalize,overlay,validate_output,polygon_valid,raster,ASSETS,NER_PY,RAPID_PY,ocr_runner
from windows.engine.pipeline.ocr_binding import bind_ocr,map_candidates,save_masked
sys.path.insert(0,str(TXT))
from windows.engine.detection.rules import improved_contacts
# Restore this experiment's namespace priority after loading read-only dependencies.
sys.path.insert(0,str(HERE))

def load_module(name,path):
    spec=importlib.util.spec_from_file_location(name,path)
    mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod);return mod

def output_path(path):
    path=Path(path).resolve()
    if not path.is_relative_to(HERE) or path==HERE:raise ValueError('Output outside experiment')
    return path
