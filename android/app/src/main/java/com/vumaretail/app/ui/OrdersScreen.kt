package com.vumaretail.app.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.PendingActions
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.vumaretail.app.data.db.QueuedActionEntity
import com.vumaretail.app.data.db.QueuedOrderEntity
import com.vumaretail.app.ui.components.EmptyState
import com.vumaretail.app.ui.components.PageHeader
import com.vumaretail.app.ui.components.StatusPill
import com.vumaretail.app.ui.components.formatMoney
import com.vumaretail.app.ui.components.formatSyncAge
import com.vumaretail.app.ui.theme.VumaGreen
import java.time.Instant
import java.time.ZoneId
import java.util.Locale

@Composable
fun OrdersScreen(vm: AppViewModel) {
    val orders by vm.orders.collectAsStateWithLifecycle()
    val actions by vm.actions.collectAsStateWithLifecycle()
    val refreshing by vm.orderRefreshing.collectAsStateWithLifecycle()
    val pending by vm.pendingOrderCount.collectAsStateWithLifecycle()

    Column(Modifier.fillMaxSize()) {
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 20.dp, vertical = 12.dp),
        ) {
            PageHeader(
                title = "Order queue",
                subtitle = when {
                    orders.isEmpty() && actions.isEmpty() ->
                        "No field records sent from this device"
                    pending > 0 -> "$pending waiting to reach the server"
                    else ->
                        "${orders.size} quotation${if (orders.size == 1) "" else "s"} · all delivered"
                },
                action = {
                    if (orders.isNotEmpty()) {
                        if (refreshing) {
                            CircularProgressIndicator(
                                modifier = Modifier
                                    .padding(horizontal = 12.dp)
                                    .width(22.dp),
                                strokeWidth = 2.dp,
                            )
                        } else {
                            IconButton(onClick = { vm.refreshOrders() }) {
                                Icon(Icons.Default.Refresh, contentDescription = "Refresh statuses")
                            }
                        }
                    }
                },
            )
        }

        if (orders.isEmpty() && actions.isEmpty()) {
            EmptyState(
                icon = Icons.Default.PendingActions,
                title = "Nothing queued",
                message = "Quotations, payments and credit notes you take offline appear here until the server accepts them.",
                modifier = Modifier.fillMaxSize(),
            )
        } else {
            LazyColumn(
                modifier = Modifier.fillMaxSize(),
                contentPadding = PaddingValues(start = 20.dp, end = 20.dp, bottom = 24.dp),
                verticalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                items(orders, key = { "order-${it.clientUuid}" }) { order ->
                    OrderCard(order = order, onRetry = { vm.retryOrder(order.clientUuid) })
                }
                if (actions.isNotEmpty()) {
                    item(key = "actions-heading") {
                        Text(
                            text = "Payments & credit notes",
                            style = MaterialTheme.typography.titleSmall,
                            fontWeight = FontWeight.SemiBold,
                            color = MaterialTheme.colorScheme.primary,
                            modifier = Modifier.padding(top = 10.dp),
                        )
                    }
                    items(actions, key = { "action-${it.clientUuid}" }) { action ->
                        ActionCard(
                            action = action,
                            onRetry = { vm.retryAction(action.clientUuid) },
                        )
                    }
                }
            }
        }
    }
}

