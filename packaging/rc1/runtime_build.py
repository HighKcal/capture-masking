"""Assemble RC1 private Windows x64 Python runtimes from approved local inputs.

No installer, pip invocation, network operation, project source, model, user
cache, or compiled Python bytecode is copied.  Inputs are installed wheel
trees (or an extracted wheel tree); their RECORD hashes are checked before
copying.  This is an application-specific runtime, not a general Python SDK.
"""
from __future__ import annotations

import argparse
import base64
import csv
import email
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import platform
import re
import shutil
import struct
import subprocess
import sys


PYTHON_VERSION = "3.12.10"
COMMON_OCR = {
    "certifi": "2026.10.23", "charset-normalizer": "3.5.2",
    "colorama": "0.4.6", "colorlog": "6.12.0", "flatbuffers": "25.12.19",
    "idna": "3.20", "numpy": "2.5.4", "omegaconf": "2.4.0",
    "onnxruntime": "1.31.1", "opencv-python-headless": "5.0.0.93",
    "packaging": "26.3", "pillow": "12.2.0", "protobuf": "7.36.2",
    "psutil": "7.2.2", "pyclipper": "1.4.0", "pyyaml": "6.0.3",
    "rapidocr": "3.10.0", "requests": "2.34.2", "shapely": "2.2.0",
    "six": "1.17.0", "tqdm": "4.70.1", "urllib3": "2.8.0",
}
LOCKS = {
    "gui": {"pyside6-essentials": "6.12.0", "shiboken6": "6.12.0",
            "numpy": "2.5.4", "pillow": "12.2.0",
            "opencv-python-headless": "5.0.0.93"},
    "ocr": COMMON_OCR,
    "ner": {
        "certifi": "2026.10.23", "charset-normalizer": "3.5.2",
        "colorama": "0.4.6", "filelock": "4.2.4", "fsspec": "2026.9.0",
        "huggingface-hub": "0.30.2", "idna": "3.20", "jinja2": "3.1.6",
        "markupsafe": "3.0.3", "mpmath": "1.3.0", "networkx": "3.7",
        "numpy": "2.2.6", "packaging": "26.3", "psutil": "7.0.0",
        "pyyaml": "6.0.3", "regex": "2026.11.9", "requests": "2.34.2",
        "safetensors": "0.5.3", "setuptools": "78.1.0", "sympy": "1.14.0",
        "tokenizers": "0.20.3", "torch": "2.7.1+cpu", "tqdm": "4.70.1",
        "transformers": "4.46.3", "typing-extensions": "4.16.0",
        "urllib3": "2.8.0",
    },
}
QT_MODULES = {"QtCore", "QtGui", "QtWidgets", "QtSvg", "QtTest"}
QT_DLLS = {"Qt6Core.dll", "Qt6Gui.dll", "Qt6Widgets.dll", "Qt6Svg.dll",
           "Qt6Test.dll", "pyside6.abi3.dll"}
MSVC_RE = re.compile(r"^(?:vcruntime|msvcp|concrt|vcomp|vcamp|vccorlib|libomp140).*\.dll$", re.I)
CRT_ALIASES = (
    "gui/Lib/site-packages/numpy.libs/msvcp140-a4c2229bdc2a2a630acdc095b4d86008.dll",
    "ocr/Lib/site-packages/numpy.libs/msvcp140-a4c2229bdc2a2a630acdc095b4d86008.dll",
    "ocr/Lib/site-packages/shapely.libs/msvcp140-0fa7eb792d3fbcf2233e4ea47e9144b9.dll",
    "ner/Lib/site-packages/numpy.libs/msvcp140-263139962577ecda4cd9469ca360a746.dll",
)
QT_PLUGINS = {"platforms/qwindows.dll", "platforms/qoffscreen.dll",
              "iconengines/qsvgicon.dll", "imageformats/qsvg.dll",
              "styles/qmodernwindowsstyle.dll"}
