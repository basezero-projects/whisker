using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Net;
using System.Net.Http;
using System.Net.Sockets;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text.Json;
using System.Threading;
using System.Threading.Tasks;

namespace Whisker.Desktop.Services;

/// <summary>
/// Spawns the Python whisker-engine sidecar on an ephemeral loopback port and
/// ties its lifetime to this process via stdin EOF watching, parent PID
/// watching, and a Win32 Job Object on Windows.
/// </summary>
public sealed class EngineProcess : IDisposable
{
    private const int RecentLineLimit = 50;
    private const long MaxLogBytes = 5 * 1024 * 1024;

    private Process? _process;
    private IntPtr _jobHandle = IntPtr.Zero;
    private bool _disposed;
    private readonly HttpClient _http = new() { Timeout = TimeSpan.FromSeconds(2) };
    private readonly object _lock = new();
    private readonly object _logLock = new();
    private readonly Queue<string> _recentLines = new(RecentLineLimit);
    private string? _lastStderrLine;
    private StreamWriter? _logWriter;

    public int Port { get; private set; }
    public string Host { get; } = "127.0.0.1";
    public string InstanceNonce { get; private set; }

    public EngineProcess()
    {
        Port = PickFreePort();
        InstanceNonce = GenerateNonce();
    }

    public Task StartAsync(Action<string>? onLogLine = null)
    {
        lock (_lock)
        {
            ObjectDisposedException.ThrowIf(_disposed, this);
            if (_process is { HasExited: false }) return Task.CompletedTask;

            // Clean up any exited process before starting fresh (e.g., on Retry).
            if (_process is not null)
            {
                _process.Dispose();
                _process = null;
                Port = PickFreePort();
                InstanceNonce = GenerateNonce();
            }

            if (_jobHandle != IntPtr.Zero)
            {
                CloseHandle(_jobHandle);
                _jobHandle = IntPtr.Zero;
            }

            var exeName = OperatingSystem.IsWindows() ? "whisker-engine.exe" : "whisker-engine";
            var enginePath = ResolveEnginePath(exeName)
                ?? throw new FileNotFoundException(
                    $"{exeName} not found. Expected under Resources/engine/ or next to the desktop binary.");

            ResetLogBuffer();
            OpenRollingLogWriter();
            RecordLogLine("sys", $"Starting {enginePath} on {Host}:{Port}");

            var psi = new ProcessStartInfo
            {
                FileName = enginePath,
                Arguments = $"serve --host {Host} --port {Port} --parent-pid {Environment.ProcessId} --watch-stdin",
                UseShellExecute = false,
                CreateNoWindow = true,
                RedirectStandardInput = true,
                RedirectStandardOutput = true,
                RedirectStandardError = true,
                WorkingDirectory = Path.GetDirectoryName(enginePath)!,
            };
            psi.Environment["WHISKER_INSTANCE_NONCE"] = InstanceNonce;
            psi.Environment["WHISKER_VERSION"] = ResolveAppVersion();

            var p = new Process { StartInfo = psi, EnableRaisingEvents = true };
            p.OutputDataReceived += (_, e) =>
            {
                if (e.Data is null) return;
                RecordLogLine("out", e.Data);
                onLogLine?.Invoke(e.Data);
            };
            p.ErrorDataReceived += (_, e) =>
            {
                if (e.Data is null) return;
                RecordLogLine("err", e.Data);
                onLogLine?.Invoke(e.Data);
            };

            p.Start();
            p.BeginOutputReadLine();
            p.BeginErrorReadLine();

            if (OperatingSystem.IsWindows())
                AttachToJobObject(p);

            _process = p;
        }
        return Task.CompletedTask;
    }

    public async Task WaitForReadyAsync(TimeSpan timeout, CancellationToken ct = default)
    {
        // /api/about is the public, no-HMAC readiness probe. It returns 200
        // with our WHISKER_INSTANCE_NONCE once FastAPI has mounted routes and
        // StaticFiles, proving we are talking to our own freshly spawned engine.
        var deadline = DateTime.UtcNow + timeout;
        var port = Port;
        var expectedNonce = InstanceNonce;
        var url = $"http://{Host}:{port}/api/about";

        while (DateTime.UtcNow < deadline)
        {
            ct.ThrowIfCancellationRequested();

            Process? proc;
            lock (_lock) proc = _process;

            if (proc is null || proc.HasExited)
            {
                // Give async stderr readers a brief moment to flush the final line.
                await Task.Delay(50, ct);
                var exitInfo = proc is not null ? $"exit code {proc.ExitCode}" : "not started";
                var detail = GetLastErrorDetail();
                var suffix = string.IsNullOrEmpty(detail) ? "" : $": {detail}";
                throw new InvalidOperationException(
                    $"Engine process exited before becoming ready ({exitInfo}){suffix}");
            }

            try
            {
                using var resp = await _http.GetAsync(url, ct);
                if (resp.IsSuccessStatusCode)
                {
                    var body = await resp.Content.ReadAsStringAsync(ct);
                    if (MatchesInstanceNonce(body, expectedNonce))
                        return;
                }
            }
            catch (OperationCanceledException) when (ct.IsCancellationRequested)
            {
                throw;
            }
            catch (HttpRequestException) { }
            catch (TaskCanceledException) { }
            catch (JsonException) { }

            await Task.Delay(250, ct);
        }

        var lastDetail = GetLastErrorDetail();
        var detailSuffix = string.IsNullOrEmpty(lastDetail) ? "" : $" (last stderr: {lastDetail})";
        throw new TimeoutException(
            $"Engine did not respond on {url} within {timeout.TotalSeconds:F0}s{detailSuffix}.");
    }

