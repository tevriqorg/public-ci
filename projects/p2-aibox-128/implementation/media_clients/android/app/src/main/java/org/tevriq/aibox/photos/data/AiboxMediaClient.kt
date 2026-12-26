package org.tevriq.aibox.photos.data

import android.content.ContentResolver
import android.net.Uri
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.Json
import okhttp3.HttpUrl.Companion.toHttpUrl
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import java.io.IOException
import java.util.concurrent.TimeUnit

sealed class AiboxMediaException(message: String) : IOException(message) {
    class StoragePaused(detail: String) : AiboxMediaException("在线 SSD 已达暂停水位，已安全暂停接收：$detail")
    class SafetyLockBlocked(detail: String) : AiboxMediaException("安全锁拦截：$detail")
    class IntegrityFailed(detail: String) : AiboxMediaException("SHA-256 完整性校验失败：$detail")
    class ServerError(code: Int, detail: String) : AiboxMediaException("服务端错误 ($code)：$detail")
}

class AiboxMediaClient(
    private val baseUrl: String,
    private val httpClient: OkHttpClient = OkHttpClient.Builder()
        .connectTimeout(15, TimeUnit.SECONDS)
        .readTimeout(60, TimeUnit.SECONDS)
        .writeTimeout(60, TimeUnit.SECONDS)
        .build()
) {
    private val json = Json { ignoreUnknownKeys = true; explicitNulls = false }
    private val jsonMediaType = "application/json; charset=utf-8".toMediaType()
    private val octetStreamType = "application/octet-stream".toMediaType()
    private val chunkSizeBytes = 2 * 1024 * 1024 // 2 MiB resumable chunks

    @Serializable
    private data class PreflightBody(
        @SerialName("imported_by_host") val importedByHost: String,
        val items: List<PreflightItemPayload>
    )

    @Serializable
    private data class PreflightResponse(val results: List<PreflightResultItem>)

    @Serializable
    private data class CreateIngestBody(
        @SerialName("content_sha256") val contentSha256: String,
        @SerialName("expected_size_bytes") val expectedSizeBytes: Long,
        val filename: String,
        @SerialName("media_type") val mediaType: String,
        @SerialName("device_source") val deviceSource: String,
        @SerialName("imported_by_host") val importedByHost: String,
        @SerialName("captured_at") val capturedAt: String? = null,
        val location: String = ""
    )

    @Serializable
    private data class CreateIngestResponse(
        val session: IngestSessionRecord,
        val deduplicated: Boolean,
        val asset: MediaAsset? = null
    )

    @Serializable
    private data class CommitResponse(val asset: MediaAsset)

    @Serializable
    private data class CatalogResponse(val assets: List<MediaAsset>)

    @Serializable
    private data class EnqueueBody(
        @SerialName("asset_id") val assetId: String,
        @SerialName("requested_by") val requestedBy: String
    )

    @Serializable
    private data class EnqueueResponse(val task: RetrievalTask)

    suspend fun preflightDedup(
        importedByHost: String,
        items: List<PreflightItemPayload>
    ): List<PreflightResultItem> = withContext(Dispatchers.IO) {
        val body = json.encodeToString(PreflightBody(importedByHost, items))
        val req = Request.Builder()
            .url("${baseUrl.trimEnd('/')}/api/v1/media/ingest/preflight")
            .post(body.toRequestBody(jsonMediaType))
            .build()
        val respText = executeValidated(req)
        json.decodeFromString<PreflightResponse>(respText).results
    }

    suspend fun uploadUriResumable(
        contentResolver: ContentResolver,
        uri: Uri,
        filename: String,
        mediaType: String,
        deviceSource: String,
        importedByHost: String,
        capturedAt: String? = null,
        location: String = ""
    ): MediaAsset = withContext(Dispatchers.IO) {
        val hashed = Sha256Hasher.hashUri(contentResolver, uri)
        val createBody = json.encodeToString(
            CreateIngestBody(
                contentSha256 = hashed.sha256,
                expectedSizeBytes = hashed.sizeBytes,
                filename = filename,
                mediaType = mediaType,
                deviceSource = deviceSource,
                importedByHost = importedByHost,
                capturedAt = capturedAt,
                location = location
            )
        )
        val createReq = Request.Builder()
            .url("${baseUrl.trimEnd('/')}/api/v1/media/ingest/sessions")
            .post(createBody.toRequestBody(jsonMediaType))
            .build()
        val created = json.decodeFromString<CreateIngestResponse>(executeValidated(createReq))
        if (created.deduplicated && created.asset != null) {
            return@withContext created.asset
        }

        val ingestId = created.session.ingestId
        var offset = created.session.receivedBytes

        contentResolver.openInputStream(uri)?.use { input ->
            if (offset > 0) {
                var skipped = 0L
                while (skipped < offset) {
                    val s = input.skip(offset - skipped)
                    if (s <= 0) break
                    skipped += s
                }
            }
            val buffer = ByteArray(chunkSizeBytes)
            while (offset < hashed.sizeBytes) {
                val read = input.read(buffer)
                if (read <= 0) break
                val chunkBytes = if (read == buffer.size) buffer else buffer.copyOf(read)
                val chunkUrl = "${baseUrl.trimEnd('/')}/api/v1/media/ingest/sessions/$ingestId/chunk"
                    .toHttpUrl()
                    .newBuilder()
                    .addQueryParameter("offset", offset.toString())
                    .build()
                val patchReq = Request.Builder()
                    .url(chunkUrl)
                    .patch(chunkBytes.toRequestBody(octetStreamType))
                    .build()
                executeValidated(patchReq)
                offset += read
            }
        } ?: error("无法读取媒体内容: $uri")

        val commitReq = Request.Builder()
            .url("${baseUrl.trimEnd('/')}/api/v1/media/ingest/sessions/$ingestId/commit")
            .post(ByteArray(0).toRequestBody(null))
            .build()
        json.decodeFromString<CommitResponse>(executeValidated(commitReq)).asset
    }

    suspend fun listCatalog(query: String = ""): List<MediaAsset> = withContext(Dispatchers.IO) {
        val urlBuilder = "${baseUrl.trimEnd('/')}/api/v1/media/catalog".toHttpUrl().newBuilder()
        if (query.isNotBlank()) {
            urlBuilder.addQueryParameter("q", query)
        }
        val req = Request.Builder().url(urlBuilder.build()).get().build()
        json.decodeFromString<CatalogResponse>(executeValidated(req)).assets
    }

    suspend fun getStorageStatus(): StorageStatusSnapshot = withContext(Dispatchers.IO) {
        val req = Request.Builder()
            .url("${baseUrl.trimEnd('/')}/api/v1/media/storage/status")
            .get()
            .build()
        json.decodeFromString(executeValidated(req))
    }

    suspend fun enqueueRetrieval(assetId: String, requestedBy: String): RetrievalTask = withContext(Dispatchers.IO) {
        val body = json.encodeToString(EnqueueBody(assetId, requestedBy))
        val req = Request.Builder()
            .url("${baseUrl.trimEnd('/')}/api/v1/media/retrieval/queue")
            .post(body.toRequestBody(jsonMediaType))
            .build()
        json.decodeFromString<EnqueueResponse>(executeValidated(req)).task
    }

    private fun executeValidated(request: Request): String {
        httpClient.newCall(request).execute().use { response ->
            val bodyText = response.body?.string().orEmpty()
            if (response.isSuccessful) return bodyText
            when (response.code) {
                507 -> throw AiboxMediaException.StoragePaused(bodyText)
                403 -> throw AiboxMediaException.SafetyLockBlocked(bodyText)
                422 -> throw AiboxMediaException.IntegrityFailed(bodyText)
                else -> throw AiboxMediaException.ServerError(response.code, bodyText)
            }
        }
    }
}
