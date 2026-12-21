package com.vumaretail.app.ui

import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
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
import androidx.compose.material.icons.filled.CloudDone
import androidx.compose.material.icons.filled.ErrorOutline
import androidx.compose.material.icons.filled.Groups
import androidx.compose.material.icons.filled.Inventory2
import androidx.compose.material.icons.filled.Payments
import androidx.compose.material.icons.filled.Language
import androidx.compose.material.icons.filled.Map
import androidx.compose.material.icons.filled.PendingActions
import androidx.compose.material.icons.filled.Person
import androidx.compose.material.icons.filled.ShoppingCart
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material.icons.filled.Storefront
import androidx.compose.material.icons.filled.Sync
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedCard
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.vumaretail.app.data.SyncStatus
import com.vumaretail.app.data.api.SessionInfo
import com.vumaretail.app.ui.components.CustomerRow
import com.vumaretail.app.ui.components.PageHeader
import com.vumaretail.app.ui.components.StatTile
import com.vumaretail.app.ui.components.formatSyncAge
import com.vumaretail.app.ui.theme.VumaGreen
import com.vumaretail.app.ui.theme.VumaOrange

@Composable
fun DashboardScreen(
    vm: AppViewModel,
    session: SessionInfo,
    expanded: Boolean,
    onNavigate: (String) -> Unit,
) {
    val productCount by vm.productCount.collectAsStateWithLifecycle()
    val customerCount by vm.customerCount.collectAsStateWithLifecycle()
    val pendingOrders by vm.pendingOrderCount.collectAsStateWithLifecycle()
    val attention by vm.attentionCustomers.collectAsStateWithLifecycle()
    val syncStatus by vm.syncStatus.collectAsStateWithLifecycle()
    val selectedCompany by vm.selectedCompany.collectAsStateWithLifecycle()
    val cartLineCount by vm.cartLines.collectAsStateWithLifecycle()

    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(horizontal = 20.dp, vertical = 16.dp),
    ) {
        PageHeader(
            title = "Good day, ${session.userName.ifBlank { session.userLogin }}",
            subtitle = listOf(
                session.companyName.ifBlank { null },
                selectedCompany?.name,
            ).filterNotNull().joinToString(" · ").ifBlank { null },
        )

        Spacer(Modifier.height(16.dp))
        SyncCard(
            status = syncStatus,
            session = session,
            expanded = expanded,
            onSync = { vm.syncNow() },
        )

        Spacer(Modifier.height(16.dp))
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .horizontalScroll(rememberScrollState()),
            horizontalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            StatTile(
                label = "Products offline",
                value = productCount.toString(),
                icon = Icons.Default.Inventory2,
                tint = VumaGreen,
                modifier = Modifier.width(170.dp),
            )
            StatTile(
                label = "Customers offline",
                value = customerCount.toString(),
                icon = Icons.Default.Groups,
                tint = MaterialTheme.colorScheme.primary,
                modifier = Modifier.width(170.dp),
            )
            StatTile(
                label = "Orders queued",
                value = pendingOrders.toString(),
                icon = Icons.Default.PendingActions,
                tint = if (pendingOrders > 0) VumaOrange else MaterialTheme.colorScheme.primary,
                modifier = Modifier.width(170.dp),
            )
            StatTile(
                label = "Cart lines",
                value = cartLineCount.size.toString(),
                icon = Icons.Default.ShoppingCart,
                tint = MaterialTheme.colorScheme.secondary,
                modifier = Modifier.width(170.dp),
            )
        }

        Spacer(Modifier.height(20.dp))
        Text(
            "Quick actions",
            style = MaterialTheme.typography.titleMedium,
            fontWeight = FontWeight.SemiBold,
        )
        Spacer(Modifier.height(10.dp))
        val actions = listOf(
            Triple("Browse catalogue", StorefrontIcon, Routes.Catalogue),
            Triple("Find customer", PersonIcon, Routes.Customers),
            Triple("Open cart", CartIcon, Routes.Cart),
            Triple("Order queue", PendingIcon, Routes.Orders),
            Triple("My route", Icons.Default.Map, Routes.Route),
            Triple("Cash & expenses", Icons.Default.Payments, Routes.Cash),
            Triple("Stock take", Icons.Default.Inventory2, Routes.StockTake),
            Triple("Web app", LanguageIcon, Routes.Web),
            Triple("Settings", SettingsIcon, Routes.Settings),
        )
        val columns = if (expanded) 3 else 2
        actions.chunked(columns).forEach { row ->
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(bottom = 10.dp),
                horizontalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                row.forEach { (label, icon, route) ->
                    OutlinedCard(
                        onClick = { onNavigate(route) },
                        modifier = Modifier.weight(1f),
                    ) {
                        Row(
                            modifier = Modifier.padding(14.dp),
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Icon(icon, contentDescription = null, tint = MaterialTheme.colorScheme.primary)
                            Spacer(Modifier.width(10.dp))
                            Text(
                                label,
                                style = MaterialTheme.typography.bodyMedium,
                                fontWeight = FontWeight.Medium,
                            )
                        }
                    }
                }
                repeat(columns - row.size) {
                    Spacer(Modifier.weight(1f))
                }
            }
        }

        if (attention.isNotEmpty()) {
            Spacer(Modifier.height(12.dp))
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Text(
                    "Needs attention",
                    style = MaterialTheme.typography.titleMedium,
                    fontWeight = FontWeight.SemiBold,
                )
                TextButton(onClick = { onNavigate(Routes.Customers) }) {
                    Text("All customers")
                }
            }
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                attention.take(6).forEach { customer ->
                    CustomerRow(
                        entity = customer,
                        onClick = { onNavigate(Routes.customer(customer.id)) },
                    )
                }
            }
        }
    }
}

