package com.vumaretail.app.ui

import android.Manifest
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.net.Uri
import android.util.Base64
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.gestures.detectDragGestures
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
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.Checkbox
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
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.IntSize
import androidx.compose.ui.unit.dp
import androidx.core.content.ContextCompat
import androidx.core.content.FileProvider
import com.vumaretail.app.data.DispatchPickingDto
import com.vumaretail.app.data.DispatchResponse
import com.vumaretail.app.data.DispatchTripDto
import com.vumaretail.app.data.PhotoUpload
import com.vumaretail.app.data.PickingLineUpdate
import com.vumaretail.app.data.PickingResponse
import com.vumaretail.app.data.PickingSlipDto
import com.vumaretail.app.data.PickingUpdateRequest
import com.vumaretail.app.data.PodRequest
import com.vumaretail.app.data.ReceivingLineDto
import com.vumaretail.app.data.ReceivingPickingDto
import com.vumaretail.app.data.ReceivingResponse
import com.vumaretail.app.data.ReceivingSubmitLine
import com.vumaretail.app.data.ReceivingSubmitRequest
import com.vumaretail.app.data.StockCountsResponse
import com.vumaretail.app.data.WarehouseBootstrapResponse
import com.vumaretail.app.data.api.ApiResult
import com.vumaretail.app.data.api.SessionInfo
import com.vumaretail.app.ui.components.LongSelector
import com.vumaretail.app.ui.components.formatQuantity
import com.vumaretail.app.ui.components.rememberBarcodeScanner
import kotlinx.coroutines.launch
import java.io.File
import kotlin.math.max

private enum class WarehouseTab(val label: String) {
    Receiving("Receiving"),
    Picking("Picking"),
    Dispatch("Dispatch"),
    StockTake("Stock Take"),
}

