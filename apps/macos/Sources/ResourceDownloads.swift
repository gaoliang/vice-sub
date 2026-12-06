import Foundation
import SwiftUI

struct ResourceRelease: Decodable, Identifiable {
    struct Archive: Decodable {
        let filename: String
        let bytes: Int64
    }

    let id: String
    let icon: String
    let channel: String
    let directory: String
    let database: String
    let workingBytes: Int64
    let releaseURL: URL
    let baseURL: URL
    let mirrorBaseURLs: [URL]?
    let pack: Archive

    var title: String { ui("resource." + id) }
    var downloadURLs: [URL] {
        ([baseURL] + (mirrorBaseURLs ?? [])).map { $0.appendingPathComponent(pack.filename) }
    }

    var downloadSize: String {
        ByteCountFormatter.string(fromByteCount: pack.bytes, countStyle: .file)
    }
}

final class ResourceDownloads: NSObject, ObservableObject, URLSessionDownloadDelegate, @unchecked Sendable {
    enum Phase: Equatable { case idle, downloading, installing, paused, failed }

    private struct Catalog: Decodable {
        struct Legacy: Decodable { let directory: String }
        let resources: [ResourceRelease]
        let legacy: Legacy
    }

    let releases: [ResourceRelease]
    private let legacyDirectory: String?
    private let root: URL
    private let worker: URL
    private let recipes: [String: Any]
    @Published private(set) var phase = Phase.idle
    @Published private(set) var currentID: String?
    @Published private(set) var message = ""
    @Published private(set) var progress: Int64 = 0
    @Published private(set) var sourceURL: URL?
    @Published private(set) var configurationError: String?
    @Published private var disabledIDs: Set<String>

    private var task: URLSessionDownloadTask?
    private var downloadSource = 0
    private var transferFailure: (message: String, retryable: Bool)?
    private var installer: Process?
    private var output = Data()
    private lazy var session = URLSession(configuration: .default, delegate: self, delegateQueue: .main)
    private var current: ResourceRelease? { releases.first { $0.id == currentID } }

