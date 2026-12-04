"""Reproduce upstream RapidOCR's constructor/call API on our public synthetic PNG.

Run using the prepared Linux OCR Python. No project adapter, name detector,
masking, image upload, or automatic model download is used.
"""
import argparse
import hashlib
import importlib.metadata as metadata
import json
from pathlib import Path
import platform
import time


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--app-root', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    root = args.app_root.resolve()
    if args.output.exists():
        raise ValueError('Use a new result file')
    import numpy as np
    import onnxruntime as ort
    from PIL import Image
    from rapidocr import RapidOCR
    from rapidocr.utils.typings import EngineType, LangDet, LangRec, ModelType, OCRVersion
    assert metadata.version('rapidocr') == '3.10.0'
    assert metadata.version('onnxruntime') == '1.31.1'
    ort.disable_telemetry_events()
    assets = root / 'assets/rapid'
    models = {
        'ch_PP-OCRv5_det_server.onnx': '0f8846b1d4bba223a2a2f9d9b44022fbc22cc019051a602b41a7fda9667e4cad',
        'korean_PP-OCRv5_rec_mobile.onnx': 'cd6e2ea50f6943ca7271eb8c56a877a5a90720b7047fe9c41a2e541a25773c9b',
    }
    for name, digest in models.items():
        with (assets / name).open('rb') as stream:
            assert hashlib.file_digest(stream, 'sha256').hexdigest() == digest
    params = {
        'Global.use_cls': False, 'Global.return_word_box': False,
        'Global.return_single_char_box': False, 'Global.model_root_dir': str(assets),
        'Global.font_path': str(root / 'assets/fonts/NotoSansCJKkr-Regular.otf'),
        'Global.log_level': 'warning', 'Global.text_score': 0.5,
        'Det.engine_type': EngineType.ONNXRUNTIME, 'Det.lang_type': LangDet.CH,
        'Det.model_type': ModelType.SERVER, 'Det.ocr_version': OCRVersion.PPOCRV5,
        'Det.model_path': str(assets / next(iter(models))),
        'Rec.engine_type': EngineType.ONNXRUNTIME, 'Rec.lang_type': LangRec.KOREAN,
        'Rec.model_type': ModelType.MOBILE, 'Rec.ocr_version': OCRVersion.PPOCRV5,
        'Rec.model_path': str(assets / 'korean_PP-OCRv5_rec_mobile.onnx'),
        'Rec.rec_keys_path': str(assets / 'embedded-character.txt'),
        'EngineConfig.onnxruntime.use_cuda': False, 'EngineConfig.onnxruntime.use_dml': False,
        'EngineConfig.onnxruntime.use_cann': False, 'EngineConfig.onnxruntime.use_coreml': False,
        'EngineConfig.onnxruntime.intra_op_num_threads': 6,
        'EngineConfig.onnxruntime.inter_op_num_threads': 1,
    }
    image = root / 'examples/synthetic.png'
    started = time.monotonic()
    engine = RapidOCR(params=params)
    constructed = time.monotonic()
    result = engine(np.asarray(Image.open(image).convert('RGB'))[:, :, ::-1].copy(),
                    use_det=True, use_cls=False, use_rec=True)
    finished = time.monotonic()
    assert result.txts and len(result.txts) == len(result.boxes) == len(result.scores)
    report = {
        'status': 'PASS', 'scope': 'Upstream RapidOCR API; local Korean models; synthetic image only',
        'environment': platform.platform(), 'python': platform.python_version(),
        'packages': {p: metadata.version(p) for p in ['rapidocr', 'onnxruntime', 'numpy', 'Pillow']},
        'input_sha256': hashlib.sha256(image.read_bytes()).hexdigest(), 'models': models,
        'input': 'assets/linux/examples/synthetic.png', 'text_count': len(result.txts),
        'texts': list(result.txts), 'boxes': result.boxes.tolist(),
        'scores': [float(x) for x in result.scores],
        'constructor_seconds': constructed - started, 'inference_seconds': finished - constructed,
        'limitations': 'One example proves API reproduction, not general OCR accuracy or app correctness.',
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({k: report[k] for k in ['status', 'text_count', 'constructor_seconds', 'inference_seconds']}))


if __name__ == '__main__':
    main()
