using System;
using System.Reflection;
using System.Text.Json.Serialization;
using System.Threading;
using System.Threading.Tasks;
using Velopack;
using Velopack.Sources;

namespace Whisker.Desktop.Services;

public sealed record UpdateState(
    [property: JsonPropertyName("status")] string Status,
    [property: JsonPropertyName("currentVersion")] string CurrentVersion,
    [property: JsonPropertyName("availableVersion")] string? AvailableVersion,
    [property: JsonPropertyName("progress")] int Progress,
    [property: JsonPropertyName("installQueued")] bool InstallQueued,
    [property: JsonPropertyName("isManual")] bool IsManual,
    [property: JsonPropertyName("error")] string? Error
);

/// <summary>
/// Velopack OTA updater backed by GitHub Releases. Checks on startup (after a
/// short delay) and every 4 hours, pre-downloads updates in the background,
/// pushes state transitions to the React UI over the WebView bridge, and
/// schedules updates via WaitExitThenApplyUpdates before closing cleanly.
/// </summary>
public sealed class UpdateService : IDisposable
{
    private const string ReleaseRepoUrl = "https://github.com/basezero-projects/whisker";
    private static readonly TimeSpan InitialDelay = TimeSpan.FromSeconds(3);
    // GitHub Releases has no push event to desktop clients; check every 4 hours
    // in addition to startup and the manual Check for updates button.
    private static readonly TimeSpan CheckInterval = TimeSpan.FromHours(4);

    private readonly UpdateManager _mgr;
    private readonly Action _requestAppClose;
    private readonly SemaphoreSlim _opLock = new(1, 1);
    private readonly object _stateLock = new();
    private readonly CancellationTokenSource _loopCts = new();

    private VelopackAsset? _readyAsset;
    private bool _installRequested;
    private bool _applying;
    private bool _disposed;
    private UpdateState _state;

    public event Action<UpdateState>? StateChanged;

    public UpdateService(Action requestAppClose)
    {
        _requestAppClose = requestAppClose;
        _mgr = new UpdateManager(new GithubSource(ReleaseRepoUrl, accessToken: null, prerelease: false));

        var currentVersion = ResolveCurrentVersion();
        if (!_mgr.IsInstalled)
        {
            _state = new UpdateState("unsupported", currentVersion, null, 0, false, false, null);
        }
        else if (_mgr.UpdatePendingRestart is { } pending)
        {
            _readyAsset = pending;
            _state = new UpdateState("ready", currentVersion, pending.Version.ToString(), 100, false, false, null);
        }
        else
        {
            _state = new UpdateState("idle", currentVersion, null, 0, false, false, null);
        }
    }

    public UpdateState CurrentState
    {
        get { lock (_stateLock) return _state; }
    }

    public void StartBackgroundChecks()
    {
        if (!_mgr.IsInstalled) return;
        CancellationToken ct;
        lock (_stateLock)
        {
            if (_disposed) return;
            ct = _loopCts.Token;
        }
        _ = Task.Run(() => AutoCheckLoopAsync(ct));
    }

    private async Task AutoCheckLoopAsync(CancellationToken ct)
    {
        try
        {
            await Task.Delay(InitialDelay, ct);
            await CheckAndPreloadAsync(manual: false, ct);

            while (!ct.IsCancellationRequested)
            {
                await Task.Delay(CheckInterval, ct);
                await CheckAndPreloadAsync(manual: false, ct);
            }
        }
        catch (OperationCanceledException)
        {
            // Normal shutdown.
        }
    }

    public Task CheckNowAsync(bool manual)
    {
        CancellationToken ct;
        lock (_stateLock)
        {
            if (_disposed) return Task.CompletedTask;
            ct = _loopCts.Token;
        }
        return CheckAndPreloadAsync(manual, ct);
    }

    private async Task CheckAndPreloadAsync(bool manual, CancellationToken ct)
    {
        if (!_mgr.IsInstalled)
        {
            UpdateAndNotify(s => s with { Status = "unsupported", IsManual = manual, Error = null });
            return;
        }

        if (!await _opLock.WaitAsync(0, ct))
        {
            // Already checking or downloading; upgrade visibility if triggered manually.
            if (manual)
                UpdateAndNotify(s => s with { IsManual = true });
            return;
        }

        try
        {
            VelopackAsset? existingReady;
            lock (_stateLock)
            {
                if (_disposed) return;
                existingReady = _readyAsset;
            }

            if (existingReady is not null)
            {
                UpdateAndNotify(s => s with
                {
                    Status = "ready",
                    AvailableVersion = existingReady.Version.ToString(),
                    Progress = 100,
                    IsManual = manual,
                    Error = null,
                });
                return;
            }

            UpdateAndNotify(s => s with
            {
                Status = "checking",
                IsManual = manual,
                Error = null,
            });

            var info = await _mgr.CheckForUpdatesAsync();
            ct.ThrowIfCancellationRequested();

            if (info is null)
            {
                UpdateAndNotify(s =>
                {
                    _installRequested = false;
                    return s with
                    {
                        Status = manual ? "up_to_date" : "idle",
                        AvailableVersion = null,
                        Progress = 0,
                        InstallQueued = false,
                        IsManual = manual,
                        Error = null,
                    };
                });
                return;
            }

            var targetVersion = info.TargetFullRelease.Version.ToString();
            UpdateAndNotify(s => s with
            {
                Status = "downloading",
                AvailableVersion = targetVersion,
                Progress = 0,
                IsManual = manual,
                Error = null,
            });

            var lastReported = -1;
            await _mgr.DownloadUpdatesAsync(info, progress =>
            {
                var clamped = Math.Clamp(progress, 0, 100);
                if (clamped == lastReported) return;
                lastReported = clamped;
                UpdateAndNotify(s => s with
                {
                    Status = "downloading",
                    AvailableVersion = targetVersion,
                    Progress = clamped,
                    InstallQueued = _installRequested,
                });
            }, ct);

            ct.ThrowIfCancellationRequested();

            bool shouldApply;
            UpdateState? readyState = null;
            lock (_stateLock)
            {
                if (_disposed) return;
                _readyAsset = info.TargetFullRelease;
                shouldApply = _installRequested;
                _state = _state with
                {
                    Status = "ready",
                    AvailableVersion = targetVersion,
                    Progress = 100,
                    InstallQueued = _installRequested,
                    Error = null,
                };
                readyState = _state;
            }
            if (readyState is not null)
                StateChanged?.Invoke(readyState);

            if (shouldApply)
                ApplyReadyUpdate();
        }
        catch (OperationCanceledException)
        {
            // Shutdown in progress.
        }
        catch (Exception ex)
        {
            UpdateState? errState = null;
            lock (_stateLock)
            {
                if (!_disposed)
                {
                    var wasRequested = _installRequested;
                    _installRequested = false;
                    var visible = manual || wasRequested;
                    _state = _state with
                    {
                        Status = visible ? "error" : "idle",
                        InstallQueued = false,
                        IsManual = visible,
                        Error = visible ? ex.Message : null,
                    };
                    errState = _state;
                }
            }
            if (errState is not null)
                StateChanged?.Invoke(errState);
        }
        finally
        {
            _opLock.Release();
        }
    }

