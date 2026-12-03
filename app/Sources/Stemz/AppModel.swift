import AppKit
import AVFoundation
import StemzCore
import Foundation
import Observation

struct ModelInfo: Identifiable, Hashable {
    var id: String { name }
    var name: String
    var notes: String
    var installed: Bool
    var isDefault: Bool
    var sizeMB: Int
    var licenceStatus: String
    var weightsLicense: String
}

struct JobState {
    var title: String
    var stage: String = ""
    var message: String = ""
    var fraction: Double?
    var warnings: [String] = []
}

struct ExportOptions {
    enum Mode: String, CaseIterable, Identifiable { case mix, stems; var id: String { rawValue } }
    var mode: Mode = .mix
    var format = "wav"
    var sampleRate = 48_000
    var muxVideo = false
    var useRange = false
    var start = 0.0
    var end = 0.0
    var destination: URL?
}

enum Workspace: String, CaseIterable, Identifiable {
    case review, layers
    var id: String { rawValue }
    var label: String { self == .review ? "Review" : "Layers" }
}

@Observable
@MainActor
final class AppModel {
    // Review (primary surface): candidates rendered by an agent, compared against the video
    var workspace: Workspace = .layers { didSet { if oldValue != workspace { applyVolumes() } } }
    private(set) var reviewSelection = "trk_source"
    var loudnessMatch = true { didSet { applyVolumes() } }
    var loopRange: ProjectManifest.Variant.ListenRange?
    private var watchTimer: Timer?
    private var manifestDate: Date?

    // Project
    private(set) var store: ProjectStore?
    private(set) var project: ProjectManifest?
    var mixer: [String: ChannelState] = [:]
    private(set) var peaks: [String: WaveformPeaks] = [:]

    // Engine & jobs
    let engine: EngineClient?
    private(set) var job: JobState?
    private var jobTask: Task<Void, Never>?
    var errorMessage: String?
    var lastExportFolder: URL?
    private(set) var models: [ModelInfo] = []
    var selectedModel = "htdemucs"
    var shifts = 1

    // Playback
    let playback = PlaybackEngine()
    private(set) var videoPlayer: AVPlayer?
    private(set) var currentTime: Double = 0
    private(set) var isPlaying = false
    private var ticker: Timer?
    private var pendingPersist: Task<Void, Never>?
    private var dirtyTracks: Set<String> = []

    init() {
        engine = EngineClient.locate()
        if engine == nil {
            errorMessage = "Stemz engine not found. Set STEMZ_ENGINE or run `uv sync --extra demucs` in engine/."
        }
        Task { await refreshModels() }
        // `Stemz --open <project-or-media>` opens on launch (automation and pipeline hand-off).
        let args = CommandLine.arguments
        if let i = args.firstIndex(of: "--open"), i + 1 < args.count {
            let url = URL(fileURLWithPath: args[i + 1])
            DispatchQueue.main.async { self.open(url) }
        }
    }

    var isBusy: Bool { job != nil }

    /// One display gain for all waveforms: the loudest track fills ~95% of its row.
    var waveformScale: Float {
        let peak = peaks.values.map { max($0.maxs.max() ?? 0, -($0.mins.min() ?? 0)) }.max() ?? 0
        return peak > 0.0001 ? 0.95 / peak : 1
    }
    var duration: Double { project?.durationSec ?? 0 }
    var variants: [ProjectManifest.Variant] { project?.variants ?? [] }
    /// Original first, then every variant in creation order (stable numbering for ⌘0…⌘9).
    var candidateIds: [String] { ["trk_source"] + variants.map(\.id) }
    var selectedVariant: ProjectManifest.Variant? { variants.first { $0.id == reviewSelection } }
    var hasVideo: Bool { project?.source.probe.hasVideo ?? false }

    var orderedTracks: [ProjectManifest.Track] {
        guard let p = project else { return [] }
        let runOrder = Dictionary(uniqueKeysWithValues: p.runs.enumerated().map { ($1.id, $0) })
        return p.tracks.enumerated().sorted { a, b in
            let ra = a.element.runId.flatMap { runOrder[$0] } ?? -1
            let rb = b.element.runId.flatMap { runOrder[$0] } ?? -1
            return ra == rb ? a.offset < b.offset : ra < rb
        }.map(\.element)
    }

    func run(for track: ProjectManifest.Track) -> ProjectManifest.Run? {
        project?.runs.first { $0.id == track.runId }
    }

    // MARK: - Opening

