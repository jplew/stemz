import Foundation

/// Live mixer state for one track, kept by the app and persisted to the manifest.
public struct ChannelState: Equatable, Sendable {
    public var gainDb: Double
    public var muted: Bool
    public var solo: Bool

    public init(gainDb: Double = 0, muted: Bool = false, solo: Bool = false) {
        self.gainDb = gainDb; self.muted = muted; self.solo = solo
    }

    public init(track: ProjectManifest.Track) {
        self.init(gainDb: track.gainDb, muted: track.muted, solo: track.solo)
    }
}

public enum Mixer {
    public static let minGainDb = -60.0
    public static let maxGainDb = 12.0

    /// dB to linear amplitude; anything at or below `minGainDb` is silence.
    public static func linearGain(db: Double) -> Float {
        db <= minGainDb ? 0 : Float(pow(10, db / 20))
    }

    /// Same rules as the engine's `active_tracks`: if any track is soloed only soloed tracks play;
    /// muted tracks never play.
    public static func isAudible(_ id: String, in states: [String: ChannelState]) -> Bool {
        guard let s = states[id], !s.muted else { return false }
        let anySolo = states.values.contains { $0.solo }
        return anySolo ? s.solo : true
    }

    /// Effective playback volume for a track given the whole mixer.
    public static func effectiveVolume(_ id: String, in states: [String: ChannelState]) -> Float {
        guard isAudible(id, in: states), let s = states[id] else { return 0 }
        return linearGain(db: s.gainDb)
    }

    /// `--overrides` JSON for `channelz-engine export` so an export matches what the user hears.
    public static func overridesJSON(_ states: [String: ChannelState]) throws -> String {
        var dict: [String: [String: Any]] = [:]
        for (id, s) in states { dict[id] = ["gainDb": s.gainDb, "muted": s.muted, "solo": s.solo] }
        let data = try JSONSerialization.data(withJSONObject: dict, options: [.sortedKeys])
        return String(decoding: data, as: UTF8.self)
    }
}

public enum Timecode {
    /// "m:ss.mmm" for display.
    public static func format(_ seconds: Double) -> String {
        let s = max(0, seconds.isFinite ? seconds : 0)
        let m = Int(s) / 60
        let rest = s - Double(m * 60)
        return String(format: "%d:%06.3f", m, rest)
    }

    /// SMPTE-style HH:MM:SS:FF at an integer frame rate (non-drop).
    public static func smpte(_ seconds: Double, fps: Double) -> String {
        let f = max(1, Int(fps.rounded()))
        let total = Int((max(0, seconds) * Double(f)).rounded(.down))
        let ff = total % f, ss = (total / f) % 60, mm = (total / f / 60) % 60, hh = total / f / 3600
        return String(format: "%02d:%02d:%02d:%02d", hh, mm, ss, ff)
    }
}
