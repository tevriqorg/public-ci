package org.tevriq.aibox.photos

import android.Manifest
import android.os.Build
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.activity.viewModels
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import org.tevriq.aibox.photos.data.MediaAsset
import org.tevriq.aibox.photos.sync.MediaStoreSyncWorker
import org.tevriq.aibox.photos.ui.AiboxMediaViewModel
import org.tevriq.aibox.photos.ui.DetailScreen
import org.tevriq.aibox.photos.ui.LibraryScreen

class MainActivity : ComponentActivity() {
    private val viewModel: AiboxMediaViewModel by viewModels()

    private val permissionLauncher = registerForActivityResult(
        ActivityResultContracts.RequestMultiplePermissions()
    ) { results ->
        if (results.values.any { it }) {
            MediaStoreSyncWorker.enqueueNow(applicationContext)
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        requestReadMediaPermissions()

        setContent {
            MaterialTheme {
                val state by viewModel.uiState.collectAsState()
                var selectedAsset by remember { mutableStateOf<MediaAsset?>(null) }

                val current = selectedAsset
                if (current != null) {
                    DetailScreen(
                        asset = current,
                        onBack = { selectedAsset = null },
                        onEnqueueRetrieval = { viewModel.enqueueRetrieval(it) }
                    )
                } else {
                    LibraryScreen(
                        state = state,
                        onSearchChange = { viewModel.updateSearchQuery(it) },
                        onSearchSubmit = { viewModel.refreshAll() },
                        onRefreshAndSync = {
                            viewModel.refreshAll()
                            MediaStoreSyncWorker.enqueueNow(applicationContext)
                        },
                        onAssetClick = { selectedAsset = it }
                    )
                }
            }
        }
    }

    private fun requestReadMediaPermissions() {
        val permissions = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            arrayOf(
                Manifest.permission.READ_MEDIA_IMAGES,
                Manifest.permission.READ_MEDIA_VIDEO
            )
        } else {
            arrayOf(Manifest.permission.READ_EXTERNAL_STORAGE)
        }
        permissionLauncher.launch(permissions)
    }
}
