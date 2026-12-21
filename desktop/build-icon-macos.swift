import AppKit

// Keep the white mark shared with the toolbar. The Dock needs its own
// dark tile because macOS can give a transparent app icon a light backing.
guard let mark = NSImage(contentsOfFile: CommandLine.arguments[1]) else {
    fatalError("Cannot load the Whisker mark")
}
mark.cacheMode = .never
let iconset = URL(fileURLWithPath: CommandLine.arguments[2], isDirectory: true)
let top = NSColor(srgbRed: 0.19, green: 0.195, blue: 0.21, alpha: 1)
let bottom = NSColor(srgbRed: 0.105, green: 0.11, blue: 0.12, alpha: 1)
let surface = NSGradient(starting: bottom, ending: top)!

for size in [16, 32, 128, 256, 512] {
    for scale in [1, 2] {
        let pixels = size * scale
        let bitmap = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: pixels, pixelsHigh: pixels,
            bitsPerSample: 8, samplesPerPixel: 4, hasAlpha: true, isPlanar: false,
            colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)!
        let context = NSGraphicsContext(bitmapImageRep: bitmap)!
        NSGraphicsContext.saveGraphicsState()
        NSGraphicsContext.current = context
        let factor = CGFloat(pixels) / 1024
        context.cgContext.scaleBy(x: factor, y: factor)
        let tile = NSRect(x: 100, y: 100, width: 824, height: 824)
        surface.draw(in: NSBezierPath(roundedRect: tile, xRadius: 185, yRadius: 185), angle: 90)
        // The mark's visual center is one unit above center in its 64 pt viewBox.
        mark.draw(in: NSRect(x: 192, y: 182, width: 640, height: 640))
        NSGraphicsContext.restoreGraphicsState()

        let suffix = scale == 2 ? "@2x" : ""
        let file = iconset.appendingPathComponent("icon_\(size)x\(size)\(suffix).png")
        try bitmap.representation(using: .png, properties: [:])!.write(to: file, options: .atomic)
    }
}
