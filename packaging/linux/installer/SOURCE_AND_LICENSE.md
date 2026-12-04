# Linux 설치 패키지의 구성과 소스 안내

확인일: 2026-12-04. 이 파일은 `garim-capture` 설치 패키지에 실제 포함한 구성에 대한 안내입니다. 기존 `notices/`의 Windows 배포 당시 기록은 보존했습니다. 그 문서의 **`notices/sources/`에 소스 아카이브가 동봉돼 있다는 문장은 이번 Linux 패키지에는 적용되지 않습니다.** 이번 패키지는 아래 원본 소스 취득 경로를 제공합니다. 소스 아카이브를 포함했다거나 모든 Qt 모듈의 라이선스가 같다고 주장하지 않습니다.

## 앱과 런타임

- 앱 소스는 `/opt/garim-capture/src/linux`에 기능별로 배치되어 있습니다. 0.1.2에서는 모듈 경로와 실행 항목을 이 구조에 맞췄고, GUI와 분석 동작, 모델은 유지했습니다.
- CPython 3.12.16은 Astral python-build-standalone의 20261201 x86_64 GNU/Linux 배포입니다. 원본 취득 URL과 SHA-256은 `runtime/PACKAGE_ORIGIN.json`에 있습니다. Python 및 함께 들어간 구성요소 고지는 `runtime/python/`에 보존했습니다. 원 프로젝트: https://github.com/astral-sh/python-build-standalone/releases/tag/20261201 . Python 원본: https://www.python.org/downloads/source/ .
- GUI/OCR/NER의 패키지와 `.dist-info` 메타데이터는 각각 `runtime/{gui,ocr,ner}/lib/python3.12/site-packages/`에 있습니다. 라이브러리 원본을 수정하지 않았습니다. 파일 단위로 분리돼 있어 원 라이선스가 허용하는 수정·교체·디버깅 권리를 제한하지 않습니다.
- 모델·폰트의 원문 고지와 revision은 기존 `notices/`, `models/name/README.md`, `assets/fonts/`에 보존했습니다.

## Qt / PySide / Shiboken

PySide6-Essentials, PySide6-Addons, Shiboken6 및 Qt는 6.12.0입니다. 이 패키지는 Addons 전체의 설치 파일도 포함하므로 기존 QtBase·QtSvg 범위 외에 QtMultimedia·QtDeclarative/Qml/Quick·Charts 등도 있습니다. 각 모듈에 실제 적용되는 조건은 해당 소스의 LICENSES 및 라이선스 표시를 따릅니다. 원 저작권은 The Qt Company Ltd. 및 각 기여자에게 있습니다.

- Qt 6.12.0 전체 소스: https://download.qt.io/official_releases/qt/6.12/6.12.0/single/qt-everywhere-src-6.12.0.tar.xz
- PySide/Shiboken 6.12.0 전체 소스: https://download.qt.io/official_releases/QtForPython/pyside6/PySide6-6.12.0-src/pyside-setup-everywhere-src-6.12.0.tar.xz
- 기존 LGPL v3/GPL v3 원문: `notices/upstream/LGPL-3.0-only.txt`, `notices/upstream/GPL-3.0-only.txt`.

## FFmpeg

Qt Multimedia의 별도 FFmpeg 공유 라이브러리를 포함합니다. 라이브러리의 `av_version_info()`는 **9.0.1**, `avutil_license()`는 **LGPL version 2.1 or later**를 반환합니다. 원 저작권은 FFmpeg 개발자와 각 기여자에게 있습니다. LGPL 2.1 원문은 `notices/upstream/LGPL-2.1-FFmpeg.txt`에 추가했습니다.

- 해당 버전 원본 소스: https://ffmpeg.org/releases/ffmpeg-9.0.1.tar.xz
- 실제 라이브러리가 반환한 구성:

```
--disable-programs --disable-doc --disable-debug --enable-network --disable-lzma --enable-pic --disable-vulkan --disable-v4l2-m2m --disable-decoder=truemotion1 --disable-avdevice --disable-avfilter --enable-shared --disable-static --enable-openssl --prefix=/usr/local/FFmpeg-n9.0.1
```

소스 링크 세 개는 확인일에 HTTP 200 응답을 확인했습니다. 위 경로는 개인 자료를 외부에 보내는 기능이 아니며, 이 설치 패키지는 외부 저장소 등록이나 자동 소스 다운로드를 수행하지 않습니다. 기존 GEOS 및 다른 구성요소의 원문 고지와 소스 취득 경로는 `notices/corresponding-sources.json`과 기존 고지에 있습니다.