STD_EXCLUDES = {"site-packages", "test", "tests", "__pycache__", "ensurepip",
                "idlelib", "tkinter", "turtledemo", "venv"}
SOURCE_URLS = {
    "torch": "https://download.pytorch.org/whl/cpu/torch-2.7.1%2Bcpu-cp312-cp312-win_amd64.whl",
    "pyside6-essentials": "https://code.qt.io/cgit/pyside/pyside-setup.git/?h=v6.12.0",
    "shiboken6": "https://code.qt.io/cgit/pyside/pyside-setup.git/?h=v6.12.0",
}


def canonical(value):
    return re.sub(r"[-_.]+", "-", value).lower()


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def ordinary(path):
    if path.is_symlink() or getattr(path, "is_junction", lambda: False)():
        raise ValueError(f"Reparse input is not accepted: {path.name}")


def copy_file(source, target):
    ordinary(source)
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists() and sha(source) != sha(target):
        raise ValueError(f"Conflicting packaged files: {target.name}")
    shutil.copyfile(source, target)


def base_runtime(source, dest):
    required = ("python.exe", "pythonw.exe", "python3.dll", "python312.dll",
                "LICENSE.txt")
    for name in required:
        copy_file(source / name, dest / name)
    for file in sorted((source / "Lib").rglob("*")):
        rel = file.relative_to(source)
        if not file.is_file() or STD_EXCLUDES.intersection(rel.parts):
            continue
        if file.suffix in {".pyc", ".pyo"}:
            continue
        copy_file(file, dest / rel)
    for file in sorted((source / "DLLs").iterdir()):
        if (file.suffix.lower() not in {".dll", ".pyd"}
                or file.stem.startswith(("_test", "_ctypes_test"))
                or file.stem in {"_tkinter", "tcl86t", "tk86t"}):
            continue
        copy_file(file, dest / "DLLs" / file.name)
    # Microsoft VC++ runtime is an explicit installed prerequisite. Its files
    # are never re-redistributed from Python, a wheel, or System32.
    # _pth ignores registry, PYTHONPATH and user site. In particular, do NOT
    # add 'import site': workers use -I -S and wait for the parent's GO gate.
    (dest / "python312._pth").write_text(
        ".\nLib\nDLLs\nLib/site-packages\n", encoding="ascii")


def package_index(root):
    result = {}
    for file in root.glob("*.dist-info/METADATA"):
        msg = email.message_from_bytes(file.read_bytes())
        name = canonical(msg["Name"])
        if name in result:
            raise ValueError(f"Duplicate distribution: {name}")
        result[name] = (file.parent, msg)
    return result


def allowed(rel, package):
    parts = rel.parts
    if (not parts or ".." in parts or rel.is_absolute()
            or "__pycache__" in parts or rel.suffix in {".pyc", ".pyo"}
            or rel.suffix.lower() == ".exe"
            or MSVC_RE.match(rel.name)
            or rel.name in {"RECORD", "INSTALLER", "REQUESTED", "direct_url.json"}
            or rel.suffix in {".onnx", ".safetensors", ".pth", ".whl"}):
        return False
    if parts[0].endswith(".dist-info"):
        return True  # Preserve every bundled license, notice and wheel metadata.
    if package == "pyside6-essentials" and parts[0] == "PySide6":
        if len(parts) == 2:
            return (rel.name in QT_DLLS
                    or rel.stem in QT_MODULES and rel.suffix in {".pyd", ".pyi"}
                    or rel.suffix == ".py" or rel.name in {"py.typed", "PySide6_Essentials.json"})
        if len(parts) > 2 and parts[1] == "plugins":
            return "/".join(parts[2:]) in QT_PLUGINS
        return parts[1] in {"support", "lib", "licenses"}
    if package == "shiboken6":
        return not ({"include"}.intersection(parts) or rel.suffix == ".lib")
    if package == "torch":
        return not ("include" in parts or rel.suffix in {".lib", ".a"}
                    or {"tests", "test"}.intersection(parts))
    if package == "rapidocr" and len(parts) > 1 and parts[1] == "models":
        return False
    if package == "opencv-python-headless" and rel.name.startswith("opencv_videoio_ffmpeg"):
        return False  # PNG-only product; optional FFmpeg backend is not shipped.
    # Packaged test suites / generated documentation are not runtime inputs.
    return not ({"tests", "test", "__pycache__"}.intersection(parts))


