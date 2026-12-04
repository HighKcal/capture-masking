using System;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Net;
using System.Reflection;
using System.Security.Cryptography;
using System.Text;
using System.Windows.Forms;

internal static class Launcher {
    const string InstallerUrl = "https://download.visualstudio.microsoft.com/download/pr/78d061c5-9ef3-42ab-98ed-3309d1095dc4/9C02C9ED120F671B900E6B9471D890E3B2414117A7E53F4AE2E855466FA2B7C9/VC_redist.x64.exe";
    const string InstallerHash = "9c02c9ed120f671b900e6b9471d890e3b2414117a7e53f4ae2e855466fa2b7c9";
    const string CpuWheel = "https://download.pytorch.org/whl/cpu/torch-2.7.1%2Bcpu-cp312-cp312-win_amd64.whl";

    static void InstallVerified(string next, string target, string expected) {
        if (Hash(next) != expected) throw new InvalidDataException();
        try {
            if (File.Exists(target)) File.Replace(next, target, null);
            else File.Move(next, target);
        } catch (IOException) {
            if (!File.Exists(target) || Hash(target) != expected) throw;
        }
    }

    static void GetWheelMember(string target, int start, int compressed, int expanded, string expected) {
        if (File.Exists(target) && Hash(target) == expected) return;
        string next = target + "." + Guid.NewGuid().ToString("N") + ".tmp";
        var request = (HttpWebRequest)WebRequest.Create(CpuWheel);
        request.AddRange(start, start + compressed - 1);
        request.Timeout = 25000;
        request.ReadWriteTimeout = 25000;
        try {
            using (var response = (HttpWebResponse)request.GetResponse()) {
                string range = String.Format(System.Globalization.CultureInfo.InvariantCulture,
                    "bytes {0}-{1}/215985616", start, start + compressed - 1);
                if (response.StatusCode != HttpStatusCode.PartialContent ||
                        response.Headers["Content-Range"] != range || response.ContentLength != compressed)
                    throw new InvalidDataException();
                using (var raw = response.GetResponseStream())
                using (var input = new DeflateStream(raw, CompressionMode.Decompress))
                using (var output = File.Open(next, FileMode.CreateNew, FileAccess.Write, FileShare.None)) {
                    byte[] chunk = new byte[16384];
                    int count;
                    while ((count = input.Read(chunk, 0, chunk.Length)) > 0) {
                        if (output.Length + count > expanded) throw new InvalidDataException();
                        output.Write(chunk, 0, count);
                    }
                    if (output.Length != expanded) throw new InvalidDataException();
                }
            }
            InstallVerified(next, target, expected);
        } finally { File.Delete(next); }
    }

    static bool PrepareOpenMP(string root) {
        string lib = Path.Combine(root, @"runtime\ner\Lib\site-packages\torch\lib");
        string first = Path.Combine(lib, "libiomp5md.dll"), second = Path.Combine(lib, "libiompstubs5md.dll");
        const string mainHash = "15e6f874a53cb54a8e266099c8da92484c6f50301d117f9a5443846e9ece90b5";
        const string stubHash = "92be85f03b359588d69d68b090880551c222e4a3837b1d2dedede767c3b6be2f";
        if (File.Exists(first) && Hash(first) == mainHash && File.Exists(second) && Hash(second) == stubHash)
            return true;
        if (MessageBox.Show("CPU 이름 탐지에 필요한 Intel OpenMP 파일 두 개를 PyTorch 공식 서버에서 준비합니다(약 0.7 MB). 이미지나 OCR 문자는 전송하지 않습니다. 이용 조건은 notices 폴더에 있습니다. 지금 받을까요?",
                "가림캡처 · 엔진 준비", MessageBoxButtons.YesNo, MessageBoxIcon.Question) != DialogResult.Yes)
            return false;
        try {
            ServicePointManager.SecurityProtocol = SecurityProtocolType.Tls12;
            GetWheelMember(first, 113945469, 681901, 1602416, mainHash);
            GetWheelMember(second, 114627429, 19148, 43888, stubHash);
            return true;
        } catch {
            MessageBox.Show("CPU 엔진 준비에 실패했습니다. 네트워크가 download.pytorch.org의 부분 다운로드를 허용하는지, 폴더에 쓸 수 있는지 확인하고 다시 실행하세요. 오프라인 준비 방법은 ‘빠른 시작.txt’에 있습니다.",
                "가림캡처 · 엔진 준비", MessageBoxButtons.OK, MessageBoxIcon.Information);
            return false;
        }
    }

    static bool HasRuntime() {
        var minimum = new Version(14, 44, 35229, 0);
        foreach (string dll in new string[] {"msvcp140", "msvcp140_1", "msvcp140_2",
                 "vcruntime140", "vcruntime140_1", "concrt140"}) {
            string file = Path.Combine(Environment.SystemDirectory, dll + ".dll");
            if (!File.Exists(file)) return false;
            if (dll == "msvcp140" || dll == "vcruntime140") {
                var v = FileVersionInfo.GetVersionInfo(file);
                if (new Version(v.FileMajorPart, v.FileMinorPart, v.FileBuildPart, v.FilePrivatePart) < minimum)
                    return false;
            }
        }
        return true;
    }

