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
/// applies updates cleanly on user click.
/// </summary>
public sealed class UpdateService : IDisposable
{
    private const string ReleaseRepoUrl = "https://github.com/basezero-projects/whisker";
    private static readonly TimeSpan InitialDelay = TimeSpan.FromSeconds(3);
    // GitHub Releases has no push event to desktop clients; check every 4 hours
    // in addition to startup and the manual Check for updates button.
    private static readonly TimeSpan CheckInterval = TimeSpan.FromHours(4);

    private readonly UpdateManager _mgr;
    private readonly Action _beforeRestart;
    private readonly SemaphoreSlim _opLock = new(1, 1);
    private readonly object _stateLock = new();
    private readonly CancellationTokenSource _loopCts = new();

    private UpdateInfo? _pendingInfo;
    private VelopackAsset? _readyAsset;
    private bool _installRequested;
    private UpdateState _state;

    public event Action<UpdateState>? StateChanged;

    public UpdateService(Action beforeRestart)
    {
        _beforeRestart = beforeRestart;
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
        _ = Task.Run(() => AutoCheckLoopAsync(_loopCts.Token));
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

    public Task CheckNowAsync(bool manual) => CheckAndPreloadAsync(manual, _loopCts.Token);

    private async Task CheckAndPreloadAsync(bool manual, CancellationToken ct)
    {
        if (!_mgr.IsInstalled)
        {
            Publish(_state with { Status = "unsupported", IsManual = manual, Error = null });
            return;
        }

        if (!await _opLock.WaitAsync(0, ct))
        {
            // Already checking or downloading; upgrade visibility if triggered manually.
            if (manual)
            {
                Publish(CurrentState with { IsManual = true });
            }
            return;
        }

        try
        {
            if (_readyAsset is not null)
            {
                Publish(CurrentState with
                {
                    Status = "ready",
                    AvailableVersion = _readyAsset.Version.ToString(),
                    Progress = 100,
                    IsManual = manual,
                    Error = null,
                });
                return;
            }

            Publish(CurrentState with
            {
                Status = "checking",
                IsManual = manual,
                Error = null,
            });

            var info = await _mgr.CheckForUpdatesAsync();
            ct.ThrowIfCancellationRequested();

            if (info is null)
            {
                Publish(CurrentState with
                {
                    Status = manual ? "up_to_date" : "idle",
                    AvailableVersion = null,
                    Progress = 0,
                    InstallQueued = false,
                    IsManual = manual,
                    Error = null,
                });
                return;
            }

            _pendingInfo = info;
            var targetVersion = info.TargetFullRelease.Version.ToString();
            Publish(CurrentState with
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
                Publish(CurrentState with
                {
                    Status = "downloading",
                    AvailableVersion = targetVersion,
                    Progress = clamped,
                    InstallQueued = _installRequested,
                });
            }, ct);

            ct.ThrowIfCancellationRequested();
            _readyAsset = info.TargetFullRelease;

            Publish(CurrentState with
            {
                Status = "ready",
                AvailableVersion = targetVersion,
                Progress = 100,
                InstallQueued = _installRequested,
                Error = null,
            });

            if (_installRequested)
            {
                ApplyReadyUpdate();
            }
        }
        catch (OperationCanceledException)
        {
            // Shutdown in progress.
        }
        catch (Exception ex)
        {
            var wasRequested = _installRequested;
            _installRequested = false;
            var current = CurrentState;
            Publish(current with
            {
                Status = (manual || wasRequested) ? "error" : "idle",
                InstallQueued = false,
                IsManual = manual || wasRequested,
                Error = (manual || wasRequested) ? ex.Message : null,
            });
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
        lock (_stateLock)
        {
            ready = _readyAsset;
            if (ready is null)
            {
                if (_state.Status == "downloading")
                {
                    _installRequested = true;
                    _state = _state with { InstallQueued = true, IsManual = true, Error = null };
                    StateChanged?.Invoke(_state);
                }
                else
                {
                    // Retry check + download and auto-install once downloaded.
                    _installRequested = true;
                    _ = Task.Run(() => CheckAndPreloadAsync(manual: true, _loopCts.Token));
                }
                return;
            }
        }

        ApplyReadyUpdate();
    }

    public void DismissError()
    {
        var cur = CurrentState;
        if (cur.Status != "error") return;
        Publish(cur with
        {
            Status = _readyAsset is not null ? "ready" : "idle",
            Error = null,
            InstallQueued = false,
        });
    }

    private void ApplyReadyUpdate()
    {
        var asset = _readyAsset ?? _pendingInfo?.TargetFullRelease;
        if (asset is null) return;

        Publish(CurrentState with
        {
            Status = "installing",
            AvailableVersion = asset.Version.ToString(),
            Progress = 100,
            InstallQueued = true,
            IsManual = true,
            Error = null,
        });

        try
        {
            // Stop the Python sidecar cleanly before Velopack replaces files and relaunches.
            _beforeRestart();
            _mgr.ApplyUpdatesAndRestart(asset);
        }
        catch (Exception ex)
        {
            _installRequested = false;
            Publish(CurrentState with
            {
                Status = "error",
                InstallQueued = false,
                IsManual = true,
                Error = ex.Message,
            });
        }
    }

    private void Publish(UpdateState next)
    {
        lock (_stateLock)
        {
            _state = next;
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
        _loopCts.Cancel();
        _loopCts.Dispose();
        _opLock.Dispose();
    }
}
