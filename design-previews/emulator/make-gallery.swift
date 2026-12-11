// Compose the official SDL LCD crops at their original 1:1 pixel size.
import AppKit
import CoreText
import ImageIO

let directory = URL(fileURLWithPath: CommandLine.arguments[1], isDirectory: true)
let width = 1696, height = 1386
let color = CGColorSpace(name: CGColorSpace.sRGB)!
let context = CGContext(data: nil, width: width, height: height, bitsPerComponent: 8,
                        bytesPerRow: width * 4, space: color,
                        bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue)!
context.interpolationQuality = .none
context.setFillColor(CGColor(srgbRed: 0.075, green: 0.09, blue: 0.11, alpha: 1))
context.fill(CGRect(x: 0, y: 0, width: width, height: height))

func label(_ text: String, _ x: Int, _ top: Int, _ size: CGFloat, bold: Bool = false) {
    let line = CTLineCreateWithAttributedString(NSAttributedString(string: text, attributes: [
        .font: NSFont.systemFont(ofSize: size, weight: bold ? .semibold : .regular),
        .foregroundColor: NSColor(srgbRed: 0.89, green: 0.92, blue: 0.94, alpha: 1)
    ]))
    context.textPosition = CGPoint(x: x, y: height - top - Int(size))
    CTLineDraw(line, context)
}

func lcd(_ name: String, _ x: Int, _ top: Int) {
    let url = directory.appendingPathComponent(name + ".png") as CFURL
    guard let source = CGImageSourceCreateWithURL(url, nil),
          let image = CGImageSourceCreateImageAtIndex(source, 0, nil),
          image.width == 320, image.height == 170 else { fatalError("Missing 320×170 capture " + name) }
    context.draw(image, in: CGRect(x: x, y: height - top - 170, width: 320, height: 170))
}

let margin = 24, step = 332
let views = [("2d", "按键自检"), ("front", "陀螺仪 · 正面"),
             ("oblique", "斜前方 · 40° / 20°"), ("side", "侧面 · 90°"), ("back", "背面 · 180°")]
for (column, item) in views.enumerated() { label(item.1, margin + column * step, 17, 20, bold: true) }
let models = [("ds5", "DualSense"), ("edge", "DualSense Edge"),
              ("joycon", "Nintendo Switch Joy-Con"), ("pro", "Nintendo Switch Pro")]
for (row, model) in models.enumerated() {
    let top = 58 + row * 209
    label(model.1, margin, top, 17, bold: true)
    for (column, view) in views.enumerated() { lcd(model.0 + "-" + view.0, margin + column * step, top + 25) }
}

label("功能页面", margin, 909, 23, bold: true)
let pages = [("home", "首页"), ("management", "手柄管理"), ("ds5-2d", "按键自检"),
             ("feedback", "反馈测试"), ("diagnostics", "连接诊断"), ("drawer", "展开页签")]
for (index, page) in pages.enumerated() {
    let x = (width - (step * 2 + 320)) / 2 + (index % 3) * step
    let top = 954 + (index / 3) * 208
    label(page.1, x, top, 17)
    lcd(page.0, x, top + 24)
}
let output = directory.appendingPathComponent("overview.png") as CFURL
let destination = CGImageDestinationCreateWithURL(output, "public.png" as CFString, 1, nil)!
CGImageDestinationAddImage(destination, context.makeImage()!, nil)
guard CGImageDestinationFinalize(destination) else { fatalError("Could not write overview.png") }
