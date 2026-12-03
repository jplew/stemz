import AVFoundation
import XCTest
@testable import StemzCore

final class CoreTests: XCTestCase {
    var tmp: URL!

    override func setUpWithError() throws {
        tmp = FileManager.default.temporaryDirectory.appendingPathComponent("stemz-tests-\(UUID().uuidString)")
        try FileManager.default.createDirectory(at: tmp, withIntermediateDirectories: true)
    }

    // A manifest shaped exactly like stemz writes it, including fields the app doesn't model.
    static let manifestJSON = """
    {
      "schemaVersion": 1, "id": "prj_1", "name": "clip", "createdAt": "2026-12-02T00:00:00+00:00",
      "updatedAt": "2026-12-02T00:00:00+00:00", "engineVersion": "0.1.0", "futureField": {"keep": [1, 2, 3]},
      "source": {"path": "/x/clip.mp4", "fileName": "clip.mp4", "sha256": "ab", "readOnly": true,
                 "probe": {"path": "/x/clip.mp4", "formatName": "mov", "durationSec": 4.06, "sizeBytes": 10,
                           "hasVideo": true, "hasAudio": true,
                           "audio": {"codec": "aac", "sampleRate": 32000, "channels": 2, "channelLayout": "stereo",
                                     "durationSec": 4.06, "startTimeSec": 0.0},
                           "video": {"codec": "h264", "width": 854, "height": 480, "frameRate": 24.0,
                                     "durationSec": 4.04, "startTimeSec": 0.0}}},
      "working": {"path": "working/source.wav", "sampleRate": 44100, "channels": 2, "frames": 179078, "format": "wav/float32"},
      "runs": [{"id": "run_1", "stage": "separate", "status": "complete", "startedAt": "t", "finishedAt": "t2",
                "engineVersion": "0.1.0", "outputDir": "runs/run_1", "error": null, "elapsedSec": 2.5,
                "model": {"name": "htdemucs", "bagModels": ["955717e8"], "torch": "2.5.1"},
                "settings": {"shifts": 2, "overlap": 0.25, "device": "cpu", "split": true, "seed": 0}}],
      "tracks": [
        {"id": "trk_source", "name": "Original mix", "kind": "source", "category": "mix", "path": "working/source.wav",
         "frames": 179078, "sampleRate": 44100, "channels": 2, "offsetFrames": 0, "runId": null, "gainDb": 0.0,
         "muted": true, "solo": false, "note": "Decoded copy"},
        {"id": "trk_a", "name": "Percussive", "kind": "stem", "category": "percussive", "stem": "drums",
         "path": "runs/run_1/drums.wav", "frames": 179078, "sampleRate": 44100, "channels": 2, "offsetFrames": 0,
         "runId": "run_1", "gainDb": 0.0, "muted": false, "solo": false, "hint": "footsteps"}
      ],
      "regions": [], "labels": {}
    }
    """

    func writeProject() throws -> ProjectStore {
        let root = tmp.appendingPathComponent("clip.stemz")
        try FileManager.default.createDirectory(at: root, withIntermediateDirectories: true)
        try Self.manifestJSON.data(using: .utf8)!.write(to: root.appendingPathComponent("project.json"))
        return ProjectStore(root: root)
    }

    func testDecodesEngineManifest() throws {
        let m = try writeProject().load()
        XCTAssertEqual(m.tracks.count, 2)
        XCTAssertEqual(m.runs.first?.modelName, "htdemucs")
        XCTAssertEqual(m.source.probe.video?.frameRate, 24)
        XCTAssertEqual(m.durationSec, 179078.0 / 44100.0, accuracy: 1e-9)
        XCTAssertNil(m.tracks[0].runId)
        XCTAssertTrue(m.runs[0].settings.displayPairs.contains { $0 == ("shifts", "2") })
    }

    func testTrackEditsPreserveUnknownFieldsAndRejectNonEditable() throws {
        let store = try writeProject()
        let m = try store.updateTracks(["trk_a": ["name": "Footsteps", "category": "effects", "gainDb": -3.5, "path": "evil.wav"]])
        let t = try XCTUnwrap(m.tracks.first { $0.id == "trk_a" })
        XCTAssertEqual(t.name, "Footsteps")
        XCTAssertEqual(t.category, "effects")
        XCTAssertEqual(t.gainDb, -3.5)
        XCTAssertEqual(t.path, "runs/run_1/drums.wav", "path is not user-editable")
        let raw = try JSONSerialization.jsonObject(with: Data(contentsOf: store.manifestURL)) as! [String: Any]
        XCTAssertNotNil(raw["futureField"], "fields unknown to the app must survive an edit")
        XCTAssertNotNil(raw["regions"])
        XCTAssertThrowsError(try store.updateTracks(["nope": ["name": "x"]]))
    }

