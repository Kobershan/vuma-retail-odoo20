package com.vumaretail.app.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import com.vumaretail.app.data.db.CustomerEntity
import com.vumaretail.app.data.toCustomerDto

@Composable
fun CustomerDetailsDialog(
    customer: CustomerEntity,
    onDismiss: () -> Unit,
) {
    val dto = remember(customer.id, customer.payload) { customer.toCustomerDto() }
    val billingAddress = listOfNotNull(
        dto?.street?.takeIf { it.isNotBlank() },
        dto?.street2?.takeIf { it.isNotBlank() },
        dto?.city?.takeIf { it.isNotBlank() },
        dto?.zip?.takeIf { it.isNotBlank() },
        dto?.state?.takeIf { it.isNotBlank() },
        dto?.country?.takeIf { it.isNotBlank() },
    ).joinToString(", ")
    val deliveryAddress = listOfNotNull(
        dto?.deliveryStreet?.takeIf { it.isNotBlank() },
        dto?.deliveryStreet2?.takeIf { it.isNotBlank() },
        dto?.deliveryCity?.takeIf { it.isNotBlank() },
        dto?.deliveryZip?.takeIf { it.isNotBlank() },
    ).joinToString(", ").ifBlank { billingAddress }

    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text(customer.name) },
        text = {
            Column(
                modifier = Modifier
                    .heightIn(max = 560.dp)
                    .verticalScroll(rememberScrollState()),
                verticalArrangement = Arrangement.spacedBy(6.dp),
            ) {
                if (customer.companyName.isNotBlank() && customer.companyName != customer.name) {
                    DetailLine("Business", customer.companyName)
                }
                if (dto?.isLead == true) {
                    Text(
                        "New lead — not yet synced to the customer list.",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.primary,
                    )
                }
                SectionLabel("Contact details")
                DetailLine("Phone", (dto?.phone ?: customer.phone).orEmpty())
                DetailLine("Mobile", (dto?.mobile ?: dto?.phone).orEmpty())
                DetailLine("Email", dto?.email.orEmpty())
                DetailLine("VAT number", dto?.vat.orEmpty())
                DetailLine("Account contact", dto?.name.orEmpty())

                SectionLabel("Billing address")
                DetailLine("Address", billingAddress)

                SectionLabel("Delivery contact")
                DetailLine("Contact name", dto?.deliveryContact.orEmpty())
                DetailLine("Contact number", dto?.deliveryPhone.orEmpty())
                DetailLine("Delivery window", dto?.deliveryWindow.orEmpty())
                DetailLine("Delivery address", deliveryAddress)
                DetailLine("Delivery instructions", dto?.deliveryInstructions.orEmpty())
                DetailLine("Notes", dto?.comment.orEmpty())
            }
        },
        confirmButton = {
            TextButton(onClick = onDismiss) { Text("Close") }
        },
    )
}

@Composable
private fun SectionLabel(text: String) {
    Text(
        text = text,
        style = MaterialTheme.typography.labelLarge,
        fontWeight = FontWeight.SemiBold,
        color = MaterialTheme.colorScheme.primary,
        modifier = Modifier.padding(top = 6.dp),
    )
}

@Composable
private fun DetailLine(label: String, value: String) {
    if (value.isBlank()) return
    Row(modifier = Modifier.fillMaxWidth()) {
        Text(
            text = "$label: ",
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
        Text(
            text = value,
            style = MaterialTheme.typography.bodySmall,
            fontWeight = FontWeight.Medium,
            modifier = Modifier.weight(1f),
        )
    }
}
