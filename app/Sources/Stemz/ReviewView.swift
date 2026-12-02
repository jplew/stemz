import AppKit
import StemzCore
import SwiftUI

/// The primary surface: watch the video while switching instantly between the original audio and
/// each candidate an agent rendered, then pick one (or reject / leave notes for the agent).
struct ReviewView: View {
    @Environment(AppModel.self) private var model

    var body: some View {
        HSplitView {
            VStack(spacing: 0) {
                if model.hasVideo, let player = model.videoPlayer {
                    VideoSurface(player: player)
                        .frame(minHeight: 200)
                        .background(Color.black)
                } else {
                    Label("Audio-only source", systemImage: "waveform")
                        .foregroundStyle(.secondary)
                        .frame(maxWidth: .infinity, minHeight: 120)
                }
                TransportBar()
                SelectedWaveform()
                    .frame(height: 92)
                    .padding(.horizontal, 14)
                    .padding(.vertical, 10)
            }
            .frame(minWidth: 480, idealWidth: 760)

            CandidateList()
                .frame(minWidth: 320, idealWidth: 400, maxWidth: 560)
        }
    }
}

/// Large waveform of whatever is audible now, with the agent's "listen here" ranges marked.
private struct SelectedWaveform: View {
    @Environment(AppModel.self) private var model

    var body: some View {
        let id = model.reviewSelection
        let ranges = model.selectedVariant?.listen ?? []
        VStack(alignment: .leading, spacing: 4) {
            HStack {
                Text(model.selectedVariant?.name ?? "Original").font(.caption.weight(.semibold))
                if let loop = model.loopRange {
                    Label("Looping \(fmt(loop.start))–\(fmt(loop.end)) s", systemImage: "repeat")
                        .font(.caption).foregroundStyle(Color.accentColor)
                    Button("Stop loop") { model.loopRange = nil }.controlSize(.mini)
                }
                Spacer()
                Text("⌘0 original · ⌘1–⌘9 candidates · ⌘↑/⌘↓ cycle").font(.caption2).foregroundStyle(.tertiary)
            }
            GeometryReader { geo in
                ZStack(alignment: .topLeading) {
                    ForEach(ranges, id: \.self) { r in
                        let d = max(model.duration, 0.001)
                        Rectangle()
                            .fill(Color.yellow.opacity(model.loopRange == r ? 0.28 : 0.14))
                            .frame(width: geo.size.width * CGFloat((r.end - r.start) / d))
                            .offset(x: geo.size.width * CGFloat(r.start / d))
                            .help(r.label ?? "Listen here")
                    }
                    WaveformView(peaks: model.peaks[id], color: id == "trk_source" ? .gray : .accentColor, dimmed: false,
                                 scale: model.waveformScale,
                                 progress: model.duration > 0 ? model.currentTime / model.duration : 0) { f in
                        model.seek(to: f * model.duration)
                    }
                }
            }
        }
    }

    private func fmt(_ t: Double) -> String { String(format: "%.2f", t) }
}

private struct CandidateList: View {
    @Environment(AppModel.self) private var model

    var body: some View {
        @Bindable var model = model
        VStack(spacing: 0) {
            HStack {
                Text("Candidates").font(.headline)
                Text("\(model.variants.count)").foregroundStyle(.secondary)
                Spacer()
                Toggle("Match loudness", isOn: $model.loudnessMatch)
                    .toggleStyle(.switch).controlSize(.mini)
                    .help("Play every candidate at the level of the quietest one, so louder doesn't sound better")
            }
            .padding(.horizontal, 12).padding(.vertical, 8)
            Divider()
            ScrollView {
                VStack(spacing: 8) {
                    CandidateCard(number: 0, variant: nil)
                    ForEach(Array(model.variants.enumerated()), id: \.element.id) { i, v in
                        CandidateCard(number: i + 1, variant: v)
                    }
                    if model.variants.isEmpty {
                        VStack(spacing: 6) {
                            Text("No candidates yet").font(.headline)
                            Text("Ask your agent for options, e.g. “remove the music at the end of this clip and give me three versions”. It renders them with `stemz variant create` and they appear here automatically.")
                                .font(.callout).foregroundStyle(.secondary).multilineTextAlignment(.center)
                        }
                        .padding(24)
                    }
                }
                .padding(10)
            }
        }
        .background(.background.secondary)
    }
}

private struct CandidateCard: View {
    @Environment(AppModel.self) private var model
    let number: Int
    let variant: ProjectManifest.Variant?
    @State private var noteDraft: String?

