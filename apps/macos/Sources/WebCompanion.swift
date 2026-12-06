import AppKit
import CoreImage
import CoreImage.CIFilterBuiltins
import Darwin
import Foundation
import SwiftUI

final class WebCompanion: ObservableObject {
    @Published private(set) var running = false
    @Published private(set) var link: URL?
    @Published private(set) var problem: String?
    private let station: RadioStation
    private var process: Process?
    private var input: FileHandle?
    private var output: FileHandle?
    private var buffer = Data()
    private var diagnostic: String?
    private let writes = DispatchQueue(label: "local.vicesub.web.input")

    init(station: RadioStation) {
        self.station = station
    }

    func start(address: String, port: UInt16) {
        guard process == nil, let resources = Bundle.main.resourceURL else { return }
        problem = nil
        diagnostic = nil
        buffer.removeAll(keepingCapacity: true)
        let source = resources.appendingPathComponent("Web", isDirectory: true)
        #if arch(arm64)
        let architecture = "arm64"
        #else
        let architecture = "x86_64"
        #endif
        let child = Process()
        let stdin = Pipe()
        let stdout = Pipe()
        child.executableURL = resources.appendingPathComponent("Runtime/\(architecture)/bin/python3.12")
        child.arguments = ["-E", "-B", "-s", "-u", source.appendingPathComponent("companion.py").path,
                           "--web-root", source.path, "--bind", address, "--port", String(port)]
        child.standardInput = stdin
        child.standardOutput = stdout
        child.standardError = stdout
        let reader = stdout.fileHandleForReading
        reader.readabilityHandler = { [weak self, weak child] handle in
            let data = handle.availableData
            if data.isEmpty { handle.readabilityHandler = nil }
            DispatchQueue.main.async {
                guard let self, let child, self.process === child else { return }
                if data.isEmpty {
                    self.problem = self.diagnostic ?? ui("web.stoppedUnexpectedly")
                    self.stop()
                } else {
                    self.receive(data)
                }
            }
        }
        do {
            try child.run()
            process = child
            input = stdin.fileHandleForWriting
            output = reader
            running = true
            publishStation()
        } catch {
            reader.readabilityHandler = nil
            problem = error.localizedDescription
        }
    }

    func stop() {
        output?.readabilityHandler = nil
        output = nil
        if let input { writes.async { try? input.close() } }
        input = nil
        if let process, process.isRunning { process.terminate() }
        process = nil
        link = nil
        running = false
    }

    func publishStation() {
        guard input != nil else { return }
        let phase: String
        switch station.phase {
        case .permission: phase = "permission"
        case .loading: phase = "loading"
        case .listening: phase = "listening"
        case .ended: phase = "ended"
        case .failed: phase = "failed"
        default: phase = "idle"
        }
        let source: String
        switch station.source {
        case .microphone: source = "mac"
        case .recording, .example: source = "recording"
        default: source = "none"
        }
        let current = station.phase == .listening ? station.state : nil
        let captionKeys: Set<String> = ["channel", "source_kind", "source_text", "translated_text", "title"]
        let songKeys: Set<String> = ["title", "artist", "reacquiring"]
        let captions = (current?["captions"] as? [[String: Any]] ?? []).prefix(3)
            .map { $0.filter { captionKeys.contains($0.key) } }
        var state: [String: Any] = [
            "phase": phase, "source": source, "canListen": station.database != nil,
            "captions": captions, "matched": current?["state"] as? String == "LOCKED",
            "radio": current?["radio_match"] is String,
        ]
        if let song = current?["now_playing"] as? [String: Any] {
            state["song"] = song.filter { songKeys.contains($0.key) }
        }
        send(["type": "state", "state": state])
    }

    private func send(_ message: [String: Any]) {
        guard let input, let data = try? JSONSerialization.data(withJSONObject: message) else { return }
        writes.async { try? input.write(contentsOf: data + Data([10])) }
    }

    private func receive(_ data: Data) {
        buffer.append(data)
        while let end = buffer.firstIndex(of: 10) {
            let line = Data(buffer[..<end])
            buffer.removeSubrange(...end)
            guard let message = (try? JSONSerialization.jsonObject(with: line)) as? [String: String] else {
                diagnostic = String(data: line, encoding: .utf8)
                continue
            }
            switch message["type"] {
            case "ready":
                if let url = message["url"] { link = URL(string: url) }
            case "error":
                diagnostic = message["detail"]
            case "control":
                guard let request = message["request"] else { continue }
                if message["action"] == "start" {
                    station.beginListening()
                } else if message["action"] == "stop" && station.source == .microphone && station.busy {
                    station.stop()
                }
                publishStation()
                send(["type": "ack", "request": request])
            default: break
            }
        }
    }
}

private struct LANAddress: Identifiable {
    let interface: String
    let address: String
    var id: String { address }