@Composable
fun WarehouseScreen(
    vm: AppViewModel,
    session: SessionInfo,
    allowedTabs: Set<String> = setOf("receiving", "picking", "dispatch", "stocktake"),
) {
    val scope = rememberCoroutineScope()
    var loading by remember { mutableStateOf(true) }
    var error by remember { mutableStateOf("") }
    var bootstrap by remember { mutableStateOf(WarehouseBootstrapResponse()) }
    var selectedCompanyId by remember { mutableStateOf<Long?>(null) }
    val permissions = bootstrap.permissions
    val companies = bootstrap.companies
    fun tabAllowed(item: WarehouseTab): Boolean {
        val key = when (item) {
            WarehouseTab.Receiving -> "receiving"
            WarehouseTab.Picking -> "picking"
            WarehouseTab.Dispatch -> "dispatch"
            WarehouseTab.StockTake -> "stocktake"
        }
        if (key !in allowedTabs) return false
        return when (item) {
            WarehouseTab.Receiving -> permissions.receiving
            WarehouseTab.Picking -> permissions.picking
            WarehouseTab.Dispatch -> permissions.dispatch
            WarehouseTab.StockTake -> permissions.stocktake
        }
    }
    var tab by remember { mutableStateOf<WarehouseTab?>(null) }

    var receiving by remember { mutableStateOf(ReceivingResponse()) }
    var picking by remember { mutableStateOf(PickingResponse()) }
    var dispatch by remember { mutableStateOf(DispatchResponse()) }
    var counts by remember { mutableStateOf(StockCountsResponse()) }

    fun refresh(which: WarehouseTab, companyId: Long? = selectedCompanyId) {
        scope.launch {
            loading = true
            error = ""
            val result: ApiResult<*> = when (which) {
                WarehouseTab.Receiving -> vm.api.warehouseReceiving(
                    session.apiBase, companyId,
                ).also {
                    if (it is ApiResult.Success) receiving = it.value
                }
                WarehouseTab.Picking -> vm.api.warehousePicking(
                    session.apiBase, companyId,
                ).also {
                    if (it is ApiResult.Success) picking = it.value
                }
                WarehouseTab.Dispatch -> vm.api.warehouseDispatch(
                    session.apiBase, companyId,
                ).also {
                    if (it is ApiResult.Success) dispatch = it.value
                }
                WarehouseTab.StockTake -> vm.api.warehouseStockCounts(
                    session.apiBase, companyId,
                ).also {
                    if (it is ApiResult.Success) counts = it.value
                }
            }
            if (result is ApiResult.Failure) error = result.message
            loading = false
        }
    }

    LaunchedEffect(session.apiBase) {
        loading = true
        when (val result = vm.api.warehouseBootstrap(session.apiBase)) {
            is ApiResult.Success -> {
                bootstrap = result.value
                val companyId = result.value.currentCompanyId.takeIf { it > 0L }
                    ?: result.value.companies.firstOrNull()?.id
                selectedCompanyId = companyId
                val first = WarehouseTab.entries.firstOrNull { tabAllowed(it) }
                if (first != null) {
                    tab = first
                    refresh(first, companyId)
                } else {
                    loading = false
                    error = "This user has no permission for this app's warehouse role."
                }
            }
            is ApiResult.Failure -> {
                loading = false
                error = result.message
            }
        }
    }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .padding(horizontal = 16.dp, vertical = 12.dp),
    ) {
        if (companies.size > 1) {
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(bottom = 8.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                LongSelector(
                    label = "Company",
                    selectedId = selectedCompanyId,
                    options = companies.map { it.id to it.name },
                    onSelect = { companyId ->
                        selectedCompanyId = companyId
                        tab?.let { active -> refresh(active, companyId) }
                    },
                )
            }
        }
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .horizontalScroll(rememberScrollState()),
            horizontalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            WarehouseTab.entries.forEach { item ->
                if (tabAllowed(item)) {
                    FilterChip(
                        selected = tab == item,
                        onClick = { tab = item; refresh(item) },
                        label = { Text(item.label) },
                    )
                }
            }
        }
        if (error.isNotBlank()) {
            Text(
                error,
                color = MaterialTheme.colorScheme.error,
                modifier = Modifier.padding(vertical = 8.dp),
            )
        }
        if (loading) {
            Spacer(Modifier.height(24.dp))
            CircularProgressIndicator(modifier = Modifier.align(Alignment.CenterHorizontally))
            return@Column
        }
        Spacer(Modifier.height(8.dp))
        val activeTab = tab ?: return@Column
        when (activeTab) {
            WarehouseTab.Receiving -> ReceivingSection(
                vm, session, selectedCompanyId, receiving,
                onDone = { refresh(activeTab) },
            )
            WarehouseTab.Picking -> PickingSection(
                vm, session, selectedCompanyId, picking,
                onDone = { refresh(activeTab) },
            )
            WarehouseTab.Dispatch -> DispatchSection(
                vm, session, selectedCompanyId, dispatch,
                onDone = { refresh(activeTab) },
            )
            WarehouseTab.StockTake -> StockTakeSection(
                vm = vm,
                session = session,
                companyId = selectedCompanyId,
                canApprove = bootstrap.canApproveStocktake,
                data = counts,
                onDone = { refresh(activeTab) },
            )
        }
    }
}

@Composable
private fun ReceivingSection(
    vm: AppViewModel,
    session: SessionInfo,
    companyId: Long?,
    data: ReceivingResponse,
    onDone: () -> Unit,
) {
    var selected by remember { mutableStateOf<ReceivingPickingDto?>(null) }
    if (data.pickings.isEmpty()) {
        Text("No goods receipts are waiting.")
        return
    }
    LazyColumn(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        items(data.pickings, key = { it.id }) { picking ->
            Card(onClick = { selected = picking }, modifier = Modifier.fillMaxWidth()) {
                Column(Modifier.padding(12.dp)) {
                    Text(picking.name, fontWeight = FontWeight.SemiBold)
                    Text("${picking.partner} · ${picking.purchaseName} · ${picking.state}")
                    Text("${picking.lines.size} line(s), ${picking.issues.size} issue(s)")
                }
            }
        }
    }
    selected?.let { picking ->
        ReceivingDialog(
            vm, session, companyId, picking,
            onDismiss = { selected = null },
            onDone = {
                selected = null
                onDone()
            },
        )
    }
}

