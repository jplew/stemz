import AVKit
import ChannelzCore
import SwiftUI

struct ProjectView: View {
    @Environment(AppModel.self) private var model

    var body: some View {
        VSplitView {
            VStack(spacing: 0) {
                if model.hasVideo, let player = model.videoPlayer {
                    VideoSurface(player: player)
                        .frame(minHeight: 160, idealHeight: 280)
                        .background(Color.black)
                } else {
                    Label("Audio-only source", systemImage: "waveform")
                        .foregroundStyle(.secondary)
                        .frame(maxWidth: .infinity, minHeight: 60)
                }
                TransportBar()
            }
            .frame(minHeight: 120)
            TrackList()
                .frame(minHeight: 200)
        }
    }
}

/// AVPlayerView without its own controls: the transport bar drives everything.
struct VideoSurface: NSViewRepresentable {
    let player: AVPlayer
    func makeNSView(context: Context) -> AVPlayerView {
        let v = AVPlayerView()
        v.controlsStyle = .none
        v.videoGravity = .resizeAspect
        v.player = player
        return v
    }
    func updateNSView(_ v: AVPlayerView, context: Context) {
        if v.player !== player { v.player = player }
    }
}

struct TransportBar: View {
    @Environment(AppModel.self) private var model
    @State private var scrubbing: Double?

    var body: some View {
        HStack(spacing: 12) {
            Button { model.seek(to: 0) } label: { Image(systemName: "backward.end.fill") }
                .buttonStyle(.borderless).help("Go to start")
                .accessibilityLabel("Go to start")
            Button { model.togglePlay() } label: {
                Image(systemName: model.isPlaying ? "pause.fill" : "play.fill").frame(width: 18)
            }
            .buttonStyle(.borderless).help("Play / pause (Space)")
            .accessibilityLabel(model.isPlaying ? "Pause" : "Play")
            Text(Timecode.format(scrubbing ?? model.currentTime)).monospacedDigit().frame(width: 76, alignment: .leading)
            Slider(value: Binding(get: { scrubbing ?? model.currentTime }, set: { scrubbing = $0 }),
                   in: 0...max(model.duration, 0.001)) { editing in
                if !editing, let s = scrubbing { model.seek(to: s); scrubbing = nil }
            }
            Text(Timecode.format(model.duration)).monospacedDigit().foregroundStyle(.secondary)
            if let fps = model.project?.source.probe.video?.frameRate {
                Text(Timecode.smpte(scrubbing ?? model.currentTime, fps: fps))
                    .monospacedDigit().font(.caption).foregroundStyle(.secondary)
                    .help("Timecode at \(String(format: "%.3g", fps)) fps")
            }
        }
        .padding(.horizontal, 14)
        .padding(.vertical, 8)
        .background(.background.secondary)
    }
}

struct TrackList: View {
    @Environment(AppModel.self) private var model

    var body: some View {
        ScrollView {
            LazyVStack(spacing: 0) {
                ForEach(model.orderedTracks) { track in
                    TrackRow(track: track)
                    Divider()
                }
                if model.orderedTracks.count <= 1 {
                    VStack(spacing: 6) {
                        Text("No separated layers yet").font(.headline)
                        Text("Choose a model and press Separate. Processing runs on this Mac with networking disabled.")
                            .foregroundStyle(.secondary)
                    }
                    .padding(30)
                }
            }
        }
    }
}

extension TrackCategory {
    var color: Color {
        switch self {
        case .mix: .gray
        case .music: .purple
        case .dialogue: .blue
        case .effects: .orange
        case .ambience: .teal
        case .percussive: .red
        case .other: .secondary
        }
    }
}

struct TrackRow: View {
    @Environment(AppModel.self) private var model
    let track: ProjectManifest.Track
    @State private var editingName: String?

    private var category: TrackCategory { TrackCategory(rawValue: track.category) ?? .other }
    private var state: ChannelState { model.mixer[track.id] ?? ChannelState(track: track) }