    func chooseMedia() {
        let panel = NSOpenPanel()
        panel.allowedContentTypes = [.movie, .audio, .mpeg4Movie, .quickTimeMovie, .mp3, .wav, .aiff]
        panel.allowsMultipleSelection = false
        panel.message = "Choose a video or audio file. Stemz never modifies the original."
        if panel.runModal() == .OK, let url = panel.url { importMedia(url) }
    }

    func chooseProject() {
        let panel = NSOpenPanel()
        panel.canChooseDirectories = true
        panel.canChooseFiles = false
        panel.message = "Choose a .stemz project folder"
        panel.directoryURL = Self.projectsFolder
        if panel.runModal() == .OK, let url = panel.url { openProject(url) }
    }

    func open(_ url: URL) {
        if ProjectStore.isProject(url) { openProject(url) } else { importMedia(url) }
    }

    static var projectsFolder: URL {
        if let override = ProcessInfo.processInfo.environment["STEMZ_PROJECTS_DIR"] {
            return URL(fileURLWithPath: override, isDirectory: true)
        }
        let docs = FileManager.default.urls(for: .documentDirectory, in: .userDomainMask)[0]
        return docs.appendingPathComponent("Stemz Projects", isDirectory: true)
    }

    private func uniqueProjectURL(for media: URL) -> URL {
        let base = media.deletingPathExtension().lastPathComponent
        var candidate = Self.projectsFolder.appendingPathComponent("\(base).stemz")
        var n = 2
        while FileManager.default.fileExists(atPath: candidate.path) {
            candidate = Self.projectsFolder.appendingPathComponent("\(base) \(n).stemz"); n += 1
        }
        return candidate
    }

    func importMedia(_ url: URL) {
        guard let engine else { return }
        let dest = uniqueProjectURL(for: url)
        try? FileManager.default.createDirectory(at: Self.projectsFolder, withIntermediateDirectories: true)
        startJob("Importing \(url.lastPathComponent)") {
            _ = try await engine.run(["create", url.path, "--project", dest.path]) { ev in
                Task { @MainActor in self.apply(ev) }
            }
            self.openProject(dest)
        }
    }

    func openProject(_ url: URL) {
        do {
            let store = ProjectStore(root: url)
            let manifest = try store.load()
            self.store = store
            setProject(manifest, reloadAudio: true)
            startWatching()
            NSDocumentController.shared.noteNewRecentDocumentURL(url)
        } catch {
            errorMessage = error.localizedDescription
        }
    }

    private func setProject(_ manifest: ProjectManifest, reloadAudio: Bool) {
        guard let store else { return }
        let previous = project
        let wasPlaying = isPlaying, resumeAt = currentTime
        let sameProject = previous?.id == manifest.id
        project = manifest
        if !sameProject {
            workspace = (manifest.variants ?? []).isEmpty ? .layers : .review
            reviewSelection = manifest.variants?.first { $0.isPicked }?.id ?? manifest.variants?.first?.id ?? "trk_source"
            loopRange = nil
        } else if !candidateIds.contains(reviewSelection) {
            reviewSelection = "trk_source"
        }
        for t in manifest.tracks where mixer[t.id] == nil || previous == nil { mixer[t.id] = ChannelState(track: t) }
        mixer = mixer.filter { id, _ in manifest.tracks.contains { $0.id == id } }
        if reloadAudio {
            stopPlayback()
            do {
                try playback.load(tracks: manifest.tracks.map { ($0.id, store.url(for: $0.path)) }
                                  + (manifest.variants ?? []).map { ($0.id, store.url(for: $0.review.path)) })
            } catch {
                errorMessage = "Could not load audio: \(error.localizedDescription)"
            }
            if manifest.source.probe.hasVideo, FileManager.default.fileExists(atPath: manifest.source.path) {
                let player = AVPlayer(url: URL(fileURLWithPath: manifest.source.path))
                player.isMuted = true  // audio comes from the stems, never from the source
                videoPlayer = player
            } else {
                videoPlayer = nil
            }
            applyVolumes()
            computePeaks(for: manifest.tracks.map { ($0.id, $0.path) } + (manifest.variants ?? []).map { ($0.id, $0.review.path) })
            if sameProject {  // an external edit (agent) reloaded audio: keep the reviewer's place
                seek(to: resumeAt)
                if wasPlaying { startPlayback(from: resumeAt) }
            }
        }
        applyVolumes()
    }

    // MARK: - Live reload (agents edit the project while it is open)

