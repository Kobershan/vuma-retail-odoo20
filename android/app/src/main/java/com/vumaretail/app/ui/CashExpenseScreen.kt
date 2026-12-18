package com.vumaretail.app.ui

import android.Manifest
import android.content.pm.PackageManager
import android.net.Uri
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.Checkbox
import androidx.compose.material3.FilterChip
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import androidx.core.content.ContextCompat
import androidx.core.content.FileProvider
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.vumaretail.app.data.CustomerDto
import com.vumaretail.app.data.FieldTripDto
import com.vumaretail.app.data.api.ApiResult
import com.vumaretail.app.data.api.SessionInfo
import com.vumaretail.app.data.toCustomerDto
import com.vumaretail.app.ui.components.PageHeader
import kotlinx.coroutines.launch
import java.io.File

@Composable
fun CashExpenseScreen(
    vm: AppViewModel,
    session: SessionInfo,
    onOpenStockTake: () -> Unit = {},
) {
    var tab by remember { mutableStateOf(0) }
    val actions by vm.actions.collectAsStateWithLifecycle()

    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(horizontal = 16.dp, vertical = 12.dp),
    ) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            PageHeader(
                title = "Cash & expenses",
                subtitle = "Receive cash, who paid, and capture expense slips",
                modifier = Modifier.weight(1f),
            )
            OutlinedButton(onClick = onOpenStockTake) { Text("Stock take") }
        }
        Spacer(Modifier.height(8.dp))
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            FilterChip(selected = tab == 0, onClick = { tab = 0 }, label = { Text("Cash payment") })
            FilterChip(selected = tab == 1, onClick = { tab = 1 }, label = { Text("Expenses") })
        }
        Spacer(Modifier.height(12.dp))
        if (tab == 0) {
            CashPaymentSection(vm, session)
        } else {
            ExpenseSection(vm, session)
        }
        if (actions.isNotEmpty()) {
            Spacer(Modifier.height(20.dp))
            Text("Recent field actions", fontWeight = FontWeight.SemiBold)
            Spacer(Modifier.height(6.dp))
            actions.take(6).forEach { action ->
                Card(Modifier.fillMaxWidth().padding(bottom = 6.dp)) {
                    Column(Modifier.padding(10.dp)) {
                        Text(action.summary, fontWeight = FontWeight.Medium)
                        Text(
                            "${action.state} · ${action.customerName}",
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                        if (!action.error.isNullOrBlank()) {
                            Text(
                                action.error.orEmpty(),
                                style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.error,
                            )
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun CashPaymentSection(vm: AppViewModel, session: SessionInfo) {
    val customers by vm.customers.collectAsStateWithLifecycle()
    var showCustomerPicker by remember { mutableStateOf(false) }
    var customer by remember { mutableStateOf<CustomerDto?>(null) }
    var selectedInvoices by remember { mutableStateOf(setOf<Long>()) }
    var amountText by remember { mutableStateOf("") }
    var payerName by remember { mutableStateOf("") }
    var reference by remember { mutableStateOf("") }
    var notes by remember { mutableStateOf("") }
    var photo by remember { mutableStateOf<String?>(null) }

    val openInvoices = customer?.invoices.orEmpty().filter {
        it.state == "posted" && it.residual > 0.0
    }

    Card(Modifier.fillMaxWidth()) {
        Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            Text("Cash payment received", fontWeight = FontWeight.SemiBold)
            OutlinedButton(onClick = { showCustomerPicker = true }, modifier = Modifier.fillMaxWidth()) {
                Text(customer?.let { "Customer: ${it.name}" } ?: "Choose customer")
            }
            if (customer != null) {
                if (openInvoices.isEmpty()) {
                    Text(
                        "No open invoices for this customer.",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                } else {
                    Text("Invoices being paid", fontWeight = FontWeight.Medium)
                    openInvoices.forEach { invoice ->
                        Row(
                            modifier = Modifier
                                .fillMaxWidth()
                                .clickable {
                                    selectedInvoices = if (invoice.id in selectedInvoices) {
                                        selectedInvoices - invoice.id
                                    } else {
                                        selectedInvoices + invoice.id
                                    }
                                    val total = openInvoices
                                        .filter { it.id in selectedInvoices }
                                        .sumOf { it.residual }
                                    amountText = if (total > 0.0) total.toString() else ""
                                }
                                .padding(vertical = 2.dp),
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Checkbox(
                                checked = invoice.id in selectedInvoices,
                                onCheckedChange = { checked ->
                                    selectedInvoices = if (checked) {
                                        selectedInvoices + invoice.id
                                    } else {
                                        selectedInvoices - invoice.id
                                    }
                                    val total = openInvoices
                                        .filter { it.id in selectedInvoices }
                                        .sumOf { it.residual }
                                    amountText = if (total > 0.0) total.toString() else ""
                                },
                            )
                            Column(Modifier.weight(1f)) {
                                Text(invoice.name, fontWeight = FontWeight.Medium)
                                Text(
                                    "Open ${invoice.residual} ${invoice.currency}",
                                    style = MaterialTheme.typography.bodySmall,
                                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                                )
                            }
                        }
                    }
                }
            }
            OutlinedTextField(
                value = amountText,
                onValueChange = { amountText = it },
                label = { Text("Amount received") },
                singleLine = true,
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal),
                modifier = Modifier.fillMaxWidth(),
            )
            OutlinedTextField(
                value = payerName,
                onValueChange = { payerName = it },
                label = { Text("Who paid (name)") },
                singleLine = true,
                modifier = Modifier.fillMaxWidth(),
            )
            OutlinedTextField(
                value = reference,
                onValueChange = { reference = it },
                label = { Text("Reference (optional)") },
                singleLine = true,
                modifier = Modifier.fillMaxWidth(),
            )
            OutlinedTextField(
                value = notes,
                onValueChange = { notes = it },
                label = { Text("Notes (optional)") },
                modifier = Modifier.fillMaxWidth(),
            )
            PhotoCaptureButton(
                label = if (photo == null) "Take photo of cash received" else "Retake cash photo",
                onCaptured = { photo = it },
            )
            if (photo != null) {
                Text("Cash photo attached ✓", color = MaterialTheme.colorScheme.primary)
            }
            Button(
                onClick = {
                    val c = customer ?: return@Button
                    vm.queueCashCollection(
                        customer = c,
                        invoiceIds = selectedInvoices.toList().sorted(),
                        amount = amountText.toDoubleOrNull() ?: 0.0,
                        payerName = payerName.trim().ifBlank { c.name },
                        photoBase64 = photo.orEmpty(),
                        reference = reference,
                        notes = notes,
                    )
                    selectedInvoices = emptySet()
                    amountText = ""
                    reference = ""
                    notes = ""
                    photo = null
                },
                modifier = Modifier.fillMaxWidth(),
                enabled = customer != null && selectedInvoices.isNotEmpty() &&
                    payerName.isNotBlank() && photo != null && amountText.toDoubleOrNull() ?: 0.0 > 0.0,
            ) { Text("Queue cash payment") }
        }
    }

    if (showCustomerPicker) {
        CustomerPickerDialog(
            customers = customers.mapNotNull { it.toCustomerDto() },
            onDismiss = { showCustomerPicker = false },
            onChosen = {
                customer = it
                selectedInvoices = emptySet()
                amountText = ""
                payerName = it.displayName.ifBlank { it.name }
                showCustomerPicker = false
            },
        )
    }
}

@Composable
private fun ExpenseSection(vm: AppViewModel, session: SessionInfo) {
    val scope = rememberCoroutineScope()
    var trips by remember { mutableStateOf<List<FieldTripDto>>(emptyList()) }
    var tripsError by remember { mutableStateOf("") }
    var selectedTripId by remember { mutableStateOf<Long?>(null) }
    var category by remember { mutableStateOf("fuel") }
    var description by remember { mutableStateOf("") }
    var amountText by remember { mutableStateOf("") }
    var notes by remember { mutableStateOf("") }
    var receipt by remember { mutableStateOf<String?>(null) }

    LaunchedEffect(session.apiBase) {
        if (session.apiBase.isBlank()) return@LaunchedEffect
        when (val result = vm.api.fieldTrips(session.apiBase)) {
            is ApiResult.Success -> {
                trips = result.value.trips
                tripsError = result.value.error.orEmpty()
            }
            is ApiResult.Failure -> tripsError = result.message
        }
    }

    val categories = listOf(
        "fuel" to "Fuel", "toll" to "Toll", "parking" to "Parking",
        "food" to "Food", "accommodation" to "Accommodation",
        "maintenance" to "Maintenance", "loading" to "Loading", "other" to "Other",
    )

    Card(Modifier.fillMaxWidth()) {
        Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            Text("Capture expense", fontWeight = FontWeight.SemiBold)
            if (tripsError.isNotBlank()) {
                Text(tripsError, color = MaterialTheme.colorScheme.error,
                    style = MaterialTheme.typography.bodySmall)
            }
            Text("Trip", fontWeight = FontWeight.Medium)
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .horizontalScroll(rememberScrollState()),
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                FilterChip(
                    selected = selectedTripId == null,
                    onClick = { selectedTripId = null },
                    label = { Text("General field expense") },
                )
                trips.forEach { trip ->
                    FilterChip(
                        selected = selectedTripId == trip.id,
                        onClick = { selectedTripId = trip.id },
                        label = { Text("${trip.name} · ${trip.town.ifBlank { trip.date }}") },
                    )
                }
            }
            Text("Category", fontWeight = FontWeight.Medium)
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .horizontalScroll(rememberScrollState()),
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                categories.forEach { (key, label) ->
                    FilterChip(
                        selected = category == key,
                        onClick = { category = key },
                        label = { Text(label) },
                    )
                }
            }
            OutlinedTextField(
                value = description,
                onValueChange = { description = it },
                label = { Text("Description") },
                singleLine = true,
                modifier = Modifier.fillMaxWidth(),
            )
            OutlinedTextField(
                value = amountText,
                onValueChange = { amountText = it },
                label = { Text("Amount") },
                singleLine = true,
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal),
                modifier = Modifier.fillMaxWidth(),
            )
            OutlinedTextField(
                value = notes,
                onValueChange = { notes = it },
                label = { Text("Notes (optional)") },
                modifier = Modifier.fillMaxWidth(),
            )
            PhotoCaptureButton(
                label = if (receipt == null) "Take photo of expense slip" else "Retake slip photo",
                onCaptured = { receipt = it },
            )
            if (receipt != null) {
                Text("Slip photo attached ✓", color = MaterialTheme.colorScheme.primary)
            }
            Button(
                onClick = {
                    val trip = trips.firstOrNull { it.id == selectedTripId }
                    vm.queueExpense(
                        tripId = selectedTripId,
                        tripName = trip?.name ?: "General field expense",
                        category = category,
                        description = description.trim(),
                        amount = amountText.toDoubleOrNull() ?: 0.0,
                        receiptBase64 = receipt.orEmpty(),
                        notes = notes,
                    )
                    description = ""
                    amountText = ""
                    notes = ""
                    receipt = null
                },
                modifier = Modifier.fillMaxWidth(),
                enabled = description.isNotBlank() && receipt != null &&
                    (amountText.toDoubleOrNull() ?: 0.0) > 0.0,
            ) { Text("Queue expense") }
        }
    }
}

@Composable
private fun PhotoCaptureButton(label: String, onCaptured: (String) -> Unit) {
    val context = LocalContext.current
    var pendingUri by remember { mutableStateOf<Uri?>(null) }
    var permissionDenied by remember { mutableStateOf(false) }
    val takeLauncher = rememberLauncherForActivityResult(ActivityResultContracts.TakePicture()) { ok ->
        val uri = pendingUri
        if (ok && uri != null) {
            val encoded = encodePhoto(context, uri)
            if (encoded != null) onCaptured(encoded)
        }
    }
    val permissionLauncher = rememberLauncherForActivityResult(
        ActivityResultContracts.RequestPermission(),
    ) { granted ->
        permissionDenied = !granted
        if (granted) {
            val file = File(context.cacheDir, "field-photo-${System.currentTimeMillis()}.jpg")
            val uri = FileProvider.getUriForFile(
                context, "${context.packageName}.fileprovider", file)
            pendingUri = uri
            takeLauncher.launch(uri)
        }
    }
    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
        OutlinedButton(
            onClick = {
                permissionDenied = false
                if (ContextCompat.checkSelfPermission(context, Manifest.permission.CAMERA)
                        == PackageManager.PERMISSION_GRANTED
                ) {
                    val file = File(context.cacheDir, "field-photo-${System.currentTimeMillis()}.jpg")
                    val uri = FileProvider.getUriForFile(
                        context, "${context.packageName}.fileprovider", file)
                    pendingUri = uri
                    takeLauncher.launch(uri)
                } else {
                    permissionLauncher.launch(Manifest.permission.CAMERA)
                }
            },
            modifier = Modifier.fillMaxWidth(),
        ) { Text(label) }
        if (permissionDenied) {
            Text(
                "Camera permission is needed to take this photo.",
                color = MaterialTheme.colorScheme.error,
                style = MaterialTheme.typography.bodySmall,
            )
        }
    }
}

@Composable
private fun CustomerPickerDialog(
    customers: List<CustomerDto>,
    onDismiss: () -> Unit,
    onChosen: (CustomerDto) -> Unit,
) {
    var query by remember { mutableStateOf("") }
    val filtered = remember(customers, query) {
        if (query.isBlank()) customers else customers.filter {
            it.name.contains(query, true) || it.displayName.contains(query, true)
        }
    }
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Choose customer") },
        text = {
            Column {
                OutlinedTextField(
                    value = query,
                    onValueChange = { query = it },
                    label = { Text("Search customers") },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth(),
                )
                Spacer(Modifier.height(8.dp))
                LazyColumn(modifier = Modifier.heightIn(max = 360.dp)) {
                    items(filtered, key = { it.id }) { c ->
                        Column(
                            modifier = Modifier
                                .fillMaxWidth()
                                .clickable { onChosen(c) }
                                .padding(vertical = 8.dp),
                        ) {
                            Text(c.name, fontWeight = FontWeight.Medium)
                            Text(
                                c.displayName,
                                style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                        }
                    }
                }
            }
        },
        confirmButton = { TextButton(onClick = onDismiss) { Text("Close") } },
    )
}