@Composable
private fun SyncCard(
    status: SyncStatus,
    session: SessionInfo,
    expanded: Boolean,
    onSync: () -> Unit,
) {
    Card(
        modifier = Modifier.fillMaxWidth(),
        colors = CardDefaults.cardColors(
            containerColor = when {
                status is SyncStatus.Failed -> MaterialTheme.colorScheme.errorContainer
                status is SyncStatus.Running -> MaterialTheme.colorScheme.primaryContainer
                else -> MaterialTheme.colorScheme.surface
            },
        ),
    ) {
        Row(
            modifier = Modifier.padding(16.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Column(Modifier.weight(1f)) {
                when (status) {
                    is SyncStatus.Running -> {
                        Text(
                            "Syncing ${status.stage.lowercase()}…",
                            style = MaterialTheme.typography.titleSmall,
                            fontWeight = FontWeight.SemiBold,
                        )
                        if (status.total > 0) {
                            Text(
                                "${status.done} of ${status.total}",
                                style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                        }
                    }
                    is SyncStatus.Failed -> {
                        Text(
                            "Sync problem",
                            style = MaterialTheme.typography.titleSmall,
                            fontWeight = FontWeight.SemiBold,
                            color = MaterialTheme.colorScheme.error,
                        )
                        Text(
                            status.message,
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurface,
                        )
                    }
                    else -> {
                        Text(
                            if (session.syncedOnce) {
                                "Offline data ready · ${formatSyncAge(session.lastSyncAt)}"
                            } else {
                                "Not synced yet"
                            },
                            style = MaterialTheme.typography.titleSmall,
                            fontWeight = FontWeight.SemiBold,
                        )
                        Text(
                            if (session.syncedOnce) {
                                "${session.productCount} products · ${session.customerCount} customers"
                            } else {
                                "Connect once to download the catalogue."
                            },
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                }
            }
            if (status is SyncStatus.Running) {
                CircularProgressIndicator(modifier = Modifier.padding(start = 12.dp))
            } else {
                FilledTonalButton(
                    onClick = onSync,
                    modifier = Modifier.padding(start = 12.dp),
                ) {
                    Icon(Icons.Default.Sync, contentDescription = null)
                    Spacer(Modifier.width(6.dp))
                    Text("Sync")
                }
            }
        }
        if (session.authExpired) {
            Text(
                "Your session expired — sign in again when online.",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.error,
                modifier = Modifier.padding(horizontal = 16.dp, vertical = 8.dp),
            )
        }
    }
}

private val StorefrontIcon: ImageVector get() = Icons.Default.Storefront
private val PersonIcon: ImageVector get() = Icons.Default.Person
private val CartIcon: ImageVector get() = Icons.Default.ShoppingCart
private val PendingIcon: ImageVector get() = Icons.Default.PendingActions
private val LanguageIcon: ImageVector get() = Icons.Default.Language
private val SettingsIcon: ImageVector get() = Icons.Default.Settings
private val CloudDoneIcon: ImageVector get() = Icons.Default.CloudDone
private val ErrorOutlineIcon: ImageVector get() = Icons.Default.ErrorOutline
