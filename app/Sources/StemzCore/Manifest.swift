import Foundation

/// Typed view of a project's `project.json` (schema v1, written by stemz).
/// Decoding is lenient: unknown fields are ignored so the engine can add data without breaking the app.
public struct ProjectManifest: Codable, Equatable, Sendable {
    public var schemaVersion: Int
    public var id: String
    public var name: String
    public var createdAt: String
    public var updatedAt: String?
    public var engineVersion: String?
    public var source: Source
    public var working: Working
    public var runs: [Run]
    public var tracks: [Track]
    public var exports: [ExportRecord]?
    public var variants: [Variant]?

    /// A candidate proposed by an agent (or person): a rendered recipe awaiting review.
    public struct Variant: Codable, Equatable, Identifiable, Sendable {
        public var id: String
        public var name: String
        public var note: String?
        public var status: String
        public var createdAt: String
        public var recipe: JSONValue?
        public var review: Review
        public var files: [FileRef]?
        public var reviewerNote: String?

        public struct Review: Codable, Equatable, Sendable {
            public var path: String
            public var rmsDb: Double?
            public var peakDb: Double?
        }

        public struct FileRef: Codable, Equatable, Sendable {
            public var path: String
            public var kind: String?
        }

        /// Time ranges the agent asks the reviewer to focus on (`recipe.listen`).
        public struct ListenRange: Equatable, Sendable, Hashable {
            public var start: Double
            public var end: Double
            public var label: String?
        }

        public var listen: [ListenRange] {
            guard case .array(let items)? = recipe?["listen"] else { return [] }
            return items.compactMap { item in
                guard let s = item["start"]?.doubleValue, let e = item["end"]?.doubleValue, e > s else { return nil }
                return ListenRange(start: s, end: e, label: item["label"]?.stringValue)
            }
        }

        public var isPicked: Bool { status == "picked" }
        public var isRejected: Bool { status == "rejected" }
    }

    public struct Source: Codable, Equatable, Sendable {
        public var path: String
        public var fileName: String
        public var sha256: String
        public var probe: Probe
        public var readOnly: Bool?
    }

    public struct Probe: Codable, Equatable, Sendable {
        public var path: String?
        public var formatName: String?
        public var durationSec: Double
        public var sizeBytes: Int?
        public var hasVideo: Bool
        public var hasAudio: Bool
        public var audio: AudioInfo?
        public var video: VideoInfo?
    }

    public struct AudioInfo: Codable, Equatable, Sendable {
        public var codec: String?
        public var sampleRate: Int?
        public var channels: Int?
        public var channelLayout: String?
        public var durationSec: Double?
    }

    public struct VideoInfo: Codable, Equatable, Sendable {
        public var codec: String?
        public var width: Int?
        public var height: Int?
        public var frameRate: Double?
        public var durationSec: Double?
    }

    public struct Working: Codable, Equatable, Sendable {
        public var path: String
        public var sampleRate: Int
        public var channels: Int
        public var frames: Int
    }

    public struct Run: Codable, Equatable, Identifiable, Sendable {
        public var id: String
        public var stage: String
        public var model: JSONValue
        public var settings: JSONValue
        public var status: String
        public var startedAt: String
        public var finishedAt: String?
        public var engineVersion: String?
        public var outputDir: String?
        public var error: String?
        public var elapsedSec: Double?

        public var modelName: String { model["name"]?.stringValue ?? "?" }
    }

    public struct Track: Codable, Equatable, Identifiable, Sendable {
        public var id: String
        public var name: String
        public var kind: String
        public var category: String
        public var stem: String?
        public var path: String
        public var frames: Int
        public var sampleRate: Int
        public var channels: Int
        public var offsetFrames: Int
        public var runId: String?
        public var gainDb: Double
        public var muted: Bool
        public var solo: Bool
        public var hint: String?
        public var note: String?
    }

    public struct ExportRecord: Codable, Equatable, Identifiable, Sendable {
        public var id: String
        public var createdAt: String
        public var mode: String
        public var format: String
        public var outDir: String
        public var ok: Bool
    }

    public var durationSec: Double { Double(working.frames) / Double(working.sampleRate) }
}

public enum TrackCategory: String, CaseIterable, Sendable {
    case mix, music, dialogue, effects, ambience, percussive, other

    public var label: String {
        switch self {
        case .mix: "Mix"
        case .music: "Music"
        case .dialogue: "Dialogue"
        case .effects: "Effects"
        case .ambience: "Ambience"
        case .percussive: "Percussive"
        case .other: "Other"
        }
    }
}

/// Minimal JSON value for free-form manifest fields (model descriptors, settings).
public enum JSONValue: Codable, Equatable, Sendable {
    case string(String), number(Double), bool(Bool), object([String: JSONValue]), array([JSONValue]), null

    public init(from decoder: Decoder) throws {
        let c = try decoder.singleValueContainer()
        if c.decodeNil() { self = .null }
        else if let b = try? c.decode(Bool.self) { self = .bool(b) }
        else if let n = try? c.decode(Double.self) { self = .number(n) }
        else if let s = try? c.decode(String.self) { self = .string(s) }
        else if let a = try? c.decode([JSONValue].self) { self = .array(a) }
        else { self = .object(try c.decode([String: JSONValue].self)) }
    }

    public func encode(to encoder: Encoder) throws {
        var c = encoder.singleValueContainer()
        switch self {
        case .string(let s): try c.encode(s)
        case .number(let n): try c.encode(n)
        case .bool(let b): try c.encode(b)
        case .object(let o): try c.encode(o)
        case .array(let a): try c.encode(a)
        case .null: try c.encodeNil()
        }
    }

    public subscript(key: String) -> JSONValue? {
        if case .object(let o) = self { return o[key] }
        return nil
    }

    public var doubleValue: Double? {
        if case .number(let n) = self { return n }
        return nil
    }

    public var stringValue: String? {
        switch self {
        case .string(let s): s
        case .number(let n): n == n.rounded() ? String(Int(n)) : String(n)
        case .bool(let b): String(b)
        default: nil
        }
    }

    /// Flat "key: value" pairs for display in an inspector.
    public var displayPairs: [(String, String)] {
        guard case .object(let o) = self else { return [] }
        return o.keys.sorted().compactMap { k in
            guard let v = o[k] else { return nil }
            switch v {
            case .array(let a): return (k, a.compactMap(\.stringValue).joined(separator: ", "))
            case .object: return (k, "…")
            case .null: return (k, "—")
            default: return (k, v.stringValue ?? "")
            }
        }
    }
}
