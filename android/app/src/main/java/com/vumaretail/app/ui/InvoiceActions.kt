package com.vumaretail.app.ui

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Checkbox
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.RadioButton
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
import com.vumaretail.app.data.CustomerDto
import com.vumaretail.app.data.InvoiceDto
import com.vumaretail.app.ui.components.formatMoney
import java.util.Locale

/**
 * "Record a payment" sheet.  Picks the open invoices being settled, so the
 * server can allocate the receipt against exactly the right documents.
 */
@Composable
fun PaymentDialog(
    customer: CustomerDto,
    symbol: String,
    decimals: Int,
    position: String,
    onDismiss: () -> Unit,
    onConfirm: (invoiceIds: List<Long>, amount: Double, reference: String, notes: String) -> Unit,
) {
    val invoices = remember(customer.id) {
        customer.invoices.filter { it.state == "posted" && it.residual > 0.0 }
    }
    var selected by remember(customer.id) { mutableStateOf(emptySet<Long>()) }
    val defaultAmount = selected.sumOf { id ->
        invoices.firstOrNull { it.id == id }?.residual ?: 0.0
    }
    var amountText by remember(customer.id, selected) {
        mutableStateOf(plainNumber(defaultAmount))
    }
    var reference by remember(customer.id) { mutableStateOf("") }
    var notes by remember(customer.id) { mutableStateOf("") }

    val amount = amountText.trim().replace(",", "").toDoubleOrNull() ?: 0.0

    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Record a payment") },
        text = {
            Column {
                Text(
                    text = customer.name,
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                Spacer(Modifier.height(10.dp))

                if (invoices.isEmpty()) {
                    Text(
                        text = "This customer has no open posted invoices to settle.",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                } else {
                    LazyColumn(
                        modifier = Modifier
                            .fillMaxWidth()
                            .heightIn(max = 240.dp),
                        verticalArrangement = Arrangement.spacedBy(2.dp),
                    ) {
                        items(invoices, key = { it.id }) { invoice ->
                            Row(
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .clickable {
                                        selected = if (selected.contains(invoice.id)) {
                                            selected - invoice.id
                                        } else {
                                            selected + invoice.id
                                        }
                                    }
                                    .padding(vertical = 4.dp),
                                verticalAlignment = Alignment.CenterVertically,
                            ) {
                                Checkbox(
                                    checked = selected.contains(invoice.id),
                                    onCheckedChange = { checked ->
                                        selected = if (checked) {
                                            selected + invoice.id
                                        } else {
                                            selected - invoice.id
                                        }
                                    },
                                )
                                Column(Modifier.weight(1f)) {
                                    Text(
                                        text = invoice.name,
                                        style = MaterialTheme.typography.bodyMedium,
                                        fontWeight = FontWeight.Medium,
                                    )
                                    Text(
                                        text = listOfNotNull(
                                            invoice.invoiceDate?.takeIf { it.isNotBlank() },
                                            "open ${formatMoney(invoice.residual, symbol, decimals, position)}",
                                        ).joinToString(" · "),
                                        style = MaterialTheme.typography.bodySmall,
                                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                                    )
                                }
                            }
                        }
                    }
                }

                Spacer(Modifier.height(10.dp))
                OutlinedTextField(
                    value = amountText,
                    onValueChange = { amountText = it },
                    label = { Text("Amount ($symbol)") },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth(),
                )
                Spacer(Modifier.height(8.dp))
                OutlinedTextField(
                    value = reference,
                    onValueChange = { reference = it },
                    label = { Text("Reference (optional)") },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth(),
                )
                Spacer(Modifier.height(8.dp))
                OutlinedTextField(
                    value = notes,
                    onValueChange = { notes = it },
                    label = { Text("Notes (optional)") },
                    minLines = 2,
                    modifier = Modifier.fillMaxWidth(),
                )
            }
        },
        confirmButton = {
            TextButton(
                enabled = selected.isNotEmpty() && amount > 0.0,
                onClick = {
                    onConfirm(selected.toList().sorted(), amount, reference, notes)
                },
            ) { Text("Queue payment") }
        },
        dismissButton = {
            TextButton(onClick = onDismiss) { Text("Cancel") }
        },
    )
}

/**
 * "Issue a credit note" sheet.  A blank amount asks the server for a full
 * reversal of the invoice; anything else credits that much ex-VAT.
 */
@Composable
fun CreditNoteDialog(
    customer: CustomerDto,
    symbol: String,
    decimals: Int,
    position: String,
    onDismiss: () -> Unit,
    onConfirm: (invoiceId: Long, amount: Double, reason: String) -> Unit,
) {
    val invoices = remember(customer.id) {
        customer.invoices.filter { it.state == "posted" }
    }
    var invoiceId by remember(customer.id) {
        mutableStateOf(invoices.firstOrNull()?.id ?: 0L)
    }
    var amountText by remember(customer.id) { mutableStateOf("") }
    var reason by remember(customer.id) { mutableStateOf("") }

    val amount = amountText.trim().replace(",", "").toDoubleOrNull() ?: 0.0
    val invoice = invoices.firstOrNull { it.id == invoiceId }

    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Issue a credit note") },
        text = {
            Column {
                Text(
                    text = customer.name,
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                Spacer(Modifier.height(10.dp))

                if (invoices.isEmpty()) {
                    Text(
                        text = "This customer has no posted invoices to credit.",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                } else {
                    LazyColumn(
                        modifier = Modifier
                            .fillMaxWidth()
                            .heightIn(max = 200.dp),
                        verticalArrangement = Arrangement.spacedBy(2.dp),
                    ) {
                        items(invoices, key = { it.id }) { row ->
                            Row(
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .clickable { invoiceId = row.id }
                                    .padding(vertical = 4.dp),
                                verticalAlignment = Alignment.CenterVertically,
                            ) {
                                RadioButton(
                                    selected = invoiceId == row.id,
                                    onClick = { invoiceId = row.id },
                                )
                                Column(Modifier.weight(1f)) {
                                    Text(
                                        text = row.name,
                                        style = MaterialTheme.typography.bodyMedium,
                                        fontWeight = FontWeight.Medium,
                                    )
                                    Text(
                                        text = listOfNotNull(
                                            row.invoiceDate?.takeIf { it.isNotBlank() },
                                            formatMoney(row.total, symbol, decimals, position),
                                        ).joinToString(" · "),
                                        style = MaterialTheme.typography.bodySmall,
                                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                                    )
                                }
                            }
                        }
                    }
                }

                Spacer(Modifier.height(10.dp))
                OutlinedTextField(
                    value = amountText,
                    onValueChange = { amountText = it },
                    label = { Text("Amount ($symbol)") },
                    placeholder = { Text(if (invoice != null) "Blank credits ${formatMoney(invoice.total, symbol, decimals, position)} in full" else "Full credit") },
                    singleLine = true,
                    enabled = invoices.isNotEmpty(),
                    modifier = Modifier.fillMaxWidth(),
                )
                Spacer(Modifier.height(8.dp))
                OutlinedTextField(
                    value = reason,
                    onValueChange = { reason = it },
                    label = { Text("Reason") },
                    minLines = 2,
                    enabled = invoices.isNotEmpty(),
                    modifier = Modifier.fillMaxWidth(),
                )
            }
        },
        confirmButton = {
            TextButton(
                enabled = invoiceId > 0 && reason.isNotBlank(),
                onClick = { onConfirm(invoiceId, amount, reason) },
            ) { Text("Queue credit note") }
        },
        dismissButton = {
            TextButton(onClick = onDismiss) { Text("Cancel") }
        },
    )
}

private fun plainNumber(value: Double): String =
    if (value <= 0.0) "" else String.format(Locale.US, "%.2f", value)
