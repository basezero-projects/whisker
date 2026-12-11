using System;
using System.IO;
using System.Threading;
using Avalonia;
using Velopack;

namespace Whisker.Desktop;

internal static class Program
{
    private const string WindowsMutexName = "Local\\WhiskerDesktopSingleInstance";

    [STAThread]
    public static void Main(string[] args)
    {
        VelopackApp.Build().Run();

        using var instanceLock = AcquireSingleInstanceLock();
        if (instanceLock is null)
            return;

        BuildAvaloniaApp().StartWithClassicDesktopLifetime(args);
        GC.KeepAlive(instanceLock);
    }

    private static IDisposable? AcquireSingleInstanceLock()
    {
        if (OperatingSystem.IsWindows())
        {
            var mutex = new Mutex(initiallyOwned: true, WindowsMutexName, out var createdNew);
            if (!createdNew)
            {
                mutex.Dispose();
                return null;
            }
            return mutex;
        }

        var home = Environment.GetFolderPath(Environment.SpecialFolder.UserProfile);
        var dataDir = OperatingSystem.IsMacOS()
            ? Path.Combine(home, "Library", "Application Support", "whisker")
            : Path.Combine(home, ".local", "share", "whisker");
        Directory.CreateDirectory(dataDir);
        var lockPath = Path.Combine(dataDir, ".instance.lock");

        try
        {
            return new FileStream(lockPath, FileMode.OpenOrCreate, FileAccess.ReadWrite, FileShare.None);
        }
        catch (IOException)
        {
            return null;
        }
    }

    public static AppBuilder BuildAvaloniaApp()
        => AppBuilder.Configure<App>()
            .UsePlatformDetect()
#if DEBUG
            .WithDeveloperTools()
#endif
            .WithInterFont()
            .LogToTrace();
}
