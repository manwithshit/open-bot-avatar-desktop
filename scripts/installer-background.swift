// Finder's icon locations in dmg-settings.py use this same 620 × 350 point canvas.
import AppKit

let width = 620, height = 350
let scale = 2
let bitmap = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: width * scale,
    pixelsHigh: height * scale, bitsPerSample: 8, samplesPerPixel: 4,
    hasAlpha: true, isPlanar: false, colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)!
let graphics = NSGraphicsContext(bitmapImageRep: bitmap)!
NSGraphicsContext.current = graphics
graphics.cgContext.scaleBy(x: CGFloat(scale), y: CGFloat(scale))
func color(_ hex: Int) -> NSColor {
    NSColor(srgbRed: CGFloat((hex >> 16) & 255) / 255, green: CGFloat((hex >> 8) & 255) / 255,
            blue: CGFloat(hex & 255) / 255, alpha: 1)
}
let panel = NSRect(x: 0, y: 0, width: width, height: height)
NSGradient(starting: color(0xE8F2ED), ending: color(0xFCF7ED))!.draw(in: panel, angle: 64)
func centerText(_ value: String, top: CGFloat, size: CGFloat, weight: NSFont.Weight, ink: Int) {
    let text = NSAttributedString(string: value, attributes: [.font: NSFont.systemFont(ofSize: size, weight: weight),
                                                              .foregroundColor: color(ink)])
    let bounds = text.size()
    text.draw(at: NSPoint(x: (CGFloat(width) - bounds.width) / 2, y: CGFloat(height) - top - bounds.height))
}
centerText("安装桌宠小聚落", top: 32, size: 32, weight: .bold, ink: 0x183E39)
centerText("将左侧橘猫拖入右侧「应用程序」", top: 86, size: 16, weight: .medium, ink: 0x34554F)
let path = NSBezierPath()
path.lineWidth = 3.5
path.lineCapStyle = .round
path.lineJoinStyle = .round
let y: CGFloat = 153
path.move(to: NSPoint(x: 274, y: y))
path.line(to: NSPoint(x: 346, y: y))
path.move(to: NSPoint(x: 334, y: y + 10))
path.line(to: NSPoint(x: 346, y: y))
path.line(to: NSPoint(x: 334, y: y - 10))
color(0x34756C).setStroke()
path.stroke()
centerText("复制完成后，推出磁盘映像，从「应用程序」打开。", top: 292,
           size: 13, weight: .medium, ink: 0x34554F)
centerText("仅支持 Apple Silicon · macOS 13+ · 首次被拦截请至「系统设置 → 隐私与安全性 → 仍要打开」", top: 317,
           size: 11, weight: .regular, ink: 0x5B736C)
graphics.flushGraphics()
bitmap.size = NSSize(width: width, height: height)
try bitmap.representation(using: .tiff, properties: [:])!
    .write(to: URL(fileURLWithPath: CommandLine.arguments[1]))