    private var id: String { variant?.id ?? "trk_source" }
    private var selected: Bool { model.reviewSelection == id }

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack(spacing: 8) {
                Text(number < 10 ? "⌘\(number)" : "")
                    .font(.caption.monospaced()).foregroundStyle(.secondary)
                    .frame(width: 26, alignment: .leading)
                Text(variant?.name ?? "Original audio").font(.callout.weight(.semibold)).lineLimit(2)
                Spacer(minLength: 4)
                if let v = variant { StatusChip(status: v.status) }
                if selected {
                    Image(systemName: "speaker.wave.2.fill").foregroundStyle(Color.accentColor)
                        .accessibilityLabel("Playing this candidate")
                }
            }
            if let note = variant?.note ?? (variant == nil ? "The source audio as delivered, for reference." : nil), !note.isEmpty {
                Text(note).font(.callout).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
            }
            if let v = variant, !v.listen.isEmpty {
                FlowRow {
                    ForEach(v.listen, id: \.self) { r in
                        Button {
                            if model.loopRange == r && !selected {
                                model.select(v.id)  // same range already looping: just switch candidate
                            } else {
                                model.select(v.id)
                                model.toggleLoop(r)
                            }
                        } label: {
                            Label("\(String(format: "%.1f–%.1f s", r.start, r.end))\(r.label.map { " · \($0)" } ?? "")",
                                  systemImage: model.loopRange == r && selected ? "repeat.circle.fill" : "repeat")
                        }
                        .controlSize(.small)
                        .help("Loop this range on this candidate (switching candidates keeps the loop)")
                    }
                }
            }
            WaveformView(peaks: model.peaks[id], color: variant == nil ? .gray : .accentColor, dimmed: !selected,
                         scale: model.waveformScale,
                         progress: model.duration > 0 ? model.currentTime / model.duration : 0) { f in
                model.select(id)
                model.seek(to: f * model.duration)
            }
            .frame(height: 34)
            HStack(spacing: 6) {
                if let level = model.levelDb(id) {
                    Text(String(format: "%.1f dB", level)).font(.caption.monospacedDigit()).foregroundStyle(.secondary)
                        .help("RMS level\(model.loudnessMatch ? String(format: " · played at %+.1f dB to match", 20 * log10(Double(max(model.matchGain(id), 0.0001)))) : "")")
                }
                Spacer()
                if let v = variant {
                    Button { model.setStatus("picked", for: v.id) } label: {
                        Label(v.isPicked ? "Picked" : "Pick", systemImage: v.isPicked ? "star.fill" : "star")
                    }
                    .tint(.green)
                    .help("Choose this candidate (one pick per project; the agent reads it back)")
                    Button { model.setStatus("rejected", for: v.id) } label: {
                        Label("Reject", systemImage: v.isRejected ? "xmark.circle.fill" : "xmark.circle")
                    }
                    .help("Mark as not usable")
                    Button { noteDraft = v.reviewerNote ?? "" } label: { Image(systemName: "text.bubble") }
                        .help("Leave a note for the agent")
                        .accessibilityLabel("Note for the agent")
                    Button { model.revealVariant(v) } label: { Image(systemName: "folder") }
                        .help("Show the rendered WAV / MP4 in Finder")
                        .accessibilityLabel("Show files in Finder")
                }
            }
            .controlSize(.small)
            if let v = variant {
                if let draft = noteDraft {
                    HStack {
                        TextField("Note for the agent (e.g. “keep this but less wind”)",
                                  text: Binding(get: { draft }, set: { noteDraft = $0 }), axis: .vertical)
                            .textFieldStyle(.roundedBorder)
                            .onSubmit { commit(v) }
                        Button("Save") { commit(v) }.controlSize(.small)
                    }
                } else if let rn = v.reviewerNote, !rn.isEmpty {
                    Label(rn, systemImage: "text.bubble.fill").font(.caption).foregroundStyle(.secondary)
                        .onTapGesture { noteDraft = rn }
                }
            }
        }
        .padding(10)
        .background(RoundedRectangle(cornerRadius: 8).fill(Color(nsColor: .controlBackgroundColor)))
        .overlay(RoundedRectangle(cornerRadius: 8)
            .strokeBorder(selected ? Color.accentColor : (variant?.isPicked == true ? Color.green.opacity(0.7) : Color.primary.opacity(0.08)),
                          lineWidth: selected ? 2 : 1))
        .opacity(variant?.isRejected == true && !selected ? 0.55 : 1)
        .contentShape(Rectangle())
        .onTapGesture { model.select(id) }
        .accessibilityElement(children: .contain)
        .accessibilityLabel("Candidate \(number): \(variant?.name ?? "Original audio")")
    }

    private func commit(_ v: ProjectManifest.Variant) {
        model.setReviewerNote(noteDraft ?? "", for: v.id)
        noteDraft = nil
    }
}

private struct StatusChip: View {
    let status: String
    var body: some View {
        let (label, color): (String, Color) = switch status {
        case "picked": ("Picked", .green)
        case "rejected": ("Rejected", .secondary)
        default: ("Candidate", .blue)
        }
        Text(label).font(.caption2.weight(.semibold))
            .padding(.horizontal, 6).padding(.vertical, 2)
            .background(Capsule().fill(color.opacity(0.15)))
            .foregroundStyle(color)
    }
}

/// Minimal wrapping row for small buttons.
private struct FlowRow: Layout {
    var spacing: CGFloat = 6

    func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize {
        let width = proposal.width ?? .infinity
        var x: CGFloat = 0, y: CGFloat = 0, rowH: CGFloat = 0
        for s in subviews {
            let size = s.sizeThatFits(.unspecified)
            if x > 0, x + size.width > width { x = 0; y += rowH + spacing; rowH = 0 }
            x += size.width + spacing; rowH = max(rowH, size.height)
        }
        return CGSize(width: width.isFinite ? width : x, height: y + rowH)
    }

    func placeSubviews(in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) {
        var x = bounds.minX, y = bounds.minY, rowH: CGFloat = 0
        for s in subviews {
            let size = s.sizeThatFits(.unspecified)
            if x > bounds.minX, x + size.width > bounds.maxX { x = bounds.minX; y += rowH + spacing; rowH = 0 }
            s.place(at: CGPoint(x: x, y: y), proposal: ProposedViewSize(size))
            x += size.width + spacing; rowH = max(rowH, size.height)
        }
    }
}