@Composable
private fun ReceivingDialog(
    vm: AppViewModel,
    session: SessionInfo,
    companyId: Long?,
    picking: ReceivingPickingDto,
    onDismiss: () -> Unit,
    onDone: () -> Unit,
) {
    val scope = rememberCoroutineScope()
    val context = LocalContext.current
    val firstLine = picking.lines.firstOrNull()
    var lineId by remember { mutableStateOf(firstLine?.id ?: 0L) }
    val received = remember {
        mutableStateMapOf<Long, String>().also { map ->
            picking.lines.forEach { line ->
                map[line.id] = formatQuantity(line.demandQty)
            }
        }
    }
    val damaged = remember { mutableStateMapOf<Long, String>() }
    val reasons = remember { mutableStateMapOf<Long, String>() }
    val photos = remember { mutableStateMapOf<Long, List<Pair<String, String>>>() }
    var pendingUri by remember { mutableStateOf<Uri?>(null) }
    var pendingLineId by remember { mutableStateOf(0L) }
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf("") }
    var cameraDenied by remember { mutableStateOf(false) }

    fun parseQty(raw: String?): Double? = raw?.replace(',', '.')?.toDoubleOrNull()

    fun acceptedQty(line: ReceivingLineDto): Double =
        parseQty(received[line.id]) ?: line.demandQty

    fun damagedQty(line: ReceivingLineDto): Double =
        parseQty(damaged[line.id]) ?: 0.0

    fun shortQty(line: ReceivingLineDto): Double =
        max(0.0, line.demandQty - acceptedQty(line) - damagedQty(line))

    val takeLauncher = rememberLauncherForActivityResult(
        ActivityResultContracts.TakePicture(),
    ) { ok ->
        val uri = pendingUri
        if (ok && uri != null) {
            val encoded = encodePhoto(context, uri)
            if (encoded == null) {
                error = "Could not read the photo. Try again."
            } else {
                val current = photos[pendingLineId].orEmpty()
                photos[pendingLineId] = current + ("damage-${current.size + 1}.jpg" to encoded)
                cameraDenied = false
            }
        }
    }

    fun launchCamera(targetLineId: Long) {
        val file = File(context.cacheDir, "damage-${System.currentTimeMillis()}.jpg")
        val uri = FileProvider.getUriForFile(
            context, "${context.packageName}.fileprovider", file)
        pendingLineId = targetLineId
        pendingUri = uri
        takeLauncher.launch(uri)
    }

    val permissionLauncher = rememberLauncherForActivityResult(
        ActivityResultContracts.RequestPermission(),
    ) { granted ->
        if (granted) launchCamera(pendingLineId) else cameraDenied = true
    }

    val scan = rememberBarcodeScanner(
        onScanned = { code ->
            val match = picking.lines.firstOrNull {
                it.barcode.isNotBlank() && it.barcode.equals(code, ignoreCase = true)
            } ?: picking.lines.firstOrNull {
                it.barcode.isNotBlank() && it.barcode.contains(code, ignoreCase = true)
            }
            if (match != null) {
                lineId = match.id
                error = ""
            } else {
                error = "No receipt line matches barcode $code."
            }
        },
        onError = { error = it },
    )

    val currentLine = picking.lines.firstOrNull { it.id == lineId } ?: firstLine

    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Receive · ${picking.name}") },
        text = {
            Column(
                modifier = Modifier
                    .heightIn(max = 580.dp)
                    .verticalScroll(rememberScrollState()),
                verticalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                Text(
                    "${picking.partner} · ${picking.purchaseName}",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    OutlinedButton(onClick = scan) { Text("Scan barcode") }
                    OutlinedButton(onClick = {
                        picking.lines.forEach { line ->
                            received[line.id] = formatQuantity(line.demandQty)
                            damaged.remove(line.id)
                            reasons.remove(line.id)
                            photos.remove(line.id)
                        }
                        error = ""
                    }) { Text("Reset all") }
                }
                Row(
                    modifier = Modifier.horizontalScroll(rememberScrollState()),
                    horizontalArrangement = Arrangement.spacedBy(6.dp),
                ) {
                    picking.lines.forEach { line ->
                        val hasVariance = damagedQty(line) > 0.0 || shortQty(line) > 0.0
                        FilterChip(
                            selected = lineId == line.id,
                            onClick = { lineId = line.id; error = "" },
                            label = {
                                Text(
                                    if (hasVariance) "${line.product} *" else line.product,
                                    maxLines = 1,
                                )
                            },
                        )
                    }
                }
                if (currentLine != null) {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Column(Modifier.weight(1f)) {
                            Text(currentLine.product, fontWeight = FontWeight.SemiBold)
                            Text(
                                "Ordered ${formatQuantity(currentLine.demandQty)} ${currentLine.uom}" +
                                    if (currentLine.barcode.isNotBlank()) " · barcode ${currentLine.barcode}" else "",
                                style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                        }
                        TextButton(onClick = {
                            received[currentLine.id] = formatQuantity(currentLine.demandQty)
                            damaged.remove(currentLine.id)
                            reasons.remove(currentLine.id)
                            photos.remove(currentLine.id)
                            error = ""
                        }) { Text("Reset line") }
                    }
                    if (currentLine.packs.isNotEmpty()) {
                        val packSummary = currentLine.packs.joinToString(", ") {
                            "${it.name} (${formatQuantity(it.unitsPerPack)} ${currentLine.uom})"
                        }
                        Text(
                            "Pack sizes: $packSummary",
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                    OutlinedTextField(
                        value = received[currentLine.id].orEmpty(),
                        onValueChange = { raw ->
                            val normalized = raw.replace(',', '.')
                            if (normalized.isBlank() || normalized.toDoubleOrNull() != null) {
                                received[currentLine.id] = normalized
                                error = ""
                            }
                        },
                        label = { Text("Accepted qty into stock (${currentLine.uom})") },
                        singleLine = true,
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal),
                        modifier = Modifier.fillMaxWidth(),
                    )
                    OutlinedTextField(
                        value = damaged[currentLine.id].orEmpty(),
                        onValueChange = { raw ->
                            val normalized = raw.replace(',', '.')
                            if (normalized.isBlank() || normalized.toDoubleOrNull() != null) {
                                damaged[currentLine.id] = normalized
                                error = ""
                            }
                        },
                        label = { Text("Damaged / rejected qty (${currentLine.uom})") },
                        singleLine = true,
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal),
                        modifier = Modifier.fillMaxWidth(),
                    )
                    val short = shortQty(currentLine)
                    if (short > 0.0) {
                        Text(
                            "Short qty: ${formatQuantity(short)} ${currentLine.uom}",
                            color = MaterialTheme.colorScheme.error,
                            fontWeight = FontWeight.Medium,
                        )
                    }
                    val lineDamaged = damagedQty(currentLine)
                    if (lineDamaged > 0.0 || short > 0.0) {
                        OutlinedTextField(
                            value = reasons[currentLine.id].orEmpty(),
                            onValueChange = { reasons[currentLine.id] = it; error = "" },
                            label = { Text("Reason for shortage / damage (required)") },
                            modifier = Modifier.fillMaxWidth(),
                        )
                        Text(
                            "Damage / shortage photos (at least one required)",
                            fontWeight = FontWeight.SemiBold,
                        )
                        OutlinedButton(onClick = {
                            error = ""
                            cameraDenied = false
                            pendingLineId = currentLine.id
                            if (ContextCompat.checkSelfPermission(
                                    context, Manifest.permission.CAMERA,
                                ) == PackageManager.PERMISSION_GRANTED
                            ) {
                                launchCamera(currentLine.id)
                            } else {
                                permissionLauncher.launch(Manifest.permission.CAMERA)
                            }
                        }) { Text("Take photo") }
                        if (cameraDenied) {
                            Text(
                                "Camera permission is needed to take this photo.",
                                color = MaterialTheme.colorScheme.error,
                                style = MaterialTheme.typography.bodySmall,
                            )
                        }
                        photos[currentLine.id].orEmpty().forEachIndexed { index, photo ->
                            Row(verticalAlignment = Alignment.CenterVertically) {
                                Text(photo.first, modifier = Modifier.weight(1f))
                                TextButton(onClick = {
                                    val list = photos[currentLine.id].orEmpty().toMutableList()
                                    if (index in list.indices) {
                                        list.removeAt(index)
                                        photos[currentLine.id] = list
                                    }
                                }) { Text("Remove") }
                            }
                        }
                    }
                }
                if (picking.issues.isNotEmpty()) {
                    Text("Recorded issues", fontWeight = FontWeight.SemiBold)
                    picking.issues.forEach {
                        Text("${it.name} · ${formatQuantity(it.damagedQty)} × ${it.product} · ${it.state} · photos ${it.photoCount}")
                    }
                }
                if (error.isNotBlank()) {
                    Text(error, color = MaterialTheme.colorScheme.error)
                }
            }
        },
        confirmButton = {
            Button(enabled = !busy, onClick = {
                val submitLines = mutableListOf<ReceivingSubmitLine>()
                var validation = ""
                for (line in picking.lines) {
                    val accepted = parseQty(received[line.id]) ?: line.demandQty
                    val damagedValue = parseQty(damaged[line.id]) ?: 0.0
                    if (accepted < 0.0 || damagedValue < 0.0) {
                        validation = "Quantities cannot be negative on ${line.product}."
                        break
                    }
                    val short = max(0.0, line.demandQty - accepted - damagedValue)
                    val reason = reasons[line.id].orEmpty().trim()
                    val linePhotos = photos[line.id].orEmpty()
                    if ((short > 0.0 || damagedValue > 0.0) && reason.isBlank()) {
                        validation = "Enter a reason for the shortage or damage on ${line.product}."
                        break
                    }
                    if ((short > 0.0 || damagedValue > 0.0) && linePhotos.isEmpty()) {
                        validation = "Take at least one photo for ${line.product}."
                        break
                    }
                    submitLines.add(
                        ReceivingSubmitLine(
                            moveId = line.id,
                            receivedQty = accepted,
                            damagedQty = damagedValue,
                            shortQty = short,
                            reason = reason,
                            photos = linePhotos.map { PhotoUpload(it.first, it.second) },
                        ),
                    )
                }
                if (validation.isNotBlank()) {
                    error = validation
                    val badLine = picking.lines.firstOrNull {
                        parseQty(received[it.id])?.let { q -> q < 0 } == true ||
                            (damagedQty(it) > 0.0 || shortQty(it) > 0.0) &&
                            (reasons[it.id].isNullOrBlank() || photos[it.id].isNullOrEmpty())
                    }
                    if (badLine != null) lineId = badLine.id
                    return@Button
                }
                busy = true
                error = ""
                scope.launch {
                    val result = vm.api.submitReceiving(
                        session.apiBase, picking.id,
                        ReceivingSubmitRequest(lines = submitLines),
                        companyId,
                    )
                    busy = false
                    when (result) {
                        is ApiResult.Success -> if (result.value.ok) onDone()
                            else error = result.value.error ?: "Could not save receipt."
                        is ApiResult.Failure -> error = result.message
                    }
                }
            }) { Text(if (busy) "Saving…" else "Submit receipt") }
        },
        dismissButton = { TextButton(onClick = onDismiss) { Text("Close") } },
    )
}

