using System;
using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;
using System.Text.Json;
using System.Threading;
using System.Threading.Tasks;
using Avalonia;
using Avalonia.Controls;
using Avalonia.Input;
using Avalonia.Interactivity;
using Avalonia.Platform;
using Avalonia.Threading;
using Whisker.Desktop.Services;

namespace Whisker.Desktop;

public partial class MainWindow : Window
{
    private readonly EngineProcess _engine = new();
    private readonly UpdateService _updates;
    private readonly CancellationTokenSource _startupCts = new();
    private NativeWebView? _webView;
    private bool _closed;
    private bool _starting;
    private bool _updatesStarted;
    private bool _wasMinimized;

    public MainWindow()
    {
        InitializeComponent();

        // The native buttons sit 14 pt from the top. Match the toolbar plus its divider.
        if (OperatingSystem.IsMacOS())
            ExtendClientAreaTitleBarHeightHint = 29;

        _updates = new UpdateService(() => Dispatcher.UIThread.Post(Close));
        _updates.StateChanged += PushUpdateStateToWebView;

        Closed += OnClosed;
        Opened += async (_, _) => await StartupAsync();

        // On Windows, pin focus to FocusSink ONLY when transitioning out of
        // WindowState.Minimized. This avoids the Avalonia.Controls.WebView
        // 12.0.0 crash where restore-from-minimized routes focus into WebView2
        // while CoreWebView2Controller is transitional (MoveFocus E_INVALIDARG),
        // without stealing keyboard focus on normal Alt-Tab or on macOS.
        if (OperatingSystem.IsWindows())
        {
            PropertyChanged += OnWindowPropertyChanged;
            Activated += OnWindowActivated;
        }
    }

    private void OnWindowPropertyChanged(object? sender, AvaloniaPropertyChangedEventArgs e)
    {
        if (e.Property != WindowStateProperty) return;
        if (WindowState == WindowState.Minimized)
        {
            _wasMinimized = true;
        }
        else if (_wasMinimized)
        {
            _wasMinimized = false;
            this.FindControl<Panel>("FocusSink")?.Focus();
        }
    }

    private void OnWindowActivated(object? sender, EventArgs e)
    {
        if (_wasMinimized && WindowState != WindowState.Minimized)
        {
            _wasMinimized = false;
            this.FindControl<Panel>("FocusSink")?.Focus();
        }
    }

    // Drag-region for the loading overlay during engine cold start.
    private void LoadingOverlay_PointerPressed(object? sender, PointerPressedEventArgs e)
    {
        if (e.GetCurrentPoint(this).Properties.IsLeftButtonPressed)
            BeginMoveDrag(e);
    }

    private async void RetryButton_Click(object? sender, RoutedEventArgs e)
    {
        await StartupAsync();
    }

    private void CloseButton_Click(object? sender, RoutedEventArgs e)
    {
        Close();
    }

    private async Task StartupAsync()
    {
        if (_closed || _starting) return;
        _starting = true;

        var statusText = this.FindControl<TextBlock>("StatusText")!;
        var errorActions = this.FindControl<StackPanel>("ErrorActions")!;
        var overlay = this.FindControl<Border>("LoadingOverlay")!;
        var rootGrid = this.FindControl<Grid>("RootGrid")!;

        errorActions.IsVisible = false;

        try
        {
            statusText.Text = "STARTING ENGINE";
            await _engine.StartAsync(_ => { /* keep engine stdout out of UI */ });

            statusText.Text = "WARMING MODELS";
            await _engine.WaitForReadyAsync(TimeSpan.FromSeconds(60), _startupCts.Token);

            if (_closed) return;
            statusText.Text = "ALMOST READY";

            // Construct the WebView only after the engine is serving. Adding it
            // earlier on Windows realizes the WebView2 HWND over the loading
            // overlay regardless of Avalonia Z-order.
            var webView = new NativeWebView();
            webView.EnvironmentRequested += OnWebViewEnvironmentRequested;
            webView.NavigationStarted += OnWebViewNavigationStarted;
            webView.NewWindowRequested += OnWebViewNewWindowRequested;
            webView.WebMessageReceived += OnWebMessageReceived;
            webView.NavigationCompleted += OnWebViewNavigationCompleted;
            webView.Source = new Uri($"http://{_engine.Host}:{_engine.Port}");

            _webView = webView;
            rootGrid.Children.Insert(0, webView);
            overlay.IsVisible = false;
        }
        catch (OperationCanceledException) when (_closed || _startupCts.IsCancellationRequested)
        {
            return;
        }
        catch (Exception ex)
        {
            if (!_closed)
            {
                statusText.Text = $"ENGINE FAILED: {ex.Message}".ToUpperInvariant();
                errorActions.IsVisible = true;
            }
        }
        finally
        {
            _starting = false;
        }

        if (!_closed && !_updatesStarted)
        {
            _updatesStarted = true;
            _updates.StartBackgroundChecks();
        }
    }