    public void RequestInstall()
    {
        if (!_mgr.IsInstalled) return;

        VelopackAsset? ready;
        UpdateState? queuedState = null;
        bool startCheck = false;
        CancellationToken ct = default;

        lock (_stateLock)
        {
            if (_disposed || _applying) return;
            ready = _readyAsset;
            if (ready is null)
            {
                if (_state.Status == "downloading")
                {
                    _installRequested = true;
                    _state = _state with { InstallQueued = true, IsManual = true, Error = null };
                    queuedState = _state;
                }
                else
                {
                    // Retry check + download and auto-install once downloaded.
                    _installRequested = true;
                    startCheck = true;
                    ct = _loopCts.Token;
                }
            }
        }

        if (queuedState is not null)
        {
            StateChanged?.Invoke(queuedState);
            return;
        }

        if (startCheck)
        {
            _ = Task.Run(() => CheckAndPreloadAsync(manual: true, ct));
            return;
        }

        if (ready is not null)
            ApplyReadyUpdate();
    }

    public void DismissError()
    {
        UpdateState? nextState = null;
        lock (_stateLock)
        {
            if (_disposed || _state.Status != "error") return;
            _installRequested = false;
            _state = _state with
            {
                Status = _readyAsset is not null ? "ready" : "idle",
                Error = null,
                InstallQueued = false,
            };
            nextState = _state;
        }
        StateChanged?.Invoke(nextState);
    }

    private void ApplyReadyUpdate()
    {
        VelopackAsset? asset;
        UpdateState installingState;
        lock (_stateLock)
        {
            if (_disposed || _applying || _readyAsset is null) return;
            _applying = true;
            asset = _readyAsset;
            _state = _state with
            {
                Status = "installing",
                AvailableVersion = asset.Version.ToString(),
                Progress = 100,
                InstallQueued = true,
                IsManual = true,
                Error = null,
            };
            installingState = _state;
        }
        StateChanged?.Invoke(installingState);

        try
        {
            // Schedule update application before requesting app shutdown: if
            // Velopack throws, the running engine stays alive and the error
            // surfaces cleanly to the UI. Closing the window runs OnClosed,
            // which waits for the engine to exit before Velopack swaps files.
            _mgr.WaitExitThenApplyUpdates(asset);
            _requestAppClose();
        }
        catch (Exception ex)
        {
            UpdateState? errState = null;
            lock (_stateLock)
            {
                _applying = false;
                _installRequested = false;
                if (!_disposed)
                {
                    _state = _state with
                    {
                        Status = "error",
                        InstallQueued = false,
                        IsManual = true,
                        Error = ex.Message,
                    };
                    errState = _state;
                }
            }
            if (errState is not null)
                StateChanged?.Invoke(errState);
        }
    }

    private void UpdateAndNotify(Func<UpdateState, UpdateState> mutator)
    {
        UpdateState? next = null;
        lock (_stateLock)
        {
            if (_disposed) return;
            _state = mutator(_state);
            next = _state;
        }
        StateChanged?.Invoke(next);
    }

    private string ResolveCurrentVersion()
    {
        if (_mgr.CurrentVersion is { } v)
            return v.ToString();
        var attr = Assembly.GetExecutingAssembly()
            .GetCustomAttribute<AssemblyInformationalVersionAttribute>()?.InformationalVersion;
        if (!string.IsNullOrWhiteSpace(attr))
            return attr.Split('+')[0];
        return Assembly.GetExecutingAssembly().GetName().Version?.ToString(3) ?? "0.0.0";
    }

    public void Dispose()
    {
        lock (_stateLock)
        {
            if (_disposed) return;
            _disposed = true;
        }
        try { _loopCts.Cancel(); } catch { }
        // Leave _opLock undisposed so an in-flight CheckAndPreloadAsync can
        // safely release it in its finally block without ObjectDisposedException.
    }
}
