import Foundation

public enum ProjectStoreError: LocalizedError {
    case notAProject(URL)
    case unsupportedSchema(Int)
    case unknownTrack(String)

    public var errorDescription: String? {
        switch self {
        case .notAProject(let u): "Not a Channelz project: \(u.path)"
        case .unsupportedSchema(let v): "Unsupported project schema v\(v)"
        case .unknownTrack(let id): "No track \(id)"
        }
    }
}

/// Reads and edits a project folder. Edits go through the raw JSON dictionary so fields the app
/// doesn't model are preserved exactly; writes are atomic (temp file + rename), matching the engine.
/// Only user-editable track fields can be changed here; processing results are the engine's job.
public struct ProjectStore: Sendable {
    public static let manifestName = "project.json"
    public static let supportedSchema = 1
    public static let editableTrackKeys: Set<String> = ["name", "category", "gainDb", "muted", "solo", "note"]

    public let root: URL
    public init(root: URL) { self.root = root }

    public var manifestURL: URL { root.appendingPathComponent(Self.manifestName) }

    public func url(for relativePath: String) -> URL { root.appendingPathComponent(relativePath) }

    public func load() throws -> ProjectManifest {
        guard FileManager.default.fileExists(atPath: manifestURL.path) else { throw ProjectStoreError.notAProject(root) }
        let data = try Data(contentsOf: manifestURL)
        let m = try JSONDecoder().decode(ProjectManifest.self, from: data)
        guard m.schemaVersion == Self.supportedSchema else { throw ProjectStoreError.unsupportedSchema(m.schemaVersion) }
        return m
    }

    /// Apply edits to several tracks in one atomic write. `changes` maps trackId -> {field: value}.
    @discardableResult
    public func updateTracks(_ changes: [String: [String: Any]]) throws -> ProjectManifest {
        let data = try Data(contentsOf: manifestURL)
        guard var obj = try JSONSerialization.jsonObject(with: data) as? [String: Any],
              var tracks = obj["tracks"] as? [[String: Any]] else { throw ProjectStoreError.notAProject(root) }
        for (trackId, fields) in changes {
            guard let idx = tracks.firstIndex(where: { ($0["id"] as? String) == trackId }) else {
                throw ProjectStoreError.unknownTrack(trackId)
            }
            for (k, v) in fields where Self.editableTrackKeys.contains(k) { tracks[idx][k] = v }
        }
        obj["tracks"] = tracks
        obj["updatedAt"] = ISO8601DateFormatter().string(from: Date())
        let out = try JSONSerialization.data(withJSONObject: obj, options: [.prettyPrinted, .sortedKeys, .withoutEscapingSlashes])
        let tmp = root.appendingPathComponent(".project.json.app.tmp")
        try out.write(to: tmp)
        _ = try FileManager.default.replaceItemAt(manifestURL, withItemAt: tmp)
        return try load()
    }

    /// Projects are folders with a `.channelz` suffix containing a manifest.
    public static func isProject(_ url: URL) -> Bool {
        FileManager.default.fileExists(atPath: url.appendingPathComponent(manifestName).path)
    }
}