@Composable
private fun PickingSection(
    vm: AppViewModel,
    session: SessionInfo,
    companyId: Long?,
    data: PickingResponse,
    onDone: () -> Unit,
) {
    var selected by remember { mutableStateOf<PickingSlipDto?>(null) }
    if (data.slips.isEmpty()) {
        Text("No open picking slips.")
        return
    }
    LazyColumn(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        items(data.slips, key = { it.id }) { slip ->
            Card(onClick = { selected = slip }, modifier = Modifier.fillMaxWidth()) {
                Column(Modifier.padding(12.dp)) {
                    Text(slip.name, fontWeight = FontWeight.SemiBold)
                    Text("${slip.date} · ${slip.state} · ${"%.0f".format(slip.progress)}%")
                    Text("${slip.pickedCount}/${slip.lineCount} picked, ${slip.shortCount} short")
                }
            }
        }
    }
    selected?.let { slip ->
        PickingDialog(
            vm, session, companyId, slip,
            onDismiss = { selected = null },
            onDone = {
                selected = null
                onDone()
            },
        )
    }
}

@Composable
private fun PickingDialog(
    vm: AppViewModel,
    session: SessionInfo,
    companyId: Long?,
    slip: PickingSlipDto,
    onDismiss: () -> Unit,
    onDone: () -> Unit,
) {
    val scope = rememberCoroutineScope()
    val qtys = remember { mutableStateListOf<Double>().also { list -> slip.lines.forEach { list.add(it.pickedQty) } } }
    val picked = remember { mutableStateListOf<Boolean>().also { list -> slip.lines.forEach { list.add(it.isPicked) } } }
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf("") }
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Pick · ${slip.name}") },
        text = {
            Column(
                modifier = Modifier.heightIn(max = 560.dp).verticalScroll(rememberScrollState()),
                verticalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                slip.lines.forEachIndexed { index, line ->
                    Column {
                        Text(line.product, fontWeight = FontWeight.SemiBold)
                        Text("Ordered ${formatQuantity(line.demandQty)} ${line.uom} · ${line.source}")
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            OutlinedTextField(
                                value = formatQuantity(qtys[index]),
                                onValueChange = { qtys[index] = it.replace(',', '.').toDoubleOrNull() ?: 0.0 },
                                label = { Text("Picked qty") },
                                singleLine = true,
                                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal),
                                modifier = Modifier.width(150.dp),
                            )
                            Checkbox(checked = picked[index], onCheckedChange = { picked[index] = it })
                            Text("Picked")
                        }
                    }
                }
                if (error.isNotBlank()) Text(error, color = MaterialTheme.colorScheme.error)
            }
        },
        confirmButton = {
            Row {
                TextButton(enabled = !busy, onClick = {
                    busy = true
                    scope.launch {
                        val result = vm.api.updatePickingSlip(
                            session.apiBase, slip.id,
                            PickingUpdateRequest(
                                lines = slip.lines.mapIndexed { index, line ->
                                    PickingLineUpdate(line.id, qtys[index], picked[index])
                                },
                            ),
                            companyId,
                        )
                        busy = false
                        when (result) {
                            is ApiResult.Success -> if (result.value.ok) onDone()
                                else error = result.value.error ?: "Could not save."
                            is ApiResult.Failure -> error = result.message
                        }
                    }
                }) { Text("Save") }
                Button(enabled = !busy, onClick = {
                    busy = true
                    scope.launch {
                        val result = vm.api.updatePickingSlip(
                            session.apiBase, slip.id,
                            PickingUpdateRequest(
                                lines = slip.lines.mapIndexed { index, line ->
                                    PickingLineUpdate(line.id, qtys[index], picked[index])
                                },
                                finish = true,
                            ),
                            companyId,
                        )
                        busy = false
                        when (result) {
                            is ApiResult.Success -> if (result.value.ok) onDone()
                                else error = result.value.error ?: "Finish the remaining lines first."
                            is ApiResult.Failure -> error = result.message
                        }
                    }
                }) { Text("Finish") }
            }
        },
        dismissButton = { TextButton(onClick = onDismiss) { Text("Close") } },
    )
}