    private func startWatching() {
        watchTimer?.invalidate()
        manifestDate = manifestModified()
        watchTimer = Timer.scheduledTimer(withTimeInterval: 1.0, repeats: true) { [weak self] _ in
            Task { @MainActor in self?.checkForExternalChanges() }
        }
    }

    private func manifestModified() -> Date? {
        guard let store else { return nil }
        return (try? FileManager.default.attributesOfItem(atPath: store.manifestURL.path))?[.modificationDate] as? Date
    }

    private func checkForExternalChanges() {
        guard job == nil, let store, let current = project else { return }
        let date = manifestModified()
        guard date != manifestDate else { return }
        manifestDate = date
        guard let m = try? store.load(), m != current else { return }
        let audioChanged = m.tracks.map { "\($0.id)|\($0.path)" } != current.tracks.map { "\($0.id)|\($0.path)" }
            || (m.variants ?? []).map { "\($0.id)|\($0.review.path)" } != (current.variants ?? []).map { "\($0.id)|\($0.review.path)" }
        let newVariants = (m.variants ?? []).count > (current.variants ?? []).count
        setProject(m, reloadAudio: audioChanged)
        if newVariants { workspace = .review }
    }

    // MARK: - Review

    func select(_ id: String) {
        guard candidateIds.contains(id) else { return }
        reviewSelection = id
        if workspace != .review { workspace = .review }
        applyVolumes()
    }

    func selectCandidate(number n: Int) {
        let ids = candidateIds
        if n < ids.count { select(ids[n]) }
    }

    func cycleCandidate(_ delta: Int) {
        let ids = candidateIds
        guard let i = ids.firstIndex(of: reviewSelection) else { return }
        select(ids[(i + delta + ids.count) % ids.count])
    }

    func levelDb(_ id: String) -> Double? {
        if let v = variants.first(where: { $0.id == id }), let r = v.review.rmsDb { return r }
        guard let r = peaks[id]?.rmsDb, r.isFinite else { return nil }
        return r
    }

    /// Gain (≤ 1) that brings every candidate down to the quietest one's level, so a louder
    /// candidate never wins the comparison just by being louder.
    func matchGain(_ id: String) -> Float {
        guard loudnessMatch, let level = levelDb(id) else { return 1 }
        let floor = candidateIds.compactMap(levelDb).min() ?? level
        return Float(min(1, pow(10, (floor - level) / 20)))
    }

    func setStatus(_ status: String, for variantId: String) {
        let current = variants.first { $0.id == variantId }?.status
        runVariantSet(variantId, ["--status", current == status ? "candidate" : status])
    }

    func setReviewerNote(_ note: String, for variantId: String) {
        runVariantSet(variantId, ["--reviewer-note", note])
    }

    private func runVariantSet(_ id: String, _ extra: [String]) {
        guard let engine, let store, job == nil else { return }
        flushPersist()
        Task { @MainActor in
            do {
                _ = try await engine.run(["variant", "set", store.root.path, id] + extra)
                if let m = try? store.load() { self.setProject(m, reloadAudio: false); self.manifestDate = self.manifestModified() }
            } catch {
                self.errorMessage = error.localizedDescription
            }
        }
    }

    func toggleLoop(_ range: ProjectManifest.Variant.ListenRange) {
        if loopRange == range { loopRange = nil; return }
        loopRange = range
        startPlayback(from: range.start)
    }

    func revealVariant(_ v: ProjectManifest.Variant) {
        guard let store else { return }
        let urls = (v.files ?? []).map { URL(fileURLWithPath: $0.path) }.filter { FileManager.default.fileExists(atPath: $0.path) }
        NSWorkspace.shared.activateFileViewerSelecting(urls.isEmpty ? [store.url(for: v.review.path)] : urls)
    }

    private func computePeaks(for items: [(id: String, path: String)]) {
        guard let store else { return }
        for t in items where peaks[t.id] == nil {
            let url = store.url(for: t.path)
            let id = t.id
            Task.detached(priority: .utility) {
                let p = (try? WaveformPeaks.compute(url: url, buckets: 1600)) ?? .empty
                await MainActor.run { self.peaks[id] = p; self.applyVolumes() }
            }
        }
    }

    // MARK: - Jobs

    private func startJob(_ title: String, _ work: @escaping @MainActor () async throws -> Void) {
        guard job == nil else { return }
        job = JobState(title: title)
        jobTask = Task { @MainActor in
            do {
                try await work()
            } catch is CancellationError {
            } catch let e as EngineFailure {
                errorMessage = e.message
            } catch {
                errorMessage = error.localizedDescription
            }
            job = nil
            jobTask = nil
            flushPersist()
        }
    }