@Composable
private fun OrderCard(order: QueuedOrderEntity, onRetry: () -> Unit) {
    val (label, color) = when (order.state) {
        "sent" -> "Sent" to VumaGreen
        "sending" -> "Sending" to MaterialTheme.colorScheme.tertiary
        "failed" -> "Failed" to MaterialTheme.colorScheme.error
        else -> "Queued" to MaterialTheme.colorScheme.primary
    }

    Card(
        modifier = Modifier.fillMaxWidth(),
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface),
    ) {
        Column(Modifier.padding(16.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    Text(
                        text = order.customerName,
                        style = MaterialTheme.typography.titleSmall,
                        fontWeight = FontWeight.SemiBold,
                        maxLines = 1,
                    )
                    Text(
                        text = listOfNotNull(
                            order.companyName.takeIf { it.isNotBlank() },
                            order.priceListName.takeIf { it.isNotBlank() },
                        ).joinToString(" · "),
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                        maxLines = 1,
                    )
                }
                StatusPill(label, color)
            }

            Spacer(Modifier.height(10.dp))
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
            ) {
                Text(
                    text = formatCreatedAt(order.createdAt),
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                Text(
                    text = formatMoney(order.total, order.currency),
                    style = MaterialTheme.typography.titleSmall,
                    fontWeight = FontWeight.Bold,
                )
            }

            val serverLine = listOfNotNull(
                order.serverOrderName?.takeIf { it.isNotBlank() },
                order.serverOrderState?.takeIf { it.isNotBlank() },
            ).joinToString(" · ")
            if (serverLine.isNotBlank()) {
                Spacer(Modifier.height(6.dp))
                Text(
                    text = serverLine,
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.primary,
                )
            }

            if (order.note.isNotBlank()) {
                Spacer(Modifier.height(6.dp))
                Text(
                    text = order.note,
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    maxLines = 2,
                )
            }

            if (order.error != null && order.state == "failed") {
                Spacer(Modifier.height(8.dp))
                HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
                Spacer(Modifier.height(8.dp))
                Text(
                    text = order.error,
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.error,
                )
                Spacer(Modifier.height(8.dp))
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Button(onClick = onRetry) { Text("Retry now") }
                    OutlinedButton(onClick = onRetry) {
                        Text("${order.attempts} attempt${if (order.attempts == 1) "" else "s"}")
                    }
                }
            } else if (order.state != "sent") {
                Spacer(Modifier.height(6.dp))
                Text(
                    text = "Attempt ${order.attempts} · updated ${formatSyncAge(order.updatedAt)}",
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        }
    }
}

@Composable
private fun ActionCard(action: QueuedActionEntity, onRetry: () -> Unit) {
    val (label, color) = when (action.state) {
        "sent" -> "Sent" to VumaGreen
        "sending" -> "Sending" to MaterialTheme.colorScheme.tertiary
        "failed" -> "Failed" to MaterialTheme.colorScheme.error
        else -> "Queued" to MaterialTheme.colorScheme.primary
    }
    val kind = when (action.actionType) {
        "credit" -> "Credit note"
        else -> "Payment"
    }

    Card(
        modifier = Modifier.fillMaxWidth(),
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface),
    ) {
        Column(Modifier.padding(16.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    Text(
                        text = "$kind · ${action.customerName}",
                        style = MaterialTheme.typography.titleSmall,
                        fontWeight = FontWeight.SemiBold,
                        maxLines = 1,
                    )
                    Text(
                        text = action.invoiceName.ifBlank { action.summary },
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                        maxLines = 1,
                    )
                }
                StatusPill(label, color)
            }

            Spacer(Modifier.height(10.dp))
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
            ) {
                Text(
                    text = formatCreatedAt(action.createdAt),
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                if (action.amount > 0.0) {
                    Text(
                        text = formatMoney(action.amount, action.currency),
                        style = MaterialTheme.typography.titleSmall,
                        fontWeight = FontWeight.Bold,
                    )
                }
            }

            if (!action.serverRef.isNullOrBlank()) {
                Spacer(Modifier.height(6.dp))
                Text(
                    text = action.serverRef,
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.primary,
                )
            }

            if (action.error != null && action.state == "failed") {
                Spacer(Modifier.height(8.dp))
                HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
                Spacer(Modifier.height(8.dp))
                Text(
                    text = action.error,
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.error,
                )
                Spacer(Modifier.height(8.dp))
                Button(onClick = onRetry) { Text("Retry now") }
            } else if (action.state != "sent") {
                Spacer(Modifier.height(6.dp))
                Text(
                    text = "Attempt ${action.attempts} · updated ${formatSyncAge(action.updatedAt)}",
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        }
    }
}

private fun formatCreatedAt(epochMillis: Long): String =
    Instant.ofEpochMilli(epochMillis)
        .atZone(ZoneId.systemDefault())
        .format(
            java.time.format.DateTimeFormatter.ofPattern(
                "dd MMM yyyy, HH:mm",
                Locale.US,
            ),
        )