    private static bool MatchesInstanceNonce(string jsonBody, string expectedNonce)
    {
        using var doc = JsonDocument.Parse(jsonBody);
        return doc.RootElement.TryGetProperty("nonce", out var nonceEl)
            && nonceEl.ValueKind == JsonValueKind.String
            && string.Equals(nonceEl.GetString(), expectedNonce, StringComparison.Ordinal);
    }

    private static int PickFreePort()
    {
        using var listener = new TcpListener(IPAddress.Loopback, 0);
        listener.Start();
        return ((IPEndPoint)listener.LocalEndpoint).Port;
    }

    private static string GenerateNonce()
        => Convert.ToHexString(RandomNumberGenerator.GetBytes(16)).ToLowerInvariant();

    private static string ResolveAppVersion()
    {
        var attr = Assembly.GetExecutingAssembly()
            .GetCustomAttribute<AssemblyInformationalVersionAttribute>()?.InformationalVersion;
        if (!string.IsNullOrWhiteSpace(attr))
            return attr.Split('+')[0];
        return Assembly.GetExecutingAssembly().GetName().Version?.ToString(3) ?? "0.0.0";
    }

    private static string ResolveEngineLogPath()
    {
        if (OperatingSystem.IsWindows())
        {
            var appData = Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData);
            return Path.Combine(appData, "whisker", "engine.log");
        }
        var home = Environment.GetFolderPath(Environment.SpecialFolder.UserProfile);
        if (OperatingSystem.IsMacOS())
            return Path.Combine(home, "Library", "Application Support", "whisker", "engine.log");
        return Path.Combine(home, ".local", "share", "whisker", "engine.log");
    }

    private void ResetLogBuffer()
    {
        lock (_logLock)
        {
            _recentLines.Clear();
            _lastStderrLine = null;
        }
    }

    private void OpenRollingLogWriter()
    {
        lock (_logLock)
        {
            try
            {
                _logWriter?.Dispose();
                _logWriter = null;

                var logPath = ResolveEngineLogPath();
                var dir = Path.GetDirectoryName(logPath);
                if (!string.IsNullOrEmpty(dir))
                    Directory.CreateDirectory(dir);

                var info = new FileInfo(logPath);
                if (info.Exists && info.Length >= MaxLogBytes)
                {
                    var backupPath = logPath + ".1";
                    File.Move(logPath, backupPath, overwrite: true);
                }

                _logWriter = new StreamWriter(
                    new FileStream(logPath, FileMode.Append, FileAccess.Write, FileShare.ReadWrite))
                {
                    AutoFlush = true,
                };
            }
            catch
            {
                _logWriter = null;
            }
        }
    }

    private void RecordLogLine(string stream, string line)
    {
        lock (_logLock)
        {
            var formatted = $"[{stream}] {line}";
            if (_recentLines.Count >= RecentLineLimit)
                _recentLines.Dequeue();
            _recentLines.Enqueue(formatted);

            if (stream == "err" && !string.IsNullOrWhiteSpace(line))
                _lastStderrLine = line.Trim();

            try
            {
                _logWriter?.WriteLine($"{DateTime.UtcNow:O} {formatted}");
            }
            catch
            {
                // Logging must never crash the desktop shell.
            }
        }
    }

    private string? GetLastErrorDetail()
    {
        lock (_logLock)
        {
            if (!string.IsNullOrWhiteSpace(_lastStderrLine))
                return _lastStderrLine;

            string? last = null;
            foreach (var line in _recentLines)
                last = line;
            return last;
        }
    }

    private static string? ResolveEnginePath(string exeName)
    {
        var baseDir = AppContext.BaseDirectory;
        string[] packagedCandidates =
        {
            // In a Mac bundle the executable lives in Contents/MacOS, beside Resources.
            Path.Combine(OperatingSystem.IsMacOS() ? Path.Combine(baseDir, "..") : baseDir,
                "Resources", "engine", exeName),
            Path.Combine(baseDir, exeName),
            Path.Combine(baseDir, "engine", exeName),
        };
        foreach (var path in packagedCandidates)
        {
            var full = Path.GetFullPath(path);
            if (File.Exists(full)) return full;
        }

        // Dev fallback: walk up to 6 parent directories looking for PyInstaller
        // --onedir output first, then legacy --onefile output.
        var dir = new DirectoryInfo(baseDir);
        for (var i = 0; i < 6 && dir is not null; i++, dir = dir.Parent)
        {
            var onedir = Path.Combine(dir.FullName, "build", "_pyinstaller-dist", "whisker-engine", exeName);
            if (File.Exists(onedir)) return onedir;

            var onefile = Path.Combine(dir.FullName, "build", "_pyinstaller-dist", exeName);
            if (File.Exists(onefile)) return onefile;
        }
        return null;
    }

    [DllImport("kernel32.dll", SetLastError = true)]
    private static extern IntPtr CreateJobObject(IntPtr lpJobAttributes, string? lpName);

    [DllImport("kernel32.dll", SetLastError = true)]
    private static extern bool SetInformationJobObject(IntPtr hJob, int jobObjectInfoClass, ref JobObjectExtendedLimitInformation info, int cbJobObjectInfoLength);

    [DllImport("kernel32.dll", SetLastError = true)]
    private static extern bool AssignProcessToJobObject(IntPtr hJob, IntPtr hProcess);

    [DllImport("kernel32.dll", SetLastError = true)]
    private static extern bool CloseHandle(IntPtr hObject);

    private const int JobObjectExtendedLimitInformationClass = 9;
    private const uint JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x2000;

    [StructLayout(LayoutKind.Sequential)]
    private struct JobObjectBasicLimitInformation
    {
        public long PerProcessUserTimeLimit;
        public long PerJobUserTimeLimit;
        public uint LimitFlags;
        public UIntPtr MinimumWorkingSetSize;
        public UIntPtr MaximumWorkingSetSize;
        public uint ActiveProcessLimit;
        public UIntPtr Affinity;
        public uint PriorityClass;
        public uint SchedulingClass;
    }

    [StructLayout(LayoutKind.Sequential)]
    private struct IoCounters
    {
        public ulong ReadOperationCount;
        public ulong WriteOperationCount;
        public ulong OtherOperationCount;
        public ulong ReadTransferCount;
        public ulong WriteTransferCount;
        public ulong OtherTransferCount;
    }

    [StructLayout(LayoutKind.Sequential)]
    private struct JobObjectExtendedLimitInformation
    {
        public JobObjectBasicLimitInformation BasicLimitInformation;
        public IoCounters IoInfo;
        public UIntPtr ProcessMemoryLimit;
        public UIntPtr JobMemoryLimit;
        public UIntPtr PeakProcessMemoryUsed;
        public UIntPtr PeakJobMemoryUsed;
    }

    private void AttachToJobObject(Process child)
    {
        // KILL_ON_JOB_CLOSE: when the last handle to this Job Object is closed
        // (i.e. when this .NET process dies, clean exit, crash, force-kill, BSOD),
        // every process in the Job is terminated. The engine cannot outlive us.
        var job = CreateJobObject(IntPtr.Zero, null);
        if (job == IntPtr.Zero) return;

        var info = new JobObjectExtendedLimitInformation
        {
            BasicLimitInformation = { LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE },
        };
        if (!SetInformationJobObject(job, JobObjectExtendedLimitInformationClass, ref info, Marshal.SizeOf(info)))
        {
            CloseHandle(job);
            return;
        }
        if (!AssignProcessToJobObject(job, child.Handle))
        {
            CloseHandle(job);
            return;
        }
        _jobHandle = job;
    }

    public void Dispose()
    {
        lock (_lock)
        {
            if (_disposed) return;
            _disposed = true;

            try
            {
                if (_process is not null)
                {
                    if (!_process.HasExited)
                    {
                        // Closing stdin triggers the engine's instant EOF watchdog.
                        try { _process.StandardInput.Close(); } catch { }
                        if (!_process.WaitForExit(3000))
                        {
                            try { _process.Kill(entireProcessTree: true); } catch { }
                            try { _process.WaitForExit(2000); } catch { }
                        }
                    }
                    _process.Dispose();
                    _process = null;
                }
            }
            finally
            {
                if (_jobHandle != IntPtr.Zero)
                {
                    CloseHandle(_jobHandle);
                    _jobHandle = IntPtr.Zero;
                }
                lock (_logLock)
                {
                    try { _logWriter?.Dispose(); } catch { }
                    _logWriter = null;
                }
                _http.Dispose();
            }
        }
    }
}