    func cancelJob() { jobTask?.cancel() }

    private func apply(_ ev: EngineEvent) {
        guard job != nil else { return }
        switch ev {
        case .stage(let name, let message):
            job?.stage = name; job?.message = message; job?.fraction = nil
        case .progress(let stage, let f):
            job?.stage = stage; job?.fraction = f
        case .warning(let w):
            job?.warnings.append(w)
        default: break
        }
    }

    func refreshModels() async {
        guard let engine else { return }
        do {
            let r = try await engine.run(["models", "list"])
            guard case .array(let arr)? = r["models"] else { return }
            models = arr.map { m in
                var size = 0
                if case .number(let n)? = m["approx_size_mb"] { size = Int(n) }
                return ModelInfo(name: m["name"]?.stringValue ?? "?", notes: m["notes"]?.stringValue ?? "",
                                 installed: m["installed"] == .bool(true), isDefault: m["default"] == .bool(true),
                                 sizeMB: size, licenceStatus: m["licence_status"]?.stringValue ?? "",
                                 weightsLicense: m["weights_license"]?.stringValue ?? "")
            }
        } catch {
            errorMessage = "Could not read model inventory: \(error.localizedDescription)"
        }
    }

    func downloadModel(_ name: String) {
        guard let engine else { return }
        startJob("Downloading \(name) (network)") {
            _ = try await engine.run(["models", "fetch", name]) { ev in Task { @MainActor in self.apply(ev) } }
            await self.refreshModels()
        }
    }

    func separate() {
        guard let engine, let store else { return }
        flushPersist()
        let model = selectedModel, shifts = self.shifts
        startJob("Separating with \(model)") {
            _ = try await engine.run(["separate", store.root.path, "--model", model, "--shifts", String(shifts)]) { ev in
                Task { @MainActor in self.apply(ev) }
            }
            if let m = try? store.load() { self.setProject(m, reloadAudio: true) }
        }
    }

    var deriveRequest: DeriveRequest?

    /// Create a derived layer (time window or ambience bed) via the engine; the source layer is untouched.
    func derive(_ r: DeriveRequest) {
        guard let engine, let store else { return }
        flushPersist()
        var args = r.arguments
        args.insert(contentsOf: [store.root.path, r.trackId], at: 1)
        let finalArgs = args
        startJob(r.kind == .bed ? "Building ambience bed" : "Creating time-range layer") {
            _ = try await engine.run(finalArgs) { ev in Task { @MainActor in self.apply(ev) } }
            if let m = try? store.load() { self.setProject(m, reloadAudio: true) }
        }
    }

    func export(_ o: ExportOptions) {
        guard let engine, let store, let project else { return }
        flushPersist()
        var args = ["export", store.root.path, "--mode", o.mode.rawValue, "--format", o.format,
                    "--sample-rate", String(o.sampleRate)]
        let states = mixer
        if let json = try? Mixer.overridesJSON(states) { args += ["--overrides", json] }
        if o.mode == .stems {
            // Individual files for every track you can currently hear (excluding the original mix).
            let ids = project.tracks.filter { $0.kind != "source" && Mixer.isAudible($0.id, in: states) }.map(\.id)
            guard !ids.isEmpty else { errorMessage = "No audible stems to export."; return }
            args += ["--tracks", ids.joined(separator: ",")]
        }
        if o.mode == .mix, o.muxVideo, hasVideo { args.append("--mux-video") }
        if o.useRange, o.end > o.start { args += ["--start", String(o.start), "--end", String(o.end)] }
        if let d = o.destination { args += ["--out", d.path] }
        let finalArgs = args
        startJob("Exporting") {
            let r = try await engine.run(finalArgs) { ev in Task { @MainActor in self.apply(ev) } }
            if let dir = r["outDir"]?.stringValue {
                let url = URL(fileURLWithPath: dir)
                self.lastExportFolder = url
                NSWorkspace.shared.activateFileViewerSelecting([url])
            }
            if r["ok"] != .bool(true) { self.errorMessage = "Export finished but verification reported problems." }
            if let m = try? store.load() { self.project = m }
        }
    }

    // MARK: - Mixer & track edits

    func setGain(_ db: Double, for id: String) { mixer[id]?.gainDb = db; mixerChanged(id) }
    func toggleMute(_ id: String) { mixer[id]?.muted.toggle(); mixerChanged(id) }
    func toggleSolo(_ id: String) { mixer[id]?.solo.toggle(); mixerChanged(id) }

