import Foundation

/// One JSON Lines event from `channelz-engine`.
public enum EngineEvent: Equatable, Sendable {
    case stage(name: String, message: String)
    case progress(stage: String, fraction: Double)
    case warning(String)
    case result(command: String, data: JSONValue)
    case error(message: String, kind: String)

    public static func parse(line: String) -> EngineEvent? {
        guard let data = line.data(using: .utf8),
              let v = try? JSONDecoder().decode(JSONValue.self, from: data),
              let event = v["event"]?.stringValue else { return nil }
        switch event {
        case "stage": return .stage(name: v["stage"]?.stringValue ?? "", message: v["message"]?.stringValue ?? "")
        case "progress":
            if case .number(let f)? = v["fraction"] { return .progress(stage: v["stage"]?.stringValue ?? "", fraction: f) }
            return nil
        case "warning": return .warning(v["message"]?.stringValue ?? "")
        case "result": return .result(command: v["command"]?.stringValue ?? "", data: v["data"] ?? .null)
        case "error": return .error(message: v["message"]?.stringValue ?? "Unknown error", kind: v["kind"]?.stringValue ?? "error")
        default: return nil
        }
    }
}

public struct EngineFailure: LocalizedError, Sendable {
    public var message: String
    public var kind: String
    public var stderrTail: String
    public var errorDescription: String? { message }
}

/// Splits a byte stream into lines across arbitrary chunk boundaries.
public struct LineBuffer: Sendable {
    private var pending = Data()
    public init() {}

    public mutating func append(_ chunk: Data) -> [String] {
        pending.append(chunk)
        var lines: [String] = []
        while let nl = pending.firstIndex(of: 0x0A) {
            let lineData = pending[pending.startIndex..<nl]
            lines.append(String(decoding: lineData, as: UTF8.self))
            pending.removeSubrange(pending.startIndex...nl)
        }
        return lines
    }

    public mutating func flush() -> String? {
        guard !pending.isEmpty else { return nil }
        defer { pending.removeAll() }
        return String(decoding: pending, as: UTF8.self)
    }
}

/// Locates and runs the engine CLI as a subprocess.
public final class EngineClient: @unchecked Sendable {
    public let executable: URL

    public init(executable: URL) { self.executable = executable }

    /// Search order: $CHANNELZ_ENGINE, a bundled engine in the app's Resources, the path recorded at
    /// build time (`engine-path.txt` in Resources), then repo checkouts above the running binary.
    public static func locate(bundle: Bundle = .main, environment: [String: String] = ProcessInfo.processInfo.environment) -> EngineClient? {
        let fm = FileManager.default
        var candidates: [URL] = []
        if let env = environment["CHANNELZ_ENGINE"] { candidates.append(URL(fileURLWithPath: env)) }
        if let res = bundle.resourceURL {
            candidates.append(res.appendingPathComponent("engine/bin/channelz-engine"))
            if let txt = try? String(contentsOf: res.appendingPathComponent("engine-path.txt"), encoding: .utf8) {
                candidates.append(URL(fileURLWithPath: txt.trimmingCharacters(in: .whitespacesAndNewlines)))
            }
        }
        var dir = bundle.bundleURL
        for _ in 0..<8 {
            candidates.append(dir.appendingPathComponent("engine/.venv/bin/channelz-engine"))
            dir = dir.deletingLastPathComponent()
        }
        return candidates.first { fm.isExecutableFile(atPath: $0.path) }.map(EngineClient.init(executable:))
    }

    /// Run a command, delivering events as they arrive. Returns the final `result` payload.
    /// Cancelling the calling Task terminates the subprocess.
    public func run(_ arguments: [String], onEvent: @escaping @Sendable (EngineEvent) -> Void = { _ in }) async throws -> JSONValue {
        let process = Process()
        process.executableURL = executable
        process.arguments = arguments
        var env = ProcessInfo.processInfo.environment
        env["PYTHONUNBUFFERED"] = "1"
        // GUI apps get a minimal PATH; make Homebrew's ffmpeg visible during development.
        env["PATH"] = ["/opt/homebrew/bin", "/usr/local/bin", env["PATH"] ?? "/usr/bin:/bin"].joined(separator: ":")
        process.environment = env
        let out = Pipe(), err = Pipe()
        process.standardOutput = out
        process.standardError = err

        final class State: @unchecked Sendable {
            let lock = NSLock()
            var buffer = LineBuffer()
            var result: JSONValue?
            var failure: (String, String)?
            var stderr = Data()
        }
        let state = State()

        let handle: @Sendable (String) -> Void = { line in
            guard let ev = EngineEvent.parse(line: line) else { return }
            state.lock.lock()
            switch ev {
            case .result(_, let data): state.result = data
            case .error(let m, let k): state.failure = (m, k)
            default: break
            }
            state.lock.unlock()
            onEvent(ev)
        }

        out.fileHandleForReading.readabilityHandler = { h in
            let chunk = h.availableData
            guard !chunk.isEmpty else { return }
            state.lock.lock()
            let lines = state.buffer.append(chunk)
            state.lock.unlock()
            lines.forEach(handle)
        }
        err.fileHandleForReading.readabilityHandler = { h in
            let chunk = h.availableData
            guard !chunk.isEmpty else { return }
            state.lock.lock()
            state.stderr.append(chunk)
            if state.stderr.count > 64_000 { state.stderr.removeFirst(state.stderr.count - 64_000) }
            state.lock.unlock()
        }

        let status: Int32 = try await withTaskCancellationHandler {
            try await withCheckedThrowingContinuation { (cont: CheckedContinuation<Int32, Error>) in
                process.terminationHandler = { p in cont.resume(returning: p.terminationStatus) }
                do { try process.run() } catch { cont.resume(throwing: error) }
            }
        } onCancel: {
            if process.isRunning { process.interrupt() }
        }

        out.fileHandleForReading.readabilityHandler = nil
        err.fileHandleForReading.readabilityHandler = nil
        let rest = out.fileHandleForReading.readDataToEndOfFile()
        let lines: [String] = state.lock.withLock {
            var l = state.buffer.append(rest)
            if let tail = state.buffer.flush() { l.append(tail) }
            return l
        }
        lines.forEach(handle)

        let (failure, result, stderrData) = state.lock.withLock { (state.failure, state.result, state.stderr) }
        let stderrTail = String(decoding: stderrData.suffix(4000), as: UTF8.self)
        if Task.isCancelled { throw CancellationError() }
        if let (m, k) = failure { throw EngineFailure(message: m, kind: k, stderrTail: stderrTail) }
        guard status == 0, let r = result else {
            throw EngineFailure(message: "Engine exited with status \(status)", kind: "exit", stderrTail: stderrTail)
        }
        return r
    }
}
