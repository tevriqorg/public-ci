package org.tevriq.aibox.photos.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.gestures.detectVerticalDragGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.ArrowBack
import androidx.compose.material.icons.rounded.CheckCircle
import androidx.compose.material.icons.rounded.Download
import androidx.compose.material.icons.rounded.Image
import androidx.compose.material.icons.rounded.Info
import androidx.compose.material.icons.rounded.PushPin
import androidx.compose.material.icons.rounded.Videocam
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import org.tevriq.aibox.photos.data.MediaAsset

/**
 * Immersive full-screen detail view with swipe-up or bottom-bar info sheet
 * displaying AIBOX OCR / MP4 timecodes / Graphiti event and orthogonal tiered storage controls.
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun DetailScreen(
    asset: MediaAsset,
    onBack: () -> Unit,
    onEnqueueRetrieval: (MediaAsset) -> Unit
) {
    var showInfoSheet by remember { mutableStateOf(false) }
    var showRetrieveDialog by remember { mutableStateOf(false) }

    Box(
        modifier = Modifier
            .fillMaxSize()
            .background(Color.Black)
            .pointerInput(Unit) {
                detectVerticalDragGestures { _, dragAmount ->
                    if (dragAmount < -24f) {
                        showInfoSheet = true
                    }
                }
            }
    ) {
        // Top header
        Row(
            verticalAlignment = Alignment.CenterVertically,
            modifier = Modifier
                .fillMaxWidth()
                .align(Alignment.TopCenter)
                .padding(horizontal = 8.dp, vertical = 36.dp)
        ) {
            IconButton(onClick = onBack) {
                Icon(
                    imageVector = Icons.AutoMirrored.Rounded.ArrowBack,
                    contentDescription = "返回",
                    tint = Color.White
                )
            }
            Column(modifier = Modifier.weight(1f)) {
                Text(
                    text = asset.location.ifBlank { asset.deviceSource },
                    color = Color.White,
                    fontWeight = FontWeight.SemiBold,
                    fontSize = 15.sp
                )
                Text(
                    text = asset.capturedAt,
                    color = Color.White.copy(alpha = 0.7f),
                    fontSize = 12.sp
                )
            }
        }

        // Center immersive preview
        Column(
            modifier = Modifier
                .align(Alignment.Center)
                .padding(24.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.spacedBy(12.dp)
        ) {
            Icon(
                imageVector = if (asset.isVideo) Icons.Rounded.Videocam else Icons.Rounded.Image,
                contentDescription = null,
                tint = Color.White.copy(alpha = 0.85f),
                modifier = Modifier.size(84.dp)
            )
            Text(
                text = asset.filename,
                color = Color.White,
                style = MaterialTheme.typography.titleMedium
            )
            if (asset.isArchivedOnly) {
                Box(
                    modifier = Modifier
                        .background(Color.White.copy(alpha = 0.14f), RoundedCornerShape(16.dp))
                        .padding(horizontal = 12.dp, vertical = 6.dp)
                ) {
                    Text(
                        text = "高清预览在线 · 原件归档于按需 NAS",
                        color = Color.White.copy(alpha = 0.9f),
                        fontSize = 12.sp
                    )
                }
            }
        }

        // Bottom action bar
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .align(Alignment.BottomCenter)
                .background(Color(0x99121212))
                .padding(vertical = 14.dp, horizontal = 24.dp),
            horizontalArrangement = Arrangement.SpaceEvenly
        ) {
            Column(horizontalAlignment = Alignment.CenterHorizontally) {
                IconButton(onClick = { if (asset.isArchivedOnly) showRetrieveDialog = true }) {
                    Icon(
                        imageVector = if (asset.isArchivedOnly) Icons.Rounded.Download else Icons.Rounded.CheckCircle,
                        contentDescription = null,
                        tint = Color.White
                    )
                }
                Text(
                    text = if (asset.isArchivedOnly) "取回原件" else "原件在线",
                    color = Color.White,
                    fontSize = 11.sp
                )
            }
            Column(horizontalAlignment = Alignment.CenterHorizontally) {
                IconButton(onClick = { showInfoSheet = true }) {
                    Icon(Icons.Rounded.Info, contentDescription = "信息", tint = Color.White)
                }
                Text("信息", color = Color.White, fontSize = 11.sp)
            }
            Column(horizontalAlignment = Alignment.CenterHorizontally) {
                IconButton(onClick = { showInfoSheet = true }) {
                    Icon(
                        Icons.Rounded.PushPin,
                        contentDescription = "固定在线",
                        tint = if (asset.pinned) Color(0xFFFACC15) else Color.White
                    )
                }
                Text(if (asset.pinned) "已固定" else "固定在线", color = Color.White, fontSize = 11.sp)
            }
        }
    }

    if (showInfoSheet) {
        ModalBottomSheet(onDismissRequest = { showInfoSheet = false }) {
            AssetInfoSheetContent(
                asset = asset,
                onRequestRetrieve = {
                    showInfoSheet = false
                    showRetrieveDialog = true
                }
            )
        }
    }

    if (showRetrieveDialog) {
        AlertDialog(
            onDismissRequest = { showRetrieveDialog = false },
            title = { Text("归档原件暂离线（非删除事件）") },
            text = {
                Text("该原件已通过 SHA-256 校验安全归档至按需 NAS。加入取回队列后，NAS 下次上线会自动回传并缓存至 Mac mini SSD。")
            },
            confirmButton = {
                Button(onClick = {
                    showRetrieveDialog = false
                    onEnqueueRetrieval(asset)
                }) {
                    Text("加入取回队列")
                }
            },
            dismissButton = {
                TextButton(onClick = { showRetrieveDialog = false }) {
                    Text("取消")
                }
            }
        )
    }
}

@Composable
private fun AssetInfoSheetContent(
    asset: MediaAsset,
    onRequestRetrieve: () -> Unit
) {
    Column(
        modifier = Modifier
            .fillMaxWidth()
            .verticalScroll(rememberScrollState())
            .padding(horizontal = 20.dp, vertical = 12.dp)
            .padding(bottom = 28.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp)
    ) {
        Text("照片信息", style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.SemiBold)

        InfoKeyValueRow("文件名", asset.filename)
        InfoKeyValueRow("大小", asset.formattedSize())
        InfoKeyValueRow("拍摄/来源设备", asset.deviceSource)
        InfoKeyValueRow("导入主机", asset.importedByHost)
        if (asset.location.isNotBlank()) {
            InfoKeyValueRow("地点", asset.location)
        }

        HorizontalDivider()
        Text("分层存储状态（正交视图）", style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.SemiBold)
        InfoKeyValueRow("在线 SSD 层", tierDisplayName(asset.serverTier))
        InfoKeyValueRow(
            "按需 NAS 归档",
            if (asset.archiveVerified) "已 SHA-256 校验归档" else "待 NAS 上线增量归档"
        )
        if (asset.isArchivedOnly) {
            Button(
                onClick = onRequestRetrieve,
                modifier = Modifier.fillMaxWidth()
            ) {
                Text("加入按需取回队列")
            }
        }

        HorizontalDivider()
        Text("AIBOX 知识理解", style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.SemiBold)
        if (asset.aiSummary.isNotBlank()) {
            Text("语义摘要", style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            Text(asset.aiSummary, style = MaterialTheme.typography.bodyMedium)
        }
        if (asset.ocrText.isNotBlank()) {
            Text("WeKnora OCR", style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            Text(asset.ocrText, style = MaterialTheme.typography.bodyMedium)
        }
        if (asset.timecodes.isNotEmpty()) {
            Text("MP4 时间码语义片段", style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            asset.timecodes.forEach { tc ->
                Row(modifier = Modifier.fillMaxWidth()) {
                    Text(
                        text = tc.ts,
                        fontFamily = FontFamily.Monospace,
                        color = MaterialTheme.colorScheme.primary,
                        fontSize = 13.sp
                    )
                    Spacer(Modifier.width(8.dp))
                    Text(tc.desc, style = MaterialTheme.typography.bodyMedium)
                }
            }
        }
        if (asset.graphitiEvent.isNotBlank()) {
            InfoKeyValueRow("Graphiti 关联事件", asset.graphitiEvent)
        }
    }
}

private fun tierDisplayName(tier: String): String = when (tier) {
    "ssd_recent" -> "Mac mini SSD（近期原件在线）"
    "ssd_pending_archive" -> "Mac mini SSD（待归档）"
    "nas_archived" -> "仅高清预览在线（原件在 NAS）"
    "nas_retrieved_cache" -> "Mac mini SSD（已从 NAS 取回缓存）"
    else -> tier
}
