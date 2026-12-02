import AVFoundation
import ChannelzCore
import Foundation

/// Sample-synchronised multitrack playback: one AVAudioPlayerNode per track, all started at the
/// same host time so stems stay aligned to the frame.
@MainActor
final class PlaybackEngine {
    private let engine = AVAudioEngine()
    private var players: [String: AVAudioPlayerNode] = [:]
    private var files: [String: AVAudioFile] = [:]
    private(set) var sampleRate: Double = 44_100
    private(set) var totalFrames: AVAudioFramePosition = 0
    private(set) var isPlaying = false
    private var startOffsetFrames: AVAudioFramePosition = 0
    private var referenceId: String?

    var duration: Double { Double(totalFrames) / sampleRate }

    func load(tracks: [(id: String, url: URL)]) throws {
        stop()
        for p in players.values { engine.detach(p) }
        players.removeAll(); files.removeAll(); referenceId = nil
        for (id, url) in tracks {
            let file = try AVAudioFile(forReading: url)
            let node = AVAudioPlayerNode()
            engine.attach(node)
            engine.connect(node, to: engine.mainMixerNode, format: file.processingFormat)
            players[id] = node
            files[id] = file
            sampleRate = file.processingFormat.sampleRate
            totalFrames = max(totalFrames, file.length)
            if referenceId == nil { referenceId = id }
        }
        engine.prepare()
        try engine.start()
    }

    func setVolume(_ volume: Float, for id: String) {
        players[id]?.volume = volume
    }

    /// Current position in seconds (derived from the audio clock while playing).
    var currentTime: Double {
        guard isPlaying, let id = referenceId, let node = players[id],
              let nodeTime = node.lastRenderTime, let pt = node.playerTime(forNodeTime: nodeTime) else {
            return Double(startOffsetFrames) / sampleRate
        }
        let played = max(0, pt.sampleTime)
        return min(duration, Double(startOffsetFrames + played) / sampleRate)
    }

    func play(from seconds: Double) {
        guard !players.isEmpty else { return }
        if !engine.isRunning { try? engine.start() }
        for p in players.values { p.stop() }
        let start = AVAudioFramePosition(max(0, min(seconds, duration)) * sampleRate)
        startOffsetFrames = start
        for (id, node) in players {
            guard let file = files[id] else { continue }
            let remaining = AVAudioFrameCount(max(0, file.length - start))
            if remaining > 0 {
                node.scheduleSegment(file, startingFrame: start, frameCount: remaining, at: nil)
            }
        }
        // Start every node at one shared host time slightly in the future => frame-aligned start.
        let hostTime = mach_absolute_time() + AVAudioTime.hostTime(forSeconds: 0.05)
        let when = AVAudioTime(hostTime: hostTime)
        for node in players.values { node.play(at: when) }
        isPlaying = true
    }

    func pause() {
        let t = currentTime
        for p in players.values { p.stop() }
        startOffsetFrames = AVAudioFramePosition(t * sampleRate)
        isPlaying = false
    }

    func stop() {
        for p in players.values { p.stop() }
        isPlaying = false
        startOffsetFrames = 0
    }

    func seek(to seconds: Double) {
        if isPlaying { play(from: seconds) } else { startOffsetFrames = AVAudioFramePosition(max(0, min(seconds, duration)) * sampleRate) }
    }
}