    static bool PrepareRuntime() {
        if (HasRuntime()) return true;
        if (MessageBox.Show("이 PC에는 Microsoft Visual C++ x64 실행 구성 요소가 필요합니다. Microsoft에서 18.9 MB를 받고 설치 창을 열까요? 설치에는 관리자 승인이 필요할 수 있습니다.",
                "가림캡처 · 첫 실행", MessageBoxButtons.YesNo, MessageBoxIcon.Question) != DialogResult.Yes) return false;
        string dir = Path.Combine(Path.GetTempPath(), "capture-setup-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(dir);
        string file = Path.Combine(dir, "VC_redist.x64.exe");
        try {
            bool completed = false;
            using (var web = new WebClient())
            using (var window = new Form())
            using (var progress = new ProgressBar()) {
                window.Text = "Microsoft 실행 구성 요소 다운로드 중";
                window.Width = 420;
                window.Height = 92;
                window.StartPosition = FormStartPosition.CenterScreen;
                progress.Dock = DockStyle.Fill;
                window.Controls.Add(progress);
                window.Shown += delegate {
                    ServicePointManager.SecurityProtocol = SecurityProtocolType.Tls12;
                    web.DownloadProgressChanged += (s, e) => progress.Value = e.ProgressPercentage;
                    web.DownloadFileCompleted += (s, e) => {
                        completed = !e.Cancelled && e.Error == null;
                        if (!window.IsDisposed) window.Close();
                    };
                    web.DownloadFileAsync(new Uri(InstallerUrl), file);
                };
                window.FormClosing += delegate { if (web.IsBusy) web.CancelAsync(); };
                window.ShowDialog();
            }
            if (!completed || Hash(file) != InstallerHash) throw new InvalidDataException();
            var info = new ProcessStartInfo(file) { UseShellExecute = true };
            using (Process installer = Process.Start(info)) installer.WaitForExit();
            if (!HasRuntime()) throw new ApplicationException();
            return true;
        } catch {
            MessageBox.Show("Microsoft 구성 요소 준비를 마치지 못했습니다. 인터넷 연결과 설치 결과를 확인하고 가림캡처를 다시 실행하세요. 조직에서 설치를 관리한다면 ‘빠른 시작.txt’의 공식 링크를 전달하세요.",
                "가림캡처 · 첫 실행", MessageBoxButtons.OK, MessageBoxIcon.Information);
            return false;
        } finally {
            try { File.Delete(file); Directory.Delete(dir); } catch (IOException) { }
        }
    }
    static string Hash(string file) {
        using (var stream = File.OpenRead(file))
        using (var algorithm = SHA256.Create())
            return BitConverter.ToString(algorithm.ComputeHash(stream)).Replace("-", "").ToLowerInvariant();
    }

    static void PrepareAliases(string root) {
        // delvewheel rewrote these PE imports in the original Windows wheels.
        // Bind them to this PC's serviced CRT without distributing Microsoft DLLs.
        string source = Path.Combine(Environment.SystemDirectory, "msvcp140.dll");
        string expected = Hash(source);
        foreach (string relative in new string[] {
            @"gui\Lib\site-packages\numpy.libs\msvcp140-a4c2229bdc2a2a630acdc095b4d86008.dll",
            @"ocr\Lib\site-packages\numpy.libs\msvcp140-a4c2229bdc2a2a630acdc095b4d86008.dll",
            @"ocr\Lib\site-packages\shapely.libs\msvcp140-0fa7eb792d3fbcf2233e4ea47e9144b9.dll",
            @"ner\Lib\site-packages\numpy.libs\msvcp140-263139962577ecda4cd9469ca360a746.dll"
        }) {
            string alias = Path.Combine(root, "runtime", relative);
            if (File.Exists(alias) && Hash(alias) == expected) continue;
            string next = alias + "." + Guid.NewGuid().ToString("N") + ".tmp";
            try {
                File.Copy(source, next);
                InstallVerified(next, alias, expected);
            } finally { File.Delete(next); }
        }
    }

    [STAThread]
    static int Main() {
        try {
            string root = Path.GetDirectoryName(Assembly.GetExecutingAssembly().Location);
            string index = Path.Combine(root, "application.sha256");
            if (Hash(index) != "642469687d3fae7c572be46460bd549f4fdde9471422687c1508041d752bc6bd") throw new InvalidDataException();
            foreach (var line in File.ReadAllLines(index, Encoding.UTF8)) {
                string filename = Path.Combine(root, line.Substring(66).Replace('/', '\\'));
                if (Hash(filename) != line.Substring(0, 64)) throw new InvalidDataException();
            }
            if (!PrepareRuntime()) return 1;
            PrepareAliases(root);
            if (!PrepareOpenMP(root)) return 1;
            string runtime = Path.Combine(root, @"runtime\gui");
            var start = new ProcessStartInfo(Path.Combine(runtime, "pythonw.exe"));
            start.Arguments = "-I -B -X utf8 \"" + Path.Combine(root, "start.py") + "\"";
            start.WorkingDirectory = root;
            start.UseShellExecute = false;
            foreach (string key in new string[] {
                "PYTHONHOME", "PYTHONPATH", "VIRTUAL_ENV", "QT_PLUGIN_PATH",
                "QT_QPA_PLATFORM_PLUGIN_PATH", "QT_QPA_PLATFORM", "QML2_IMPORT_PATH",
                "QT_STYLE_OVERRIDE", "QT_QPA_PLATFORMTHEME", "QT_DEBUG_PLUGINS"
            }) start.EnvironmentVariables.Remove(key);
            start.EnvironmentVariables["PATH"] = Environment.SystemDirectory + ";" +
                Environment.GetFolderPath(Environment.SpecialFolder.Windows);
            using (Process gui = Process.Start(start)) {
                gui.WaitForExit();
                if (gui.ExitCode != 0) throw new ApplicationException();
            }
            return 0;
        } catch {
            MessageBox.Show("가림캡처를 실행할 수 없습니다. ZIP 전체를 짧은 로컬 경로에 다시 풀고, ‘빠른 시작.txt’의 실행 조건을 확인하세요.",
                "가림캡처 RC1", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
    }
}
