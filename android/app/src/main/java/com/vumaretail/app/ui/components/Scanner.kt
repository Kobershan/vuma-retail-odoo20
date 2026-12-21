package com.vumaretail.app.ui.components

import android.Manifest
import android.content.pm.PackageManager
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.platform.LocalContext
import androidx.core.content.ContextCompat
import com.journeyapps.barcodescanner.ScanContract
import com.journeyapps.barcodescanner.ScanOptions

/**
 * Opens the camera barcode scanner, asking for camera permission first.
 * Returns a lambda that starts the scan.
 */
@Composable
fun rememberBarcodeScanner(
    onScanned: (String) -> Unit,
    onError: (String) -> Unit = {},
): () -> Unit {
    val context = LocalContext.current
    val options = remember {
        ScanOptions()
            .setDesiredBarcodeFormats(ScanOptions.ALL_CODE_TYPES)
            .setPrompt("Scan barcode")
            .setBeepEnabled(false)
            .setOrientationLocked(false)
    }
    val scanLauncher = rememberLauncherForActivityResult(ScanContract()) { result ->
        val contents = result.contents?.trim()
        if (!contents.isNullOrEmpty()) {
            onScanned(contents)
        }
    }
    var launchAfterPermission by remember { mutableStateOf(false) }
    val permissionLauncher = rememberLauncherForActivityResult(
        ActivityResultContracts.RequestPermission(),
    ) { granted ->
        if (granted && launchAfterPermission) {
            launchAfterPermission = false
            scanLauncher.launch(options)
        } else {
            launchAfterPermission = false
            onError("Camera permission is needed to scan a barcode.")
        }
    }
    return {
        if (ContextCompat.checkSelfPermission(
                context, Manifest.permission.CAMERA,
            ) == PackageManager.PERMISSION_GRANTED
        ) {
            scanLauncher.launch(options)
        } else {
            launchAfterPermission = true
            permissionLauncher.launch(Manifest.permission.CAMERA)
        }
    }
}