    override init() {
        worker = Bundle.main.resourceURL!.appendingPathComponent("Worker", isDirectory: true)
        let catalog = (try? Data(contentsOf: worker.appendingPathComponent("resources-release.json")))
            .flatMap { try? JSONDecoder().decode(Catalog.self, from: $0) }
        releases = catalog?.resources ?? []
        legacyDirectory = catalog?.legacy.directory
        if let data = try? Data(contentsOf: worker.appendingPathComponent("resources-channels.json")),
           let document = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any] {
            recipes = document
        } else {
            recipes = [:]
        }
        let support = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
        root = support.appendingPathComponent("Sideband", isDirectory: true)
        disabledIDs = Set(UserDefaults.standard.stringArray(forKey: "disabledResourceIDs") ?? [])
        super.init()
        refreshSource()
    }

    var active: Bool { phase == .downloading || phase == .installing }
    var enabledCount: Int { releases.filter { installed($0) && isEnabled($0) }.count }
    var hasInstalledResources: Bool { releases.contains(where: installed) }
    func isEnabled(_ release: ResourceRelease) -> Bool { !disabledIDs.contains(release.id) }

    func setEnabled(_ enabled: Bool, for release: ResourceRelease) -> Bool {
        guard installed(release) else { return false }
        let previous = disabledIDs
        if enabled { disabledIDs.remove(release.id) } else { disabledIDs.insert(release.id) }
        guard refreshSource() else {
            disabledIDs = previous
            return false
        }
        UserDefaults.standard.set(disabledIDs.sorted(), forKey: "disabledResourceIDs")
        return true
    }

    func installed(_ release: ResourceRelease) -> Bool { location(for: release) != nil }

    private var localData: URL {
        Bundle.main.bundleURL.deletingLastPathComponent().appendingPathComponent("LocalData", isDirectory: true)
    }

    private func location(for release: ResourceRelease) -> (folder: URL, direct: Bool)? {
        let files = FileManager.default
        let folder = root.appendingPathComponent(release.directory, isDirectory: true)
        if files.isReadableFile(atPath: folder.appendingPathComponent("prepare-ready.txt").path),
           files.isReadableFile(atPath: folder.appendingPathComponent(release.database).path) {
            return (folder, release.id == "radio")
        }
        if release.id == "radio", files.isReadableFile(atPath: localData.appendingPathComponent(release.database).path) {
            return (localData, true)
        }
        guard let legacyDirectory else { return nil }
        let database = release.id == "radio" ? "radio/tracks.sqlite" : release.database
        for parent in [root, localData] {
            let legacy = parent.appendingPathComponent(legacyDirectory, isDirectory: true)
            if files.isReadableFile(atPath: legacy.appendingPathComponent("prepare-ready.txt").path),
               files.isReadableFile(atPath: legacy.appendingPathComponent(database).path) {
                return (legacy, false)
            }
        }
        return nil
    }

    @discardableResult private func refreshSource() -> Bool {
        do {
            try writeActiveManifest()
            configurationError = nil
            return true
        } catch {
            configurationError = error.localizedDescription
            return false
        }
    }

    private func writeActiveManifest() throws {
        let selected = releases.filter(isEnabled).compactMap { release in
            location(for: release).map { (release: release, folder: $0.folder, direct: $0.direct) }
        }
        guard !selected.isEmpty else {
            sourceURL = nil
            return
        }
        if selected.count == 1, let radio = selected.first, radio.direct {
            sourceURL = radio.folder.appendingPathComponent(radio.release.database)
            return
        }

        let upstream = recipes["resources"] as? [[String: Any]] ?? []
        let rows = try selected.map { item -> [String: Any] in
            let template = item.direct ? recipes["directRadio"] as? [String: Any] :
                upstream.first { ($0["id"] as? String) == item.release.channel }
            guard var row = template else {
                throw CocoaError(.fileReadCorruptFile, userInfo: [NSLocalizedDescriptionKey: ui("resource.missingConfig", item.release.title)])
            }
            for key in ["database", "index", "track_index", "templates", "spectral_templates",
                        "config", "conversations", "police_metadata"] {
                if let path = row[key] as? String { row[key] = item.folder.appendingPathComponent(path).path }
            }
            if let subtitles = row["subtitles"] as? [String: String] {
                row["subtitles"] = subtitles.mapValues { item.folder.appendingPathComponent($0).path }
            }
            return row
        }
        let manifest = root.appendingPathComponent("active-resources.json")
        let data = try JSONSerialization.data(withJSONObject: ["version": 1, "resources": rows], options: [.sortedKeys])
        try FileManager.default.createDirectory(at: root, withIntermediateDirectories: true)
        try data.write(to: manifest, options: .atomic)
        sourceURL = manifest
    }

    func start(_ release: ResourceRelease) {
        guard !active, !installed(release) else { return }
        if currentID != release.id || phase != .paused { downloadSource = 0 }
        currentID = release.id
        progress = 0
        message = ""
        transferFailure = nil
        do {
            let archive = archiveURL(release)
            try FileManager.default.createDirectory(at: archive.deletingLastPathComponent(), withIntermediateDirectories: true)
            let size = (try? archive.resourceValues(forKeys: [.fileSizeKey]).fileSize) ?? 0
            let hasArchive = Int64(size) == release.pack.bytes
            let disk = try root.resourceValues(forKeys: [.volumeAvailableCapacityForImportantUsageKey])
            let required = release.workingBytes + (hasArchive ? 0 : release.pack.bytes)
            if let free = disk.volumeAvailableCapacityForImportantUsage, free < required {
                fail(ui("resource.spaceRequired", ByteCountFormatter.string(fromByteCount: required, countStyle: .file)))
                return
            }
            if hasArchive {
                prepare(release)
                return
            }
            download(release)
        } catch {
            fail(error.localizedDescription)
        }
    }

    private func download(_ release: ResourceRelease) {
        progress = 0
        transferFailure = nil
        phase = .downloading
        message = ui(downloadSource == 0 ? "resource.downloading" : "resource.downloadingMirror")
        if let resume = try? Data(contentsOf: resumeURL(release, source: downloadSource)) {
            task = session.downloadTask(withResumeData: resume)
        } else {
            task = session.downloadTask(with: release.downloadURLs[downloadSource])
        }
        task?.resume()
    }

    private func tryMirror(_ release: ResourceRelease) -> Bool {
        guard downloadSource + 1 < release.downloadURLs.count else { return false }
        downloadSource += 1
        download(release)
        return true
    }

    func pause() {
        guard phase == .downloading, let task, let current else { return }
        self.task = nil
        message = ui("resource.pausing")
        let saved = resumeURL(current, source: downloadSource)
        task.cancel { [weak self] resume in
            if let resume { try? resume.write(to: saved, options: .atomic) }
            DispatchQueue.main.async {
                self?.phase = .paused
                self?.message = ui("resource.paused")
            }
        }
    }

    private func archiveURL(_ release: ResourceRelease) -> URL {
        root.appendingPathComponent("Downloads/\(release.id)", isDirectory: true)
            .appendingPathComponent(release.pack.filename)
    }

    private func resumeURL(_ release: ResourceRelease, source: Int) -> URL {
        archiveURL(release).appendingPathExtension(source == 0 ? "resume" : "mirror-\(source).resume")
    }

    func urlSession(_ session: URLSession, downloadTask: URLSessionDownloadTask, didWriteData bytesWritten: Int64,
                    totalBytesWritten: Int64, totalBytesExpectedToWrite: Int64) {
        guard downloadTask === task, let current else { return }
        progress = min(totalBytesWritten, current.pack.bytes)
    }

    func urlSession(_ session: URLSession, downloadTask: URLSessionDownloadTask,
                    didFinishDownloadingTo location: URL) {
        guard downloadTask === task, let current else { return }
        do {
            if let response = downloadTask.response as? HTTPURLResponse, !(200..<300).contains(response.statusCode) {
                transferFailure = (ui("resource.httpError", response.statusCode), true)
                return
            }
            let values = try location.resourceValues(forKeys: [.fileSizeKey])
            guard Int64(values.fileSize ?? 0) == current.pack.bytes else {
                transferFailure = (ui("resource.incomplete"), true)
                return
            }
            let destination = archiveURL(current)
            if FileManager.default.fileExists(atPath: destination.path) {
                _ = try FileManager.default.replaceItemAt(destination, withItemAt: location)
            } else {
                try FileManager.default.moveItem(at: location, to: destination)
            }
        } catch {
            transferFailure = (error.localizedDescription, false)
        }
    }

    func urlSession(_ session: URLSession, task finished: URLSessionTask, didCompleteWithError error: Error?) {
        guard finished === task, let current else { return }
        task = nil
        let saved = resumeURL(current, source: downloadSource)
        if let error = error as NSError? {
            if let resume = error.userInfo[NSURLSessionDownloadTaskResumeData] as? Data {
                try? resume.write(to: saved, options: .atomic)
            } else {
                try? FileManager.default.removeItem(at: saved)
            }
            if !tryMirror(current) { fail(error.localizedDescription) }
        } else {
            try? FileManager.default.removeItem(at: saved)
            if let failure = transferFailure {
                if !failure.retryable || !tryMirror(current) { fail(failure.message) }
            } else {
                prepare(current)
            }
        }
    }

    private func prepare(_ release: ResourceRelease) {
        phase = .installing
        message = ui("resource.verifying")
        progress = release.pack.bytes
        output.removeAll()
        #if arch(arm64)
        let arch = "arm64"
        #else
        let arch = "x86_64"
        #endif
        let process = Process()
        process.executableURL = Bundle.main.resourceURL!.appendingPathComponent("Runtime/\(arch)/bin/python3.12")
        process.arguments = ["-E", "-B", "-s", "-u", worker.appendingPathComponent("install_resources.py").path,
                             archiveURL(release).deletingLastPathComponent().path, root.path, "--profile", release.id]
        var environment = ProcessInfo.processInfo.environment
        environment["VICESUB_UI_LANGUAGE"] = ViceSubLanguage()
        process.environment = environment
        let pipe = Pipe()
        process.standardOutput = pipe
        process.standardError = pipe
        pipe.fileHandleForReading.readabilityHandler = { [weak self, weak process] handle in
            let data = handle.availableData
            if data.isEmpty { handle.readabilityHandler = nil }
            DispatchQueue.main.async {
                if let process, self?.installer === process { self?.readInstaller(data, release: release) }
            }
        }
        do {
            try process.run()
            installer = process
        } catch {
            pipe.fileHandleForReading.readabilityHandler = nil
            fail(error.localizedDescription)
        }
    }

    private func readInstaller(_ chunk: Data, release: ResourceRelease) {
        if chunk.isEmpty {
            installer = nil
            guard installed(release) else { fail(ui("resource.installInterrupted")); return }
            try? FileManager.default.removeItem(at: archiveURL(release))
            for source in release.downloadURLs.indices {
                try? FileManager.default.removeItem(at: resumeURL(release, source: source))
            }
            _ = setEnabled(true, for: release)
            phase = .idle
            currentID = nil
            message = ""
            return
        }
        output.append(chunk)
        while let newline = output.firstIndex(of: 10) {
            let line = Data(output[..<newline])
            output.removeSubrange(...newline)
            guard let json = (try? JSONSerialization.jsonObject(with: line)) as? [String: String] else { continue }
            switch json["phase"] {
            case "verifying": message = ui("resource.verifying")
            case "extracting": message = ui("resource.extracting")
            case "preparing": message = ui("resource.preparing")
            case "invalid_archive":
                try? FileManager.default.removeItem(at: archiveURL(release))
                if tryMirror(release) {
                    installer = nil
                    return
                }
            case "error":
                installer = nil
                fail(json["message"] ?? ui("resource.installFailure"))
            default: break
            }
        }
    }

    private func fail(_ message: String) {
        phase = .failed
        self.message = message
    }
}