    func testMuteSoloRulesMatchEngine() {
        var s: [String: ChannelState] = ["a": .init(), "b": .init(muted: true), "c": .init(solo: true)]
        XCTAssertFalse(Mixer.isAudible("a", in: s))
        XCTAssertFalse(Mixer.isAudible("b", in: s))
        XCTAssertTrue(Mixer.isAudible("c", in: s))
        s["c"]?.solo = false
        XCTAssertTrue(Mixer.isAudible("a", in: s))
        XCTAssertFalse(Mixer.isAudible("b", in: s))
        s["b"]?.solo = true  // muted beats solo
        XCTAssertFalse(Mixer.isAudible("b", in: s))
        XCTAssertEqual(Mixer.linearGain(db: -6.0206), 0.5, accuracy: 1e-4)
        XCTAssertEqual(Mixer.linearGain(db: -60), 0)
    }

    func testOverridesJSONRoundTrips() throws {
        let json = try Mixer.overridesJSON(["a": .init(gainDb: -3, muted: false, solo: true)])
        let obj = try JSONSerialization.jsonObject(with: Data(json.utf8)) as! [String: [String: Any]]
        XCTAssertEqual(obj["a"]?["gainDb"] as? Double, -3)
        XCTAssertEqual(obj["a"]?["solo"] as? Bool, true)
    }

