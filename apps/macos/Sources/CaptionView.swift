import AppKit
import Darwin
import SwiftUI

func ui(_ key: String, _ arguments: CVarArg...) -> String {
    let format = ViceSubLocalized(key)
    if arguments.isEmpty { return format }
    return String(format: format, locale: Locale(identifier: ViceSubLanguage()), arguments: arguments)
}

@main
struct ViceSub: App {
    @StateObject private var model = CaptionModel()
    @StateObject private var downloads = ResourceDownloads()
    @AppStorage("interfaceLanguage") private var interfaceLanguage = "system"

    init() { signal(SIGPIPE, SIG_IGN) }

    var body: some Scene {
        Window(ui("app.name"), id: "captions") {
            CaptionView(model: model, downloads: downloads, interfaceLanguage: $interfaceLanguage)
                .environment(\.locale, Locale(identifier: ViceSubLanguage()))
                .frame(minWidth: 680, minHeight: 460)
                .onDisappear { model.web.stop(); model.station.stop() }
        }
        .defaultSize(width: 940, height: 610)
        .windowResizability(.contentMinSize)
        .commands { CommandGroup(replacing: .newItem) {} }
    }
}

enum SubtitleMode: String {
    case chinese, bilingual, english
}

struct CaptionLine {
    let primary: String
    let secondary: String
    let source: String
    let title: String
    let isLyric: Bool

