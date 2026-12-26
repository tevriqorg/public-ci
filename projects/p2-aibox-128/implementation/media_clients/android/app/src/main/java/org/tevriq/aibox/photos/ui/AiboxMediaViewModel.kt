package org.tevriq.aibox.photos.ui

import android.os.Build
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import org.tevriq.aibox.photos.BuildConfig
import org.tevriq.aibox.photos.data.AiboxMediaClient
import org.tevriq.aibox.photos.data.MediaAsset
import org.tevriq.aibox.photos.data.StorageStatusSnapshot
import org.tevriq.aibox.photos.data.ThumbnailSyncDot

data class GalleryUiState(
    val assets: List<MediaAsset> = emptyList(),
    val storageStatus: StorageStatusSnapshot? = null,
    val searchQuery: String = "",
    val isLoading: Boolean = false,
    val bannerMessage: String? = null,
    val failedAssetIds: Set<String> = emptySet(),
    val currentDeviceName: String = "${Build.MANUFACTURER} ${Build.MODEL}".trim()
) {
    val isCloudHealthy: Boolean
        get() {
            val serverHealthy = storageStatus?.cloudHealth?.healthy ?: true
            return serverHealthy && failedAssetIds.isEmpty()
        }

    /**
     * Strict #14 thumbnail bottom-right 3-state dot semantics (normal = NONE).
     */
    fun syncDotFor(asset: MediaAsset): ThumbnailSyncDot {
        if (failedAssetIds.contains(asset.assetId)) return ThumbnailSyncDot.FAILED
        val isLocal = asset.deviceSource == currentDeviceName
        return if (isLocal) ThumbnailSyncDot.NONE else ThumbnailSyncDot.PENDING
    }
}

class AiboxMediaViewModel(
    private val client: AiboxMediaClient = AiboxMediaClient(BuildConfig.AIBOX_MEDIA_URL)
) : ViewModel() {

    private val _uiState = MutableStateFlow(GalleryUiState())
    val uiState: StateFlow<GalleryUiState> = _uiState.asStateFlow()

    init {
        refreshAll()
    }

    fun updateSearchQuery(query: String) {
        _uiState.update { it.copy(searchQuery = query) }
        if (query.isBlank()) {
            refreshAll()
        }
    }

    fun refreshAll() {
        viewModelScope.launch {
            _uiState.update { it.copy(isLoading = true) }
            try {
                val query = _uiState.value.searchQuery
                val assets = client.listCatalog(query = query)
                val status = client.getStorageStatus()
                _uiState.update {
                    it.copy(
                        assets = assets,
                        storageStatus = status,
                        isLoading = false,
                        bannerMessage = null
                    )
                }
            } catch (e: Exception) {
                _uiState.update {
                    it.copy(
                        isLoading = false,
                        bannerMessage = e.message ?: "无法连接 Mac mini AIBOX 媒体中心"
                    )
                }
            }
        }
    }

    fun enqueueRetrieval(asset: MediaAsset) {
        viewModelScope.launch {
            try {
                client.enqueueRetrieval(
                    assetId = asset.assetId,
                    requestedBy = _uiState.value.currentDeviceName
                )
                _uiState.update {
                    it.copy(bannerMessage = "已加入取回队列，NAS 下次上线后自动缓存至 Mac mini SSD")
                }
                refreshAll()
            } catch (e: Exception) {
                _uiState.update {
                    it.copy(bannerMessage = e.message ?: "加入取回队列失败")
                }
            }
        }
    }
}
