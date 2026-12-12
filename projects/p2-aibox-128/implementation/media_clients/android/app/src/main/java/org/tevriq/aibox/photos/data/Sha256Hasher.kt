package org.tevriq.aibox.photos.data

import android.content.ContentResolver
import android.net.Uri
import java.security.MessageDigest

data class HashedStreamResult(
    val sha256: String,
    val sizeBytes: Long
)

object Sha256Hasher {
    private const val BUFFER_SIZE = 1024 * 1024 // 1 MiB bounded-memory streaming

    fun hashUri(contentResolver: ContentResolver, uri: Uri): HashedStreamResult {
        val digest = MessageDigest.getInstance("SHA-256")
        val buffer = ByteArray(BUFFER_SIZE)
        var totalBytes = 0L

        contentResolver.openInputStream(uri)?.use { input ->
            while (true) {
                val read = input.read(buffer)
                if (read <= 0) break
                digest.update(buffer, 0, read)
                totalBytes += read
            }
        } ?: error("无法打开媒体流: $uri")

        val hex = digest.digest().joinToString("") { "%02x".format(it) }
        return HashedStreamResult(sha256 = hex, sizeBytes = totalBytes)
    }
}
