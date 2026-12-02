import StemzCore
import SwiftUI
import UniformTypeIdentifiers

struct ContentView: View {
    @Environment(AppModel.self) private var model
    @State private var showInspector = true
    @State private var showExport = false

    var body: some View {
        @Bindable var model = model
        Group {
            if model.project == nil {
                WelcomeView()
            } else if model.workspace == .review {
                ReviewView()
            } else {
                ProjectView()
                    .inspector(isPresented: $showInspector) {
                        InspectorView().inspectorColumnWidth(min: 260, ideal: 300, max: 420)
                    }
            }
        }
        .safeAreaInset(edge: .bottom, spacing: 0) {
            if let job = model.job { JobBar(job: job) }
        }
        .toolbar { toolbar }
        .navigationTitle(model.project?.name ?? "Stemz")
        .navigationSubtitle(model.project.map { "\($0.source.fileName) · \(Timecode.format($0.durationSec))" } ?? "")
        .dropDestination(for: URL.self) { urls, _ in
            guard let url = urls.first, !model.isBusy else { return false }
            model.open(url)
            return true
        }
        .sheet(isPresented: $showExport) { ExportSheet() }
        .sheet(item: $model.deriveRequest) { req in DeriveSheet(request: req) }
        .alert("Stemz", isPresented: Binding(get: { model.errorMessage != nil }, set: { if !$0 { model.errorMessage = nil } })) {
            Button("OK", role: .cancel) {}
        } message: {
            Text(model.errorMessage ?? "")
        }
    }

    @ToolbarContentBuilder
    private var toolbar: some ToolbarContent {
        ToolbarItemGroup(placement: .navigation) {
            Button { model.chooseMedia() } label: { Label("Import", systemImage: "square.and.arrow.down") }
                .disabled(model.isBusy)
                .help("Import a video or audio file (⌘O)")
        }
        ToolbarItem(placement: .principal) {
            if model.project != nil {
                Picker("Workspace", selection: Bindable(model).workspace) {
                    ForEach(Workspace.allCases) { w in Text(w.label).tag(w) }
                }
                .pickerStyle(.segmented)
                .frame(width: 180)
                .help("Review: compare candidates against the video. Layers: separated stems and manual edits.")
            }
        }
        ToolbarItemGroup(placement: .primaryAction) {
            if model.project != nil, model.workspace == .layers {
                Picker("Model", selection: Bindable(model).selectedModel) {
                    ForEach(model.models) { m in
                        Text(m.installed ? m.name : "\(m.name) (not installed)").tag(m.name)
                    }
                }
                .frame(width: 210)
                .help("Separation model")
                Picker("Passes", selection: Bindable(model).shifts) {
                    ForEach(1...5, id: \.self) { n in Text(n == 1 ? "1 pass" : "\(n) passes").tag(n) }
                }
                .frame(width: 100)
                .help("Random-shift passes averaged together: higher is slightly cleaner and proportionally slower")
                Button { model.separate() } label: { Label("Separate", systemImage: "waveform.path.ecg") }
                    .disabled(model.isBusy || !(model.models.first { $0.name == model.selectedModel }?.installed ?? false))
                    .help("Run separation locally (offline)")
                Button { showExport = true } label: { Label("Export", systemImage: "square.and.arrow.up") }
                    .disabled(model.isBusy)
                Button { showInspector.toggle() } label: { Label("Inspector", systemImage: "sidebar.right") }
            }
        }
    }
}

struct WelcomeView: View {
    @Environment(AppModel.self) private var model

    var body: some View {
        VStack(spacing: 18) {
            Image(systemName: "waveform.badge.magnifyingglass")
                .font(.system(size: 56, weight: .light))
                .foregroundStyle(.secondary)
            Text("Drop a video or audio file").font(.title2.weight(.semibold))
            Text("Stemz separates it into music, percussive/effects and dialogue layers on this Mac.\nThe original file is never modified and nothing is uploaded.")
                .multilineTextAlignment(.center)
                .foregroundStyle(.secondary)
            HStack {
                Button("Import Media…") { model.chooseMedia() }.keyboardShortcut(.defaultAction)
                Button("Open Project…") { model.chooseProject() }
            }
            .disabled(model.isBusy || model.engine == nil)
        }
        .padding(40)
        .frame(maxWidth: .infinity, maxHeight: .infinity)
    }
}

struct JobBar: View {
    @Environment(AppModel.self) private var model
    let job: JobState

    var body: some View {
        HStack(spacing: 12) {
            if let f = job.fraction {
                ProgressView(value: f).frame(width: 220)
                Text("\(Int(f * 100))%").monospacedDigit().foregroundStyle(.secondary)
            } else {
                ProgressView().controlSize(.small)
            }
            VStack(alignment: .leading, spacing: 1) {
                Text(job.title).font(.callout.weight(.medium))
                Text(job.message.isEmpty ? job.stage : job.message).font(.caption).foregroundStyle(.secondary).lineLimit(1)
            }
            Spacer()
            if let w = job.warnings.last {
                Label(w, systemImage: "exclamationmark.triangle").font(.caption).foregroundStyle(.orange).lineLimit(1)
            }
            Button("Cancel") { model.cancelJob() }
        }
        .padding(.horizontal, 14)
        .padding(.vertical, 8)
        .background(.bar)
    }
}