    func testEventParsing() {
        XCTAssertEqual(EngineEvent.parse(line: #"{"event":"progress","stage":"separate","fraction":0.5}"#),
                       .progress(stage: "separate", fraction: 0.5))
        XCTAssertEqual(EngineEvent.parse(line: #"{"event":"error","message":"boom","kind":"ValueError"}"#),
                       .error(message: "boom", kind: "ValueError"))
        XCTAssertNil(EngineEvent.parse(line: "not json"))
        if case .result(let cmd, let data)? = EngineEvent.parse(line: #"{"event":"result","command":"create","data":{"projectDir":"/p"}}"#) {
            XCTAssertEqual(cmd, "create"); XCTAssertEqual(data["projectDir"]?.stringValue, "/p")
        } else { XCTFail("result not parsed") }
    }

    func testLineBufferHandlesSplitChunks() {
        var b = LineBuffer()
        XCTAssertEqual(b.append(Data("{\"a\":".utf8)), [])
        XCTAssertEqual(b.append(Data("1}\n{\"b\"".utf8)), ["{\"a\":1}"])
        XCTAssertEqual(b.append(Data(":2}\n".utf8)), ["{\"b\":2}"])
        XCTAssertNil(b.flush())
    }

    func fakeEngine(_ body: String) throws -> EngineClient {
        let url = tmp.appendingPathComponent("fake-engine.sh")
        try ("#!/bin/sh\n" + body).write(to: url, atomically: true, encoding: .utf8)
        try FileManager.default.setAttributes([.posixPermissions: 0o755], ofItemAtPath: url.path)
        return EngineClient(executable: url)
    }

    func testEngineClientStreamsEventsAndReturnsResult() async throws {
        let engine = try fakeEngine("""
        echo '{"event":"stage","stage":"separate","message":"go"}'
        echo '{"event":"progress","stage":"separate","fraction":0.5}'
        echo 'log line on stderr' 1>&2
        echo "{\\"event\\":\\"result\\",\\"command\\":\\"echo\\",\\"data\\":{\\"arg\\":\\"$1\\"}}"
        """)
        final class Box: @unchecked Sendable { var events: [EngineEvent] = []; let lock = NSLock() }
        let box = Box()
        let result = try await engine.run(["hello"]) { ev in box.lock.lock(); box.events.append(ev); box.lock.unlock() }
        XCTAssertEqual(result["arg"]?.stringValue, "hello")
        XCTAssertTrue(box.events.contains(.progress(stage: "separate", fraction: 0.5)))
    }

    func testEngineClientSurfacesErrors() async throws {
        let engine = try fakeEngine("""
        echo 'Traceback...' 1>&2
        echo '{"event":"error","message":"Model not installed","kind":"FileNotFoundError"}'
        exit 1
        """)
        do {
            _ = try await engine.run([])
            XCTFail("expected failure")
        } catch let e as EngineFailure {
            XCTAssertEqual(e.message, "Model not installed")
            XCTAssertTrue(e.stderrTail.contains("Traceback"))
        }
    }

    func testEngineClientCancellationTerminatesProcess() async throws {
        let engine = try fakeEngine("trap 'exit 130' INT; sleep 30 & wait")
        let task = Task { try await engine.run([]) }
        try await Task.sleep(nanoseconds: 300_000_000)
        task.cancel()
        let started = Date()
        do { _ = try await task.value; XCTFail("expected cancellation") } catch {}
        XCTAssertLessThan(Date().timeIntervalSince(started), 5)
    }

    func testWaveformPeaks() throws {
        let url = tmp.appendingPathComponent("tone.wav")
        let fmt = AVAudioFormat(standardFormatWithSampleRate: 44100, channels: 2)!
        let n = 44100
        try autoreleasepool {
        let file = try AVAudioFile(forWriting: url, settings: fmt.settings)
        let buf = AVAudioPCMBuffer(pcmFormat: fmt, frameCapacity: AVAudioFrameCount(n))!
        buf.frameLength = AVAudioFrameCount(n)
        for i in 0..<n {
            let v = Float(0.5 * sin(2 * Double.pi * 220 * Double(i) / 44100))
            buf.floatChannelData![0][i] = v; buf.floatChannelData![1][i] = v
        }
        try file.write(from: buf)
        }  // AVAudioFile finalises the WAV header when released
        let peaks = try WaveformPeaks.compute(url: url, buckets: 100)
        XCTAssertEqual(peaks.maxs.count, 100)
        XCTAssertEqual(peaks.duration, 1.0, accuracy: 1e-6)
        XCTAssertEqual(Double(peaks.maxs.max()!), 0.5, accuracy: 0.01)
        XCTAssertEqual(peaks.peakDb, 20 * log10(0.5), accuracy: 0.2)
        XCTAssertEqual(peaks.rmsDb, 20 * log10(0.5 / 2.0.squareRoot()), accuracy: 0.05)  // sine RMS = A/√2
    }

    func testDecodesVariantsWithListenRanges() throws {
        var obj = try JSONSerialization.jsonObject(with: Self.manifestJSON.data(using: .utf8)!) as! [String: Any]
        obj["variants"] = [[
            "id": "var_1", "name": "Duck", "note": "quieter leak", "status": "picked", "createdAt": "t",
            "recipe": ["steps": [], "mix": [["track": "a"]],
                       "listen": [["start": 8.4, "end": 9.5, "label": "leak"], ["start": 3, "end": 1]]],
            "stepTracks": ["a": "trk_a"], "mix": [["trackId": "trk_a", "gainDb": 0]],
            "review": ["path": "variants/var_1/review.wav", "sampleRate": 44100, "frames": 179078, "rmsDb": -43.0, "peakDb": -19.5],
            "files": [["path": "/x/a.wav", "kind": "audio", "ok": true], ["path": "/x/a.mp4", "kind": "video", "ok": true]],
            "reviewerNote": NSNull(),
        ]]
        let data = try JSONSerialization.data(withJSONObject: obj)
        let m = try JSONDecoder().decode(ProjectManifest.self, from: data)
        let v = try XCTUnwrap(m.variants?.first)
        XCTAssertTrue(v.isPicked)
        XCTAssertEqual(v.review.rmsDb, -43.0)
        XCTAssertEqual(v.files?.map(\.kind), ["audio", "video"])
        XCTAssertEqual(v.listen, [.init(start: 8.4, end: 9.5, label: "leak")])  // the inverted range is dropped
        // Projects without variants (older engine) still decode.
        XCTAssertNil(try writeProject().load().variants)
    }

    func testTimecode() {
        XCTAssertEqual(Timecode.format(65.25), "1:05.250")
        XCTAssertEqual(Timecode.smpte(3661.5, fps: 24), "01:01:01:12")
    }
}
