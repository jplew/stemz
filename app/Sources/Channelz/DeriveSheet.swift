import ChannelzCore
import SwiftUI

/// Parameters for a derived-track operation (engine `window` / `bed` commands).
struct DeriveRequest: Identifiable {
    enum Kind { case window, bed }
    let id = UUID()
    let kind: Kind
    let trackId: String
    let trackName: String
    var start: Double
    var end: Double
    var fromStart: Bool
    var toEnd: Bool
    var fade: Double
    var name = ""

    init(kind: Kind, track: ProjectManifest.Track, now: Double, duration: Double) {
        self.kind = kind
        trackId = track.id
        trackName = track.name
        switch kind {
        case .window:
            // Common case: "from the playhead to the end" (e.g. footsteps after the music starts).
            start = now; end = duration; fromStart = now <= 0.001; toEnd = true; fade = 0.25
        case .bed:
            // A 4-second region ending at the playhead (a clean stretch just before the music).
            end = max(min(now, duration), min(duration, 1)); start = max(0, end - 4); fromStart = false; toEnd = false; fade = 0.5
        }
    }

    var arguments: [String] {
        switch kind {
        case .window:
            var a = ["window"]
            a.append(contentsOf: ["--fade", String(fade)])
            if !fromStart { a.append(contentsOf: ["--start", String(start)]) }
            if !toEnd { a.append(contentsOf: ["--end", String(end)]) }
            return a + (name.isEmpty ? [] : ["--name", name])
        case .bed:
            return ["bed", "--start", String(start), "--end", String(end), "--crossfade", String(fade)]
                + (name.isEmpty ? [] : ["--name", name])
        }
    }
}

struct DeriveSheet: View {
    @Environment(AppModel.self) private var model
    @Environment(\.dismiss) private var dismiss
    @State var request: DeriveRequest

    private var valid: Bool {
        let s = request.kind == .window && request.fromStart ? 0 : request.start
        let e = request.kind == .window && request.toEnd ? model.duration : request.end
        return e > s && (request.kind == .window || e - s >= 0.5)
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            Text(request.kind == .window ? "Keep Only a Time Range" : "Make Ambience Bed").font(.title3.weight(.semibold))
            Text(request.kind == .window
                 ? "Creates a new layer from “\(request.trackName)” that only sounds inside the range. Ranges that meet at the same time with the same fade crossfade at constant loudness."
                 : "Loops a clean region of “\(request.trackName)” across the whole clip with smooth crossfades. Use it to replace ambience that was lost under music.")
                .font(.callout).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
            Form {
                if request.kind == .window {
                    Toggle("From the beginning", isOn: $request.fromStart)
                }
                if request.kind == .bed || !request.fromStart {
                    timeField(request.kind == .bed ? "Region start" : "Start", value: $request.start)
                }
                if request.kind == .window {
                    Toggle("To the end", isOn: $request.toEnd)
                }
                if request.kind == .bed || !request.toEnd {
                    timeField(request.kind == .bed ? "Region end" : "End", value: $request.end)
                }
                LabeledContent(request.kind == .window ? "Fade" : "Loop crossfade") {
                    TextField("", value: $request.fade, format: .number.precision(.fractionLength(2))).frame(width: 70)
                    Text("s").foregroundStyle(.secondary)
                }
                TextField("Layer name (optional)", text: $request.name)
            }
            .formStyle(.grouped)
            HStack {
                Spacer()
                Button("Cancel") { dismiss() }.keyboardShortcut(.cancelAction)
                Button("Create Layer") { model.derive(request); dismiss() }
                    .keyboardShortcut(.defaultAction).disabled(!valid)
            }
        }
        .padding(20)
        .frame(width: 480)
    }

    private func timeField(_ label: String, value: Binding<Double>) -> some View {
        LabeledContent(label) {
            TextField("", value: value, format: .number.precision(.fractionLength(3))).frame(width: 90)
            Text("s").foregroundStyle(.secondary)
            Button("Playhead") { value.wrappedValue = model.currentTime }.controlSize(.small)
        }
    }
}
