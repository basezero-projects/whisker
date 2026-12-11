using System;
using System.Diagnostics;
using System.IO;
using System.Net.Http;
using System.Runtime.InteropServices;
using System.Threading;
using System.Threading.Tasks;

namespace Whisker.Desktop.Services;

/// <summary>
/// Spawns the Python whisker-engine.exe sidecar and ties its lifetime to this
/// process via a Win32 Job Object so it cannot outlive the desktop shell.
/// Engine binary is placed under desktop/Resources/engine/ alongside the .NET
/// output and packaged by Velopack.
/// </summary>
public sealed class EngineProcess : IDisposable
{
    private Process? _process;
    private IntPtr _jobHandle = IntPtr.Zero;
    private readonly HttpClient _http = new() { Timeout = TimeSpan.FromSeconds(2) };
    private readonly object _lock = new();

    public int Port { get; } = 8765;
    public string Host { get; } = "127.0.0.1";

    public Task StartAsync(Action<string>? onLogLine = null)
    {
        lock (_lock)
        {
            if (_process is { HasExited: false }) return Task.CompletedTask;

            var enginePath = ResolveEnginePath()
                ?? throw new FileNotFoundException(
                    "whisker-engine.exe not found. Expected next to the desktop binary or under Resources/engine/.");

            var psi = new ProcessStartInfo
            {
                FileName = enginePath,
                Arguments = $"serve --host {Host} --port {Port} --parent-pid {Environment.ProcessId}",
                UseShellExecute = false,
                CreateNoWindow = true,
                RedirectStandardOutput = true,
                RedirectStandardError = true,
                WorkingDirectory = Path.GetDirectoryName(enginePath)!,
            };

            var p = new Process { StartInfo = psi, EnableRaisingEvents = true };
            p.OutputDataReceived += (_, e) => { if (e.Data is not null) onLogLine?.Invoke(e.Data); };
            p.ErrorDataReceived += (_, e) => { if (e.Data is not null) onLogLine?.Invoke(e.Data); };

            p.Start();
            p.BeginOutputReadLine();
            p.BeginErrorReadLine();

            if (OperatingSystem.IsWindows())
                AttachToJobObject(p);

            _process = p;
        }
        return Task.CompletedTask;
    }

    public async Task WaitForReadyAsync(TimeSpan timeout)
    {
        // /api/about is the public, no-HMAC readiness probe — returns 200 with the
        // engine version once FastAPI has mounted routes + StaticFiles. Other
        // candidates were wrong: /api/health doesn't exist, /api/internal/health
        // requires HMAC and 500s on plain GET. Verify with curl before changing.
        var deadline = DateTime.UtcNow + timeout;
        var url = $"http://{Host}:{Port}/api/about";
        while (DateTime.UtcNow < deadline)
        {
            if (_process is null || _process.HasExited)
                throw new InvalidOperationException("Engine process exited before becoming ready.");
            try
            {
                using var resp = await _http.GetAsync(url);
                if (resp.IsSuccessStatusCode) return;
            }
            catch (HttpRequestException) { }
            catch (TaskCanceledException) { }
            await Task.Delay(250);
        }
        throw new TimeoutException($"Engine did not respond on {url} within {timeout.TotalSeconds:F0}s.");
    }

    private static string? ResolveEnginePath()
    {
        var exeName = OperatingSystem.IsWindows() ? "whisker-engine.exe" : "whisker-engine";
        var baseDir = AppContext.BaseDirectory;
        string[] candidates =
        {
            // Packaged install: Velopack drops the engine alongside the desktop binary.
            Path.Combine(baseDir, exeName),
            Path.Combine(baseDir, "Resources", "engine", exeName),
            Path.Combine(baseDir, "engine", exeName),
            // Dev fallback: PyInstaller onefile output from build/whisker-engine.spec
            // resolves from desktop/bin/<Config>/<TFM>/ up four levels to the repo root.
            Path.Combine(baseDir, "..", "..", "..", "..", "build", "_pyinstaller-dist", exeName),
        };
        foreach (var path in candidates)
        {
            var full = Path.GetFullPath(path);
            if (File.Exists(full)) return full;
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
        try
        {
            if (_process is { HasExited: false })
            {
                try { _process.Kill(entireProcessTree: true); } catch { }
            }
            _process?.Dispose();
        }
        finally
        {
            if (_jobHandle != IntPtr.Zero)
            {
                CloseHandle(_jobHandle);
                _jobHandle = IntPtr.Zero;
            }
            _http.Dispose();
        }
    }
}
