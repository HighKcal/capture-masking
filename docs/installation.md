# 설치와 실행

다운로드: [최종 릴리스](https://github.com/HighKcal/capture-masking/releases/tag/final-2026-12-04). 릴리스의 `SHA256SUMS.txt`와 내려받은 파일의 해시를 비교한다. GitHub의 Source code ZIP은 모델·런타임이 포함된 실행 파일과 다르다.

## Windows x64

1. `garim-capture-windows-x64-final-20261204-r1.zip`을 내려받아 로컬의 짧은 경로에 모두 푼다. 예: `C:\Garim`.
2. 압축 안의 `가림캡처.exe`를 실행한다. Python을 따로 설치할 필요는 없다.
3. PNG를 열거나 주 모니터 영역을 캡처한다. 기본값은 ON·완전 자동이다. PNG·OFF·개별 승인 결과는 확인 후 복사 버튼을 사용한다.
4. 결과 이미지를 공유할 앱에 붙여넣고 남은 개인정보를 확인한다.

최초 실행은 누락된 Intel OpenMP 구성요소 취득과 Microsoft 런타임 준비에 인터넷이 필요할 수 있다. 해당 취득은 원본 이미지의 외부 전송과 별개다. 배포 ZIP에 Windows 시스템 글꼴이나 실행 중 취득한 DLL을 임의로 넣지 않았다. 자세한 조건은 [취득·재배포 고지](../licenses/third-party/windows/ACQUISITION_AND_REDISTRIBUTION.ko.md)에 있다.

이번 최종 native 시험은 검증한 기존 DLL과 해당 Windows의 CRT를 별도의 시험 폴더에 준비한 상태에서 수행했다. 최초 네트워크 취득·새 PC의 런타임 설치를 다시 시험한 것은 아니다. 초기 임시 시험 경로가 깊을 때 시작 실패와 지연을 관찰해 짧은 경로를 사용했다. 모든 긴 경로가 지원된다고 안내하지 않는다. 보안 정책으로 차단되는 PC에서는 정책을 임의 해제하지 말고 오류와 환경을 확인한다.

```powershell
Get-FileHash .\garim-capture-windows-x64-final-20261204-r1.zip -Algorithm SHA256
```

## Ubuntu amd64

`garim-capture_0.1.1-2_amd64.deb`는 Python 3.12.16·OCR·이름 모델·Noto 폰트를 포함한다. 파일 약 1.06 GB, 설치 파일 약 2.48 GB이며 설치·임시 공간을 고려해 약 5 GB를 확보한다. Intel/AMD 64비트용이며 ARM용이 아니다.

파일이 있는 폴더에서:

```bash
sha256sum garim-capture_0.1.1-2_amd64.deb
sudo apt install ./garim-capture_0.1.1-2_amd64.deb
garim-capture
```

설치 후 앱 메뉴의 **가림캡처 / Garim Capture**로도 실행할 수 있다. 필요한 시스템 패키지는 Ubuntu 저장소에서 설치되므로 인터넷이 필요할 수 있다. 임의 외부 저장소를 추가하지 않으며 시스템 Python을 교체하지 않는다. 실제 패키지는 Ubuntu 26.04.1 격리 환경에서 APT 설치와 desktop entry 실행을 확인했다. App Center의 버튼 조작은 미검증이다.

공개 예제는 `/opt/garim-capture/examples/synthetic.png`다. PNG 열기 → 후보·결과 확인 → 복사 또는 PNG 저장을 사용한다. Linux는 자동 복사하지 않는다. 다른 앱에 붙여넣는 동안 가림캡처를 켜 둔다. Wayland 화면 공유 권한 창이 나오면 해당 화면을 선택한다. 24.04 nested GNOME Wayland 소스 시험과 26.04 X11 패키지 시험의 범위는 [검증 기록](qa/linux-installer.json)을 참조한다.

제거:

```bash
sudo apt remove garim-capture
```

사용자가 저장한 문서를 지우는 명령은 포함하지 않는다.

## 소스에서 확인하기

```bash
git clone https://github.com/HighKcal/capture-masking.git
cd capture-masking
python -B scripts/test.py
```

이 검사는 Python 3.12만으로 실행한다. 앱을 실행하려면 모델과 GUI/OCR/NER 환경을 갖춰야 한다. [개발 안내](development.md)의 조립·실행 절차를 따른다. `.deb`를 설치하지 않고 내용만 확인하려면 새 폴더에 `dpkg-deb -x`로 풀 수 있지만 시스템 의존성이 준비됐다는 뜻은 아니다.
