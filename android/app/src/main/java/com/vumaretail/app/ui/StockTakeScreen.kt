package com.vumaretail.app.ui

import androidx.compose.foundation.horizontalScroll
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
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.FilterChip
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import com.vumaretail.app.data.FilterOptionDto
import com.vumaretail.app.data.StockCountCreateRequest
import com.vumaretail.app.data.StockCountDto
import com.vumaretail.app.data.StockCountLineDto
import com.vumaretail.app.data.StockCountLineUpdate
import com.vumaretail.app.data.StockCountUpdateRequest
import com.vumaretail.app.data.StockCountsResponse
import com.vumaretail.app.data.StockFiltersResponse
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
import java.util.Locale

private fun normalizeQtyInput(raw: String): String? {
    val normalized = raw.replace(',', '.')
    return if (normalized.isBlank() || normalized.toDoubleOrNull() != null) normalized else null
}

@Composable
fun StockTakeSection(
    vm: AppViewModel,
    session: SessionInfo,
    companyId: Long?,
    canApprove: Boolean,
    data: StockCountsResponse,
    onDone: () -> Unit,
) {
    val scope = rememberCoroutineScope()
    var selected by remember { mutableStateOf<StockCountDto?>(null) }
    var showNew by remember { mutableStateOf(false) }
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf("") }
    Column {
        Row(
            modifier = Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            Button(enabled = !busy, onClick = { showNew = true }) {
                Text("New stock take")
            }
            if (error.isNotBlank()) {
                Text(error, color = MaterialTheme.colorScheme.error)
            }
        }
        Spacer(Modifier.height(8.dp))
        if (data.counts.isEmpty()) {
            Text("No stock takes yet. Start one to count by supplier, department, category, location or single item.")
        }
        LazyColumn(verticalArrangement = Arrangement.spacedBy(8.dp)) {
            items(data.counts, key = { it.id }) { count ->
                Card(onClick = { selected = count }, modifier = Modifier.fillMaxWidth()) {
                    Column(Modifier.padding(12.dp)) {
                        Text("${count.name} · ${stateLabel(count.state)}", fontWeight = FontWeight.SemiBold)
                        val filters = listOf(
                            count.companyName,
                            count.warehouse,
                            count.location,
                            count.supplierName,
                            count.departmentName,
                            count.productCategoryName,
                            count.productName,
                            count.lotName,
                        ).filter { it.isNotBlank() }.joinToString(" · ")
                        if (filters.isNotBlank()) Text(filters)
                        Text("${count.date} · ${count.countedCount}/${count.lineCount} counted, ${count.differenceCount} difference(s)")
                        if (count.state == "recount") {
                            Text(
                                "${count.needsRecountCount} item(s) need a second count",
                                color = MaterialTheme.colorScheme.error,
                                style = MaterialTheme.typography.bodySmall,
                            )
                        }
                    }
                }
            }
        }
    }
    if (showNew) {
        NewStockTakeDialog(
            vm = vm,
            session = session,
            companyId = companyId,
            onDismiss = { showNew = false },
            onCreated = { created ->
                showNew = false
                selected = created
            },
        )
    }
    selected?.let { count ->
        StockTakeDialog(
            vm = vm,
            session = session,
            companyId = companyId,
            canApprove = canApprove,
            count = count,
            onDismiss = { selected = null },
            onDone = {
                selected = null
                onDone()
            },
        )
    }
}

private fun stateLabel(state: String): String = when (state) {
    "draft" -> "Draft"
    "counting" -> "Counting"
    "recount" -> "Second count"
    "pending" -> "Pending approval"
    "approved" -> "Approved"
    "cancelled" -> "Cancelled"
    else -> state.replaceFirstChar { it.uppercase() }
}

