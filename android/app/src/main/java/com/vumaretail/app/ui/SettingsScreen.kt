package com.vumaretail.app.ui

import android.Manifest
import android.content.Context
import android.content.pm.PackageManager
import android.location.Location
import android.location.LocationManager
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.Logout
import androidx.compose.material.icons.filled.CloudDone
import androidx.compose.material.icons.filled.Sync
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.core.content.ContextCompat
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.vumaretail.app.BuildConfig
import com.vumaretail.app.data.SyncStatus
import com.vumaretail.app.data.api.SessionInfo
import com.vumaretail.app.ui.components.CompanyScopeSelector
import com.vumaretail.app.ui.components.KeyValue
import com.vumaretail.app.ui.components.LongSelector
import com.vumaretail.app.ui.components.PageHeader
import com.vumaretail.app.ui.components.formatSyncAge
import com.vumaretail.app.ui.theme.VumaGreen

@Composable
fun SettingsScreen(vm: AppViewModel, session: SessionInfo) {
    val syncStatus by vm.syncStatus.collectAsStateWithLifecycle()
    val companies by vm.companies.collectAsStateWithLifecycle()
    val priceLists by vm.priceLists.collectAsStateWithLifecycle()
    val companyScopeIds by vm.companyScopeIds.collectAsStateWithLifecycle()
    val selectedPriceList by vm.selectedPriceList.collectAsStateWithLifecycle()

    var confirmClear by remember { mutableStateOf(false) }
    var confirmLogout by remember { mutableStateOf(false) }
    var newLockCode by remember { mutableStateOf("") }
    val context = LocalContext.current

    fun shareCurrentLocation() {
        val location = lastKnownLocation(context)
        if (location != null) {
            vm.shareLocation(
                latitude = location.latitude,
                longitude = location.longitude,
                accuracy = location.accuracy.toDouble(),
            )
        } else {
            vm.emitMessage("No GPS fix yet. Move to an open area and tap again.")
        }
    }

    val locationPermissionLauncher = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.RequestMultiplePermissions(),
    ) { grants ->
        if (grants.values.any { it }) {
            shareCurrentLocation()
        } else {
            vm.emitMessage("Location permission is needed to share your position.")
        }
    }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(horizontal = 20.dp, vertical = 16.dp),
    ) {
        PageHeader(title = "Settings", subtitle = "Account, server and offline data")

        Spacer(Modifier.height(16.dp))
        SectionCard(title = "Account") {
            KeyValue("Name", session.userName.ifBlank { session.userLogin })
            KeyValue("Login", session.userLogin)
            KeyValue("Email", session.userEmail)
            KeyValue("Company", session.companyName)
            KeyValue(
                "Permissions",
                listOfNotNull(
                    if (session.canOrder) "Can order" else "Read only",
                    if (session.isManager) "Manager" else null,
                ).joinToString(" · "),
            )
        }

        Spacer(Modifier.height(12.dp))
        SectionCard(title = "Server") {
            KeyValue("URL", session.serverUrl)
            KeyValue("Database", session.database)
            KeyValue("API base", session.apiBase)
            KeyValue("Web base", session.webBase)
        }

        Spacer(Modifier.height(12.dp))
        SectionCard(title = "Offline data") {
            Row(verticalAlignment = androidx.compose.ui.Alignment.CenterVertically) {
                Icon(
                    Icons.Default.CloudDone,
                    contentDescription = null,
                    tint = if (session.syncedOnce) {
                        VumaGreen
                    } else {
                        MaterialTheme.colorScheme.onSurfaceVariant
                    },
                )
                Spacer(Modifier.width(10.dp))
                Column(Modifier.weight(1f)) {
                    Text(
                        text = if (session.syncedOnce) {
                            "Ready for offline use"
                        } else {
                            "Not synced yet"
                        },
                        style = MaterialTheme.typography.titleSmall,
                        fontWeight = FontWeight.SemiBold,
                    )
                    Text(
                        text = "Last sync ${formatSyncAge(session.lastSyncAt)}",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
                if (syncStatus is SyncStatus.Running) {
                    Text(
                        text = "Syncing…",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.primary,
                    )
                } else {
                    FilledTonalButton(onClick = { vm.syncNow() }) {
                        Icon(Icons.Default.Sync, contentDescription = null)
                        Spacer(Modifier.width(6.dp))
                        Text("Sync")
                    }
                }
            }
            Spacer(Modifier.height(10.dp))
            KeyValue("Products offline", session.productCount.toString())
            KeyValue("Customers offline", session.customerCount.toString())
            if (session.serverProductCount > 0) {
                KeyValue(
                    "Server totals",
                    "${session.serverProductCount} products · " +
                        "${session.serverCustomerCount} customers",
                )
            }
            if (session.lastSyncError.isNotBlank()) {
                Spacer(Modifier.height(6.dp))
                Text(
                    text = session.lastSyncError,
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.error,
                )
            }
            if (session.authExpired) {
                Spacer(Modifier.height(6.dp))
                Text(
                    text = "Your session expired. Sign in again when online to keep syncing.",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.error,
                )
            }
        }

        if (companies.isNotEmpty() || priceLists.isNotEmpty()) {
            Spacer(Modifier.height(12.dp))
            SectionCard(title = "Defaults") {
                if (companies.isNotEmpty()) {
                    CompanyScopeSelector(
                        label = "Company",
                        companies = companies,
                        scopeIds = companyScopeIds,
                        onSelect = { vm.setCompanyScope(it) },
                    )
                }
                if (priceLists.isNotEmpty()) {
                    Spacer(Modifier.height(8.dp))
                    LongSelector(
                        label = "Price list",
                        selectedId = selectedPriceList?.id,
                        options = priceLists.map { it.id to it.name },
                        onSelect = { vm.selectPriceList(it) },
                    )
                }
            }
        }

        Spacer(Modifier.height(12.dp))
        SectionCard(title = "Live tracking") {
            Text(
                text = "Allow location so dispatch can see the driver or rep live. The driver and field apps share the last known position every few minutes while open, and the background tracker updates about every 15 minutes.",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            Spacer(Modifier.height(10.dp))
            Button(onClick = {
                val fine = ContextCompat.checkSelfPermission(
                    context, Manifest.permission.ACCESS_FINE_LOCATION,
                ) == PackageManager.PERMISSION_GRANTED
                val coarse = ContextCompat.checkSelfPermission(
                    context, Manifest.permission.ACCESS_COARSE_LOCATION,
                ) == PackageManager.PERMISSION_GRANTED
                if (fine || coarse) {
                    shareCurrentLocation()
                } else {
                    locationPermissionLauncher.launch(
                        arrayOf(
                            Manifest.permission.ACCESS_FINE_LOCATION,
                            Manifest.permission.ACCESS_COARSE_LOCATION,
                        ),
                    )
                }
            }) {
                Text("Share my location now")
            }
        }

        Spacer(Modifier.height(12.dp))
        SectionCard(title = "Customer lock") {
            KeyValue(
                "Tablet lock",
                if (session.isLocked) "Locked in customer mode" else "Unlocked",
            )
            KeyValue(
                "Lock password",
                if (session.lockCode == "1234") {
                    "Default (1234) — change it below"
                } else {
                    "Custom password set"
                },
            )
            Spacer(Modifier.height(8.dp))
            OutlinedTextField(
                value = newLockCode,
                onValueChange = { newLockCode = it },
                label = { Text("New lock password") },
                singleLine = true,
                modifier = Modifier.fillMaxWidth(),
            )
            Spacer(Modifier.height(8.dp))
            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                Button(
                    onClick = {
                        vm.setLockCode(newLockCode)
                        newLockCode = ""
                    },
                    enabled = newLockCode.trim().length >= 4,
                ) { Text("Change password") }
                if (!session.isLocked) {
                    OutlinedButton(onClick = { vm.lockForCustomer() }) {
                        Text("Lock catalogue for customer")
                    }
                }
            }
        }

        Spacer(Modifier.height(12.dp))
        SectionCard(title = "Data") {
            Text(
                text = "Clearing removes downloaded products, customers, prices and the cart. " +
                    "Queued orders are kept until they reach the server.",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            Spacer(Modifier.height(10.dp))
            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                OutlinedButton(onClick = { confirmClear = true }) {
                    Text("Clear offline data")
                }
                OutlinedButton(onClick = { confirmLogout = true }) {
                    Icon(Icons.AutoMirrored.Filled.Logout, contentDescription = null)
                    Spacer(Modifier.width(6.dp))
                    Text("Sign out")
                }
            }
        }

        Spacer(Modifier.height(12.dp))
        SectionCard(title = "About") {
            KeyValue("App", "Vuma Retail mobile")
            KeyValue("Version", "${BuildConfig.VERSION_NAME} (${BuildConfig.VERSION_CODE})")
            KeyValue("Build type", BuildConfig.BUILD_TYPE)
        }

        Spacer(Modifier.height(24.dp))
    }

    if (confirmClear) {
        AlertDialog(
            onDismissRequest = { confirmClear = false },
            title = { Text("Clear offline data?") },
            text = {
                Text(
                    "Products, customers, prices and the current cart are removed from this " +
                        "device. The next sync downloads them again.",
                )
            },
            confirmButton = {
                Button(
                    onClick = {
                        confirmClear = false
                        vm.clearOfflineData()
                    },
                ) { Text("Clear") }
            },
            dismissButton = {
                TextButton(onClick = { confirmClear = false }) { Text("Cancel") }
            },
        )
    }

    if (confirmLogout) {
        AlertDialog(
            onDismissRequest = { confirmLogout = false },
            title = { Text("Sign out?") },
            text = {
                Text(
                    "Queued orders stay on the device. Offline data remains until you clear it.",
                )
            },
            confirmButton = {
                Button(
                    onClick = {
                        confirmLogout = false
                        vm.logout()
                    },
                ) { Text("Sign out") }
            },
            dismissButton = {
                TextButton(onClick = { confirmLogout = false }) { Text("Cancel") }
            },
        )
    }
}

private fun lastKnownLocation(context: Context): Location? {
    val manager = context.getSystemService(Context.LOCATION_SERVICE) as? LocationManager
        ?: return null
    val providers = listOf(
        LocationManager.GPS_PROVIDER,
        LocationManager.NETWORK_PROVIDER,
        LocationManager.PASSIVE_PROVIDER,
    )
    var best: Location? = null
    for (provider in providers) {
        val candidate = try {
            manager.getLastKnownLocation(provider)
        } catch (_: SecurityException) {
            null
        } catch (_: IllegalArgumentException) {
            null
        }
        if (candidate != null && (best == null || candidate.time > best.time)) {
            best = candidate
        }
    }
    return best
}

@Composable
private fun SectionCard(title: String, content: @Composable ColumnScope.() -> Unit) {
    Card(
        modifier = Modifier.fillMaxWidth(),
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface),
    ) {
        Column(Modifier.padding(16.dp)) {
            Text(
                text = title,
                style = MaterialTheme.typography.titleSmall,
                fontWeight = FontWeight.SemiBold,
                color = MaterialTheme.colorScheme.primary,
            )
            Spacer(Modifier.height(10.dp))
            content()
        }
    }
}