    static func available() -> [LANAddress] {
        var list: UnsafeMutablePointer<ifaddrs>?
        guard getifaddrs(&list) == 0, let first = list else { return [] }
        defer { freeifaddrs(first) }
        var result: [LANAddress] = []
        for pointer in sequence(first: first, next: { $0.pointee.ifa_next }) {
            let item = pointer.pointee
            let name = String(cString: item.ifa_name)
            guard name.hasPrefix("en") || name.hasPrefix("bridge") || name.hasPrefix("bond"),
                  item.ifa_flags & UInt32(IFF_UP) != 0, item.ifa_flags & UInt32(IFF_RUNNING) != 0,
                  let socket = item.ifa_addr, Int32(socket.pointee.sa_family) == AF_INET else { continue }
            var host = [CChar](repeating: 0, count: Int(NI_MAXHOST))
            let count = socklen_t(socket.pointee.sa_len)
            guard getnameinfo(socket, count, &host, socklen_t(NI_MAXHOST), nil, 0, NI_NUMERICHOST) == 0 else { continue }
            let address = String(cString: host)
            if !result.contains(where: { $0.address == address }) {
                result.append(LANAddress(interface: name, address: address))
            }
        }
        return result.sorted {
            let lhs = $0.address.hasPrefix("169.254.")
            let rhs = $1.address.hasPrefix("169.254.")
            return lhs == rhs ? $0.interface.localizedStandardCompare($1.interface) == .orderedAscending : !lhs
        }
    }
}

struct WebCompanionView: View {
    @ObservedObject var web: WebCompanion
    @Environment(\.dismiss) private var dismiss
    @AppStorage("webPort") private var port = "8732"
    @State private var copied = false
    @State private var addresses: [LANAddress] = []
    @State private var address = ""

    var body: some View {
        VStack(alignment: .leading, spacing: 17) {
            HStack(alignment: .top) {
                VStack(alignment: .leading, spacing: 5) {
                    Text(ui("web.title")).font(.title2.bold())
                    Text(ui("web.description")).foregroundStyle(.secondary)
                }
                Spacer()
                Button(ui("web.done")) { dismiss() }
            }

            if let link = web.link {
                HStack(spacing: 18) {
                    if let qr = qrImage(for: link) {
                        Image(nsImage: qr).interpolation(.none).resizable()
                            .frame(width: 144, height: 144)
                            .padding(9).background(.white, in: RoundedRectangle(cornerRadius: 8))
                            .accessibilityLabel(ui("web.qr"))
                    }
                    VStack(alignment: .leading, spacing: 10) {
                        Text(ui("web.openOnDevice")).font(.headline)
                        Text(link.host.map { "\($0):\(link.port ?? 8732)" } ?? "")
                            .font(.system(.callout, design: .monospaced)).textSelection(.enabled)
                        Button(copied ? ui("web.copied") : ui("web.copy")) {
                            NSPasteboard.general.clearContents()
                            NSPasteboard.general.setString(link.absoluteString, forType: .string)
                            copied = true
                        }
                        .buttonStyle(.borderedProminent)
                    }
                }
                Text(ui("web.access")).font(.callout).foregroundStyle(.secondary)
            }

            if let problem = web.problem {
                Text(problem).font(.callout).foregroundStyle(.red).textSelection(.enabled)
            }
            HStack {
                if web.running {
                    Button(ui("web.stop")) { web.stop(); copied = false }
                } else {
                    Button(ui("web.start")) {
                        if let value = UInt16(port), value > 0 { web.start(address: address, port: value) }
                    }
                    .buttonStyle(.borderedProminent)
                    .disabled(address.isEmpty || UInt16(port) == nil || UInt16(port) == 0)
                    TextField(ui("web.port"), text: $port).frame(width: 80)
                    Button(ui("web.refreshNetwork")) { refreshAddresses() }
                }
                if web.running && web.link == nil { ProgressView().controlSize(.small) }
            }
            if !web.running {
                if addresses.isEmpty {
                    Text(ui("web.noNetwork")).font(.callout).foregroundStyle(.secondary)
                } else {
                    Picker(ui("web.network"), selection: $address) {
                        ForEach(addresses) { item in
                            Text("\(item.address) · \(item.interface)").tag(item.address)
                        }
                    }
                }
            }
        }
        .padding(24)
        .frame(width: 480)
        .onAppear { refreshAddresses() }
    }

    private func refreshAddresses() {
        addresses = LANAddress.available()
        if !addresses.contains(where: { $0.address == address }) {
            address = addresses.first?.address ?? ""
        }
    }

    private func qrImage(for url: URL) -> NSImage? {
        let filter = CIFilter.qrCodeGenerator()
        filter.message = Data(url.absoluteString.utf8)
        filter.correctionLevel = "M"
        guard let qr = filter.outputImage?.transformed(by: CGAffineTransform(scaleX: 4, y: 4)),
              let pixels = CIContext().createCGImage(qr, from: qr.extent) else { return nil }
        return NSImage(cgImage: pixels, size: NSSize(width: qr.extent.width, height: qr.extent.height))
    }
}