@Composable
private fun NewStockTakeDialog(
    vm: AppViewModel,
    session: SessionInfo,
    companyId: Long?,
    onDismiss: () -> Unit,
    onCreated: (StockCountDto) -> Unit,
) {
    val scope = rememberCoroutineScope()
    var locations by remember { mutableStateOf<List<StockLocationDto>>(emptyList()) }
    var filters by remember { mutableStateOf(StockFiltersResponse()) }
    var locationId by remember { mutableStateOf<Long?>(null) }
    var supplierId by remember { mutableStateOf<Long?>(null) }
    var departmentId by remember { mutableStateOf<Long?>(null) }
    var categoryId by remember { mutableStateOf<Long?>(null) }
    var lotId by remember { mutableStateOf<Long?>(null) }
    var selectedProduct by remember { mutableStateOf<StockProductDto?>(null) }
    var query by remember { mutableStateOf("") }
    var products by remember { mutableStateOf<List<StockProductDto>>(emptyList()) }
    var loadingProducts by remember { mutableStateOf(false) }
    var pendingBarcode by remember { mutableStateOf<String?>(null) }
    var notes by remember { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf("") }

    LaunchedEffect(session.apiBase, companyId) {
        when (val loc = vm.api.stockLocations(session.apiBase, companyId)) {
            is ApiResult.Success -> {
                locations = loc.value.locations
                locationId = locations.firstOrNull { it.isWarehouseStock }?.id
                    ?: locations.firstOrNull()?.id
            }
            is ApiResult.Failure -> error = loc.message
        }
        when (val result = vm.api.stockFilters(session.apiBase, companyId)) {
            is ApiResult.Success -> if (result.value.ok) filters = result.value
                else error = result.value.error ?: "Could not load stock filters."
            is ApiResult.Failure -> error = result.message
        }
    }

    LaunchedEffect(session.apiBase, companyId, query, selectedProduct) {
        if (selectedProduct != null) return@LaunchedEffect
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

    fun optionalOptions(label: String, options: List<FilterOptionDto>): List<Pair<Long, String>> =
        listOf(0L to label) + options.map { it.id to (it.completeName.ifBlank { it.name }) }

    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("New stock take") },
        text = {
            Column(
                modifier = Modifier
                    .heightIn(max = 580.dp)
                    .verticalScroll(rememberScrollState()),
                verticalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                Text(
                    "Choose a location or any combination of filters. The count is blind: system stock values stay hidden while counting.",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                if (locations.isNotEmpty()) {
                    LongSelector(
                        label = "Location / shelf / bin",
                        selectedId = locationId,
                        options = locations.map { it.id to it.name },
                        onSelect = { locationId = it },
                    )
                }
                Row(
                    modifier = Modifier.horizontalScroll(rememberScrollState()),
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    if (filters.suppliers.isNotEmpty()) {
                        LongSelector(
                            label = "Supplier",
                            selectedId = supplierId ?: 0L,
                            options = optionalOptions("All suppliers", filters.suppliers),
                            onSelect = { supplierId = it.takeIf { id -> id > 0L } },
                        )
                    }
                    if (filters.departments.isNotEmpty()) {
                        LongSelector(
                            label = "Department",
                            selectedId = departmentId ?: 0L,
                            options = optionalOptions("All departments", filters.departments),
                            onSelect = { departmentId = it.takeIf { id -> id > 0L } },
                        )
                    }
                }
                Row(
                    modifier = Modifier.horizontalScroll(rememberScrollState()),
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    if (filters.categories.isNotEmpty()) {
                        LongSelector(
                            label = "Subcategory",
                            selectedId = categoryId ?: 0L,
                            options = optionalOptions("All categories", filters.categories),
                            onSelect = { categoryId = it.takeIf { id -> id > 0L } },
                        )
                    }
                    if (filters.lots.isNotEmpty()) {
                        LongSelector(
                            label = "Lot / batch",
                            selectedId = lotId ?: 0L,
                            options = optionalOptions("All lots", filters.lots),
                            onSelect = { lotId = it.takeIf { id -> id > 0L } },
                        )
                    }
                }

                Text("Single item (optional)", fontWeight = FontWeight.SemiBold)
                val product = selectedProduct
                if (product == null) {
                    SearchField(
                        value = query,
                        onValueChange = { query = it; error = "" },
                        placeholder = "Search name, code or barcode",
                    )
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                    ) {
                        OutlinedButton(onClick = scan) { Text("Scan barcode") }
                        if (loadingProducts) CircularProgressIndicator(Modifier.height(22.dp))
                    }
                    products.take(8).forEach { item ->
                        Card(
                            onClick = { selectedProduct = item; error = "" },
                            modifier = Modifier.fillMaxWidth(),
                        ) {
                            Column(Modifier.padding(10.dp)) {
                                Text(item.name, fontWeight = FontWeight.SemiBold)
                                Text(
                                    listOfNotNull(
                                        item.code.takeIf { it.isNotBlank() },
                                        item.barcode.takeIf { it.isNotBlank() },
                                        item.uom.takeIf { it.isNotBlank() },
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
                            modifier = Modifier.padding(10.dp),
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Column(Modifier.weight(1f)) {
                                Text(product.name, fontWeight = FontWeight.SemiBold)
                                Text(
                                    listOfNotNull(
                                        product.code.takeIf { it.isNotBlank() },
                                        product.barcode.takeIf { it.isNotBlank() },
                                    ).joinToString(" · "),
                                    style = MaterialTheme.typography.bodySmall,
                                )
                            }
                            TextButton(onClick = { selectedProduct = null }) { Text("Change") }
                        }
                    }
                }

                OutlinedTextField(
                    value = notes,
                    onValueChange = { notes = it },
                    label = { Text("Notes (optional)") },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth(),
                )
                if (error.isNotBlank()) {
                    Text(error, color = MaterialTheme.colorScheme.error)
                }
            }
        },
        confirmButton = {
            Button(
                enabled = !busy && locationId != null,
                onClick = {
                    busy = true
                    error = ""
                    scope.launch {
                        val request = StockCountCreateRequest(
                            countType = when {
                                selectedProduct != null -> "cycle"
                                categoryId != null -> "category"
                                supplierId != null -> "supplier"
                                departmentId != null -> "department"
                                lotId != null -> "location"
                                else -> "full"
                            },
                            notes = notes.trim(),
                            locationId = locationId,
                            supplierId = supplierId,
                            departmentId = departmentId,
                            productCategoryId = categoryId,
                            productId = selectedProduct?.id,
                            lotId = lotId,
                        )
                        when (val outcome = vm.api.createStockCount(
                            session.apiBase, request, companyId,
                        )) {
                            is ApiResult.Success -> {
                                if (outcome.value.ok) {
                                    val created = outcome.value.count
                                    if (created != null) onCreated(created)
                                    else error = "The stock take was created but no count was returned."
                                } else {
                                    error = outcome.value.error ?: "Could not start stock take."
                                }
                            }
                            is ApiResult.Failure -> error = outcome.message
                        }
                        busy = false
                    }
                },
            ) { Text(if (busy) "Starting…" else "Start stock take") }
        },
        dismissButton = { TextButton(onClick = onDismiss) { Text("Cancel") } },
    )
}

@Composable
private fun StockTakeDialog(
    vm: AppViewModel,
    session: SessionInfo,
    companyId: Long?,
    canApprove: Boolean,
    count: StockCountDto,
    onDismiss: () -> Unit,
    onDone: () -> Unit,
) {
    val scope = rememberCoroutineScope()
    var active by remember { mutableStateOf(count) }
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf("") }
    var showResetConfirm by remember { mutableStateOf(false) }
    var editorNonce by remember { mutableStateOf(0) }

    fun applyOutcome(outcome: ApiResult<StockCountsResponse>, closeOnApproved: Boolean = false) {
        when (outcome) {
            is ApiResult.Success -> {
                if (outcome.value.ok) {
                    val updated = outcome.value.count
                    if (updated != null) active = updated
                    if (closeOnApproved && updated?.state == "approved") onDone()
                } else {
                    error = outcome.value.error ?: "Could not save stock take."
                }
            }
            is ApiResult.Failure -> error = outcome.message
        }
    }

    val editable = active.state in listOf("draft", "counting", "recount")

    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Stock Take · ${active.name}") },
        text = {
            Column(
                modifier = Modifier
                    .heightIn(max = 580.dp)
                    .verticalScroll(rememberScrollState()),
                verticalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                val meta = listOf(
                    stateLabel(active.state),
                    active.companyName,
                    active.warehouse,
                    active.location,
                    active.supplierName,
                    active.departmentName,
                    active.productCategoryName,
                    active.productName,
                    active.lotName,
                ).filter { it.isNotBlank() }.joinToString(" · ")
                Text(
                    meta,
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                if (editable) {
                    key(active.id, active.state, active.lines.size, active.lines.sumOf { it.id }, editorNonce) {
                        StockCountEditor(
                            vm = vm,
                            session = session,
                            companyId = companyId,
                            count = active,
                            busy = busy,
                            error = error,
                            onBusy = { busy = it },
                            onError = { error = it },
                            onUpdated = { updated ->
                                if (updated != null) active = updated
                            },
                            onResetRequested = { showResetConfirm = true },
                        )
                    }
                    if (error.isNotBlank()) {
                        Text(error, color = MaterialTheme.colorScheme.error)
                    }
                } else if (active.state == "pending") {
                    Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                        Text(
                            "${active.countedCount}/${active.lineCount} line(s) counted · ${active.differenceCount} variance(s)",
                            fontWeight = FontWeight.SemiBold,
                        )
                        Text("Waiting for a manager to approve and adjust the stock register.")
                        if (canApprove) {
                            Button(
                                enabled = !busy,
                                onClick = {
                                    busy = true
                                    error = ""
                                    scope.launch {
                                        val outcome = vm.api.approveStockCount(
                                            session.apiBase, active.id, companyId,
                                        )
                                        busy = false
                                        applyOutcome(outcome, closeOnApproved = true)
                                    }
                                },
                            ) { Text(if (busy) "Approving…" else "Approve & adjust") }
                        }
                        if (error.isNotBlank()) {
                            Text(error, color = MaterialTheme.colorScheme.error)
                        }
                    }
                } else if (active.state == "approved") {
                    Text("Stock take approved and the stock register adjusted.", fontWeight = FontWeight.SemiBold)
                    Text("${active.countedCount}/${active.lineCount} line(s) counted · ${active.differenceCount} variance(s)")
                } else {
                    Text("This stock take is ${stateLabel(active.state).lowercase()}.")
                }
            }
        },
        confirmButton = {
            if (!editable) {
                TextButton(onClick = onDismiss) { Text("Close") }
            }
        },
        dismissButton = {
            if (editable) {
                TextButton(onClick = onDismiss) { Text("Close") }
            }
        },
    )

    if (showResetConfirm) {
        AlertDialog(
            onDismissRequest = { showResetConfirm = false },
            title = { Text("Reset stock count?") },
            text = { Text("Clear every entered quantity on this stock take and start counting again.") },
            confirmButton = {
                Button(onClick = {
                    showResetConfirm = false
                    busy = true
                    error = ""
                    scope.launch {
                        val outcome = vm.api.resetStockCount(
                            session.apiBase, active.id, companyId,
                        )
                        busy = false
                        applyOutcome(outcome)
                        editorNonce++
                    }
                }) { Text("Reset count") }
            },
            dismissButton = {
                TextButton(onClick = { showResetConfirm = false }) { Text("Cancel") }
            },
        )
    }
}

