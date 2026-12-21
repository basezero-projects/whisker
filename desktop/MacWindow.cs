using System.Runtime.InteropServices;
using System.Runtime.Versioning;
using Avalonia.Controls;

namespace Whisker.Desktop;

[SupportedOSPlatform("macos")]
internal static class MacWindow
{
    private const string ObjC = "/usr/lib/libobjc.A.dylib";

    [DllImport(ObjC)]
    private static extern nint objc_getClass(string name);

    [DllImport(ObjC)]
    private static extern nint sel_registerName(string name);

    [DllImport(ObjC, EntryPoint = "objc_msgSend")]
    private static extern nint Get(nint target, nint selector);

    [DllImport(ObjC, EntryPoint = "objc_msgSend")]
    private static extern void Send(nint target, nint selector, nint argument);

    private static nint Application => Get(objc_getClass("NSApplication"), sel_registerName("sharedApplication"));

    public static void ShowAbout() =>
        Send(Application, sel_registerName("orderFrontStandardAboutPanel:"), 0);

    public static void Drag(Window window)
    {
        // WKWebView owns the mouse down, so there is no Avalonia pointer event
        // to pass to BeginMoveDrag. AppKit can use the original native event.
        if (window.TryGetPlatformHandle() is not { HandleDescriptor: "NSWindow" } handle) return;
        var mouse = Get(Application, sel_registerName("currentEvent"));
        if (mouse == 0 || Get(mouse, sel_registerName("window")) != handle.Handle) return;

        // The bridge can deliver the message after the button was released.
        const int leftMouseDown = 1, leftMouseDragged = 6;
        if (Get(mouse, sel_registerName("type")) is leftMouseDown or leftMouseDragged)
            Send(handle.Handle, sel_registerName("performWindowDragWithEvent:"), mouse);
    }

    public static void Zoom(Window window)
    {
        if (window.TryGetPlatformHandle() is { HandleDescriptor: "NSWindow" } handle)
            Send(handle.Handle, sel_registerName("performZoom:"), 0);
    }
}
