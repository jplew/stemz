import ChannelzCore
import SwiftUI

struct InspectorView: View {
    @Environment(AppModel.self) private var model

    var body: some View {
        Form {
            if let p = model.project {
                Section("Source (read-only)") {
                    LabeledContent("File", value: p.source.fileName)
                    LabeledContent("Duration", value: Timecode.format(p.source.probe.durationSec))
                    if let a = p.source.probe.audio {
                        LabeledContent("Audio", value: "\(a.codec ?? "?") · \(a.sampleRate ?? 0) Hz · \(a.channels ?? 0) ch")
                    }
                    if let v = p.source.probe.video {
                        LabeledContent("Video", value: "\(v.codec ?? "?") · \(v.width ?? 0)×\(v.height ?? 0) · \(String(format: "%.3g", v.frameRate ?? 0)) fps")
                    }
                    LabeledContent("SHA-256", value: String(p.source.sha256.prefix(12)) + "…")
                        .help(p.source.sha256)
                    Button("Show Original in Finder") {
                        NSWorkspace.shared.activateFileViewerSelecting([URL(fileURLWithPath: p.source.path)])
                    }
                }
                Section("Working audio") {
                    LabeledContent("Format", value: "\(p.working.sampleRate) Hz · \(p.working.channels) ch · float32")
                    LabeledContent("Frames", value: "\(p.working.frames)")
                }
                Section("Processing history") {
                    if p.runs.isEmpty { Text("No runs yet").foregroundStyle(.secondary) }
                    ForEach(p.runs.reversed()) { run in
                        DisclosureGroup {
                            ForEach(run.settings.displayPairs, id: \.0) { k, v in LabeledContent(k, value: v) }
                            ForEach(run.model.displayPairs.filter { ["hfRevision", "torch", "licenceStatus"].contains($0.0) }, id: \.0) { k, v in
                                LabeledContent(k, value: v)
                            }
                            if let e = run.error { Text(e).font(.caption).foregroundStyle(.red) }
                        } label: {
                            HStack {
                                Image(systemName: run.status == "complete" ? "checkmark.circle.fill" : "xmark.circle.fill")
                                    .foregroundStyle(run.status == "complete" ? .green : .red)
                                Text(run.modelName)
                                Spacer()
                                if let s = run.elapsedSec { Text(String(format: "%.1fs", s)).foregroundStyle(.secondary) }
                            }
                        }
                    }
                }
            }
            Section("Models") {
                ForEach(model.models) { m in
                    VStack(alignment: .leading, spacing: 3) {
                        HStack {
                            Text(m.name).font(.callout.weight(.medium))
                            if m.isDefault { Text("default").font(.caption2).padding(.horizontal, 4).background(.quaternary, in: Capsule()) }
                            Spacer()
                            if m.installed {
                                Image(systemName: "checkmark.seal.fill").foregroundStyle(.green).help("Installed locally")
                            } else {
                                Button("Download \(m.sizeMB) MB") { model.downloadModel(m.name) }
                                    .controlSize(.small).disabled(model.isBusy)
                                    .help("Downloads the weights once from HuggingFace. This is the only network access Channelz makes.")
                            }
                        }
                        Text(m.notes).font(.caption).foregroundStyle(.secondary)
                        Text("Weights licence: \(m.weightsLicense) (\(m.licenceStatus))").font(.caption2).foregroundStyle(.tertiary)
                    }
                }
            }
            Section("Privacy") {
                Label("Processing runs with networking blocked. Media never leaves this Mac.", systemImage: "lock.shield")
                    .font(.caption)
            }
        }
        .formStyle(.grouped)
    }
}

struct ExportSheet: View {
    @Environment(AppModel.self) private var model
    @Environment(\.dismiss) private var dismiss
    @State private var o = ExportOptions()

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            Text("Export").font(.title3.weight(.semibold))
            Form {
                Picker("What", selection: $o.mode) {
                    Text("Mix of what you hear").tag(ExportOptions.Mode.mix)
                    Text("Each audible layer as its own file").tag(ExportOptions.Mode.stems)
                }
                .pickerStyle(.radioGroup)
                Picker("Format", selection: $o.format) {
                    Text("WAV 24-bit").tag("wav")
                    Text("WAV 32-bit float").tag("wav32f")
                    Text("AIFF 24-bit").tag("aiff")
                    Text("FLAC").tag("flac")
                    Text("MP3 320k").tag("mp3")
                }
                Picker("Sample rate", selection: $o.sampleRate) {
                    Text("48 kHz (video)").tag(48_000)
                    Text("44.1 kHz").tag(44_100)
                }
                if model.hasVideo && o.mode == .mix {
                    Toggle("Also write a video with this mix as its soundtrack", isOn: $o.muxVideo)
                }
                Toggle("Only a time range", isOn: $o.useRange)
                if o.useRange {
                    HStack {
                        TextField("Start (s)", value: $o.start, format: .number.precision(.fractionLength(3)))
                        TextField("End (s)", value: $o.end, format: .number.precision(.fractionLength(3)))
                        Button("Use playhead → end") { o.start = model.currentTime; o.end = model.duration }
                    }
                }
                LabeledContent("Destination") {
                    HStack {
                        Text(o.destination?.path ?? "Project exports folder").lineLimit(1).truncationMode(.middle)
                        Button("Choose…") {
                            let panel = NSOpenPanel()
                            panel.canChooseDirectories = true; panel.canChooseFiles = false; panel.canCreateDirectories = true
                            if panel.runModal() == .OK { o.destination = panel.url }
                        }
                    }
                }
            }
            .formStyle(.grouped)
            Text("Mute, solo and gain are applied exactly as you hear them. Every file is reopened after writing to verify duration, channels and sample rate.")
                .font(.caption).foregroundStyle(.secondary)
            HStack {
                Spacer()
                Button("Cancel") { dismiss() }.keyboardShortcut(.cancelAction)
                Button("Export") { model.export(o); dismiss() }.keyboardShortcut(.defaultAction)
            }
        }
        .padding(20)
        .frame(width: 520)
        .onAppear { o.end = model.duration }
    }
}
