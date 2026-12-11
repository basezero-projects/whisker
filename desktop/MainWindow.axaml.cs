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
    private readonly UpdateService _updates = new();

    public MainWindow()
    {
        InitializeComponent();
        Closed += OnClosed;
        Opened += async (_, _) => await StartupAsync();

        // Pin focus to the FocusSink on every Activated event. This is the
        // workaround for the Avalonia.Controls.WebView 12.0.0 crash where
        // window activation routes focus into the NativeWebView while its
        // CoreWebView2Controller is in a transitional state — MoveFocus
        // throws E_INVALIDARG and the app dies. Activated fires on initial
        // show + every minimize-restore + every window-state change.
        Activated += (_, _) =>
        {
            var sink = this.FindControl<Panel>("FocusSink");
            sink?.Focus();
        };
    }

    // Drag-region for the loading overlay. Without this the entire window is
    // unmoveable for the 20-40s engine cold-start because the React title bar
    // (which normally drives BeginMoveDrag via the JS bridge) hasn't mounted.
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
            await _engine.StartAsync(_ => { /* don't leak engine logs into UI */ });

            statusText.Text = "WARMING MODELS";
            await _engine.WaitForReadyAsync(TimeSpan.FromSeconds(60));

            statusText.Text = "ALMOST READY";

            // Construct the WebView only NOW. Adding it earlier would create
            // its WebView2 HWND, which paints a blank surface over the overlay
            // for the entire engine cold-start. The HWND ignores Avalonia's
            // Z-order on Windows, so the only reliable mitigation is to not
            // realize it until the engine is serving.
            var webView = new NativeWebView
            {
                Source = new Uri($"http://127.0.0.1:{_engine.Port}"),
            };
            webView.WebMessageReceived += OnWebMessageReceived;
            rootGrid.Children.Insert(0, webView);
            overlay.IsVisible = false;
        }
        catch (Exception ex)
        {
            statusText.Text = $"ENGINE FAILED: {ex.Message}".ToUpperInvariant();
        }

        _ = Task.Run(_updates.CheckInBackgroundAsync);
    }

    /// <summary>
    /// Bridge from the React title bar (running inside the WebView) to the
    /// host Window. The React TitleBar calls
    /// <c>invokeCSharpAction(JSON.stringify({ kind: "window", action: "..." }))</c>
    /// for drag, minimize, toggle-maximize, and close.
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
                if (!root.TryGetProperty("kind", out var kindEl) || kindEl.GetString() != "window") return;
                if (!root.TryGetProperty("action", out var actEl)) return;
                switch (actEl.GetString())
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
    /// Without ReleaseCapture, the WebView2 HWND keeps eating mouse events and
    /// the drag never starts; without the cursor coords in lParam, the drag
    /// jumps to (0,0) on first move.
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
