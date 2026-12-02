import AppKit
import SwiftUI

@main
struct ChannelzApp: App {
    @State private var model = AppModel()

    init() {
        // When launched as a bare SwiftPM executable (no .app bundle), become a regular foreground app.
        NSApplication.shared.setActivationPolicy(.regular)
        DispatchQueue.main.async { NSApplication.shared.activate(ignoringOtherApps: true) }
    }

    var body: some Scene {
        WindowGroup("Channelz") {
            ContentView()
                .environment(model)
                .frame(minWidth: 1000, minHeight: 640)
        }
        .commands {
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
        }
    }
}
