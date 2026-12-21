package com.vumaretail.app.ui

import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.FilterChip
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedCard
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
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import com.vumaretail.app.data.StockCaptureRequest
import com.vumaretail.app.data.StockLocationDto
import com.vumaretail.app.data.StockProductDto
import com.vumaretail.app.data.api.ApiResult
import com.vumaretail.app.data.api.SessionInfo
import com.vumaretail.app.ui.components.LongSelector
import com.vumaretail.app.ui.components.SearchField
import com.vumaretail.app.ui.components.formatQuantity
import com.vumaretail.app.ui.components.rememberBarcodeScanner
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

private enum class OfficeStockTab(val label: String) {
    Capture("Capture stock"),
    StockTake("Stock take"),
}

@Composable
fun OfficeStockScreen(
    vm: AppViewModel,
    session: SessionInfo,
) {
    var tab by remember { mutableStateOf(OfficeStockTab.Capture) }
    Column(Modifier.fillMaxSize()) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 16.dp, vertical = 8.dp),
            horizontalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            OfficeStockTab.entries.forEach { item ->
                FilterChip(
                    selected = tab == item,
                    onClick = { tab = item },
                    label = { Text(item.label) },
                )
            }
        }
        Box(Modifier.weight(1f).fillMaxWidth()) {
            when (tab) {
                OfficeStockTab.Capture -> StockCapturePanel(vm, session)
                OfficeStockTab.StockTake -> WarehouseScreen(
                    vm = vm,
                    session = session,
                    allowedTabs = setOf("stocktake"),
                )
            }
        }
    }
}

