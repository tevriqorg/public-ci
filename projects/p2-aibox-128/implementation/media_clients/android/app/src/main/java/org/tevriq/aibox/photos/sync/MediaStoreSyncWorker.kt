package org.tevriq.aibox.photos.sync

import android.content.ContentUris
import android.content.Context
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import android.os.Build
import android.provider.MediaStore
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.ExistingWorkPolicy
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import org.tevriq.aibox.photos.BuildConfig
import org.tevriq.aibox.photos.data.AiboxMediaClient
import org.tevriq.aibox.photos.data.AiboxMediaException
import org.tevriq.aibox.photos.data.PreflightItemPayload
import org.tevriq.aibox.photos.data.Sha256Hasher
import java.time.Instant
import java.time.format.DateTimeFormatter

/**
 * Native Android MediaStore + WorkManager incremental sync worker.
 * - Photos upload automatically over HTTPS to Mac mini Staging.
 * - Videos defer original upload until unmetered Wi-Fi (waiting for Wi-Fi keeps Cloud icon green).
 * - Safety Lock: NEVER invokes ContentResolver.delete(); local phone originals remain intact until manual user action.
 */
class MediaStoreSyncWorker(
    appContext: Context,
    params: WorkerParameters
) : CoroutineWorker(appContext, params) {

    override suspend fun doWork(): Result {
        val client = AiboxMediaClient(BuildConfig.AIBOX_MEDIA_URL)
        val deviceName = "${Build.MANUFACTURER} ${Build.MODEL}".trim()
        val isUnmetered = isOnUnmeteredNetwork(applicationContext)

        val resolver = applicationContext.contentResolver
        val items = queryRecentLocalMedia(limit = 40)

        for (item in items) {
            if (item.isVideo && !isUnmetered) {
                // Defer video originals until Wi-Fi; normal behavior, not a failure.
                continue
            }

            try {
                val hashed = Sha256Hasher.hashUri(resolver, item.uri)
                val preflight = client.preflightDedup(
                    importedByHost = deviceName,
                    items = listOf(
                        PreflightItemPayload(
                            clientRef = item.id.toString(),
                            filename = item.displayName,
                            contentSha256 = hashed.sha256,
                            sizeBytes = hashed.sizeBytes
                        )
                    )
                )

                if (preflight.firstOrNull()?.status == "new") {
                    client.uploadUriResumable(
                        contentResolver = resolver,
                        uri = item.uri,
                        filename = item.displayName,
                        mediaType = if (item.isVideo) "video" else "photo",
                        deviceSource = deviceName,
                        importedByHost = deviceName,
                        capturedAt = item.capturedAtIso
                    )
                }
            } catch (e: AiboxMediaException.StoragePaused) {
                // Fail-closed on HTTP 507: Mac mini SSD reached pause watermark; stop immediately without false success.
                return Result.retry()
            } catch (_: Exception) {
                // Continue scanning remaining assets and retry failed ones in the next WorkManager cycle.
                return Result.retry()
            }
        }
        return Result.success()
    }

    private data class LocalMediaEntry(
        val id: Long,
        val uri: android.net.Uri,
        val displayName: String,
        val isVideo: Boolean,
        val capturedAtIso: String
    )

    private fun queryRecentLocalMedia(limit: Int): List<LocalMediaEntry> {
        val entries = mutableListOf<LocalMediaEntry>()
        val collection = MediaStore.Files.getContentUri("external")
        val projection = arrayOf(
            MediaStore.Files.FileColumns._ID,
            MediaStore.Files.FileColumns.DISPLAY_NAME,
            MediaStore.Files.FileColumns.MEDIA_TYPE,
            MediaStore.Files.FileColumns.DATE_ADDED
        )
        val selection = "${MediaStore.Files.FileColumns.MEDIA_TYPE} IN (?, ?)"
        val selectionArgs = arrayOf(
            MediaStore.Files.FileColumns.MEDIA_TYPE_IMAGE.toString(),
            MediaStore.Files.FileColumns.MEDIA_TYPE_VIDEO.toString()
        )
        val sortOrder = "${MediaStore.Files.FileColumns.DATE_ADDED} DESC"

        applicationContext.contentResolver.query(
            collection,
            projection,
            selection,
            selectionArgs,
            sortOrder
        )?.use { cursor ->
            val idIdx = cursor.getColumnIndexOrThrow(MediaStore.Files.FileColumns._ID)
            val nameIdx = cursor.getColumnIndexOrThrow(MediaStore.Files.FileColumns.DISPLAY_NAME)
            val typeIdx = cursor.getColumnIndexOrThrow(MediaStore.Files.FileColumns.MEDIA_TYPE)
            val dateIdx = cursor.getColumnIndexOrThrow(MediaStore.Files.FileColumns.DATE_ADDED)

            while (cursor.moveToNext() && entries.size < limit) {
                val id = cursor.getLong(idIdx)
                val name = cursor.getString(nameIdx) ?: "media_$id"
                val mediaType = cursor.getInt(typeIdx)
                val isVideo = mediaType == MediaStore.Files.FileColumns.MEDIA_TYPE_VIDEO
                val baseUri = if (isVideo) {
                    MediaStore.Video.Media.EXTERNAL_CONTENT_URI
                } else {
                    MediaStore.Images.Media.EXTERNAL_CONTENT_URI
                }
                val contentUri = ContentUris.withAppendedId(baseUri, id)
                val epochSec = cursor.getLong(dateIdx)
                val iso = DateTimeFormatter.ISO_INSTANT.format(Instant.ofEpochSecond(epochSec))
                entries.add(LocalMediaEntry(id, contentUri, name, isVideo, iso))
            }
        }
        return entries
    }

    private fun isOnUnmeteredNetwork(context: Context): Boolean {
        val cm = context.getSystemService(Context.CONNECTIVITY_SERVICE) as? ConnectivityManager ?: return false
        val active = cm.activeNetwork ?: return false
        val caps = cm.getNetworkCapabilities(active) ?: return false
        return caps.hasCapability(NetworkCapabilities.NET_CAPABILITY_NOT_METERED)
    }

    companion object {
        private const val UNIQUE_WORK_NAME = "aibox_media_incremental_sync"

        fun enqueueNow(context: Context) {
            val request = OneTimeWorkRequestBuilder<MediaStoreSyncWorker>()
                .setConstraints(
                    Constraints.Builder()
                        .setRequiredNetworkType(NetworkType.CONNECTED)
                        .build()
                )
                .build()
            WorkManager.getInstance(context).enqueueUniqueWork(
                UNIQUE_WORK_NAME,
                ExistingWorkPolicy.KEEP,
                request
            )
        }
    }
}
