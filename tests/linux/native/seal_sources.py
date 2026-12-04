"""Developer-only: refresh this Linux copy's explicit source pins after review.

Never called by the launcher. Model/algorithm pins are not automatically accepted.
Only the two path/font sources and OCR setting changed in the frozen baseline.
"""
import hashlib
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
METHOD = ROOT / 'experiments/account-field-link-v1/METHOD_FREEZE.json'
ALLOWED = {'experiments/ocr-adapters-v0/adapters/rapid.py',
           'experiments/ocr-ner-link-v0/support.py',
           'experiments/ocr-ner-link-v0/ocr-settings.json'}


def main():
    record = json.loads(METHOD.read_text(encoding='utf-8'))
    for name, expected in list(record['files'].items()):
        actual = hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
        if actual != expected and name not in ALLOWED:
            raise SystemExit('Unapproved frozen source/model change: ' + name)
        record['files'][name] = actual
    font = 'assets/fonts/NotoSansCJKkr-Regular.otf'
    record['files'][font] = '6bcb2a0703aa137e874fc2dffa85f6c21ba9a67fa329e81b8c801663af7e992a'
    record['linux_port_basis'] = 'final-source 2026-11-26; isolated CPU; Noto 2.004'
    METHOD.write_text(json.dumps(record, ensure_ascii=False, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    digest = hashlib.sha256(METHOD.read_bytes()).hexdigest()
    protocol = ROOT / 'experiments/gui-selection-v0/resident_protocol.py'
    source = protocol.read_text(encoding='utf-8')
    source, count = re.subn(r"METHOD_SHA = '[0-9a-f]{64}'", "METHOD_SHA = '" + digest + "'", source)
    assert count == 1
    protocol.write_text(source, encoding='utf-8')
    print('Sealed Linux frozen method:', digest)


if __name__ == '__main__':
    main()
