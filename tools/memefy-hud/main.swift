import AppKit
import Foundation

enum HUDPosition: String {
    case bottomRight = "bottom-right"
    case topRight = "top-right"
    case bottomLeft = "bottom-left"
    case topLeft = "top-left"
}

struct HUDOptions {
    var watchMode = false
    var stateFile: String?
    var imagePath: String?
    var duration: TimeInterval = 4.5
    var maxSize: CGFloat = 280
    var position: HUDPosition = .bottomRight
    var showHelp = false
}

func defaultStateFilePath() -> String {
    if let env = ProcessInfo.processInfo.environment["MEMEFY_STATE_FILE"],
       !env.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
        return NSString(string: env).expandingTildeInPath
    }
    return NSString(string: "~/.memefy/latest.json").expandingTildeInPath
}

func printUsage() {
    let text = """
    memefy-hud - Non-activating floating meme & GIF HUD for macOS

    Usage:
      memefy-hud --watch [state_file] [options]
      memefy-hud <image_path> [options]

    Options:
      --watch [path]      Watch state JSON file (default: ~/.memefy/latest.json)
      --duration <sec>    Display duration before fade-out (default: 4.5)
      --max-size <px>     Maximum width/height in points (default: 280)
      --position <pos>    bottom-right | top-right | bottom-left | top-left
      -h, --help          Show this help message and exit
    """
    print(text)
}

func parseOptions(_ args: [String]) -> HUDOptions {
    var opts = HUDOptions()
    var i = 1
    while i < args.count {
        let arg = args[i]
        switch arg {
        case "-h", "--help":
            opts.showHelp = true
        case "--watch":
            opts.watchMode = true
            if i + 1 < args.count, !args[i + 1].hasPrefix("-") {
                i += 1
                opts.stateFile = NSString(string: args[i]).expandingTildeInPath
            }
        case "--duration":
            if i + 1 < args.count, let val = Double(args[i + 1]), val > 0 {
                i += 1
                opts.duration = val
            }
        case "--max-size":
            if i + 1 < args.count, let val = Double(args[i + 1]), val >= 64 {
                i += 1
                opts.maxSize = CGFloat(val)
            }
        case "--position":
            if i + 1 < args.count, let pos = HUDPosition(rawValue: args[i + 1]) {
                i += 1
                opts.position = pos
            }
        default:
            if !arg.hasPrefix("-"), opts.imagePath == nil {
                opts.imagePath = NSString(string: arg).expandingTildeInPath
            }
        }
        i += 1
    }
    return opts
}

@MainActor
final class ClickableImageView: NSImageView {
    var onClick: (() -> Void)?

    override func mouseDown(with event: NSEvent) {
        onClick?()
    }
}

@MainActor
final class HUDPanel: NSPanel {
    override var canBecomeKey: Bool { false }
    override var canBecomeMain: Bool { false }
}

@MainActor
final class HUDController: NSObject {
    private let options: HUDOptions
    private let panel: HUDPanel
    private let container: NSView
    private let imageView: ClickableImageView
    private var hideWorkItem: DispatchWorkItem?
    private var pollTimer: Timer?
    private var lastShownKey: String?

    init(options: HUDOptions) {
        self.options = options
        self.panel = HUDPanel(
            contentRect: NSRect(x: 0, y: 0, width: 200, height: 200),
            styleMask: [.borderless, .nonactivatingPanel],
            backing: .buffered,
            defer: false
        )
        self.container = NSView(frame: .zero)
        self.imageView = ClickableImageView(frame: .zero)
        super.init()

        panel.level = .floating
        panel.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary, .ignoresCycle]
        panel.isOpaque = false
        panel.backgroundColor = .clear
        panel.hasShadow = true
        panel.hidesOnDeactivate = false
        panel.ignoresMouseEvents = false
        panel.alphaValue = 0

        container.wantsLayer = true
        container.layer?.backgroundColor = NSColor(white: 0.08, alpha: 0.88).cgColor
        container.layer?.cornerRadius = 12
        container.layer?.masksToBounds = true
        container.layer?.borderWidth = 1
        container.layer?.borderColor = NSColor(white: 1.0, alpha: 0.12).cgColor

        imageView.imageScaling = .scaleProportionallyUpOrDown
        imageView.animates = true
        imageView.onClick = { [weak self] in
            self?.hideHUD(terminateAfter: !(self?.options.watchMode ?? false))
        }