    func soloExclusive(_ id: String) {
        for k in mixer.keys { mixer[k]?.solo = (k == id) }
        for k in mixer.keys { dirtyTracks.insert(k) }
        applyVolumes(); schedulePersist()
    }

    private func mixerChanged(_ id: String) {
        dirtyTracks.insert(id)
        applyVolumes()
        schedulePersist()
    }

    private func applyVolumes() {
        if workspace == .review {
            for id in mixer.keys { playback.setVolume(id == "trk_source" && reviewSelection == id ? matchGain(id) : 0, for: id) }
            for v in variants { playback.setVolume(v.id == reviewSelection ? matchGain(v.id) : 0, for: v.id) }
        } else {
            for id in mixer.keys { playback.setVolume(Mixer.effectiveVolume(id, in: mixer), for: id) }
            for v in variants { playback.setVolume(0, for: v.id) }
        }
    }


    func rename(_ id: String, to name: String) {
        let trimmed = name.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return }
        editTrack(id, ["name": trimmed])
    }

    func setCategory(_ id: String, _ category: TrackCategory) { editTrack(id, ["category": category.rawValue]) }

    private func editTrack(_ id: String, _ fields: [String: Any]) {
        guard let store, !isBusy else {
            errorMessage = "Track edits are disabled while a job is running."
            return
        }
        do { project = try store.updateTracks([id: fields]) } catch { errorMessage = error.localizedDescription }
    }

    private func schedulePersist() {
        pendingPersist?.cancel()
        pendingPersist = Task { [weak self] in
            try? await Task.sleep(nanoseconds: 600_000_000)
            guard !Task.isCancelled else { return }
            self?.flushPersist()
        }
    }

    /// Writes mixer state to the manifest. Deferred while the engine is running so the two never
    /// write project.json at the same time.
    private func flushPersist() {
        guard let store, !dirtyTracks.isEmpty, job == nil else { return }
        var changes: [String: [String: Any]] = [:]
        for id in dirtyTracks {
            guard let s = mixer[id] else { continue }
            changes[id] = ["gainDb": s.gainDb, "muted": s.muted, "solo": s.solo]
        }
        do {
            project = try store.updateTracks(changes)
            dirtyTracks.removeAll()
        } catch {
            errorMessage = "Could not save mixer state: \(error.localizedDescription)"
        }
    }

    // MARK: - Transport

    func togglePlay() { isPlaying ? pausePlayback() : startPlayback(from: currentTime >= duration - 0.01 ? 0 : currentTime) }

    func startPlayback(from t: Double) {
        playback.play(from: t)
        isPlaying = true
        syncVideo(to: t, play: true)
        ticker?.invalidate()
        ticker = Timer.scheduledTimer(withTimeInterval: 1.0 / 30.0, repeats: true) { [weak self] _ in
            Task { @MainActor in self?.tick() }
        }
    }

    func pausePlayback() {
        playback.pause()
        isPlaying = false
        currentTime = playback.currentTime
        ticker?.invalidate(); ticker = nil
        videoPlayer?.pause()
        syncVideo(to: currentTime, play: false)
    }

    func stopPlayback() {
        playback.stop()
        isPlaying = false
        currentTime = 0
        ticker?.invalidate(); ticker = nil
        videoPlayer?.pause()
    }

    func seek(to t: Double) {
        let clamped = max(0, min(t, duration))
        currentTime = clamped
        playback.seek(to: clamped)
        syncVideo(to: clamped, play: isPlaying)
    }

    func nudge(_ delta: Double) { seek(to: currentTime + delta) }

    private func tick() {
        currentTime = playback.currentTime
        if let loop = loopRange, currentTime >= loop.end {
            startPlayback(from: loop.start)
            return
        }
        if currentTime >= duration - 0.001 {
            pausePlayback(); seek(to: duration)
            return
        }
        // Keep the (muted) picture slaved to the audio clock.
        if let v = videoPlayer, isPlaying {
            let vt = v.currentTime().seconds
            if vt.isFinite, abs(vt - currentTime) > 0.08 { syncVideo(to: currentTime, play: true) }
        }
    }

    private func syncVideo(to t: Double, play: Bool) {
        guard let v = videoPlayer else { return }
        let time = CMTime(seconds: t, preferredTimescale: 600)
        v.seek(to: time, toleranceBefore: .zero, toleranceAfter: .zero) { _ in
            Task { @MainActor in if play && self.isPlaying { v.play() } }
        }
    }
}
