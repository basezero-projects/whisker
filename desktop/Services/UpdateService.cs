using System;
using System.Threading.Tasks;
using Velopack;
using Velopack.Sources;

namespace Whisker.Desktop.Services;

/// <summary>
/// Wraps Velopack's UpdateManager. Checks GitHub Releases, downloads the delta
/// in the background, and applies on next launch. Silent by default — surfaces
/// errors only when verbose flagged. Update feed lives at the public Whisker
/// repo: github.com/basezero-projects/whisker.
/// </summary>
public sealed class UpdateService
{
    private const string ReleaseRepoUrl = "https://github.com/basezero-projects/whisker";
    private readonly UpdateManager _mgr;

    public UpdateService()
    {
        _mgr = new UpdateManager(new GithubSource(ReleaseRepoUrl, accessToken: null, prerelease: false));
    }

    public async Task CheckInBackgroundAsync()
    {
        if (!_mgr.IsInstalled) return;

        try
        {
            var info = await _mgr.CheckForUpdatesAsync();
            if (info is null) return;

            await _mgr.DownloadUpdatesAsync(info);
            // Stage the update; it will be applied on next clean exit + relaunch.
            // We don't force-restart: the engine may be mid-transcription.
        }
        catch
        {
            // Update failures must not crash the shell. The next launch will retry.
        }
    }
}