def copy_distribution(root, dest, name, version):
    index = package_index(root)
    if name not in index:
        raise ValueError(f"Missing approved input distribution: {name}=={version}")
    info, metadata = index[name]
    if metadata["Version"] != version:
        raise ValueError(f"Version mismatch for {name}: {metadata['Version']}")
    rows = list(csv.reader(io.StringIO((info / "RECORD").read_text(encoding="utf-8"))))
    installed = []
    licenses = []
    for path, record_hash, size in rows:
        rel = PurePosixPath(path)
        if not allowed(rel, name):
            continue
        source = root.joinpath(*rel.parts)
        if not source.is_file():
            raise ValueError(f"Missing wheel RECORD member: {name}/{path}")
        digest = sha(source)
        if record_hash:
            algorithm, value = record_hash.split("=", 1)
            expected = base64.urlsafe_b64encode(bytes.fromhex(digest)).decode().rstrip("=")
            if algorithm != "sha256" or expected != value:
                raise ValueError(f"Wheel RECORD hash mismatch: {name}/{path}")
        if size and source.stat().st_size != int(size):
            raise ValueError(f"Wheel RECORD size mismatch: {name}/{path}")
        copy_file(source, dest.joinpath(*rel.parts))
        installed.append((path, "sha256=" + base64.urlsafe_b64encode(bytes.fromhex(digest)).decode().rstrip("="), str(source.stat().st_size)))
        if any(token in path.lower() for token in ("license", "copying", "notice", "copyright")):
            licenses.append(path)
    # RECORD describes the actual subset and contains no source-machine path.
    target_record = dest / info.name / "RECORD"
    with target_record.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerows(installed)
        writer.writerow((info.name + "/RECORD", "", ""))
    return dict(name=name, version=version,
                distribution_url=(SOURCE_URLS["torch"] if name == "torch" else
                                  f"https://pypi.org/project/{metadata['Name']}/{version}/"),
                source_url=SOURCE_URLS.get(name),
                project_urls=metadata.get_all("Project-URL", []),
                home_page=metadata.get("Home-page"),
                license_expression=metadata.get("License-Expression") or metadata.get("License"),
                requires_dist=metadata.get_all("Requires-Dist", []),
                metadata_path=info.name + "/METADATA", license_paths=sorted(licenses),
                file_count=len(installed), bytes=sum(int(row[2]) for row in installed))


