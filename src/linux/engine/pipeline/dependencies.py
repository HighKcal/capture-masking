"""Explicit read-only imports of the existing algorithms; no installation or downloads."""

from pathlib import Path as _Path
_APP_ROOT = _Path(__file__).resolve().parents[4]
import importlib.util
import os
from pathlib import Path
import sys

sys.dont_write_bytecode = True
os.environ.update(PYTHONDONTWRITEBYTECODE='1', HF_HUB_OFFLINE='1',
                  TRANSFORMERS_OFFLINE='1', HF_HUB_DISABLE_TELEMETRY='1')
HERE = _APP_ROOT / 'src/linux/engine/pipeline'
EXP = _APP_ROOT / 'src/linux'
LINK = _APP_ROOT / 'src/linux/engine/pipeline'
FIELD = _APP_ROOT / 'src/linux/engine/fields'
COORD = _APP_ROOT / 'src/linux/engine/geometry'


def load(name, path):
    path = Path(path).resolve()
    name = '.'.join(path.relative_to(_APP_ROOT / 'src').with_suffix('').parts)
    __import__(name.rpartition('.')[0])
    if name in sys.modules:
        module = sys.modules[name]
        if Path(module.__file__).resolve() != path:
            raise ImportError('Conflicting module: ' + name)
        return module
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        del sys.modules[name]
        raise
    return module


support = load('support', _APP_ROOT / 'src/linux/engine/pipeline/support.py')
link = load('link', _APP_ROOT / 'src/linux/engine/pipeline/ocr_binding.py')
bridge = load('bridge', _APP_ROOT / 'src/linux/engine/fields/support.py')
field = load('field_relations', _APP_ROOT / 'src/linux/engine/fields/relations.py')
coord_common = load('coord_common', _APP_ROOT / 'src/linux/engine/geometry/common.py')
refine = load('refine', _APP_ROOT / 'src/linux/engine/geometry/refinement.py')
detail_adapter = load('detail_adapter', _APP_ROOT / 'src/linux/engine/ocr/details.py')
baseline_runner = load('integration_existing_runner', _APP_ROOT / 'src/linux/engine/pipeline/runner.py')
# Shared modules prepend their own paths. This layer has a unique namespace and
# restores its entry point directory so tests/CLI cannot import an older runner.
sys.path.insert(0, str(HERE))


def source_hashes():
    """Runtime dependency versions, including adapters and transitive rules."""
    files = {_APP_ROOT / name for name in (
        'src/linux/engine/detection/candidates.py',
        'src/linux/engine/detection/evaluation.py',
        'src/linux/engine/detection/pipeline.py',
        'src/linux/engine/detection/rules.py',
        'src/linux/engine/fields/relations.py',
        'src/linux/engine/fields/support.py',
        'src/linux/engine/geometry/common.py',
        'src/linux/engine/geometry/refinement.py',
        'src/linux/engine/ocr/details.py',
        'src/linux/engine/ocr/formats.py',
        'src/linux/engine/ocr/image_metrics.py',
        'src/linux/engine/ocr/rapid.py',
        'src/linux/engine/ocr/runner.py',
        'src/linux/engine/pipeline/ocr_binding.py',
        'src/linux/engine/pipeline/runner.py',
        'src/linux/engine/pipeline/support.py',
    )}
    files.add(_APP_ROOT / 'config/linux/text-detection-ab-v0/models.json')
    return {str(p.resolve()): support.sha(p) for p in sorted(files)}