@Composable
private fun DispatchSection(
    vm: AppViewModel,
    session: SessionInfo,
    companyId: Long?,
    data: DispatchResponse,
    onDone: () -> Unit,
) {
    var selected by remember { mutableStateOf<DispatchPickingDto?>(null) }
    if (data.trips.isEmpty()) {
        Text("No open dispatch trips.")
        return
    }
    LazyColumn(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        items(data.trips, key = { it.id }) { trip ->
            Card(modifier = Modifier.fillMaxWidth()) {
                Column(Modifier.padding(12.dp)) {
                    Text("${trip.name} · ${trip.state}", fontWeight = FontWeight.SemiBold)
                    Text("${trip.date} · ${trip.town} · driver ${trip.driver}")
                    Text("${trip.pickingCount} deliveries, ${trip.podPendingCount} POD pending")
                    trip.pickings.forEach { p ->
                        OutlinedButton(
                            onClick = { selected = p },
                            modifier = Modifier.fillMaxWidth().padding(top = 4.dp),
                        ) {
                            Text("${p.name} · ${p.partner} · POD ${p.podState}")
                        }
                    }
                }
            }
        }
    }
    selected?.let { picking ->
        PodDialog(
            vm, session, companyId, picking,
            onDismiss = { selected = null },
            onDone = {
                selected = null
                onDone()
            },
        )
    }
}

