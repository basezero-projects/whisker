using System;
using System.Runtime.InteropServices;
using System.Text.Json;
using System.Threading.Tasks;
using Avalonia.Controls;
using Avalonia.Input;
using Avalonia.Threading;
using Whisker.Desktop.Services;

namespace Whisker.Desktop;

public partial class MainWindow : Window
{
    private readonly EngineProcess _engine = new();
    private readonly UpdateService _updates;
    private NativeWebView? _webView;

    public MainWindow()
    {
        InitializeComponent();

        // On macOS, use the native title bar (native traffic lights, drag, zoom,
        // and fullscreen). On Windows, keep the borderless extended title bar
        // driven by the React TitleBar bridge.
        if (OperatingSystem.IsMacOS())
        {
            ExtendClientAreaToDecorationsHint = false;
            Title = "Whisker";
        }

        _updates = new UpdateService(() => _engine.Dispose());
        _updates.StateChanged += PushUpdateStateToWebView;

        Closed += OnClosed;
        Opened += async (_, _) => await StartupAsync();

        // Pin focus to the FocusSink on every Activated event. This avoids the
        // Avalonia.Controls.WebView 12.0.0 crash on Windows where activation
        // routes focus into WebView2 while CoreWebView2Controller is in a
        // transitional state and MoveFocus throws E_INVALIDARG.
        Activated += (_, _) =>
        {
            var sink = this.FindControl<Panel>("FocusSink");
            sink?.Focus();
        };
    }

    // Drag-region for the loading overlay during engine cold start.
    private void LoadingOverlay_PointerPressed(object? sender, PointerPressedEventArgs e)
    {
        if (e.GetCurrentPoint(this).Properties.IsLeftButtonPressed)
            BeginMoveDrag(e);
    }

    private async Task StartupAsync()
    {
        var statusText = this.FindControl<TextBlock>("StatusText")!;
        var overlay = this.FindControl<Border>("LoadingOverlay")!;
        var rootGrid = this.FindControl<Grid>("RootGrid")!;

        try
        {
            statusText.Text = "STARTING ENGINE";
            await _engine.StartAsync(_ => { /* keep engine stdout out of UI */ });

            statusText.Text = "WARMING MODELS";
            await _engine.WaitForReadyAsync(TimeSpan.FromSeconds(60));

            statusText.Text = "ALMOST READY";

            // Construct the WebView only after the engine is serving. Adding it
            // earlier on Windows realizes the WebView2 HWND over the loading
            // overlay regardless of Avalonia Z-order.
            var webView = new NativeWebView
            {
                Source = new Uri($"http://127.0.0.1:{_engine.Port}"),
            };
            webView.WebMessageReceived += OnWebMessageReceived;
            webView.NavigationCompleted += (_, _) => PushUpdateStateToWebView(_updates.CurrentState);
            _webView = webView;
            rootGrid.Children.Insert(0, webView);
            overlay.IsVisible = false;
        }
        catch (Exception ex)
        {
            statusText.Text = $"ENGINE FAILED: {ex.Message}".ToUpperInvariant();
        }

        _updates.StartBackgroundChecks();
    }

    private void PushUpdateStateToWebView(UpdateState state)
    {
        var json = JsonSerializer.Serialize(state);
        Dispatcher.UIThread.Post(() =>
        {
            try
            {
                _webView?.InvokeScript($"window.__whiskerUpdateState && window.__whiskerUpdateState({json});");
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
    private void OnWebMessageReceived(object? sender, Avalonia.Controls.WebMessageReceivedEventArgs e)
    {
        if (string.IsNullOrEmpty(e.Body)) return;
        Dispatcher.UIThread.Post(() =>
        {
            try
            {
                using var doc = JsonDocument.Parse(e.Body);
                var root = doc.RootElement;
                if (!root.TryGetProperty("kind", out var kindEl)) return;
                if (!root.TryGetProperty("action", out var actEl)) return;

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
                            WindowState = WindowState == WindowState.Maximized
                                ? WindowState.Normal
                                : WindowState.Maximized;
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

    /// <summary>
    /// Releases the WebView's pending mouse capture, then posts
    /// WM_NCLBUTTONDOWN with HTCAPTION and the current cursor position so
    /// Windows starts a system-level move-drag from where the user clicked.
    /// </summary>
    private void StartNativeDrag()
    {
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