    private void OnWebViewEnvironmentRequested(object? sender, WebViewEnvironmentRequestedEventArgs e)
    {
#if DEBUG
        e.EnableDevTools = true;
#else
        e.EnableDevTools = false;
#endif
        if (OperatingSystem.IsWindows() && e is WindowsWebView2EnvironmentRequestedEventArgs winArgs)
        {
            var userDataDir = Path.Combine(
                Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                "Whisker",
                "WebView2");
            Directory.CreateDirectory(userDataDir);
            winArgs.UserDataFolder = userDataDir;
        }
    }

    private void OnWebViewNavigationStarted(object? sender, WebViewNavigationStartingEventArgs e)
    {
        var uri = e.Request;
        if (uri is null) return;

        if (IsAllowedWebViewUri(uri))
            return;

        e.Cancel = true;

        // Open external http/https links in the system browser; silently drop
        // file:// and other non-web schemes.
        if (uri.IsAbsoluteUri && (uri.Scheme == Uri.UriSchemeHttp || uri.Scheme == Uri.UriSchemeHttps))
            OpenExternalUri(uri);
    }

    private void OnWebViewNewWindowRequested(object? sender, WebViewNewWindowRequestedEventArgs e)
    {
        e.Handled = true;
        OpenExternalUri(e.Request);
    }

    internal async Task OpenSettingsAsync()
    {
        if (_closed || _webView is null) return;
        if (WindowState == WindowState.Minimized) WindowState = WindowState.Normal;
        Activate();
        await _webView.InvokeScript("window.dispatchEvent(new Event('whisker:settings'))");
    }

    private void OnWebViewNavigationCompleted(object? sender, WebViewNavigationCompletedEventArgs e)
    {
        PushUpdateStateToWebView(_updates.CurrentState);
    }

    private bool IsAllowedWebViewUri(Uri uri)
    {
        if (!uri.IsAbsoluteUri) return false;

        if (string.Equals(uri.AbsoluteUri, "about:blank", StringComparison.OrdinalIgnoreCase))
            return true;

        if (uri.Scheme == Uri.UriSchemeHttp
            && string.Equals(uri.Host, _engine.Host, StringComparison.OrdinalIgnoreCase)
            && uri.Port == _engine.Port)
        {
            return true;
        }

        // Allow YouTube embed iframes used by Studio's YouTubePlayer.
        if (uri.Scheme == Uri.UriSchemeHttps
            && (string.Equals(uri.Host, "www.youtube.com", StringComparison.OrdinalIgnoreCase)
                || string.Equals(uri.Host, "www.youtube-nocookie.com", StringComparison.OrdinalIgnoreCase))
            && uri.AbsolutePath.StartsWith("/embed/", StringComparison.OrdinalIgnoreCase))
        {
            return true;
        }

        return false;
    }

    private static void OpenExternalUri(Uri? uri)
    {
        if (uri is null || !uri.IsAbsoluteUri) return;
        if (uri.Scheme != Uri.UriSchemeHttp && uri.Scheme != Uri.UriSchemeHttps) return;
        try
        {
            Process.Start(new ProcessStartInfo(uri.AbsoluteUri) { UseShellExecute = true });
        }
        catch
        {
            // Ignore shell launch errors if no default browser is registered.
        }
    }

    private void PushUpdateStateToWebView(UpdateState state)
    {
        if (_closed) return;
        var json = JsonSerializer.Serialize(state);
        Dispatcher.UIThread.Post(async () =>
        {
            if (_closed) return;
            var webView = _webView;
            if (webView is null) return;
            try
            {
                await webView.InvokeScript($"window.__whiskerUpdateState && window.__whiskerUpdateState({json});");
            }
            catch
            {
                // Ignore transient script dispatch errors during reload or shutdown.
            }
        });
    }

