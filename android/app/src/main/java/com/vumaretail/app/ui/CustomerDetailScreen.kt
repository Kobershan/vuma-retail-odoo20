package com.vumaretail.app.ui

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
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.Person
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.vumaretail.app.data.api.SessionInfo
import com.vumaretail.app.data.availableCredit
import com.vumaretail.app.data.toCustomerDto
import com.vumaretail.app.ui.components.EmptyState
import com.vumaretail.app.ui.components.KeyValue
import com.vumaretail.app.ui.components.PageHeader
import com.vumaretail.app.ui.components.StatusPill
import com.vumaretail.app.ui.components.formatMoney
import com.vumaretail.app.ui.components.formatServerDate
import com.vumaretail.app.ui.theme.VumaOrange
import java.util.Locale

@Composable
fun CustomerDetailScreen(
    vm: AppViewModel,
    session: SessionInfo,
    customerId: Long,
    onStartOrder: () -> Unit,
    onBack: () -> Unit = onStartOrder,
) {
    Column(Modifier.fillMaxSize()) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .padding(start = 6.dp, top = 6.dp, end = 20.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            IconButton(onClick = onBack) {
                Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "Back")
            }
            PageHeader(
                title = "Customer",
                subtitle = if (session.selectedCustomerId == customerId) {
                    "Current order customer"
                } else {
                    null
                },
            )
        }
        CustomerDetailContent(
            vm = vm,
            customerId = customerId,
            onStartOrder = onStartOrder,
            modifier = Modifier
                .weight(1f)
                .fillMaxWidth(),
        )
    }
}

