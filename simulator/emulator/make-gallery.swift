// Compose the official SDL LCD crops at their original 1:1 pixel size.
import AppKit
import CoreText
import ImageIO

let directory = URL(fileURLWithPath: CommandLine.arguments[1], isDirectory: true)
let width = 1376, height = 768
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
        .foregroundColor: bold ? NSColor(srgbRed: 0.95, green: 0.96, blue: 0.95, alpha: 1)
                               : NSColor(srgbRed: 0.74, green: 0.80, blue: 0.79, alpha: 1)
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

let sections: [(String, [(String, String)])] = [
    ("接收器", [("home", "首页"), ("management", "手柄管理"),
              ("feedback", "振动与扳机"), ("diagnostics", "连接诊断")]),
    ("按键自检", [("ds5-2d", "DualSense"), ("edge-2d", "DualSense Edge"),
               ("joycon-2d", "Joy-Con"), ("pro-2d", "Switch Pro Controller")]),
    ("陀螺仪  /  DualSense 30 周年纪念版", [("ds5-front", "正面"), ("ds5-oblique", "斜前方"),
                                   ("ds5-side", "侧面"), ("ds5-back", "背面")])
]
for (row, section) in sections.enumerated() {
    let top = 18 + row * 250
    label(section.0, 24, top, 23, bold: true)
    for (column, item) in section.1.enumerated() {
        let x = 24 + column * 336
        label(item.1, x, top + 36, 16)
        lcd(item.0, x, top + 62)
    }
}
let output = directory.appendingPathComponent("overview.png") as CFURL
let destination = CGImageDestinationCreateWithURL(output, "public.png" as CFString, 1, nil)!
CGImageDestinationAddImage(destination, context.makeImage()!, nil)
guard CGImageDestinationFinalize(destination) else { fatalError("Could not write overview.png") }