    /// <summary>
    /// Bridge from the React UI (running inside NativeWebView) to the host
    /// Window and Velopack updater.
    /// </summary>
    private void OnWebMessageReceived(object? sender, WebMessageReceivedEventArgs e)
    {
        if (_closed || string.IsNullOrEmpty(e.Body)) return;
        var body = e.Body;
        Dispatcher.UIThread.Post(() =>
        {
            if (_closed) return;
            try
            {
                using var doc = JsonDocument.Parse(body);
                var root = doc.RootElement;
                if (root.ValueKind != JsonValueKind.Object) return;
                if (!root.TryGetProperty("kind", out var kindEl) || kindEl.ValueKind != JsonValueKind.String) return;
                if (!root.TryGetProperty("action", out var actEl) || actEl.ValueKind != JsonValueKind.String) return;

                var kind = kindEl.GetString();
                var action = actEl.GetString();

                if (kind == "window")
                {
                    switch (action)
                    {
                        case "drag":
                            StartNativeDrag();
                            break;
                        case "minimize":
                            WindowState = WindowState.Minimized;
                            break;
                        case "toggle-maximize":
                            if (OperatingSystem.IsMacOS())
                                MacWindow.Zoom(this);
                            else
                                WindowState = WindowState == WindowState.Maximized
                                    ? WindowState.Normal
                                    : WindowState.Maximized;
                            break;
                        case "set-title":
                            if (root.TryGetProperty("title", out var titleEl)
                                && titleEl.ValueKind == JsonValueKind.String)
                            {
                                var nextTitle = titleEl.GetString();
                                if (!string.IsNullOrWhiteSpace(nextTitle))
                                    Title = nextTitle;
                            }
                            break;
                        case "close":
                            Close();
                            break;
                    }
                }
                else if (kind == "updater")
                {
                    switch (action)
                    {
                        case "get-state":
                            PushUpdateStateToWebView(_updates.CurrentState);
                            break;
                        case "check":
                            _ = Task.Run(() => _updates.CheckNowAsync(manual: true));
                            break;
                        case "install":
                            _ = Task.Run(() => _updates.RequestInstall());
                            break;
                        case "dismiss-error":
                            _updates.DismissError();
                            break;
                    }
                }
            }
            catch (JsonException)
            {
                // Ignore malformed bridge messages; the React side may be
                // updated independently.
            }
        });
    }

    private void StartNativeDrag()
    {
        if (OperatingSystem.IsMacOS())
        {
            MacWindow.Drag(this);
            return;
        }
        if (!OperatingSystem.IsWindows()) return;
        var handle = TryGetPlatformHandle()?.Handle ?? IntPtr.Zero;
        if (handle == IntPtr.Zero) return;
        if (!NativeMethods.GetCursorPos(out var pt)) return;

        const uint WM_NCLBUTTONDOWN = 0x00A1;
        const int HTCAPTION = 0x0002;

        // Pack screen coords into lParam: low word = x, high word = y.
        var lparam = (IntPtr)((pt.Y << 16) | (pt.X & 0xFFFF));

        NativeMethods.ReleaseCapture();
        NativeMethods.PostMessage(handle, WM_NCLBUTTONDOWN, (IntPtr)HTCAPTION, lparam);
    }

    private void OnClosed(object? sender, EventArgs e)
    {
        _closed = true;

        try { _startupCts.Cancel(); } catch { }
        _startupCts.Dispose();

        if (_webView is { } webView)
        {
            webView.EnvironmentRequested -= OnWebViewEnvironmentRequested;
            webView.NavigationStarted -= OnWebViewNavigationStarted;
            webView.NewWindowRequested -= OnWebViewNewWindowRequested;
            webView.WebMessageReceived -= OnWebMessageReceived;
            webView.NavigationCompleted -= OnWebViewNavigationCompleted;
            _webView = null;
        }

        _updates.StateChanged -= PushUpdateStateToWebView;
        _updates.Dispose();
        _engine.Dispose();
    }

    [StructLayout(LayoutKind.Sequential)]
    private struct POINT
    {
        public int X;
        public int Y;
    }

    private static class NativeMethods
    {
        [DllImport("user32.dll")]
        public static extern bool ReleaseCapture();

        [DllImport("user32.dll")]
        public static extern bool PostMessage(IntPtr hWnd, uint Msg, IntPtr wParam, IntPtr lParam);

        [DllImport("user32.dll")]
        public static extern bool GetCursorPos(out POINT pt);
    }
}
