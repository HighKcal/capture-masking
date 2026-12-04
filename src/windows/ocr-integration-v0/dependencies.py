"""Explicit read-only imports of the existing algorithms; no installation or downloads."""
import importlib.util
import os
from pathlib import Path
import sys

sys.dont_write_bytecode = True
os.environ.update(PYTHONDONTWRITEBYTECODE='1', HF_HUB_OFFLINE='1',
                  TRANSFORMERS_OFFLINE='1', HF_HUB_DISABLE_TELEMETRY='1')
HERE = Path(__file__).resolve().parent
EXP = HERE.parent
LINK = EXP / 'ocr-ner-link-v0'
FIELD = EXP / 'ocr-field-link-v0'
COORD = EXP / 'ocr-coordinate-refinement-v0'


def load(name, path):
    path = Path(path).resolve()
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


support = load('support', LINK / 'support.py')
link = load('link', LINK / 'link.py')
bridge = load('bridge', FIELD / 'bridge.py')
field = load('field_relations', FIELD / 'field_relations.py')
coord_common = load('coord_common', COORD / 'coord_common.py')
refine = load('refine', COORD / 'refine.py')
detail_adapter = load('detail_adapter', COORD / 'detail_adapter.py')
baseline_runner = load('integration_existing_runner', LINK / 'runner.py')
# Shared modules prepend their own paths. This layer has a unique namespace and
# restores its entry point directory so tests/CLI cannot import an older runner.
sys.path.insert(0, str(HERE))


def source_hashes():
    """Runtime dependency versions, including adapters and transitive rules."""
    files = set()
    for folder in (LINK, FIELD, COORD, EXP / 'ocr-adapters-v0',
                   EXP / 'text-detection-ab-v0', EXP / 'text-detection-v0',
                   EXP / 'text-detection-v1', EXP / 'ocr-comparison-v0'):
        files.update(folder.glob('*.py'))
    files.update((EXP / 'ocr-adapters-v0/adapters').glob('*.py'))
    files.add(EXP / 'text-detection-ab-v0/models.json')
    return {str(p.resolve()): support.sha(p) for p in sorted(files)}