SMOKES = {
    "gui": """
import io, json, sys
import numpy as np, cv2
from PIL import Image
from PySide6 import QtCore, QtGui, QtWidgets, QtSvg, QtTest
assert QtCore.qVersion() == '6.12.0'
img = Image.new('RGB', (3, 2), (21, 45, 79))
buf = io.BytesIO(); img.save(buf, format='PNG')
assert np.asarray(Image.open(io.BytesIO(buf.getvalue()))).shape == (2,3,3)
q = QtGui.QImage.fromData(buf.getvalue()); assert (q.width(), q.height()) == (3,2)
assert cv2.cvtColor(np.asarray(img), cv2.COLOR_RGB2BGR)[0,0].tolist() == [79,45,21]
print(json.dumps(dict(qt=QtCore.qVersion(), numpy=np.__version__, opencv=cv2.__version__)))
""",
    "ocr": """
import json, sys
import rapidocr, onnxruntime as ort, cv2, numpy, psutil, shapely, pyclipper
from omegaconf import OmegaConf
from google.protobuf import descriptor
ort.disable_telemetry_events()
assert 'CPUExecutionProvider' in ort.get_available_providers()
assert not any('CUDA' in p for p in ort.get_available_providers())
assert OmegaConf.to_container(OmegaConf.create({'a':1})) == {'a':1}
assert pyclipper.Area([(0,0),(2,0),(2,2),(0,2)]) == 4.0
# Tiny in-memory ONNX Identity graph, encoded directly with protobuf wire
# fields. No model file, model download or extra ONNX authoring package.
def varint(n):
    out=bytearray()
    while n>127: out.append((n&127)|128); n>>=7
    out.append(n); return bytes(out)
def field(number, value):
    return varint(number*8+2)+varint(len(value))+value
def integer(number, value): return varint(number*8)+varint(value)
def value_info(name):
    shape=field(1,integer(1,2))
    tensor=integer(1,1)+field(2,shape)
    return field(1,name)+field(2,field(1,tensor))
node=field(1,b'X')+field(2,b'Y')+field(4,b'Identity')
graph=field(1,node)+field(2,b'runtime-smoke')+field(11,value_info(b'X'))+field(12,value_info(b'Y'))
model=integer(1,10)+field(7,graph)+field(8,integer(2,13))
options=ort.SessionOptions(); options.intra_op_num_threads=6; options.inter_op_num_threads=1
session=ort.InferenceSession(model,sess_options=options,providers=['CPUExecutionProvider'])
assert session.get_providers()==['CPUExecutionProvider']
assert numpy.array_equal(session.run(None,{'X':numpy.array([2.,3.],dtype=numpy.float32)})[0],numpy.array([2.,3.],dtype=numpy.float32))
print(json.dumps(dict(onnxruntime=ort.__version__, providers=session.get_providers(), numpy=numpy.__version__, cpu_identity_inference=True)))
""",
    "ner": """
import json, sys, torch, transformers, tokenizers, safetensors, psutil, numpy
from transformers import RobertaConfig, RobertaForTokenClassification
assert torch.__version__ == '2.7.1+cpu' and torch.version.cuda is None
torch.set_num_threads(6); torch.set_num_interop_threads(1)
torch.use_deterministic_algorithms(True); torch.manual_seed(1729)
config = RobertaConfig(vocab_size=32, hidden_size=16, num_hidden_layers=1, num_attention_heads=2, intermediate_size=32, num_labels=3)
config._attn_implementation='eager'
model=RobertaForTokenClassification(config).to('cpu').eval()
with torch.inference_mode(): result=model(torch.tensor([[0,5,2]],dtype=torch.long)).logits
assert result.shape==(1,3,3) and torch.isfinite(result).all()
assert all(p.device.type=='cpu' and p.dtype==torch.float32 for p in model.parameters())
print(json.dumps(dict(torch=torch.__version__, transformers=transformers.__version__, numpy=numpy.__version__, cuda=torch.version.cuda, threads=torch.get_num_threads(), interop=torch.get_num_interop_threads())))
""",
}


def _validate_populated(dest):
    results = {}
    for role, code in SMOKES.items():
        interpreter = dest / role / "python.exe"
        # Pre-GO state must contain no site or third-party package imports.
        pre = subprocess.run([str(interpreter), "-B", "-I", "-S", "-X", "utf8", "-c",
            "import sys,json; assert 'site' not in sys.modules; assert not any(x in sys.modules for x in ('numpy','torch','PySide6')); print(json.dumps(dict(python=sys.version.split()[0],prefix=sys.prefix,path=sys.path)))"],
            capture_output=True, text=True, check=True)
        data = json.loads(pre.stdout)
        if data["python"] != PYTHON_VERSION:
            raise ValueError("Portable CPython version mismatch")
        assert all(Path(p).is_relative_to(dest / role) for p in data["path"])
        env = dict(os.environ, HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1",
                   HF_HUB_DISABLE_TELEMETRY="1", PYTHONDONTWRITEBYTECODE="1")
        child = subprocess.run([str(interpreter), "-B", "-I", "-S", "-X", "utf8", "-c", code],
            capture_output=True, text=True, env=env)
        if child.returncode:
            raise RuntimeError(f"{role} runtime smoke failed:\n{child.stderr}")
        results[role] = dict(pre_go_site_imported=False, details=json.loads(child.stdout))
    return results