@Composable
fun CustomerDetailContent(
    vm: AppViewModel,
    customerId: Long,
    onStartOrder: () -> Unit,
    modifier: Modifier = Modifier,
    extraAction: (@Composable () -> Unit)? = null,
) {
    val entity = vm.customer(customerId)
        .collectAsStateWithLifecycle(initialValue = null).value
    val selectedCompany by vm.selectedCompany.collectAsStateWithLifecycle()

    if (entity == null) {
        EmptyState(
            icon = Icons.Default.Person,
            title = "Customer not available",
            message = "Sync to download customers for offline use.",
            modifier = modifier,
        )
        return
    }

    val customer = rememberCustomer(entity)
    var showPayment by remember { mutableStateOf(false) }
    var showCredit by remember { mutableStateOf(false) }
    var showEdit by remember { mutableStateOf(false) }
    var showSignature by remember { mutableStateOf(false) }
    val symbol = selectedCompany?.currencySymbol ?: "R"
    val decimals = selectedCompany?.decimalPlaces ?: 2
    val position = selectedCompany?.currencyPosition ?: "before"

    Column(
        modifier = modifier
            .verticalScroll(rememberScrollState())
            .padding(horizontal = 20.dp, vertical = 8.dp),
    ) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Text(
                    text = entity.name,
                    style = MaterialTheme.typography.titleLarge,
                    fontWeight = FontWeight.Bold,
                )
                if (entity.companyName.isNotBlank() && entity.companyName != entity.name) {
                    Text(
                        text = entity.companyName,
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
            }
            Column(horizontalAlignment = Alignment.End) {
                Text(
                    text = formatMoney(entity.balance, symbol, decimals, position),
                    style = MaterialTheme.typography.titleMedium,
                    fontWeight = FontWeight.Bold,
                )
                Text(
                    text = "balance",
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        }

        Spacer(Modifier.height(10.dp))
        Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            if (entity.onHold) {
                StatusPill("Credit hold", MaterialTheme.colorScheme.error)
            }
            if (entity.overdue > 0.0) {
                StatusPill(
                    "Overdue ${formatMoney(entity.overdue, symbol, decimals, position)}",
                    VumaOrange,
                )
            }
            if (!entity.active) {
                StatusPill("Archived", MaterialTheme.colorScheme.outline)
            }
            if (customer?.isLead == true) {
                StatusPill("New lead", MaterialTheme.colorScheme.primary)
            }
        }

        Spacer(Modifier.height(16.dp))
        Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            Button(
                onClick = onStartOrder,
                modifier = Modifier.weight(1f),
                enabled = entity.active,
            ) {
                Text("Start an order")
            }
            extraAction?.invoke()
        }

        if (customer != null && customer.isLead != true) {
            Spacer(Modifier.height(10.dp))
            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                OutlinedButton(
                    onClick = { showEdit = true },
                    modifier = Modifier.weight(1f),
                ) { Text("Edit customer") }
                OutlinedButton(
                    onClick = { showSignature = true },
                    modifier = Modifier.weight(1f),
                ) { Text("Customer signature") }
            }
            Spacer(Modifier.height(10.dp))
            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                OutlinedButton(
                    onClick = { showPayment = true },
                    modifier = Modifier.weight(1f),
                    enabled = entity.active,
                ) { Text("Record payment") }
                OutlinedButton(
                    onClick = { showCredit = true },
                    modifier = Modifier.weight(1f),
                    enabled = entity.active,
                ) { Text("Credit note") }
            }
        } else if (customer?.isLead == true) {
            Spacer(Modifier.height(10.dp))
            Text(
                "This is a new lead. It becomes a customer automatically when the first quotation is sent.",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.primary,
            )
        }

        if (showEdit && customer != null) {
            CustomerEditDialog(
                customer = customer,
                onDismiss = { showEdit = false },
                onSave = { request ->
                    vm.updateCustomer(customer.id, request)
                    showEdit = false
                },
            )
        }

        if (showSignature && customer != null) {
            SignatureDialog(
                customer = customer,
                deliveries = customer.deliveries,
                onDismiss = { showSignature = false },
                onSave = { pickingId, invoiceId, name, signature, email, notes ->
                    vm.captureSignature(
                        pickingId = pickingId,
                        invoiceId = invoiceId,
                        name = name,
                        signatureBase64 = signature,
                        email = email,
                        notes = notes,
                    )
                    showSignature = false
                },
            )
        }

        if (showPayment && customer != null) {
            PaymentDialog(
                customer = customer,
                symbol = symbol,
                decimals = decimals,
                position = position,
                onDismiss = { showPayment = false },
                onConfirm = { invoiceIds, amount, reference, notes ->
                    showPayment = false
                    vm.recordPayment(
                        customer = customer,
                        invoiceIds = invoiceIds,
                        amount = amount,
                        reference = reference,
                        notes = notes,
                        onQueued = { },
                    )
                },
            )
        }

        if (showCredit && customer != null) {
            CreditNoteDialog(
                customer = customer,
                symbol = symbol,
                decimals = decimals,
                position = position,
                onDismiss = { showCredit = false },
                onConfirm = { invoiceId, amount, reason ->
                    showCredit = false
                    vm.issueCreditNote(
                        customer = customer,
                        invoiceId = invoiceId,
                        amount = amount,
                        reason = reason,
                        onQueued = { },
                    )
                },
            )
        }

        Spacer(Modifier.height(16.dp))
        SectionCard(title = "Account") {
            KeyValue("Phone", customer?.phone.orEmpty())
            KeyValue("Mobile", customer?.mobile.orEmpty())
            KeyValue("Email", customer?.email.orEmpty())
            KeyValue("VAT number", customer?.vat.orEmpty())
            KeyValue(
                "Address",
                listOf(
                    customer?.street.orEmpty(),
                    customer?.street2.orEmpty(),
                    customer?.city.orEmpty(),
                    customer?.zip.orEmpty(),
                ).filter { it.isNotBlank() }.joinToString(", "),
            )
            KeyValue(
                "Credit limit",
                if (entity.creditLimit > 0) {
                    formatMoney(entity.creditLimit, symbol, decimals, position)
                } else {
                    "Not set"
                },
            )
            val available = availableCredit(entity.creditLimit, entity.balance)
            KeyValue(
                "Available credit",
                when {
                    available == null -> "No limit set"
                    available < 0.0 ->
                        "Over by ${formatMoney(-available, symbol, decimals, position)}"
                    else -> formatMoney(available, symbol, decimals, position)
                },
            )
            KeyValue(
                "Outstanding balance",
                formatMoney(entity.balance, symbol, decimals, position),
            )
            KeyValue(
                "Overdue amount",
                formatMoney(entity.overdue, symbol, decimals, position),
            )
            KeyValue(
                "Oldest due date",
                formatServerDate(customer?.oldestDue),
            )
            KeyValue("Payment term", customer?.paymentTerm.orEmpty())
            KeyValue("Salesperson", customer?.salesperson.orEmpty())
            KeyValue("Price list", entity.priceListName)
            KeyValue(
                label = "Default discount",
                value = when {
                    customer != null && customer.discountPercent > 0.0 ->
                        "${customer.discountPercent}%"
                    else -> ""
                },
            )
        }

        val delivery = listOf(
            "Contact" to customer?.deliveryContact.orEmpty(),
            "Phone" to customer?.deliveryPhone.orEmpty(),
            "Window" to customer?.deliveryWindow.orEmpty(),
            "Street" to customer?.deliveryStreet.orEmpty(),
            "City" to customer?.deliveryCity.orEmpty(),
            "Instructions" to customer?.deliveryInstructions.orEmpty(),
        ).filter { it.second.isNotBlank() }
        if (delivery.isNotEmpty()) {
            Spacer(Modifier.height(12.dp))
            SectionCard(title = "Delivery") {
                delivery.forEach { (label, value) -> KeyValue(label, value) }
            }
        }

        if (!customer?.comment.isNullOrBlank()) {
            Spacer(Modifier.height(12.dp))
            SectionCard(title = "Notes") {
                Text(
                    text = customer?.comment.orEmpty(),
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        }

        val invoices = customer?.invoices.orEmpty()
        if (invoices.isNotEmpty()) {
            Spacer(Modifier.height(12.dp))
            SectionCard(title = "Invoices") {
                invoices.take(12).forEach { invoice ->
                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .padding(vertical = 6.dp),
                        horizontalArrangement = Arrangement.SpaceBetween,
                    ) {
                        Column(Modifier.weight(1f)) {
                            Text(
                                text = invoice.name,
                                style = MaterialTheme.typography.bodyMedium,
                                fontWeight = FontWeight.Medium,
                            )
                            Text(
                                text = listOfNotNull(
                                    formatServerDate(invoice.invoiceDate).takeIf { it.isNotBlank() },
                                    formatServerDate(invoice.dueDate)
                                        .takeIf { it.isNotBlank() }
                                        ?.let { "due $it" },
                                    invoice.paymentState.ifBlank { null },
                                ).joinToString(" · "),
                                style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                        }
                        Column(horizontalAlignment = Alignment.End) {
                            Text(
                                text = formatMoney(invoice.total, symbol, decimals, position),
                                style = MaterialTheme.typography.bodyMedium,
                                fontWeight = FontWeight.SemiBold,
                            )
                            if (invoice.residual > 0.0) {
                                Text(
                                    text = "open ${formatMoney(invoice.residual, symbol, decimals, position)}",
                                    style = MaterialTheme.typography.labelSmall,
                                    color = if (invoice.isOverdue) {
                                        MaterialTheme.colorScheme.error
                                    } else {
                                        MaterialTheme.colorScheme.onSurfaceVariant
                                    },
                                )
                            }
                        }
                    }
                    HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
                }
            }
        }

        val orders = customer?.orders.orEmpty()
        if (orders.isNotEmpty()) {
            Spacer(Modifier.height(12.dp))
            SectionCard(title = "Orders") {
                orders.take(12).forEach { order ->
                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .padding(vertical = 6.dp),
                        horizontalArrangement = Arrangement.SpaceBetween,
                    ) {
                        Column(Modifier.weight(1f)) {
                            Text(
                                text = order.name,
                                style = MaterialTheme.typography.bodyMedium,
                                fontWeight = FontWeight.Medium,
                            )
                            Text(
                                text = listOfNotNull(
                                    formatServerDate(order.date).takeIf { it.isNotBlank() },
                                    order.state.ifBlank { null },
                                    order.invoiceStatus.ifBlank { null },
                                ).joinToString(" · "),
                                style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                        }
                        Text(
                            text = formatMoney(order.total, symbol, decimals, position),
                            style = MaterialTheme.typography.bodyMedium,
                            fontWeight = FontWeight.SemiBold,
                        )
                    }
                    HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
                }
            }
        }

        val deliveries = customer?.deliveries.orEmpty()
        if (deliveries.isNotEmpty()) {
            Spacer(Modifier.height(12.dp))
            SectionCard(title = "Deliveries") {
                deliveries.take(12).forEach { delivery ->
                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .padding(vertical = 6.dp),
                        horizontalArrangement = Arrangement.SpaceBetween,
                    ) {
                        Column(Modifier.weight(1f)) {
                            Text(
                                text = delivery.name,
                                style = MaterialTheme.typography.bodyMedium,
                                fontWeight = FontWeight.Medium,
                            )
                            Text(
                                text = listOfNotNull(
                                    formatServerDate(delivery.scheduledDate)
                                        .takeIf { it.isNotBlank() },
                                    delivery.origin.ifBlank { null },
                                ).joinToString(" · "),
                                style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                        }
                        Text(
                            text = delivery.state,
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                    Row(
                        modifier = Modifier.fillMaxWidth().padding(bottom = 8.dp),
                        horizontalArrangement = Arrangement.SpaceBetween,
                    ) {
                        Text(
                            text = listOfNotNull(
                                delivery.deliveryStarted?.takeIf { it.isNotBlank() }
                                    ?.let { "Started ${formatServerDate(it)}" },
                                if (delivery.durationMinutes > 0.0) {
                                    "Duration ${String.format(Locale.US, "%.0f", delivery.durationMinutes)} min"
                                } else {
                                    null
                                },
                            ).joinToString(" · ").ifBlank { "Not started yet" },
                            style = MaterialTheme.typography.labelSmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                        if (delivery.deliveryStarted.isNullOrBlank() &&
                            delivery.state !in listOf("done", "cancel")
                        ) {
                            OutlinedButton(onClick = { vm.startDelivery(delivery.id) }) {
                                Text("Start delivery", style = MaterialTheme.typography.labelSmall)
                            }
                        }
                    }
                    HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
                }
            }
        }

        Spacer(Modifier.height(24.dp))
    }
}

@Composable
private fun rememberCustomer(
    entity: com.vumaretail.app.data.db.CustomerEntity,
): com.vumaretail.app.data.CustomerDto? =
    androidx.compose.runtime.remember(entity.id, entity.payload) { entity.toCustomerDto() }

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
            Spacer(Modifier.height(8.dp))
            content()
        }
    }
}