@Composable
private fun StockCapturePanel(
    vm: AppViewModel,
    session: SessionInfo,
) {
    val scope = rememberCoroutineScope()
    var allowed by remember { mutableStateOf<Boolean?>(null) }
    var companies by remember { mutableStateOf<List<Pair<Long, String>>>(emptyList()) }
    var companyId by remember { mutableStateOf<Long?>(null) }
    var locations by remember { mutableStateOf<List<StockLocationDto>>(emptyList()) }
    var locationId by remember { mutableStateOf<Long?>(null) }
    var query by remember { mutableStateOf("") }
    var products by remember { mutableStateOf<List<StockProductDto>>(emptyList()) }
    var loadingProducts by remember { mutableStateOf(false) }
    var selectedProduct by remember { mutableStateOf<StockProductDto?>(null) }
    var pendingBarcode by remember { mutableStateOf<String?>(null) }
    var captureMode by remember { mutableStateOf("add") }
    var quantity by remember { mutableStateOf("") }
    var note by remember { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf("") }
    var resultMessage by remember { mutableStateOf("") }

    LaunchedEffect(session.apiBase) {
        when (val boot = vm.api.warehouseBootstrap(session.apiBase)) {
            is ApiResult.Success -> {
                allowed = boot.value.permissions.stocktake
                companies = boot.value.companies.map { it.id to it.name }
                companyId = boot.value.currentCompanyId.takeIf { it > 0L }
                    ?: boot.value.companies.firstOrNull()?.id
            }
            is ApiResult.Failure -> {
                allowed = false
                error = boot.message
            }
        }
    }

    LaunchedEffect(session.apiBase, companyId, allowed) {
        if (allowed != true || companyId == null) return@LaunchedEffect
        when (val loc = vm.api.stockLocations(session.apiBase, companyId)) {
            is ApiResult.Success -> {
                locations = loc.value.locations
                locationId = locations.firstOrNull { it.isWarehouseStock }?.id
                    ?: locations.firstOrNull()?.id
            }
            is ApiResult.Failure -> error = loc.message
        }
    }

    LaunchedEffect(session.apiBase, companyId, query, selectedProduct) {
        if (allowed != true || selectedProduct != null) return@LaunchedEffect
        delay(250)
        loadingProducts = true
        when (val outcome = vm.api.stockProducts(session.apiBase, query, companyId)) {
            is ApiResult.Success -> {
                if (outcome.value.ok) {
                    products = outcome.value.products
                    val code = pendingBarcode
                    if (!code.isNullOrBlank()) {
                        pendingBarcode = null
                        val match = products.firstOrNull {
                            it.barcode.equals(code, ignoreCase = true)
                        } ?: products.firstOrNull {
                            it.barcode.contains(code, ignoreCase = true)
                        }
                        if (match != null) {
                            selectedProduct = match
                            query = ""
                        } else {
                            error = "No stock item matches barcode $code."
                        }
                    }
                } else {
                    error = outcome.value.error ?: "Could not search stock items."
                }
            }
            is ApiResult.Failure -> error = outcome.message
        }
        loadingProducts = false
    }

    val scan = rememberBarcodeScanner(
        onScanned = { code ->
            error = ""
            selectedProduct = null
            query = code
            pendingBarcode = code
        },
        onError = { error = it },
    )

    if (allowed == false) {
        Column(Modifier.padding(20.dp)) {
            Text(
                text = "This account cannot capture stock.",
                style = MaterialTheme.typography.titleMedium,
                fontWeight = FontWeight.SemiBold,
            )
            Spacer(Modifier.height(6.dp))
            Text(
                text = "Ask a manager to grant warehouse stock access, or use the Vuma tab in Office.",
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            if (error.isNotBlank()) {
                Spacer(Modifier.height(8.dp))
                Text(error, color = MaterialTheme.colorScheme.error)
            }
        }
        return
    }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(horizontal = 16.dp, vertical = 8.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        Text(
            text = "Capture stock",
            style = MaterialTheme.typography.titleLarge,
            fontWeight = FontWeight.Bold,
        )
        Text(
            text = "Add new stock, remove stock, or capture the counted quantity in a stock location.",
            style = MaterialTheme.typography.bodyMedium,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )

        if (companies.size > 1) {
            LongSelector(
                label = "Company",
                selectedId = companyId,
                options = companies,
                onSelect = { companyId = it },
            )
        }
        if (locations.isNotEmpty()) {
            LongSelector(
                label = "Location",
                selectedId = locationId,
                options = locations.map {
                    it.id to listOf(it.companyName, it.name)
                        .filter { part -> part.isNotBlank() }
                        .joinToString(" · ")
                },
                onSelect = { locationId = it },
            )
        } else if (allowed == true) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                CircularProgressIndicator(Modifier.height(18.dp))
                Spacer(Modifier.height(4.dp))
            }
        }

        val product = selectedProduct
        if (product == null) {
            SearchField(
                value = query,
                onValueChange = { query = it; error = "" },
                placeholder = "Search stock item by name, code or barcode",
            )
            Row(
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                androidx.compose.material3.OutlinedButton(onClick = scan) {
                    Text("Scan barcode")
                }
                if (loadingProducts) {
                    CircularProgressIndicator(Modifier.height(22.dp))
                }
            }
            products.take(12).forEach { item ->
                Card(
                    onClick = {
                        selectedProduct = item
                        error = ""
                        resultMessage = ""
                    },
                    modifier = Modifier.fillMaxWidth(),
                ) {
                    Column(Modifier.padding(12.dp)) {
                        Text(item.name, fontWeight = FontWeight.SemiBold)
                        Text(
                            listOfNotNull(
                                item.code.takeIf { it.isNotBlank() },
                                item.barcode.takeIf { it.isNotBlank() },
                                "On hand ${formatQuantity(item.onHand)} ${item.uom}",
                            ).joinToString(" · "),
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                }
            }
            if (!loadingProducts && products.isEmpty() && query.isNotBlank()) {
                Text(
                    "No stock items match that search.",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        } else {
            Card(
                modifier = Modifier.fillMaxWidth(),
                colors = CardDefaults.cardColors(
                    containerColor = MaterialTheme.colorScheme.surfaceVariant,
                ),
            ) {
                Row(
                    modifier = Modifier.padding(12.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Column(Modifier.weight(1f)) {
                        Text(product.name, fontWeight = FontWeight.SemiBold)
                        Text(
                            listOfNotNull(
                                product.code.takeIf { it.isNotBlank() },
                                "On hand ${formatQuantity(product.onHand)} ${product.uom}",
                            ).joinToString(" · "),
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                    TextButton(onClick = {
                        selectedProduct = null
                        resultMessage = ""
                    }) { Text("Change") }
                }
            }

            Row(
                modifier = Modifier.horizontalScroll(rememberScrollState()),
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                listOf(
                    "add" to "Add new stock",
                    "remove" to "Remove stock",
                    "set" to "Set counted stock",
                ).forEach { (key, label) ->
                    FilterChip(
                        selected = captureMode == key,
                        onClick = { captureMode = key; error = "" },
                        label = { Text(label) },
                    )
                }
                TextButton(onClick = {
                    quantity = ""
                    note = ""
                    error = ""
                    resultMessage = ""
                }) { Text("Reset") }
            }

            OutlinedTextField(
                value = quantity,
                onValueChange = { quantity = it },
                label = {
                    Text(
                        when (captureMode) {
                            "remove" -> "Quantity to remove (${product.uom})"
                            "set" -> "Counted quantity (${product.uom})"
                            else -> "Quantity to add (${product.uom})"
                        },
                    )
                },
                singleLine = true,
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal),
                modifier = Modifier.fillMaxWidth(),
            )
            OutlinedTextField(
                value = note,
                onValueChange = { note = it },
                label = { Text("Reference / reason (optional)") },
                singleLine = true,
                modifier = Modifier.fillMaxWidth(),
            )

            Button(
                enabled = !busy && locationId != null &&
                    (quantity.toDoubleOrNull() ?: -1.0) >= 0.0,
                onClick = {
                    val qty = quantity.replace(',', '.').toDoubleOrNull()
                    if (qty == null) {
                        error = "Enter a valid quantity."
                        return@Button
                    }
                    if (captureMode != "set" && qty <= 0.0) {
                        error = "Enter a quantity greater than zero."
                        return@Button
                    }
                    busy = true
                    error = ""
                    resultMessage = ""
                    scope.launch {
                        when (val outcome = vm.api.captureStock(
                            session.apiBase,
                            StockCaptureRequest(
                                productId = product.id,
                                locationId = locationId ?: 0L,
                                quantity = qty,
                                mode = captureMode,
                                note = note.trim(),
                            ),
                            companyId,
                        )) {
                            is ApiResult.Success -> {
                                if (outcome.value.ok) {
                                    val captured = outcome.value
                                    resultMessage = when (captureMode) {
                                        "add" -> "Added ${formatQuantity(captured.quantity)} ${captured.uom} to ${captured.location}."
                                        "remove" -> "Removed ${formatQuantity(captured.quantity)} ${captured.uom} from ${captured.location}."
                                        else -> "Stock count set at ${formatQuantity(captured.newQty)} ${captured.uom} in ${captured.location}."
                                    }
                                    quantity = ""
                                    note = ""
                                    selectedProduct = captured.let { item ->
                                        product.copy(onHand = item.newQty)
                                    }
                                    vm.syncNow()
                                } else {
                                    error = outcome.value.error ?: "Could not capture stock."
                                }
                            }
                            is ApiResult.Failure -> error = outcome.message
                        }
                        busy = false
                    }
                },
                modifier = Modifier.fillMaxWidth(),
            ) {
                Text(if (busy) "Capturing…" else "Capture stock")
            }

            if (resultMessage.isNotBlank()) {
                OutlinedCard(Modifier.fillMaxWidth()) {
                    Column(Modifier.padding(12.dp)) {
                        Text(
                            text = "Stock captured",
                            fontWeight = FontWeight.SemiBold,
                            color = MaterialTheme.colorScheme.primary,
                        )
                        Spacer(Modifier.height(4.dp))
                        Text(resultMessage)
                    }
                }
            }
        }
        if (error.isNotBlank()) {
            Text(error, color = MaterialTheme.colorScheme.error)
        }
        Spacer(Modifier.height(24.dp))
    }
}