@Composable
private fun StockCountEditor(
    vm: AppViewModel,
    session: SessionInfo,
    companyId: Long?,
    count: StockCountDto,
    busy: Boolean,
    error: String,
    onBusy: (Boolean) -> Unit,
    onError: (String) -> Unit,
    onUpdated: (StockCountDto?) -> Unit,
    onResetRequested: () -> Unit,
) {
    val scope = rememberCoroutineScope()
    val recountMode = count.state == "recount"
    val values = remember {
        mutableStateMapOf<Long, String>().also { map ->
            count.lines.forEach { line ->
                if (recountMode) {
                    if (line.isRecounted) map[line.id] = formatQuantity(line.recountQty)
                } else if (line.isCounted) {
                    map[line.id] = formatQuantity(line.countedQty)
                }
            }
        }
    }
    var query by remember { mutableStateOf("") }
    var message by remember { mutableStateOf("") }

    val targetLines = if (recountMode) {
        count.lines.filter { it.needsRecount || it.isRecounted }
    } else {
        count.lines
    }
    val filtered = targetLines.filter { line ->
        query.isBlank() || listOf(
            line.templateName,
            line.product,
            line.barcode,
            line.packName,
        ).any { it.contains(query.trim(), ignoreCase = true) }
    }
    val groups = filtered.groupBy { line ->
        line.templateId.takeIf { it > 0L } ?: line.productId
    }.toList().sortedBy { (_, lines) -> lines.firstOrNull()?.templateName.orEmpty() }

    val scan = rememberBarcodeScanner(
        onScanned = { code ->
            message = ""
            query = code
        },
        onError = { message = it },
    )

    fun lineQty(line: StockCountLineDto): Double =
        (values[line.id] ?: "").replace(',', '.').toDoubleOrNull() ?: 0.0

    fun submit(submit: Boolean) {
        onBusy(true)
        onError("")
        message = ""
        scope.launch {
            val lines = count.lines.map { line ->
                if (recountMode) {
                    val target = line.needsRecount || line.isRecounted
                    val text = values[line.id].orEmpty()
                    val isRecounted = target && text.isNotBlank()
                    StockCountLineUpdate(
                        lineId = line.id,
                        recountQty = if (target) {
                            (text.replace(',', '.').toDoubleOrNull() ?: 0.0)
                        } else null,
                        isRecounted = if (target) isRecounted else null,
                    )
                } else {
                    val text = values[line.id].orEmpty()
                    val isCounted = text.isNotBlank()
                    StockCountLineUpdate(
                        lineId = line.id,
                        countedQty = if (isCounted) {
                            (text.replace(',', '.').toDoubleOrNull() ?: 0.0)
                        } else 0.0,
                        isCounted = isCounted,
                    )
                }
            }
            val outcome = vm.api.updateStockCount(
                session.apiBase, count.id,
                StockCountUpdateRequest(lines = lines, submit = submit),
                companyId,
            )
            onBusy(false)
            when (outcome) {
                is ApiResult.Success -> {
                    if (outcome.value.ok) {
                        onUpdated(outcome.value.count)
                        if (!submit) message = "Count saved."
                    } else {
                        onError(outcome.value.error ?: "Could not save count.")
                    }
                }
                is ApiResult.Failure -> onError(outcome.message)
            }
        }
    }

    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        if (recountMode) {
            Text(
                "The first count did not match the stock register. Count the highlighted items again to finalise them. A second person must do this count.",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.error,
                fontWeight = FontWeight.Medium,
            )
        } else {
            Text(
                "Enter the quantity for loose stock and each pack size created for the item. System stock values are hidden during the count.",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
        SearchField(
            value = query,
            onValueChange = { query = it },
            placeholder = if (recountMode) "Search items to recount" else "Search or scan your count",
        )
        Row(
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            OutlinedButton(onClick = scan) { Text("Scan barcode") }
            OutlinedButton(enabled = !busy, onClick = onResetRequested) { Text("Reset count") }
            if (busy) CircularProgressIndicator(Modifier.height(20.dp))
        }
        if (message.isNotBlank()) {
            Text(message, color = MaterialTheme.colorScheme.primary, style = MaterialTheme.typography.bodySmall)
        }
        if (groups.isEmpty()) {
            Text(
                if (recountMode) "There are no items waiting for a second count."
                else "No stock items match this search.",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
        groups.forEach { (_, lines) ->
            val first = lines.first()
            Card(
                modifier = Modifier.fillMaxWidth(),
                colors = CardDefaults.cardColors(
                    containerColor = MaterialTheme.colorScheme.surfaceVariant,
                ),
            ) {
                Column(Modifier.padding(10.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Column(Modifier.weight(1f)) {
                            Text(first.templateName.ifBlank { first.product }, fontWeight = FontWeight.SemiBold)
                            val sub = listOf(first.barcode, first.location, first.lotName)
                                .filter { it.isNotBlank() }.joinToString(" · ")
                            if (sub.isNotBlank()) {
                                Text(
                                    sub,
                                    style = MaterialTheme.typography.bodySmall,
                                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                                )
                            }
                        }
                        TextButton(
                            enabled = !busy,
                            onClick = {
                                lines.forEach { line -> values.remove(line.id) }
                            },
                        ) { Text("Reset item") }
                    }
                    lines.sortedWith(compareBy({ it.packSequence }, { it.id })).forEach { line ->
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Column(Modifier.weight(1f)) {
                                val packLabel = line.packName.ifBlank { "Loose" }
                                Text(packLabel, fontWeight = FontWeight.Medium)
                                val packMeta = if (line.unitsPerPack > 1.0) {
                                    "${formatQuantity(line.unitsPerPack)} ${line.uom} per $packLabel"
                                } else {
                                    "Loose ${line.uom}"
                                }
                                Text(
                                    packMeta,
                                    style = MaterialTheme.typography.bodySmall,
                                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                                )
                                if (recountMode) {
                                    Text(
                                        "First count: ${formatQuantity(line.countedQty)} ${line.uom}",
                                        style = MaterialTheme.typography.bodySmall,
                                    )
                                }
                            }
                            OutlinedTextField(
                                value = values[line.id].orEmpty(),
                                onValueChange = { raw ->
                                    normalizeQtyInput(raw)?.let { normalized ->
                                        if (normalized.isBlank()) values.remove(line.id)
                                        else values[line.id] = normalized
                                    }
                                },
                                label = { Text(if (recountMode) "Second count" else "Count") },
                                singleLine = true,
                                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal),
                                modifier = Modifier.width(120.dp),
                            )
                        }
                    }
                    val total = lines.sumOf { line -> lineQty(line) * line.unitsPerPack }
                    val totalBase = if (recountMode) {
                        lines.sumOf { line ->
                            val value = lineQty(line)
                            val units = line.unitsPerPack.takeIf { it > 0.0 } ?: 1.0
                            value * units
                        }
                    } else {
                        total
                    }
                    Text(
                        "Total: ${formatQuantity(totalBase)} ${first.uom} equivalent",
                        style = MaterialTheme.typography.bodySmall,
                        fontWeight = FontWeight.SemiBold,
                        color = MaterialTheme.colorScheme.primary,
                    )
                }
            }
        }
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.spacedBy(8.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            TextButton(enabled = !busy, onClick = { submit(false) }) {
                Text(if (busy) "Saving…" else "Save")
            }
            Button(enabled = !busy, onClick = { submit(true) }) {
                Text(
                    when {
                        busy -> "Submitting…"
                        recountMode -> "Submit second count"
                        else -> "Submit count"
                    },
                )
            }
        }
    }
}