@Composable
private fun PodDialog(
    vm: AppViewModel,
    session: SessionInfo,
    companyId: Long?,
    picking: DispatchPickingDto,
    onDismiss: () -> Unit,
    onDone: () -> Unit,
) {
    val scope = rememberCoroutineScope()
    val context = LocalContext.current
    var name by remember { mutableStateOf("") }
    var notes by remember { mutableStateOf("") }
    var result by remember { mutableStateOf("full") }
    var photo by remember { mutableStateOf<String?>(null) }
    var pendingUri by remember { mutableStateOf<Uri?>(null) }
    var cameraDenied by remember { mutableStateOf(false) }
    var strokes by remember { mutableStateOf<List<List<Offset>>>(emptyList()) }
    var current by remember { mutableStateOf<List<Offset>>(emptyList()) }
    var padSize by remember { mutableStateOf(IntSize.Zero) }
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf("") }
    val launcher = rememberLauncherForActivityResult(
        ActivityResultContracts.TakePicture(),
    ) { ok ->
        val uri = pendingUri
        if (ok && uri != null) {
            photo = encodePhoto(context, uri)
            cameraDenied = false
        }
    }
    fun launchCamera() {
        val file = File(context.cacheDir, "pod-${System.currentTimeMillis()}.jpg")
        val uri = FileProvider.getUriForFile(
            context, "${context.packageName}.fileprovider", file)
        pendingUri = uri
        launcher.launch(uri)
    }
    val permissionLauncher = rememberLauncherForActivityResult(
        ActivityResultContracts.RequestPermission(),
    ) { granted ->
        if (granted) launchCamera() else cameraDenied = true
    }

    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("POD · ${picking.name}") },
        text = {
            Column(
                modifier = Modifier.heightIn(max = 580.dp).verticalScroll(rememberScrollState()),
                verticalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                Text("${picking.partner} · ${picking.address}")
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    listOf("full" to "Delivered", "partial" to "Partial", "refused" to "Refused", "failed" to "Failed").forEach {
                        FilterChip(selected = result == it.first, onClick = { result = it.first }, label = { Text(it.second) })
                    }
                }
                OutlinedTextField(value = name, onValueChange = { name = it },
                    label = { Text("Received by (name)") }, singleLine = true,
                    modifier = Modifier.fillMaxWidth())
                Text("Customer signature", fontWeight = FontWeight.SemiBold)
                Canvas(
                    modifier = Modifier.fillMaxWidth().height(160.dp)
                        .border(1.dp, MaterialTheme.colorScheme.outline, RoundedCornerShape(12.dp))
                        .background(Color.White, RoundedCornerShape(12.dp))
                        .onSizeChanged { padSize = it }
                        .pointerInput(Unit) {
                            detectDragGestures(
                                onDragStart = { current = listOf(it) },
                                onDrag = { change, _ -> current = current + change.position },
                                onDragEnd = { strokes = strokes + listOf(current); current = emptyList() },
                            )
                        },
                ) {
                    (strokes + listOf(current)).forEach { stroke ->
                        if (stroke.size > 1) {
                            stroke.zipWithNext().forEach { (a, b) ->
                                drawLine(Color.Black, a, b, strokeWidth = 5f)
                            }
                        }
                    }
                }
                OutlinedTextField(value = notes, onValueChange = { notes = it },
                    label = { Text("Notes") }, modifier = Modifier.fillMaxWidth())
                OutlinedButton(onClick = {
                    error = ""
                    cameraDenied = false
                    if (ContextCompat.checkSelfPermission(
                            context, Manifest.permission.CAMERA,
                        ) == PackageManager.PERMISSION_GRANTED
                    ) {
                        launchCamera()
                    } else {
                        permissionLauncher.launch(Manifest.permission.CAMERA)
                    }
                }) { Text(if (photo == null) "Take delivery photo" else "Retake delivery photo") }
                if (cameraDenied) {
                    Text(
                        "Camera permission is needed to take this photo.",
                        color = MaterialTheme.colorScheme.error,
                        style = MaterialTheme.typography.bodySmall,
                    )
                }
                if (error.isNotBlank()) Text(error, color = MaterialTheme.colorScheme.error)
            }
        },
        confirmButton = {
            Button(enabled = !busy, onClick = {
                if (name.isBlank()) { error = "Enter who received the goods."; return@Button }
                if (strokes.isEmpty()) { error = "Ask the customer to sign."; return@Button }
                if (result in listOf("refused", "failed") && photo == null) {
                    error = "A photo is required for a refused or failed delivery."; return@Button
                }
                val signature = encodeSignaturePng(strokes, padSize.width, padSize.height)
                if (signature == null) { error = "Signature could not be encoded."; return@Button }
                busy = true
                scope.launch {
                    val outcome = vm.api.postPod(
                        session.apiBase, picking.id,
                        PodRequest(
                            name = name.trim(), signature = signature, photo = photo,
                            notes = notes.trim(), result = result,
                            damage = result in listOf("refused", "failed"),
                        ),
                        companyId,
                    )
                    busy = false
                    when (outcome) {
                        is ApiResult.Success -> if (outcome.value.ok) onDone()
                            else error = outcome.value.error ?: "Could not save POD."
                        is ApiResult.Failure -> error = outcome.message
                    }
                }
            }) { Text(if (busy) "Saving…" else "Save POD") }
        },
        dismissButton = { TextButton(onClick = onDismiss) { Text("Close") } },
    )
}

fun encodePhoto(context: android.content.Context, uri: Uri): String? = runCatching {
    val raw = context.contentResolver.openInputStream(uri)?.use { it.readBytes() } ?: return null
    val bitmap = BitmapFactory.decodeByteArray(raw, 0, raw.size) ?: return null
    val maxDim = 1600
    val scale = minOf(1f, maxDim.toFloat() / maxOf(bitmap.width, bitmap.height))
    val resized = if (scale < 1f) Bitmap.createScaledBitmap(
        bitmap, (bitmap.width * scale).toInt(), (bitmap.height * scale).toInt(), true) else bitmap
    val stream = java.io.ByteArrayOutputStream()
    resized.compress(Bitmap.CompressFormat.JPEG, 78, stream)
    if (resized !== bitmap) resized.recycle()
    bitmap.recycle()
    Base64.encodeToString(stream.toByteArray(), Base64.NO_WRAP)
}.getOrNull()
