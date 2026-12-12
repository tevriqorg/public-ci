package org.tevriq.aibox.photos.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Cloud
import androidx.compose.material.icons.rounded.CloudOff
import androidx.compose.material.icons.rounded.Image
import androidx.compose.material.icons.rounded.PlayArrow
import androidx.compose.material.icons.rounded.Refresh
import androidx.compose.material.icons.rounded.Search
import androidx.compose.material.icons.rounded.Videocam
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import org.tevriq.aibox.photos.data.MediaAsset
import org.tevriq.aibox.photos.data.StorageStatusSnapshot
import org.tevriq.aibox.photos.data.ThumbnailSyncDot

/**
 * Edge-to-edge 3-column timeline mirroring Apple Photos restraint in native Material 3.
 * - Top-right: Green/Red global Cloud health icon (Green allows normal NAS offline or video waiting Wi-Fi).
 * - Bottom-left thumbnail badge: ONLY non-local device ("☁ DeviceName").
 * - Bottom-right thumbnail dot: ONLY 3-state dot (NONE / AMBER / RED; never green dots or clocks).
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun LibraryScreen(
    state: GalleryUiState,
    onSearchChange: (String) -> Unit,
    onSearchSubmit: () -> Unit,
    onRefreshAndSync: () -> Unit,
    onAssetClick: (MediaAsset) -> Unit
) {
    var showStorageSheet by remember { mutableStateOf(false) }

    Scaffold(
        topBar = {
            TopAppBar(
                title = {
                    Text(
                        text = "图库",
                        style = MaterialTheme.typography.headlineSmall.copy(fontWeight = FontWeight.Bold)
                    )
                },
                actions = {
                    IconButton(onClick = onRefreshAndSync) {
                        Icon(Icons.Rounded.Refresh, contentDescription = "刷新与增量同步")
                    }
                    IconButton(onClick = { showStorageSheet = true }) {
                        Icon(
                            imageVector = if (state.isCloudHealthy) Icons.Rounded.Cloud else Icons.Rounded.CloudOff,
                            contentDescription = if (state.isCloudHealthy) "云同步健康" else "云同步异常",
                            tint = if (state.isCloudHealthy) Color(0xFF2E7D32) else Color(0xFFD32F2F)
                        )
                    }
                }
            )
        }
    ) { innerPadding ->
        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(innerPadding)
        ) {
            // AIBOX semantic / OCR / MP4 timecode search bar
            OutlinedTextField(
                value = state.searchQuery,
                onValueChange = onSearchChange,
                placeholder = { Text("搜索照片、OCR 文字、视频时间码或事件", fontSize = 14.sp) },
                leadingIcon = { Icon(Icons.Rounded.Search, contentDescription = null) },
                trailingIcon = {
                    if (state.searchQuery.isNotBlank()) {
                        IconButton(onClick = onSearchSubmit) {
                            Icon(Icons.Rounded.Search, contentDescription = "执行搜索")
                        }
                    }
                },
                singleLine = true,
                shape = RoundedCornerShape(24.dp),
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(horizontal = 12.dp, vertical = 6.dp)
            )

            state.bannerMessage?.let { msg ->
                Box(
                    modifier = Modifier
                        .fillMaxWidth()
                        .background(Color(0x1AD32F2F))
                        .padding(horizontal = 14.dp, vertical = 8.dp)
                ) {
                    Text(
                        text = msg,
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurface
                    )
                }
            }

            if (state.assets.isEmpty() && !state.isLoading) {
                Box(
                    modifier = Modifier.fillMaxSize(),
                    contentAlignment = Alignment.Center
                ) {
                    Column(horizontalAlignment = Alignment.CenterHorizontally) {
                        Icon(
                            Icons.Rounded.Image,
                            contentDescription = null,
                            modifier = Modifier.size(48.dp),
                            tint = MaterialTheme.colorScheme.onSurfaceVariant
                        )
                        Spacer(Modifier.height(8.dp))
                        Text("图库暂无内容", style = MaterialTheme.typography.titleMedium)
                        Text(
                            "本机拍摄或在 Mac 导入 SD 卡后将自动同步",
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant
                        )
                    }
                }
            } else {
                LazyVerticalGrid(
                    columns = GridCells.Fixed(3),
                    horizontalArrangement = Arrangement.spacedBy(2.dp),
                    verticalArrangement = Arrangement.spacedBy(2.dp),
                    modifier = Modifier.fillMaxSize()
                ) {
                    items(state.assets, key = { it.assetId }) { asset ->
                        PhotoGridTile(
                            asset = asset,
                            isLocalDevice = asset.deviceSource == state.currentDeviceName,
                            dot = state.syncDotFor(asset),
                            onClick = { onAssetClick(asset) }
                        )
                    }
                }
            }
        }
    }

    if (showStorageSheet) {
        ModalBottomSheet(onDismissRequest = { showStorageSheet = false }) {
            StorageSyncBottomSheetContent(status = state.storageStatus)
        }
    }
}

@Composable
private fun PhotoGridTile(
    asset: MediaAsset,
    isLocalDevice: Boolean,
    dot: ThumbnailSyncDot,
    onClick: () -> Unit
) {
    Box(
        modifier = Modifier
            .aspectRatio(1f)
            .background(MaterialTheme.colorScheme.surfaceVariant)
            .clickable(onClick = onClick)
    ) {
        Column(
            modifier = Modifier
                .align(Alignment.Center)
                .padding(6.dp),
            horizontalAlignment = Alignment.CenterHorizontally
        ) {
            Icon(
                imageVector = if (asset.isVideo) Icons.Rounded.Videocam else Icons.Rounded.Image,
                contentDescription = null,
                tint = MaterialTheme.colorScheme.onSurfaceVariant
            )
            Text(
                text = asset.filename,
                fontSize = 10.sp,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
                color = MaterialTheme.colorScheme.onSurfaceVariant
            )
        }

        if (asset.isVideo) {
            Icon(
                imageVector = Icons.Rounded.PlayArrow,
                contentDescription = "视频",
                tint = Color.White,
                modifier = Modifier
                    .align(Alignment.TopEnd)
                    .padding(4.dp)
                    .size(16.dp)
            )
        }

        // Strict #14 bottom-left non-local source pill
        if (!isLocalDevice) {
            Row(
                verticalAlignment = Alignment.CenterVertically,
                modifier = Modifier
                    .align(Alignment.BottomStart)
                    .padding(4.dp)
                    .clip(RoundedCornerShape(10.dp))
                    .background(Color(0x73000000))
                    .padding(horizontal = 5.dp, vertical = 2.dp)
            ) {
                Icon(
                    imageVector = Icons.Rounded.Cloud,
                    contentDescription = null,
                    tint = Color.White,
                    modifier = Modifier.size(10.dp)
                )
                Spacer(Modifier.width(2.dp))
                Text(
                    text = asset.deviceSource,
                    color = Color.White,
                    fontSize = 9.sp,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis
                )
            }
        }

        // Strict #14 bottom-right 3-state dot (NONE / PENDING amber / FAILED red)
        val dotColor = when (dot) {
            ThumbnailSyncDot.NONE -> null
            ThumbnailSyncDot.PENDING -> Color(0xFFF59E0B)
            ThumbnailSyncDot.FAILED -> Color(0xFFEF4444)
        }
        if (dotColor != null) {
            Box(
                modifier = Modifier
                    .align(Alignment.BottomEnd)
                    .padding(5.dp)
                    .size(8.dp)
                    .clip(CircleShape)
                    .background(dotColor)
                    .border(1.dp, Color.White, CircleShape)
            )
        }
    }
}

@Composable
private fun StorageSyncBottomSheetContent(status: StorageStatusSnapshot?) {
    Column(
        modifier = Modifier
            .fillMaxWidth()
            .padding(horizontal = 20.dp, vertical = 12.dp)
            .padding(bottom = 28.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp)
    ) {
        Text("同步与分层存储", style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.SemiBold)

        if (status == null) {
            Text("正在读取 Mac mini 分层存储状态...", color = MaterialTheme.colorScheme.onSurfaceVariant)
            return
        }

        // SSD Tier
        Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                Text("Mac mini 在线 SSD", fontWeight = FontWeight.Medium)
                Text(
                    text = String.format("%.1f%%", status.ssdUsedPct),
                    color = when {
                        status.ssdPaused -> Color(0xFFD32F2F)
                        status.ssdWarning -> Color(0xFFED6C02)
                        else -> Color(0xFF2E7D32)
                    },
                    fontWeight = FontWeight.SemiBold
                )
            }
            LinearProgressIndicator(
                progress = { (status.ssdUsedPct / 100.0).coerceIn(0.0, 1.0).toFloat() },
                modifier = Modifier
                    .fillMaxWidth()
                    .height(8.dp)
                    .clip(RoundedCornerShape(4.dp)),
                color = when {
                    status.ssdPaused -> Color(0xFFD32F2F)
                    status.ssdWarning -> Color(0xFFED6C02)
                    else -> MaterialTheme.colorScheme.primary
                }
            )
            Text(
                text = "警戒水位 ${status.policy.warnWatermarkPct.toInt()}% · 暂停接收水位 ${status.policy.pauseWatermarkPct.toInt()}% · 保留窗口 ${status.policy.retentionDays} 天",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant
            )
        }

        HorizontalDivider()

        // NAS Tier
        InfoKeyValueRow(
            label = "按需归档 NAS",
            value = when {
                status.nasOnline -> "在线（可增量归档与取回）"
                status.nasStale -> "长期离线告警"
                else -> "正常离线（非删除事件）"
            }
        )
        InfoKeyValueRow("已 SHA-256 校验归档", "${status.archivedVerifiedAssets} / ${status.totalAssets}")
        InfoKeyValueRow("待取回原件队列", "${status.pendingRetrievalTasks} 项")

        HorizontalDivider()

        // Safety locks
        InfoKeyValueRow("手机原件策略", "默认保留（仅手动清理）")
        InfoKeyValueRow(
            "自动释放唯一原件",
            if (status.policy.destructiveAutoCleanupAuthorized) "已授权" else "默认锁定关闭"
        )
    }
}

@Composable
internal fun InfoKeyValueRow(label: String, value: String) {
    Row(
        modifier = Modifier.fillMaxWidth(),
        horizontalArrangement = Arrangement.SpaceBetween
    ) {
        Text(label, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
        Spacer(Modifier.width(12.dp))
        Text(value, style = MaterialTheme.typography.bodyMedium, fontWeight = FontWeight.Medium)
    }
}
