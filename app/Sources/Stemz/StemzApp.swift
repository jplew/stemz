import AppKit
import SwiftUI

/// Handles `open -a Stemz <project>` (and `stemz review`): LaunchServices open events.
final class AppDelegate: NSObject, NSApplicationDelegate {
    var onOpen: ((URL) -> Void)?
    private var pending: [URL] = []

    func application(_ application: NSApplication, open urls: [URL]) {
        guard let url = urls.first else { return }
        if let onOpen { onOpen(url) } else { pending.append(url) }
    }

    func attach(_ handler: @escaping (URL) -> Void) {
        onOpen = handler
        if let url = pending.last { handler(url) }
        pending.removeAll()
    }
}

@main
struct StemzApp: App {
    @NSApplicationDelegateAdaptor(AppDelegate.self) private var delegate
    @State private var model = AppModel()

    init() {
        // When launched as a bare SwiftPM executable (no .app bundle), become a regular foreground app.
        NSApplication.shared.setActivationPolicy(.regular)
        DispatchQueue.main.async { NSApplication.shared.activate(ignoringOtherApps: true) }
    }

    var body: some Scene {
        WindowGroup("Stemz") {
            ContentView()
                .environment(model)
                .frame(minWidth: 1000, minHeight: 640)
                .onAppear { delegate.attach { url in model.open(url) } }
        }        .commands {
            CommandGroup(replacing: .newItem) {
                Button("Import Media…") { model.chooseMedia() }.keyboardShortcut("o")
                Button("Open Project…") { model.chooseProject() }.keyboardShortcut("o", modifiers: [.command, .shift])
            }
            CommandMenu("Playback") {
                Button(model.isPlaying ? "Pause" : "Play") { model.togglePlay() }
                    .keyboardShortcut(.space, modifiers: [])
                    .disabled(model.project == nil)
                Button("Back 1 Second") { model.nudge(-1) }.keyboardShortcut(.leftArrow, modifiers: [])
                Button("Forward 1 Second") { model.nudge(1) }.keyboardShortcut(.rightArrow, modifiers: [])
                Button("Go to Start") { model.seek(to: 0) }.keyboardShortcut(.home, modifiers: [])
            }
            CommandMenu("Review") {
                Button("Original Audio") { model.selectCandidate(number: 0) }.keyboardShortcut("0")
                ForEach(1..<10, id: \.self) { n in
                    Button(model.variants.count >= n ? "\(n). \(model.variants[n - 1].name)" : "Candidate \(n)") {
                        model.selectCandidate(number: n)
                    }
                    .keyboardShortcut(KeyEquivalent(Character(String(n))))
                    .disabled(model.variants.count < n)
                }
                Divider()
                Button("Next Candidate") { model.cycleCandidate(1) }.keyboardShortcut(.downArrow)
                Button("Previous Candidate") { model.cycleCandidate(-1) }.keyboardShortcut(.upArrow)
                Divider()
                Button("Pick Current Candidate") {
                    if let v = model.selectedVariant { model.setStatus("picked", for: v.id) }
                }
                .keyboardShortcut(.return)
                .disabled(model.selectedVariant == nil)
                Button("Reject Current Candidate") {
                    if let v = model.selectedVariant { model.setStatus("rejected", for: v.id) }
                }
                .keyboardShortcut(.delete)
                .disabled(model.selectedVariant == nil)
                Toggle("Match Loudness", isOn: Bindable(model).loudnessMatch)
                Divider()
                Button("Review") { model.workspace = .review }.keyboardShortcut("r", modifiers: [.command, .option])
                Button("Layers") { model.workspace = .layers }.keyboardShortcut("l", modifiers: [.command, .option])
            }
        }
    }
}