        container.addSubview(imageView)
        panel.contentView = container
    }

    func start() {
        if options.watchMode {
            let statePath = options.stateFile ?? defaultStateFilePath()
            pollTimer = Timer.scheduledTimer(withTimeInterval: 0.3, repeats: true) { [weak self] _ in
                Task { @MainActor in
                    self?.checkStateFile(at: statePath)
                }
            }
            checkStateFile(at: statePath)
        } else if let imgPath = options.imagePath {
            if !showImage(at: imgPath, terminateAfter: true) {
                NSApp.terminate(nil)
            }
        } else {
            NSApp.terminate(nil)
        }
    }

    private func checkStateFile(at path: String) {
        guard let data = try? Data(contentsOf: URL(fileURLWithPath: path)),
              let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              let imgPath = obj["path"] as? String,
              !imgPath.isEmpty else {
            return
        }
        let ts = (obj["timestamp"] as? NSNumber)?.doubleValue ?? 0
        let key = "\(imgPath)|\(ts)"
        if key == lastShownKey {
            return
        }
        lastShownKey = key
        _ = showImage(at: imgPath, terminateAfter: false)
    }

    @discardableResult
    private func showImage(at path: String, terminateAfter: Bool) -> Bool {
        guard FileManager.default.fileExists(atPath: path),
              let image = NSImage(contentsOfFile: path) else {
            return false
        }

        let rawSize = image.size
        let srcW = max(1, rawSize.width)
        let srcH = max(1, rawSize.height)
        let scale = min(options.maxSize / srcW, options.maxSize / srcH, 1.0)
        let targetW = max(80, round(srcW * scale))
        let targetH = max(80, round(srcH * scale))
        let pad: CGFloat = 8
        let boxSize = NSSize(width: targetW + pad * 2, height: targetH + pad * 2)

        let screenFrame = (NSScreen.main ?? NSScreen.screens.first)?.visibleFrame
            ?? NSRect(x: 0, y: 0, width: 1280, height: 800)
        let margin: CGFloat = 20

        let originX: CGFloat
        let originY: CGFloat
        switch options.position {
        case .bottomRight:
            originX = screenFrame.maxX - boxSize.width - margin
            originY = screenFrame.minY + margin
        case .topRight:
            originX = screenFrame.maxX - boxSize.width - margin
            originY = screenFrame.maxY - boxSize.height - margin
        case .bottomLeft:
            originX = screenFrame.minX + margin
            originY = screenFrame.minY + margin
        case .topLeft:
            originX = screenFrame.minX + margin
            originY = screenFrame.maxY - boxSize.height - margin
        }

        panel.setFrame(NSRect(origin: NSPoint(x: originX, y: originY), size: boxSize), display: true)
        container.frame = NSRect(origin: .zero, size: boxSize)
        imageView.frame = NSRect(x: pad, y: pad, width: targetW, height: targetH)
        imageView.image = image

        hideWorkItem?.cancel()
        panel.orderFrontRegardless()
        NSAnimationContext.runAnimationGroup { ctx in
            ctx.duration = 0.18
            panel.animator().alphaValue = 1.0
        }

        let work = DispatchWorkItem { [weak self] in
            self?.hideHUD(terminateAfter: terminateAfter)
        }
        hideWorkItem = work
        DispatchQueue.main.asyncAfter(deadline: .now() + options.duration, execute: work)
        return true
    }

    private func hideHUD(terminateAfter: Bool) {
        hideWorkItem?.cancel()
        hideWorkItem = nil
        NSAnimationContext.runAnimationGroup({ ctx in
            ctx.duration = 0.25
            panel.animator().alphaValue = 0.0
        }, completionHandler: { [weak self] in
            Task { @MainActor in
                self?.panel.orderOut(nil)
                if terminateAfter {
                    NSApp.terminate(nil)
                }
            }
        })
    }
}

@MainActor
final class AppDelegate: NSObject, NSApplicationDelegate {
    private let controller: HUDController

    init(options: HUDOptions) {
        self.controller = HUDController(options: options)
        super.init()
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        controller.start()
    }
}

let options = parseOptions(CommandLine.arguments)
if options.showHelp || (!options.watchMode && options.imagePath == nil) {
    printUsage()
    exit(options.showHelp ? 0 : 1)
}

MainActor.assumeIsolated {
    let app = NSApplication.shared
    app.setActivationPolicy(.accessory)
    let delegate = AppDelegate(options: options)
    app.delegate = delegate
    app.run()
}