def validate(dest):
    """Exercise runtime with recipient-side CRT aliases, removing our copies.

    The final ZIP never includes these Microsoft DLLs. The launcher's explicit
    prerequisite workflow copies the installed system MSVCP under these four
    wheel-specific basenames. Validation reproduces that same local operation.
    """
    created = []
    try:
        for rel in CRT_ALIASES:
            target = dest.joinpath(*PurePosixPath(rel).parts)
            if not target.is_file():
                copy_file(Path(os.environ["SystemRoot"]) / "System32/msvcp140.dll", target)
                created.append(target)
        results = _validate_populated(dest)
        for result in results.values():
            result["system_crt_aliases_temporarily_provisioned"] = True
        return results
    finally:
        for target in created:
            target.unlink()


def verification_report(dest, results):
    """Reproducible runtime-only QA, without GUI, clipboard or model assets."""
    dependency_code = r'''
from pathlib import Path
import email,json,sys
from packaging.requirements import Requirement
from packaging.utils import canonicalize_name
out={}
for role in ('gui','ocr','ner'):
    packages={}
    for file in (Path(sys.argv[1])/role/'Lib/site-packages').glob('*.dist-info/METADATA'):
        msg=email.message_from_bytes(file.read_bytes())
        packages[canonicalize_name(msg['Name'])]=msg
    for name,msg in packages.items():
        for value in msg.get_all('Requires-Dist',[]):
            req=Requirement(value)
            if req.marker and not req.marker.evaluate({'extra':''}): continue
            key=canonicalize_name(req.name)
            if key not in packages or req.specifier and packages[key]['Version'] not in req.specifier:
                raise RuntimeError('Mandatory dependency missing or incompatible: '+name+': '+str(req))
    out[role]={'packages':len(packages),'mandatory_requirements_satisfied':True}
print(json.dumps(out))
'''
    dep = subprocess.run([str(dest / "ner/python.exe"), "-B", "-I", "-S", "-X", "utf8",
                          "-c", dependency_code, str(dest)], capture_output=True, text=True)
    if dep.returncode:
        raise RuntimeError("Runtime dependency closure failed:\n" + dep.stderr)
    files = [p for p in dest.rglob("*") if p.is_file() and p.name != "RUNTIME_VERIFICATION.json"]
    for file in files:
        if (MSVC_RE.match(file.name) or file.suffix in {".pyc", ".pyo", ".onnx", ".safetensors", ".whl"}
                or file.name == "opengl32sw.dll" or file.name.startswith("opencv_videoio_ffmpeg")):
            raise ValueError("Excluded runtime file was included: " + str(file.relative_to(dest)))
    return dict(schema="dist01-rc1-runtime-verification-v1", host=platform.platform(),
        python_builder=platform.python_version(), builder_sha256=sha(Path(__file__)), tests=results,
        measurement_scope="All runtime files except this RUNTIME_VERIFICATION.json; counts measured after final manifest update",
        file_count=len(files), bytes=sum(p.stat().st_size for p in files),
        shipped_msvc_dlls=0, shipped_models_or_bytecode=0, shipped_optional_ffmpeg_or_mesa=0,
        dependency_closure=json.loads(dep.stdout),
        roles={role: dict(file_count=len(role_files := [p for p in files if p.is_relative_to(dest / role)]),
                          bytes=sum(p.stat().st_size for p in role_files)) for role in LOCKS})


