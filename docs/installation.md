# 설치와 실행

다운로드: [Windows 릴리스](https://github.com/HighKcal/capture-masking/releases/tag/windows-final-2026-12-04) | [Ubuntu 릴리스](https://github.com/HighKcal/capture-masking/releases/tag/ubuntu-final-2026-12-04). 실행판과 `SHA256SUMS.txt`는 같은 플랫폼의 릴리스에서 받는다. 이 문서는 모델·Python 환경이 포함된 **실행판** 안내다. 저장소 소스를 수정하며 실행하려면 [개발 안내](development.md)를 따른다. GitHub의 자동 생성 Source code ZIP에는 모델·런타임이 포함되지 않는다.

## Windows x64

1. Windows 10 이상 x64에서 [garim-capture-windows-x64-final-20261204-r1.zip](https://github.com/HighKcal/capture-masking/releases/download/windows-final-2026-12-04/garim-capture-windows-x64-final-20261204-r1.zip)을 내려받고 아래 해시를 확인한 뒤 짧은 로컬 경로에 모두 푼다. 예: `C:\Garim`.
2. 압축 안의 `가림캡처.exe`를 실행한다. Python을 따로 설치할 필요는 없다.
3. PNG를 열거나 주 모니터 영역을 캡처한다. 기본값은 ON·완전 자동이다. PNG·OFF·개별 승인 결과는 확인 후 복사 버튼을 사용한다.
4. 결과 이미지를 공유할 앱에 붙여넣고 남은 개인정보를 확인한다.

최초 실행은 누락된 Intel OpenMP 구성요소 취득과 Microsoft 런타임 준비에 인터넷이 필요할 수 있다. 해당 취득은 원본 이미지의 외부 전송과 별개다. 배포 ZIP에 Windows 시스템 글꼴이나 실행 중 취득한 DLL을 임의로 넣지 않았다. 자세한 조건은 [취득·재배포 고지](../licenses/third-party/windows/ACQUISITION_AND_REDISTRIBUTION.ko.md)에 있다.

기존 최종 native 시험은 검증한 DLL과 Windows CRT를 별도의 시험 폴더에 준비한 상태에서 수행했다. 이후 [공개 소스 재현](qa/source-reproduction.json)에서는 OpenMP 최초 네트워크 취득도 확인했다. 새 Windows의 CRT 설치·UAC는 재시험하지 않았다. 초기 임시 시험 경로가 깊을 때 시작 실패와 지연을 관찰해 짧은 경로를 사용했다. 모든 긴 경로가 지원된다고 안내하지 않는다.

```powershell
$Zip = '.\garim-capture-windows-x64-final-20261204-r1.zip'
if ((Get-FileHash -LiteralPath $Zip -Algorithm SHA256).Hash.ToLowerInvariant() -ne 'f8e9ccad0b5eb812b0fce605834394fa80f724c2513951e33f1bd47b05df6344') { throw 'Release hash mismatch' }
Expand-Archive -LiteralPath $Zip -DestinationPath C:\Garim
& 'C:\Garim\가림캡처.exe'
```

위 명령은 ZIP이 있는 폴더와 아직 없는 `C:\Garim`을 전제로 한다. ZIP 루트에 바로 EXE·`runtime`·`models`가 있으므로 EXE 하나만 옮기지 않는다. [공개 합성 PNG](../assets/linux/examples/synthetic.png)를 다운로드해 PNG 이미지 열기로 불러오면 기본 자동 모드에서 이름 2개·전화번호·이메일·계정 각 1개, 총 5개 후보를 확인할 수 있다.

## Ubuntu amd64

[garim-capture_0.1.1-2_amd64.deb](https://github.com/HighKcal/capture-masking/releases/download/ubuntu-final-2026-12-04/garim-capture_0.1.1-2_amd64.deb)는 Python 3.12.16·OCR·이름 모델·Noto 폰트를 포함한다. 파일 약 1.06 GB, 설치 파일 약 2.48 GB이며 설치·임시 공간을 고려해 약 5 GB를 확보한다. Intel/AMD 64비트 Ubuntu 데스크톱용이며 ARM용이 아니다.

파일이 있는 폴더에서:

```bash
echo '5ab57eb4e91eef7b91b3f333efb66f55e0061f01d9b8cf58471c2a7c58b94ca5  garim-capture_0.1.1-2_amd64.deb' | sha256sum --check
```

`OK`일 때만 다음을 실행한다.

```bash
sudo apt-get update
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

Git 복제·Python 3.12 준비부터 공개 모델·폰트·런타임의 다운로드와 검증, 소스 조립, 앱 실행까지 [Windows](development.md#windows-source)와 [Ubuntu](development.md#linux-source)의 전체 절차를 따른다. `scripts/test.py` 통과만으로 모델과 GUI 환경이 준비되지는 않는다. DEB를 설치하지 않고 내용만 추출하는 경로도 개발 안내에 있으며, OS 의존성 설치는 별도 단계다.
