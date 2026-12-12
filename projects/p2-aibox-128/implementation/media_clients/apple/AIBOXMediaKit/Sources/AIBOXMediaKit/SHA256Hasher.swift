import CryptoKit
import Foundation

public enum SHA256Hasher {
    private static let chunkSize = 1024 * 1024 // 1 MiB bounded-memory streaming

    public static func hashFile(at url: URL) throws -> (sha256: String, sizeBytes: Int64) {
        let handle = try FileHandle(forReadingFrom: url)
        defer { try? handle.close() }

        var hasher = SHA256()
        var totalBytes: Int64 = 0

        while autoreleasepool(invoking: {
            let chunk = try? handle.read(upToCount: chunkSize)
            guard let data = chunk, !data.isEmpty else { return false }
            hasher.update(data: data)
            totalBytes += Int64(data.count)
            return true
        }) {}

        let digest = hasher.finalize()
        let hex = digest.map { String(format: "%02x", $0) }.joined()
        return (hex, totalBytes)
    }
}