def write_metadata(dest, manifest, metadata_output):
    path = dest / "RUNTIME_MANIFEST.json"
    path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    report = verification_report(dest, manifest["validation"])
    (dest / "RUNTIME_VERIFICATION.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if metadata_output:
        metadata_output.mkdir(parents=True, exist_ok=True)
        for name in ("RUNTIME_MANIFEST.json", "RUNTIME_VERIFICATION.json", "crt-aliases.txt"):
            shutil.copyfile(dest / name, metadata_output / name)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="New, absent output directory")
    parser.add_argument("--python-home", type=Path)
    parser.add_argument("--gui-site", type=Path)
    parser.add_argument("--ocr-site", type=Path)
    parser.add_argument("--ner-site", type=Path)
    parser.add_argument("--cpu-torch-tree", type=Path)
    parser.add_argument("--metadata-output", type=Path)
    parser.add_argument("--validate-only", action="store_true")
    args = parser.parse_args()
    dest = args.output.resolve()
    if args.validate_only:
        manifest = json.loads((dest / "RUNTIME_MANIFEST.json").read_text(encoding="utf-8"))
        manifest["validation"] = validate(dest)
        print(json.dumps(write_metadata(dest, manifest, args.metadata_output), indent=2))
        return
    if any(value is None for value in (args.python_home, args.gui_site, args.ocr_site,
                                       args.ner_site, args.cpu_torch_tree)):
        parser.error("Building requires --python-home, --gui-site, --ocr-site, --ner-site, --cpu-torch-tree")
    if os.name != "nt" or struct.calcsize("P") != 8 or sys.version_info[:3] != (3, 12, 10):
        raise RuntimeError("Builder requires the approved Windows x64 Python 3.12.10")
    if dest.exists():
        raise ValueError("Output must not exist; no existing directory is removed or changed")
    dest.mkdir(parents=True)
    sources = dict(gui=args.gui_site, ocr=args.ocr_site, ner=args.ner_site)
    manifest = dict(schema="dist01-rc1-runtimes-v1", python=PYTHON_VERSION,
        architecture="win_amd64", network_downloads=0,
        python_source="https://www.python.org/downloads/release/python-31210/",
        python_license_path="<role>/LICENSE.txt", roles={},
        trimming="Application runtime only: no pip/venv, bytecode, tests, headers, build libraries, model weights, optional Qt modules or tools. Wheel RECORD regenerated for shipped files.",
        torch_build_change="2.7.1+cu128 -> 2.7.1+cpu; CPU FP32 eager/thread/determinism contract unchanged; actual application equivalence must be tested separately.")
    for role, packages in LOCKS.items():
        runtime = dest / role
        base_runtime(args.python_home, runtime)
        site = runtime / "Lib/site-packages"
        manifest["roles"][role] = [copy_distribution(
            args.cpu_torch_tree if name == "torch" else sources[role], site, name, version)
            for name, version in sorted(packages.items())]
    (dest / "crt-aliases.txt").write_text("\n".join(CRT_ALIASES) + "\n", encoding="ascii")
    manifest["validation"] = validate(dest)
    manifest["msvc_prerequisite"] = dict(
        redistributable="Microsoft Visual C++ v14 x64", conservative_version_floor="14.44.35229.0",
        basis="Highest supplied MSVC source-wheel CRT version; not a tested minimum across all earlier CRT releases",
        shipped_msvc_dlls=[], installer="https://aka.ms/vc14/vc_redist.x64.exe")
    manifest["msvc_prerequisite"]["recipient_crt_alias_targets"] = CRT_ALIASES
    write_metadata(dest, manifest, args.metadata_output)
    print(json.dumps({"output": str(dest), "validation": manifest["validation"]}, indent=2))


if __name__ == "__main__":
    main()
