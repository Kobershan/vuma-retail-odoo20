package com.vumaretail.app.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.DeleteOutline
import androidx.compose.material.icons.filled.ShoppingCart
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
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
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.vumaretail.app.data.api.SessionInfo
import com.vumaretail.app.ui.components.CompanyScopeSelector
import com.vumaretail.app.ui.components.CreditSummary
import com.vumaretail.app.ui.components.CustomerRow
import com.vumaretail.app.ui.components.EmptyState
import com.vumaretail.app.ui.components.KeyValue
import com.vumaretail.app.ui.components.LongSelector
import com.vumaretail.app.ui.components.PageHeader
import com.vumaretail.app.ui.components.QuantityStepper
import com.vumaretail.app.ui.components.SearchField
import com.vumaretail.app.ui.components.formatMoney
import com.vumaretail.app.ui.components.formatQuantity

@Composable
fun CartScreen(
    vm: AppViewModel,
    session: SessionInfo,
    onOrderQueued: () -> Unit,
    onBrowseCatalogue: () -> Unit,
) {
    val lines by vm.cartLines.collectAsStateWithLifecycle()
    val totals by vm.cartTotals.collectAsStateWithLifecycle()
    val customer by vm.selectedCustomer.collectAsStateWithLifecycle()
    val priceLists by vm.priceLists.collectAsStateWithLifecycle()
    val companies by vm.companies.collectAsStateWithLifecycle()
    val selectedPriceList by vm.selectedPriceList.collectAsStateWithLifecycle()
    val selectedCompany by vm.selectedCompany.collectAsStateWithLifecycle()
    val companyScopeIds by vm.companyScopeIds.collectAsStateWithLifecycle()

    var note by remember { mutableStateOf("") }
    var pickerOpen by remember { mutableStateOf(false) }

    val symbol = selectedCompany?.currencySymbol ?: "R"
    val decimals = selectedCompany?.decimalPlaces ?: 2
    val position = selectedCompany?.currencyPosition ?: "before"
    val codTotal = lines.filter { it.priceMode == "cod" }
        .sumOf { it.quantity * it.priceIncVat }
    val accountTotal = lines.filter { it.priceMode != "cod" }
        .sumOf { it.quantity * it.priceIncVat }

    Column(Modifier.fillMaxSize()) {
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 20.dp, vertical = 12.dp),
        ) {
            PageHeader(
                title = "Cart",
                subtitle = if (lines.isEmpty()) {
                    "No products yet"
                } else {
                    "${lines.size} line${if (lines.size == 1) "" else "s"} · " +
                        formatMoney(totals.incVat, symbol, decimals, position)
                },
            )
            Spacer(Modifier.height(12.dp))

            Card(
                modifier = Modifier.fillMaxWidth(),
                colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface),
            ) {
                Column(Modifier.padding(16.dp)) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Column(Modifier.weight(1f)) {
                            Text(
                                text = customer?.name ?: "No customer selected",
                                style = MaterialTheme.typography.titleSmall,
                                fontWeight = FontWeight.SemiBold,
                            )
                            Text(
                                text = when {
                                    customer == null -> "Pick the customer this order is for."
                                    else -> customer?.phone?.takeIf { it.isNotBlank() }
                                        ?: customer?.city.orEmpty()
                                },
                                style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                        }
                        OutlinedButton(onClick = { pickerOpen = true }) {
                            Text(if (customer == null) "Choose" else "Change")
                        }
                    }
                    if (customer != null) {
                        Spacer(Modifier.height(8.dp))
                        CreditSummary(
                            creditLimit = customer?.creditLimit ?: 0.0,
                            balance = customer?.balance ?: 0.0,
                            symbol = symbol,
                            decimals = decimals,
                            position = position,
                            accountEstimate = accountTotal,
                        )
                    }
                    if (priceLists.isNotEmpty()) {
                        Spacer(Modifier.height(10.dp))
                        LongSelector(
                            label = "Price list",
                            selectedId = selectedPriceList?.id,
                            options = priceLists.map { it.id to it.name },
                            onSelect = { vm.selectPriceList(it) },
                        )
                    }
                    if (companies.isNotEmpty()) {
                        Spacer(Modifier.height(8.dp))
                        CompanyScopeSelector(
                            label = "Company",
                            companies = companies,
                            scopeIds = companyScopeIds,
                            onSelect = { vm.setCompanyScope(it) },
                        )
                    }
                }
            }
        }

        if (lines.isEmpty()) {
            EmptyState(
                icon = Icons.Default.ShoppingCart,
                title = "Your cart is empty",
                message = "Browse the offline catalogue and add products to build a quotation.",
                actionLabel = "Browse catalogue",
                onAction = onBrowseCatalogue,
                modifier = Modifier.fillMaxSize(),
            )
        } else {
            Column(
                modifier = Modifier
                    .weight(1f)
                    .verticalScroll(rememberScrollState())
                    .padding(horizontal = 20.dp),
            ) {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    lines.forEach { line ->
                        Card(
                            modifier = Modifier.fillMaxWidth(),
                            colors = CardDefaults.cardColors(
                                containerColor = MaterialTheme.colorScheme.surface,
                            ),
                        ) {
                            Column(Modifier.padding(14.dp)) {
                                Row(verticalAlignment = Alignment.Top) {
                                    Column(Modifier.weight(1f)) {
                                        Text(
                                            text = line.productName,
                                            style = MaterialTheme.typography.titleSmall,
                                            fontWeight = FontWeight.SemiBold,
                                            maxLines = 2,
                                        )
                                        val meta = listOfNotNull(
                                            line.productCode.takeIf { it.isNotBlank() },
                                            line.packName.takeIf { it.isNotBlank() },
                                            line.priceListName.takeIf { it.isNotBlank() },
                                        ).joinToString(" · ")
                                        if (meta.isNotBlank()) {
                                            Text(
                                                text = meta,
                                                style = MaterialTheme.typography.bodySmall,
                                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                                            )
                                        }
                                    }
                                    IconButton(onClick = { vm.removeCartLine(line.id) }) {
                                        Icon(
                                            Icons.Default.DeleteOutline,
                                            contentDescription = "Remove line",
                                            tint = MaterialTheme.colorScheme.error,
                                        )
                                    }
                                }
                                Spacer(Modifier.height(4.dp))
                                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                    FilterChip(
                                        selected = line.priceMode != "cod",
                                        onClick = { vm.setCartLinePriceMode(line.id, "account") },
                                        label = { Text("Account") },
                                    )
                                    FilterChip(
                                        selected = line.priceMode == "cod",
                                        onClick = { vm.setCartLinePriceMode(line.id, "cod") },
                                        label = { Text("Cash / COD") },
                                    )
                                }
                                Spacer(Modifier.height(8.dp))
                                Row(
                                    verticalAlignment = Alignment.CenterVertically,
                                    horizontalArrangement = Arrangement.SpaceBetween,
                                ) {
                                    QuantityStepper(
                                        value = line.quantity,
                                        onValueChange = { vm.updateCartQuantity(line.id, it) },
                                        minimum = 1.0,
                                    )
                                    Column(horizontalAlignment = Alignment.End) {
                                        Text(
                                            text = formatMoney(
                                                line.quantity * line.priceIncVat,
                                                symbol,
                                                decimals,
                                                position,
                                            ),
                                            style = MaterialTheme.typography.titleSmall,
                                            fontWeight = FontWeight.Bold,
                                        )
                                        Text(
                                            text = "ex VAT " + formatMoney(
                                                line.quantity * line.priceExVat,
                                                symbol,
                                                decimals,
                                                position,
                                            ),
                                            style = MaterialTheme.typography.labelSmall,
                                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                                        )
                                    }
                                }
                                Spacer(Modifier.height(4.dp))
                                Text(
                                    text = "@ ${formatQuantity(line.quantity)} × " +
                                        formatMoney(line.priceIncVat, symbol, decimals, position) +
                                        " ${line.uom}",
                                    style = MaterialTheme.typography.labelSmall,
                                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                                )
                            }
                        }
                    }
                }

                Spacer(Modifier.height(16.dp))
                Card(
                    modifier = Modifier.fillMaxWidth(),
                    colors = CardDefaults.cardColors(
                        containerColor = MaterialTheme.colorScheme.surface,
                    ),
                ) {
                    Column(Modifier.padding(16.dp)) {
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.SpaceBetween,
                        ) {
                            Text("Ex VAT", color = MaterialTheme.colorScheme.onSurfaceVariant)
                            Text(
                                formatMoney(totals.exVat, symbol, decimals, position),
                                fontWeight = FontWeight.Medium,
                            )
                        }
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.SpaceBetween,
                        ) {
                            Text("VAT", color = MaterialTheme.colorScheme.onSurfaceVariant)
                            Text(
                                formatMoney(totals.vat, symbol, decimals, position),
                                fontWeight = FontWeight.Medium,
                            )
                        }
                        HorizontalDivider(
                            modifier = Modifier.padding(vertical = 8.dp),
                            color = MaterialTheme.colorScheme.outlineVariant,
                        )
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.SpaceBetween,
                        ) {
                            Text("Total", fontWeight = FontWeight.SemiBold)
                            Text(
                                formatMoney(totals.incVat, symbol, decimals, position),
                                style = MaterialTheme.typography.titleMedium,
                                fontWeight = FontWeight.Bold,
                            )
                        }
                        if (lines.any { it.priceMode == "cod" } ||
                            lines.any { it.priceMode != "cod" }
                        ) {
                            Spacer(Modifier.height(6.dp))
                            Row(
                                modifier = Modifier.fillMaxWidth(),
                                horizontalArrangement = Arrangement.SpaceBetween,
                            ) {
                                Text(
                                    "On Account",
                                    style = MaterialTheme.typography.bodySmall,
                                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                                )
                                Text(
                                    formatMoney(accountTotal, symbol, decimals, position),
                                    style = MaterialTheme.typography.bodySmall,
                                )
                            }
                            Row(
                                modifier = Modifier.fillMaxWidth(),
                                horizontalArrangement = Arrangement.SpaceBetween,
                            ) {
                                Text(
                                    "Cash / COD due before delivery",
                                    style = MaterialTheme.typography.bodySmall,
                                    color = MaterialTheme.colorScheme.primary,
                                )
                                Text(
                                    formatMoney(codTotal, symbol, decimals, position),
                                    style = MaterialTheme.typography.bodySmall,
                                    fontWeight = FontWeight.SemiBold,
                                    color = MaterialTheme.colorScheme.primary,
                                )
                            }
                        }
                        Spacer(Modifier.height(12.dp))
                        OutlinedTextField(
                            value = note,
                            onValueChange = { note = it },
                            modifier = Modifier.fillMaxWidth(),
                            label = { Text("Order note (optional)") },
                            minLines = 2,
                        )
                        Spacer(Modifier.height(12.dp))
                        Button(
                            onClick = { vm.submitOrder(note) { onOrderQueued() } },
                            modifier = Modifier.fillMaxWidth(),
                            enabled = session.canOrder && customer != null,
                        ) {
                            Text("Queue quotation")
                        }
                        if (!session.canOrder) {
                            Spacer(Modifier.height(6.dp))
                            Text(
                                text = "Your account cannot create quotations.",
                                style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.error,
                            )
                        } else if (customer == null) {
                            Spacer(Modifier.height(6.dp))
                            Text(
                                text = "Choose a customer before sending.",
                                style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                        } else {
                            Spacer(Modifier.height(6.dp))
                            Text(
                                text = "Queued orders are sent automatically when you are online. " +
                                    "Prices and stock are confirmed by the server.",
                                style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                        }
                    }
                }
                Spacer(Modifier.height(24.dp))
            }
        }
    }

    if (pickerOpen) {
        CustomerPickerDialog(
            vm = vm,
            onDismiss = { pickerOpen = false },
            onPicked = { id ->
                vm.selectCustomer(id)
                pickerOpen = false
            },
        )
    }
}

@Composable
private fun CustomerPickerDialog(
    vm: AppViewModel,
    onDismiss: () -> Unit,
    onPicked: (Long) -> Unit,
) {
    val results by vm.pickerCustomers.collectAsStateWithLifecycle()
    val query by vm.pickerQuery.collectAsStateWithLifecycle()

    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Choose customer") },
        text = {
            Column {
                SearchField(
                    value = query,
                    onValueChange = { vm.setPickerQuery(it) },
                    placeholder = "Search customers",
                )
                Spacer(Modifier.height(8.dp))
                if (results.isEmpty()) {
                    Text(
                        text = "No matching customers. Sync to refresh the offline list.",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                } else {
                    LazyColumn(
                        modifier = Modifier
                            .fillMaxWidth()
                            .heightIn(max = 320.dp),
                        verticalArrangement = Arrangement.spacedBy(8.dp),
                    ) {
                        items(results, key = { it.id }) { customer ->
                            CustomerRow(
                                entity = customer,
                                onClick = { onPicked(customer.id) },
                            )
                        }
                    }
                }
            }
        },
        confirmButton = {
            TextButton(onClick = onDismiss) { Text("Cancel") }
        },
    )
}