struct ResourceDownloadView: View {
    @ObservedObject var downloads: ResourceDownloads
    let usingCustomSource: Bool
    let activate: () -> Void
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        VStack(alignment: .leading, spacing: 15) {
            HStack {
                Text(ui("resource.title")).font(.title2.bold())
                Spacer()
                Button { dismiss() } label: { Image(systemName: "xmark").padding(4) }
                    .accessibilityLabel(ui("resource.close"))
            }

            VStack(spacing: 0) {
                ForEach(downloads.releases) { release in
                    if release.id != downloads.releases.first?.id { Divider().padding(.leading, 45) }
                    resourceRow(release)
                }
            }
            .padding(.horizontal, 12)
            .background(Color.primary.opacity(0.05), in: RoundedRectangle(cornerRadius: 12))

            HStack {
                if let error = downloads.configurationError {
                    Text(error).foregroundStyle(.red).textSelection(.enabled)
                } else {
                    Text(summary)
                        .foregroundStyle(.secondary)
                }
                Spacer()
                if usingCustomSource, downloads.sourceURL != nil {
                    Button(ui("resource.useEnabled"), action: activate)
                }
            }
            .font(.callout)
        }
        .padding(23)
        .frame(width: 500)
    }

    private var summary: String {
        if downloads.enabledCount > 0 { return ui("resource.enabledCount", downloads.enabledCount) }
        return downloads.hasInstalledResources ? ui("resource.none") : ui("resource.choose")
    }

    private func resourceRow(_ release: ResourceRelease) -> some View {
        let current = downloads.currentID == release.id
        let installed = downloads.installed(release)
        return VStack(alignment: .leading, spacing: 7) {
            HStack(spacing: 11) {
                Image(systemName: release.icon).frame(width: 21)
                    .font(.system(size: 16, weight: .medium)).foregroundStyle(.secondary)
                    .accessibilityHidden(true)
                VStack(alignment: .leading, spacing: 3) {
                    Text(release.title).font(.system(size: 13, weight: .semibold))
                    HStack(spacing: 7) {
                        Text(installed ? ui("resource.installed") : release.downloadSize)
                        if release.id == "police", !installed { Text(ui("resource.policeSpace")) }
                        Link(ui("resource.source"), destination: release.releaseURL)
                            .accessibilityLabel(ui("resource.sourceOf", release.title))
                    }
                    .font(.system(size: 11))
                    .foregroundStyle(.secondary)
                }
                Spacer(minLength: 15)
                if installed {
                    Toggle(release.title, isOn: Binding(get: { downloads.isEnabled(release) }, set: { enabled in
                        if downloads.setEnabled(enabled, for: release), downloads.sourceURL != nil { activate() }
                    }))
                    .toggleStyle(.switch)
                    .controlSize(.small)
                    .labelsHidden()
                    .accessibilityLabel(ui("resource.enableItem", release.title))
                } else if current, downloads.phase == .installing {
                    ProgressView().controlSize(.small).accessibilityLabel(ui("resource.installingItem", release.title))
                } else if current, downloads.phase == .downloading {
                    Button(ui("resource.pause")) { downloads.pause() }
                        .accessibilityLabel(ui("resource.pauseItem", release.title))
                } else {
                    let action = current && downloads.phase == .paused ? "resume" :
                        current && downloads.phase == .failed ? "retry" : "download"
                    Button(ui("resource." + action)) { downloads.start(release) }
                        .disabled(downloads.active)
                        .accessibilityLabel(ui("resource." + action + "Item", release.title))
                }
            }
            if current, downloads.phase != .idle {
                if downloads.phase == .downloading {
                    ProgressView(value: Double(downloads.progress), total: Double(release.pack.bytes))
                        .accessibilityLabel(ui("resource.downloadProgress", release.title))
                }
                if !downloads.message.isEmpty {
                    Text(downloads.message).font(.caption)
                        .foregroundStyle(downloads.phase == .failed ? .red : .secondary)
                        .textSelection(.enabled)
                }
            }
        }
        .padding(.vertical, 12)
    }
}