    init?(_ payload: [String: Any], mode: SubtitleMode, titleOverride: String? = nil) {
        let translated = (payload["translated_text"] as? String ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        let original = (payload["source_text"] as? String ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        switch mode {
        case .chinese: (primary, secondary) = (translated, "")
        case .english: (primary, secondary) = (original, "")
        case .bilingual:
            primary = translated.isEmpty ? original : translated
            secondary = !translated.isEmpty && original != translated ? original : ""
        }
        guard !primary.isEmpty else { return nil }
        let channel = payload["channel"] as? String ?? ""
        let kind = payload["source_kind"] as? String ?? channel
        source = channelName(kind.isEmpty ? channel : kind)
        title = titleOverride ?? payload["title"] as? String ?? ""
        isLyric = channel == "music" || kind == "music"
    }

    func heading(showingSong: Bool) -> String {
        if isLyric && showingSong { return ui("playback.lyrics") }
        return [source, title].filter { !$0.isEmpty }.joined(separator: "  ·  ")
    }
}

struct PlayingSong {
    let title: String
    let artist: String
    let id: String
    let reacquiring: Bool

    init?(_ payload: [String: Any]) {
        let title = (payload["title"] as? String ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        guard !title.isEmpty else { return nil }
        self.title = title
        artist = (payload["artist"] as? String ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        id = (payload["id"] as? String) ?? [title, artist].joined(separator: "\n")
        reacquiring = payload["reacquiring"] as? Bool ?? false
    }
}

private func channelName(_ channel: String) -> String {
    switch channel {
    case "radio": return ui("channel.radio")
    case "podcast": return ui("channel.podcast")
    case "music": return ui("channel.music")
    case "npc": return ui("resource.npc")
    case "police", "police_unified": return ui("resource.police")
    default: return ""
    }
}

struct ReaderStatus {
    let title: String
    let detail: String
    let icon: String
    var warning = false
    var confirmed = false
}

final class CaptionModel: ObservableObject {
    let station = RadioStation()
    let web: WebCompanion

    init() {
        web = WebCompanion(station: station)
        station.onChange = { [weak self] in
            self?.web.publishStation()
            self?.objectWillChange.send()
        }
    }
    var active: Bool { station.phase == .listening }
    var matched: Bool { active && station.state?["state"] as? String == "LOCKED" }

    func lines(for mode: SubtitleMode) -> [CaptionLine] {
        guard active, let current = station.state else { return [] }
        let cues = current["captions"] as? [[String: Any]] ?? [current]
        let title = station.source == .example ? ui("example.station") : nil
        return cues.compactMap { CaptionLine($0, mode: mode, titleOverride: title) }
    }

    var nowPlaying: PlayingSong? {
        guard active, let payload = station.state?["now_playing"] as? [String: Any] else { return nil }
        return PlayingSong(payload)
    }

    var radioMatch: String? {
        guard active, let match = station.state?["radio_match"] as? String, !match.isEmpty else { return nil }
        return match
    }

    func status(hasLines: Bool) -> ReaderStatus {
        switch station.phase {
        case .idle:
            let detail = station.database == nil ? ui("status.noResources") : ui("status.readyDetail")
            return .init(title: ui("status.idle"), detail: detail, icon: "circle")
        case .permission: return .init(title: ui("status.permission"), detail: ui("status.permissionDetail"), icon: "mic")
        case .loading:
            let loaded = (station.resourceStatus?["loaded_channels"] as? [String] ?? []).count
            let pending = (station.resourceStatus?["loading_channels"] as? [String] ?? []).count
            return .init(title: ui("status.loading"),
                         detail: pending > 0 ? ui("status.loadingCount", loaded, pending) : ui("status.loadingDetail"),
                         icon: "clock")
        case .listening where hasLines || nowPlaying?.reacquiring == false:
            return .init(title: ui("status.matched"), detail: inputLabel, icon: "checkmark.circle.fill", confirmed: true)
        case .listening where matched:
            return .init(title: ui("status.waiting"), detail: inputLabel, icon: "pause.circle", confirmed: true)
        case .listening:
            let quiet = (station.state?["elapsed"] as? Double ?? 0) > 3
                && station.recentLevels.suffix(16).allSatisfy { $0.doubleValue < -55 }
            return .init(title: quiet ? ui("status.quiet") : ui("status.listening"), detail: inputLabel, icon: "waveform", warning: quiet)
        case .ended: return .init(title: ui("status.ended"), detail: ui("status.endedDetail"), icon: "checkmark.circle")
        case .failed: return .init(title: ui("status.failed"), detail: station.problem ?? ui("status.failedDetail"),
                                   icon: "exclamationmark.triangle.fill", warning: true)
        @unknown default: return .init(title: ui("status.idle"), detail: "", icon: "circle")
        }
    }

    func libraryLabel(enabledCount: Int) -> String {
        if station.database?.pathExtension.lowercased() == "json" {
            let loaded = (station.resourceStatus?["loaded_channels"] as? [String] ?? []).count
            if loaded > 0 { return ui("library.loaded", loaded) }
            return station.usingCustomResource ? ui("library.custom") : ui("library.enabled", enabledCount)
        }
        if let tracks = station.tracks, station.source != .example { return ui("library.tracks", tracks.intValue) }
        return station.database == nil ? ui("library.none") : ui("library.enabled", 1)
    }

    var issues: [String] {
        (station.resourceStatus?["issues"] as? [[String: Any]] ?? []).compactMap { row in
            guard let channel = row["channel"] as? String else { return nil }
            let title = channelName(channel)
            return title.isEmpty ? channel : title
        }
    }

    private var inputLabel: String {
        switch station.source {
        case .microphone: return ui("input.microphone")
        case .recording: return ui("input.recording")
        case .example: return ui("input.example")
        default: return ""
        }
    }
}

private let ink = Color(red: 0.14, green: 0.17, blue: 0.26)
private let paper = Color(red: 0.95, green: 0.95, blue: 0.98)
private let slate = Color(red: 0.10, green: 0.13, blue: 0.21)
private let musicSurface = Color(red: 0.09, green: 0.19, blue: 0.22)
private let muted = Color(red: 0.34, green: 0.38, blue: 0.48)
private let soft = Color(red: 0.75, green: 0.81, blue: 0.89)
private let mint = Color(red: 0.61, green: 0.88, blue: 0.77)
private let green = Color(red: 0.15, green: 0.45, blue: 0.35)
private let amber = Color(red: 0.68, green: 0.43, blue: 0.10)
private let rule = Color(red: 0.83, green: 0.85, blue: 0.90)

private struct MatchSignal: View {
    let id: String
    let icon: String
    let tint: Color
    let diameter: CGFloat

    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var expanded = false

    var body: some View {
        ZStack {
            Circle().fill(tint.opacity(0.17))
            if !reduceMotion {
                Circle().strokeBorder(tint, lineWidth: 1.5)
                    .scaleEffect(expanded ? 1.95 : 0.85)
                    .opacity(expanded ? 0 : 0.8)
            }
            Image(systemName: icon)
                .font(.system(size: diameter * 0.57, weight: .semibold))
                .foregroundStyle(tint)
        }
        .frame(width: diameter, height: diameter)
        .accessibilityHidden(true)
        .task(id: id) {
            guard !reduceMotion else { return }
            expanded = false
            try? await Task.sleep(nanoseconds: 20_000_000)
            guard !Task.isCancelled else { return }
            withAnimation(.easeOut(duration: 0.8)) { expanded = true }
        }
    }
}

private struct TrackArtwork: View {
    let id: String
    let size: CGFloat

    var body: some View {
        let colorIndex = id.utf8.reduce(0) { ($0 * 17 + Int($1)) % 200 }
        let base = Color(hue: Double(colorIndex) / 200, saturation: 0.68, brightness: 0.75)
        return ZStack {
            RoundedRectangle(cornerRadius: 13)
                .fill(LinearGradient(colors: [base, musicSurface], startPoint: .topLeading, endPoint: .bottomTrailing))
            ForEach([0.87, 0.69, 0.52], id: \.self) { fraction in
                Circle().strokeBorder(.white.opacity(0.22), lineWidth: 1)
                    .frame(width: size * fraction, height: size * fraction)
            }
            Circle().fill(slate.opacity(0.9)).frame(width: size * 0.36, height: size * 0.36)
            Image(systemName: "music.note")
                .font(.system(size: size * 0.17, weight: .semibold))
                .foregroundStyle(.white)
        }
        .frame(width: size, height: size)
        .accessibilityHidden(true)
    }
}

struct CaptionView: View {
    @ObservedObject var model: CaptionModel
    @ObservedObject var downloads: ResourceDownloads
    @Binding var interfaceLanguage: String
    @AppStorage("subtitleMode") private var subtitlePreference = ""
    @AppStorage("captionSize") private var captionSize = 1
    @State private var fullScreen = false
    @State private var showingResources = false
    @State private var showingWeb = false

    private var station: RadioStation { model.station }
    private var subtitleMode: Binding<SubtitleMode> {
        Binding {
            if let mode = SubtitleMode(rawValue: subtitlePreference) { return mode }
            if let legacy = UserDefaults.standard.object(forKey: "showOriginal") as? Bool {
                return legacy ? .bilingual : .chinese
            }
            return ViceSubLanguage() == "en" ? .english : .bilingual
        } set: { subtitlePreference = $0.rawValue }
    }
    private var secondaryInk: Color { fullScreen ? soft : muted }
    private var readingScale: CGFloat { [0.8, 1.0, 1.15, 1.32][min(3, max(0, captionSize))] }
    private var primarySize: CGFloat { (fullScreen ? 58 : 40) * readingScale }
    private var needsResources: Bool {
        !station.busy && station.database == nil && downloads.sourceURL == nil && !downloads.releases.isEmpty
    }
    private var readerWindow: NSWindow? {
        NSApp.windows.first(where: { $0.identifier?.rawValue == "captions" }) ?? NSApp.mainWindow
    }

    var body: some View {
        let song = model.nowPlaying
        let lines = model.lines(for: subtitleMode.wrappedValue)
        return VStack(spacing: fullScreen ? 12 : 11) {
            masthead
            if let song { nowPlayingPanel(song) }
            captionStage(lines.prefix(3), showingSong: song != nil)
            statusBar(hasLines: !lines.isEmpty)
            if !fullScreen { controls }
        }
        .padding(.horizontal, fullScreen ? 34 : 25)
        .padding(.vertical, fullScreen ? 18 : 21)
        .foregroundStyle(fullScreen ? Color.white : ink)
        .background(fullScreen ? slate : paper)
        .preferredColorScheme(fullScreen ? .dark : .light)
        .onAppear {
            fullScreen = readerWindow?.styleMask.contains(.fullScreen) == true
            readerWindow?.title = ui("app.name")
            station.applyManagedResources(downloads.sourceURL, activate: false)
        }
        .onChange(of: interfaceLanguage) { _ in readerWindow?.title = ui("app.name") }
        .onChange(of: downloads.sourceURL) { url in station.applyManagedResources(url, activate: false) }
        .onChange(of: station.busy) { busy in
            if !busy { station.applyManagedResources(downloads.sourceURL, activate: false) }
        }
        .onReceive(NotificationCenter.default.publisher(for: NSWindow.didEnterFullScreenNotification)) { note in
            if (note.object as? NSWindow) === readerWindow { fullScreen = true }
        }
        .onReceive(NotificationCenter.default.publisher(for: NSWindow.didExitFullScreenNotification)) { note in
            if (note.object as? NSWindow) === readerWindow { fullScreen = false }
        }
        .onExitCommand {
            if fullScreen { toggleFullScreen() }
            else if station.busy { station.stop() }
        }
        .sheet(isPresented: $showingResources) {
            ResourceDownloadView(downloads: downloads, usingCustomSource: station.usingCustomResource) {
                station.applyManagedResources(downloads.sourceURL, activate: true)
            }
        }
    }

    private var masthead: some View {
        HStack(spacing: 12) {
            Image(systemName: "waveform")
                .font(.system(size: 20, weight: .medium))
                .foregroundStyle(mint)
                .frame(width: 40, height: 40)
                .background(fullScreen ? Color.white.opacity(0.10) : slate, in: RoundedRectangle(cornerRadius: 10))
                .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 2) {
                Text(ui("app.name")).font(.system(size: fullScreen ? 20 : 25, weight: .semibold))
                Text(ui("app.description")).font(.system(size: 11, weight: .medium)).foregroundStyle(secondaryInk)
            }
            Spacer()
            if fullScreen { listeningButton }
            Menu {
                Picker(ui("settings.subtitles"), selection: subtitleMode) {
                    Text(ui("subtitles.chinese")).tag(SubtitleMode.chinese)
                    Text(ui("subtitles.bilingual")).tag(SubtitleMode.bilingual)
                    Text(ui("language.english")).tag(SubtitleMode.english)
                }
                Picker(ui("settings.size"), selection: $captionSize) {
                    Text(ui("settings.small")).tag(0)
                    Text(ui("settings.standard")).tag(1)
                    Text(ui("settings.large")).tag(2)
                    Text(ui("settings.distance")).tag(3)
                }
                Divider()
                Picker(ui("settings.interface"), selection: $interfaceLanguage) {
                    Text(ui("language.system")).tag("system")
                    Text(ui("language.chinese")).tag("zh-Hans")
                    Text(ui("language.english")).tag("en")
                }
            } label: {
                Label(ui("settings.reading"), systemImage: "slider.horizontal.3")
            }
            .menuStyle(.borderlessButton)
            .fixedSize()
            Button { toggleFullScreen() } label: {
                Label(fullScreen ? ui("window.exitFullScreen") : ui("window.fullScreen"),
                      systemImage: fullScreen ? "arrow.down.right.and.arrow.up.left" : "arrow.up.left.and.arrow.down.right")
            }
            .keyboardShortcut("f", modifiers: [.control, .command])
        }
    }

    private func nowPlayingPanel(_ song: PlayingSong) -> some View {
        let titleSize = (fullScreen ? 44 : 34) * readingScale
        let artistSize = (fullScreen ? 26 : 19) * readingScale
        return HStack(alignment: .center, spacing: fullScreen ? 20 : 15) {
            TrackArtwork(id: song.id, size: fullScreen ? 110 : 80)
            VStack(alignment: .leading, spacing: 3) {
                Text(ui(song.reacquiring ? "playback.verifyingSong" : "playback.nowPlaying"))
                    .font(.system(size: fullScreen ? 15 : 12, weight: .medium))
                    .foregroundStyle(mint)
                Text(song.title)
                    .font(.system(size: titleSize, weight: .semibold))
                    .foregroundStyle(.white)
                    .lineLimit(1)
                    .minimumScaleFactor(0.7)
                if !song.artist.isEmpty {
                    Text(song.artist)
                        .font(.system(size: artistSize, weight: .medium))
                        .foregroundStyle(soft)
                        .lineLimit(1)
                        .minimumScaleFactor(0.75)
                }
            }
            Spacer(minLength: 0)
            MatchSignal(id: song.id, icon: "waveform", tint: mint, diameter: fullScreen ? 31 : 24)
                .padding(.trailing, 5)
        }
        .padding(.horizontal, fullScreen ? 24 : 19)
        .padding(.vertical, fullScreen ? 13 : 10)
        .background(musicSurface, in: RoundedRectangle(cornerRadius: 12))
        .help([song.title, song.artist].filter { !$0.isEmpty }.joined(separator: " — "))
        .accessibilityElement(children: .combine)
        .accessibilityIdentifier("now-playing")
    }

    private func captionStage(_ lines: ArraySlice<CaptionLine>, showingSong: Bool) -> some View {
        Group {
            if needsResources {
                resourceGuide
            } else {
                ViewThatFits(in: .vertical) {
                    if lines.count > 2 {
                        captionStack(lines, showingSong: showingSong)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    if lines.count > 1 {
                        captionStack(lines.prefix(2), showingSong: showingSong)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    captionStack(lines.prefix(1), showingSong: showingSong)
                }
            }
        }
        .frame(maxWidth: fullScreen ? 1340 : .infinity, alignment: .leading)
        .padding(.horizontal, fullScreen ? 30 : 24)
        .padding(.vertical, fullScreen ? 20 : 12)
        .frame(maxWidth: .infinity, minHeight: 120, maxHeight: .infinity)
        .background(slate, in: RoundedRectangle(cornerRadius: fullScreen ? 0 : 15))
        .accessibilityIdentifier("caption-stage")
    }

    private var resourceGuide: some View {
        let installed = downloads.hasInstalledResources
        return VStack(alignment: .leading, spacing: 12) {
            Image(systemName: "tray.and.arrow.down")
                .font(.title2.weight(.semibold))
                .foregroundStyle(mint)
                .accessibilityHidden(true)
            Text(ui(installed ? "onboarding.enableTitle" : "onboarding.downloadTitle"))
                .font(.title.bold())
                .foregroundStyle(.white)
                .accessibilityAddTraits(.isHeader)
            Text(ui(installed ? "onboarding.enableDetail" : "onboarding.downloadDetail"))
                .font(.body)
                .foregroundStyle(soft)
                .fixedSize(horizontal: false, vertical: true)
                .frame(maxWidth: 430, alignment: .leading)
            HStack(spacing: 10) {
                Button(ui("onboarding.chooseResources")) { showingResources = true }
                    .buttonStyle(.borderedProminent)
                    .tint(green)
                Button(ui("playback.demo")) { station.playExample() }
                    .buttonStyle(.bordered)
                    .tint(.white)
            }
            .controlSize(.large)
            .padding(.top, 4)
        }
        .padding(.horizontal, 16)
        .frame(maxWidth: .infinity, alignment: .leading)
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("resource-onboarding")
    }

    private func captionStack(_ lines: ArraySlice<CaptionLine>, showingSong: Bool) -> some View {
        VStack(alignment: .leading, spacing: fullScreen ? 20 : 14) {
            ForEach(Array(lines.enumerated()), id: \.offset) { index, line in
                captionLine(line, size: index == 0 ? primarySize : primarySize * 0.62, showingSong: showingSong)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    private func captionLine(_ line: CaptionLine, size: CGFloat, showingSong: Bool) -> some View {
        let heading = line.heading(showingSong: showingSong)
        return VStack(alignment: .leading, spacing: fullScreen ? 7 : 5) {
            if !heading.isEmpty {
                Text(heading)
                    .font(.system(size: (fullScreen ? 16 : 13) * readingScale, weight: .medium))
                    .foregroundStyle(mint)
                    .lineLimit(1)
                    .help(heading)
            }
            Text(line.primary)
                .font(.system(size: size, weight: .semibold))
                .foregroundStyle(.white)
                .lineLimit(3)
                .minimumScaleFactor(0.7)
                .layoutPriority(1)
            if !line.secondary.isEmpty {
                Text(line.secondary)
                    .font(.system(size: max(fullScreen ? 18 : 15, size * 0.45)))
                    .foregroundStyle(soft)
                    .lineLimit(2)
                    .minimumScaleFactor(0.78)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .accessibilityElement(children: .combine)
    }

    private func statusBar(hasLines: Bool) -> some View {
        let display = model.status(hasLines: hasLines)
        let tint = display.warning ? (fullScreen ? Color.orange : amber) :
            display.confirmed ? (fullScreen ? mint : green) : secondaryInk
        return HStack(spacing: 13) {
            Label(display.title, systemImage: display.icon)
                .font(.system(size: fullScreen ? 15 : 12, weight: .semibold))
                .foregroundStyle(tint)
                .padding(.horizontal, 9)
                .padding(.vertical, 5)
                .background(tint.opacity(0.11), in: Capsule())
                .layoutPriority(1)
                .accessibilityIdentifier("recognition-status")
            if !needsResources || display.warning {
                Text(display.detail)
                    .font(.system(size: fullScreen ? 13 : 11))
                    .foregroundStyle(secondaryInk)
                    .lineLimit(1)
                    .help(display.detail)
            }
            Spacer(minLength: 7)
            if let radio = model.radioMatch {
                HStack(spacing: 8) {
                    MatchSignal(id: radio, icon: "antenna.radiowaves.left.and.right",
                                tint: fullScreen ? mint : green, diameter: fullScreen ? 28 : 22)
                    Text(ui("playback.radioMatched"))
                        .font(.system(size: fullScreen ? 16 : 13, weight: .semibold))
                        .foregroundStyle(fullScreen ? mint : green)
                        .lineLimit(1)
                }
                .layoutPriority(1)
            }
            if !model.issues.isEmpty {
                Text(ui("status.resourcesUnavailable", model.issues.joined(separator: ui("list.separator"))))
                    .font(.system(size: 11))
                    .foregroundStyle(fullScreen ? Color.orange : amber)
                    .lineLimit(1)
            }
            if model.active {
                signalMeter.frame(width: fullScreen ? 65 : 105, height: 15)
            }
            if !fullScreen, let duration = station.state?["match_ms"] as? Double, duration > 0 {
                Text(String(format: "%.0f ms", duration)).monospacedDigit()
                    .font(.system(size: 11)).foregroundStyle(secondaryInk).help(ui("status.latency"))
            }
        }
        .padding(.horizontal, 11).padding(.vertical, 6)
        .frame(minHeight: 39)
        .background(fullScreen ? Color.white.opacity(0.05) : Color.white, in: RoundedRectangle(cornerRadius: 8))
    }

    private var signalMeter: some View {
        Canvas { context, size in
            let levels = Array(station.recentLevels.suffix(14))
            let step = size.width / 14
            for index in 0..<14 {
                let levelIndex = index + levels.count - 14
                let value = levelIndex >= 0 ? levels[levelIndex].doubleValue : -100
                let fraction = min(1, max(0, (value + 65) / 62))
                let height = 2 + (size.height - 2) * fraction
                let block = CGRect(x: Double(index) * step, y: size.height - height, width: step - 2, height: height)
                context.fill(Path(roundedRect: block, cornerRadius: 1.5),
                             with: .color(fraction > 0 ? (fullScreen ? mint : green) : rule.opacity(0.65)))
            }
        }
        .accessibilityLabel(ui("status.inputLevel"))
        .accessibilityValue(String(format: "%.0f dBFS", station.state?["level_db"] as? Double ?? -100))
    }

    private var controls: some View {
        HStack(spacing: 9) {
            Button { showingWeb.toggle() } label: { Label(ui("web.button"), systemImage: "globe") }
                .popover(isPresented: $showingWeb, arrowEdge: .bottom) {
                    WebCompanionView(web: model.web)
                }
                .onDisappear { showingWeb = false }
            Button { showingResources = true } label: {
                Label(downloads.active ? ui("resource.working") : ui("resource.manage"), systemImage: "tray.and.arrow.down")
            }
                .disabled(station.busy)
            Menu {
                Button(ui("file.chooseLibraryMenu")) { station.chooseDatabase() }
                Button(ui("playback.demo")) { station.playExample() }
            } label: { Image(systemName: "ellipsis.circle") }
                .menuStyle(.borderlessButton).fixedSize()
                .accessibilityLabel(ui("actions.more"))
                .disabled(station.busy)
            Button { station.replayRecording() } label: { Label(ui("playback.replay"), systemImage: "play.rectangle") }
                .disabled(station.busy || station.database == nil)
            Spacer()
            Text(model.libraryLabel(enabledCount: downloads.enabledCount)).font(.system(size: 11)).foregroundStyle(muted).lineLimit(1)
                .help(station.database?.path ?? ui("resource.downloadHint"))
            listeningButton
        }
        .controlSize(.large)
    }

    private var listeningButton: some View {
        Button {
            if station.busy { station.stop() } else { station.beginListening() }
        } label: {
            Label(station.busy ? ui("playback.stop") : ui("playback.listen"), systemImage: station.busy ? "stop.fill" : "mic.fill")
        }
        .buttonStyle(.borderedProminent)
        .tint(fullScreen ? green : slate)
        .disabled(!station.busy && station.database == nil)
    }

    private func toggleFullScreen() {
        readerWindow?.toggleFullScreen(nil)
    }
}
