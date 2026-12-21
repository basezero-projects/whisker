using Avalonia;
using Avalonia.Controls.ApplicationLifetimes;
using Avalonia.Markup.Xaml;

namespace Whisker.Desktop;

public partial class App : Application
{
    public override void Initialize()
    {
        AvaloniaXamlLoader.Load(this);
    }

    private void ShowAbout(object? sender, EventArgs e)
    {
        if (OperatingSystem.IsMacOS())
            MacWindow.ShowAbout();
    }

    private async void OpenSettings(object? sender, EventArgs e)
    {
        if (ApplicationLifetime is not IClassicDesktopStyleApplicationLifetime { MainWindow: MainWindow window })
            return;
        try
        {
            await window.OpenSettingsAsync();
        }
        catch (Exception ex)
        {
            System.Diagnostics.Trace.TraceError("Cannot open Whisker settings: {0}", ex.Message);
        }
    }

    public override void OnFrameworkInitializationCompleted()
    {
        if (ApplicationLifetime is IClassicDesktopStyleApplicationLifetime desktop)
        {
            desktop.MainWindow = new MainWindow();
        }

        base.OnFrameworkInitializationCompleted();
    }
}