    var body: some View {
        HStack(spacing: 10) {
            RoundedRectangle(cornerRadius: 2).fill(category.color).frame(width: 4)
            VStack(alignment: .leading, spacing: 4) {
                if let name = editingName {
                    TextField("Name", text: Binding(get: { name }, set: { editingName = $0 }))
                        .textFieldStyle(.roundedBorder)
                        .onSubmit { model.rename(track.id, to: name); editingName = nil }
                        .onExitCommand { editingName = nil }
                } else {
                    Text(track.name).font(.callout.weight(.semibold)).lineLimit(1)
                        .onTapGesture(count: 2) { editingName = track.name }
                        .help(track.hint ?? "Double-click to rename")
                }
                HStack(spacing: 6) {
                    Menu {
                        ForEach(TrackCategory.allCases, id: \.self) { c in
                            Button(c.label) { model.setCategory(track.id, c) }
                        }
                    } label: { Text(category.label) }
                    .menuStyle(.borderlessButton).fixedSize()
                    .font(.caption)
                    if let run = model.run(for: track) {
                        Text(run.modelName).font(.caption).foregroundStyle(.secondary)
                    } else if track.kind == "source" {
                        Text("source").font(.caption).foregroundStyle(.secondary)
                    }
                }
                HStack(spacing: 4) {
                    Toggle("M", isOn: Binding(get: { state.muted }, set: { _ in model.toggleMute(track.id) }))
                        .toggleStyle(.button).tint(.orange).help("Mute")
                    Toggle("S", isOn: Binding(get: { state.solo }, set: { _ in model.toggleSolo(track.id) }))
                        .toggleStyle(.button).tint(.yellow).help("Solo (⌥-click for exclusive solo)")
                        .simultaneousGesture(TapGesture().modifiers(.option).onEnded { model.soloExclusive(track.id) })
                    Slider(value: Binding(get: { state.gainDb }, set: { model.setGain($0, for: track.id) }),
                           in: Mixer.minGainDb...Mixer.maxGainDb)
                        .frame(width: 90)
                        .help("Gain")
                    Text(state.gainDb <= Mixer.minGainDb ? "-∞" : String(format: "%+.1f", state.gainDb))
                        .font(.caption.monospacedDigit()).frame(width: 34, alignment: .trailing)
                        .onTapGesture(count: 2) { model.setGain(0, for: track.id) }
                }
                .controlSize(.small)
            }
            .frame(width: 240, alignment: .leading)

            WaveformView(peaks: model.peaks[track.id], color: category.color,
                         dimmed: !Mixer.isAudible(track.id, in: model.mixer),
                         scale: model.waveformScale,
                         progress: model.duration > 0 ? model.currentTime / model.duration : 0) { fraction in
                model.seek(to: fraction * model.duration)
            }
            .frame(height: 64)
        }
        .padding(.horizontal, 12)
        .padding(.vertical, 8)
        .contextMenu {
            Button("Rename…") { editingName = track.name }
            Button("Solo Only This") { model.soloExclusive(track.id) }
            Button("Reset Gain") { model.setGain(0, for: track.id) }
            Divider()
            Button("Keep Only a Time Range…") { model.deriveRequest = DeriveRequest(kind: .window, track: track, now: model.currentTime, duration: model.duration) }
                .disabled(model.isBusy)
            Button("Make Ambience Bed from a Region…") { model.deriveRequest = DeriveRequest(kind: .bed, track: track, now: model.currentTime, duration: model.duration) }
                .disabled(model.isBusy)
            Divider()
            if let store = model.store {
                Button("Show File in Finder") {
                    NSWorkspace.shared.activateFileViewerSelecting([store.url(for: track.path)])
                }
            }
        }
    }
}

struct WaveformView: View {
    let peaks: WaveformPeaks?
    let color: Color
    let dimmed: Bool
    /// Display gain shared by every track (normalised to the loudest track), so quiet
    /// generated audio stays visible while relative levels between tracks remain honest.
    var scale: Float = 1
    let progress: Double
    let onSeek: (Double) -> Void

    var body: some View {
        GeometryReader { geo in
            ZStack(alignment: .leading) {
                RoundedRectangle(cornerRadius: 4).fill(Color.primary.opacity(0.04))
                if let p = peaks, !p.maxs.isEmpty {
                    Canvas { ctx, size in
                        let mid = size.height / 2
                        let n = p.maxs.count
                        let cols = max(1, Int(size.width))
                        var path = Path()
                        for x in 0..<cols {
                            let lo = x * n / cols, hi = max(lo + 1, (x + 1) * n / cols)
                            var mn: Float = 0, mx: Float = 0
                            for i in lo..<min(hi, n) { mn = min(mn, p.mins[i]); mx = max(mx, p.maxs[i]) }
                            let top = mid - CGFloat(min(1, mx * scale)) * mid
                            let bottom = mid - CGFloat(max(-1, mn * scale)) * mid
                            path.addRect(CGRect(x: CGFloat(x), y: top, width: 1, height: max(0.5, bottom - top)))
                        }
                        ctx.fill(path, with: .color(color.opacity(dimmed ? 0.25 : 0.85)))
                    }
                } else {
                    ProgressView().controlSize(.small).frame(maxWidth: .infinity)
                }
                Rectangle().fill(Color.accentColor).frame(width: 1.5)
                    .offset(x: geo.size.width * CGFloat(min(1, max(0, progress))))
            }
            .contentShape(Rectangle())
            .gesture(DragGesture(minimumDistance: 0).onChanged { v in
                onSeek(min(1, max(0, v.location.x / geo.size.width)))
            })
        }
    }
}
