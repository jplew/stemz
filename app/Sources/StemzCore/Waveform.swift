import AVFoundation
import Foundation

/// Min/max peak pairs for drawing a waveform, computed by streaming the file in blocks.
public struct WaveformPeaks: Sendable, Equatable {
    public var mins: [Float]
    public var maxs: [Float]
    public var duration: Double
    /// RMS level over every sample of every channel, in dBFS (same definition as the engine).
    public var rmsDb: Double = -.infinity

    public static let empty = WaveformPeaks(mins: [], maxs: [], duration: 0)

    /// Reads `url` and reduces it to `buckets` min/max pairs (channels are averaged).
    public static func compute(url: URL, buckets: Int = 1200) throws -> WaveformPeaks {
        let file = try AVAudioFile(forReading: url, commonFormat: .pcmFormatFloat32, interleaved: false)
        let total = Int(file.length)
        guard total > 0, buckets > 0 else { return .empty }
        let channels = Int(file.processingFormat.channelCount)
        let perBucket = max(1, Int((Double(total) / Double(buckets)).rounded(.up)))
        let n = Int((Double(total) / Double(perBucket)).rounded(.up))
        var mins = [Float](repeating: 0, count: n)
        var maxs = [Float](repeating: 0, count: n)
        let blockFrames = AVAudioFrameCount(max(perBucket, 65_536))
        guard let buf = AVAudioPCMBuffer(pcmFormat: file.processingFormat, frameCapacity: blockFrames) else { return .empty }
        var frame = 0
        var bucketMin: Float = .greatestFiniteMagnitude, bucketMax: Float = -.greatestFiniteMagnitude
        var inBucket = 0, bucketIdx = 0
        var sumSq: Double = 0
        while frame < total {
            try file.read(into: buf, frameCount: blockFrames)
            let got = Int(buf.frameLength)
            if got == 0 { break }
            guard let data = buf.floatChannelData else { break }
            for i in 0..<got {
                var v: Float = 0
                for c in 0..<channels { let s = data[c][i]; v += s; sumSq += Double(s * s) }
                v /= Float(channels)
                bucketMin = min(bucketMin, v); bucketMax = max(bucketMax, v)
                inBucket += 1
                if inBucket == perBucket {
                    if bucketIdx < n { mins[bucketIdx] = bucketMin; maxs[bucketIdx] = bucketMax }
                    bucketIdx += 1; inBucket = 0
                    bucketMin = .greatestFiniteMagnitude; bucketMax = -.greatestFiniteMagnitude
                }
            }
            frame += got
        }
        if inBucket > 0, bucketIdx < n { mins[bucketIdx] = bucketMin; maxs[bucketIdx] = bucketMax }
        let rms = (sumSq / Double(max(1, frame * channels))).squareRoot()
        return WaveformPeaks(mins: mins, maxs: maxs, duration: Double(total) / file.processingFormat.sampleRate,
                             rmsDb: rms > 0 ? 20 * log10(rms) : -.infinity)
    }

    /// Peak level in dBFS across the whole file (for display).
    public var peakDb: Double {
        let p = max(maxs.max() ?? 0, -(mins.min() ?? 0))
        return p > 0 ? 20 * log10(Double(p)) : -.infinity
    }
}
