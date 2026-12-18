package com.vumaretail.app.ui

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
import com.vumaretail.app.data.ReceivingIssueRequest
import com.vumaretail.app.data.ReceivingPickingDto
import com.vumaretail.app.data.ReceivingResponse
import com.vumaretail.app.data.StockCountCreateRequest
import com.vumaretail.app.data.StockCountDto
import com.vumaretail.app.data.StockCountLineUpdate
import com.vumaretail.app.data.StockCountUpdateRequest
import com.vumaretail.app.data.StockCountsResponse
import com.vumaretail.app.data.WarehouseBootstrapResponse
import com.vumaretail.app.data.api.ApiResult
import com.vumaretail.app.data.api.SessionInfo
import com.vumaretail.app.ui.components.formatQuantity
import kotlinx.coroutines.launch
import java.io.File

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
    val context = LocalContext.current
    var loading by remember { mutableStateOf(true) }
    var error by remember { mutableStateOf("") }
    var permissions by remember { mutableStateOf(WarehouseBootstrapResponse().permissions) }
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

    fun refresh(which: WarehouseTab) {
        scope.launch {
            loading = true
            error = ""
            val result: ApiResult<*> = when (which) {
                WarehouseTab.Receiving -> vm.api.warehouseReceiving(session.apiBase).also {
                    if (it is ApiResult.Success) receiving = it.value
                }
                WarehouseTab.Picking -> vm.api.warehousePicking(session.apiBase).also {
                    if (it is ApiResult.Success) picking = it.value
                }
                WarehouseTab.Dispatch -> vm.api.warehouseDispatch(session.apiBase).also {
                    if (it is ApiResult.Success) dispatch = it.value
                }
                WarehouseTab.StockTake -> vm.api.warehouseStockCounts(session.apiBase).also {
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
                permissions = result.value.permissions
                val first = WarehouseTab.entries.firstOrNull { tabAllowed(it) }
                if (first != null) {
                    tab = first
                    refresh(first)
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
            WarehouseTab.Receiving -> ReceivingSection(vm, session, receiving, onDone = { refresh(activeTab) })
            WarehouseTab.Picking -> PickingSection(vm, session, picking, onDone = { refresh(activeTab) })
            WarehouseTab.Dispatch -> DispatchSection(vm, session, dispatch, onDone = { refresh(activeTab) })
            WarehouseTab.StockTake -> StockTakeSection(vm, session, counts, onDone = { refresh(activeTab) })
        }
    }
}

@Composable
private fun ReceivingSection(
    vm: AppViewModel,
    session: SessionInfo,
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
        ReceivingDialog(vm, session, picking, onDismiss = { selected = null }, onDone = {
            selected = null
            onDone()
        })
    }
}

@Composable
private fun ReceivingDialog(
    vm: AppViewModel,
    session: SessionInfo,
    picking: ReceivingPickingDto,
    onDismiss: () -> Unit,
    onDone: () -> Unit,
) {
    val scope = rememberCoroutineScope()
    val context = LocalContext.current
    val firstLine = picking.lines.firstOrNull()
    var lineId by remember { mutableStateOf(firstLine?.id ?: 0L) }
    var received by remember { mutableStateOf(firstLine?.demandQty?.toString() ?: "") }
    var qty by remember { mutableStateOf("") }
    var reason by remember { mutableStateOf("") }
    var photos = remember { mutableStateListOf<Pair<String, String>>() }
    var pendingUri by remember { mutableStateOf<Uri?>(null) }
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf("") }
    val launcher = rememberLauncherForActivityResult(ActivityResultContracts.TakePicture()) { ok ->
        val uri = pendingUri
        if (ok && uri != null) {
            val encoded = encodePhoto(context, uri)
            if (encoded == null) error = "Could not read the photo. Try again."
            else photos.add("damage-${photos.size + 1}.jpg" to encoded)
        }
    }

    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Damage / Return · ${picking.name}") },
        text = {
            Column(
                modifier = Modifier.heightIn(max = 560.dp).verticalScroll(rememberScrollState()),
                verticalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                Text("Receipt line", fontWeight = FontWeight.SemiBold)
                picking.lines.forEach { line ->
                    FilterChip(
                        selected = lineId == line.id,
                        onClick = { lineId = line.id; received = line.demandQty.toString() },
                        label = { Text("${line.product} (${line.demandQty} ${line.uom})") },
                    )
                }
                OutlinedTextField(
                    value = received,
                    onValueChange = { received = it },
                    label = { Text("Accepted qty into stock") },
                    singleLine = true,
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal),
                    modifier = Modifier.fillMaxWidth(),
                )
                OutlinedTextField(
                    value = qty,
                    onValueChange = { qty = it },
                    label = { Text("Damaged / rejected qty") },
                    singleLine = true,
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal),
                    modifier = Modifier.fillMaxWidth(),
                )
                OutlinedTextField(
                    value = reason,
                    onValueChange = { reason = it },
                    label = { Text("Reason (required)") },
                    modifier = Modifier.fillMaxWidth(),
                )
                Text(
                    "Damage photos (at least one is required)",
                    fontWeight = FontWeight.SemiBold,
                )
                OutlinedButton(onClick = {
                    val file = File(context.cacheDir, "damage-${System.currentTimeMillis()}.jpg")
                    val uri = FileProvider.getUriForFile(
                        context, "${context.packageName}.fileprovider", file)
                    pendingUri = uri
                    launcher.launch(uri)
                }) { Text("Take photo") }
                photos.forEachIndexed { index, photo ->
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text(photo.first, modifier = Modifier.weight(1f))
                        TextButton(onClick = { photos.removeAt(index) }) { Text("Remove") }
                    }
                }
                if (picking.issues.isNotEmpty()) {
                    Text("Recorded issues", fontWeight = FontWeight.SemiBold)
                    picking.issues.forEach {
                        Text("${it.name} · ${it.damagedQty} × ${it.product} · ${it.state} · photos ${it.photoCount}")
                    }
                }
                if (error.isNotBlank()) {
                    Text(error, color = MaterialTheme.colorScheme.error)
                }
            }
        },
        confirmButton = {
            Button(enabled = !busy, onClick = {
                val damaged = qty.toDoubleOrNull() ?: 0.0
                if (lineId == 0L) { error = "Choose a receipt line."; return@Button }
                if (damaged <= 0.0) { error = "Enter the damaged quantity."; return@Button }
                if (reason.isBlank()) { error = "Enter a reason."; return@Button }
                if (photos.isEmpty()) { error = "Take at least one damage photo."; return@Button }
                busy = true
                error = ""
                scope.launch {
                    val result = vm.api.postReceivingIssue(
                        session.apiBase, picking.id,
                        ReceivingIssueRequest(
                            moveId = lineId,
                            damagedQty = damaged,
                            reason = reason.trim(),
                            photos = photos.map { PhotoUpload(it.first, it.second) },
                            receivedQty = received.toDoubleOrNull(),
                            submit = true,
                            createReturn = true,
                        ),
                    )
                    busy = false
                    when (result) {
                        is ApiResult.Success -> if (result.value.ok) onDone()
                            else error = result.value.error ?: "Could not save issue."
                        is ApiResult.Failure -> error = result.message
                    }
                }
            }) { Text(if (busy) "Saving…" else "Submit issue") }
        },
        dismissButton = { TextButton(onClick = onDismiss) { Text("Close") } },
    )
}

@Composable
private fun PickingSection(
    vm: AppViewModel,
    session: SessionInfo,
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
        PickingDialog(vm, session, slip, onDismiss = { selected = null }, onDone = {
            selected = null
            onDone()
        })
    }
}

@Composable
private fun PickingDialog(
    vm: AppViewModel,
    session: SessionInfo,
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
                        Text("Ordered ${line.demandQty} ${line.uom} · ${line.source}")
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            OutlinedTextField(
                                value = qtys[index].toString(),
                                onValueChange = { qtys[index] = it.toDoubleOrNull() ?: 0.0 },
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
        PodDialog(vm, session, picking, onDismiss = { selected = null }, onDone = {
            selected = null
            onDone()
        })
    }
}

@Composable
private fun PodDialog(
    vm: AppViewModel,
    session: SessionInfo,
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
    var strokes by remember { mutableStateOf<List<List<Offset>>>(emptyList()) }
    var current by remember { mutableStateOf<List<Offset>>(emptyList()) }
    var padSize by remember { mutableStateOf(IntSize.Zero) }
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf("") }
    val launcher = rememberLauncherForActivityResult(ActivityResultContracts.TakePicture()) { ok ->
        val uri = pendingUri
        if (ok && uri != null) photo = encodePhoto(context, uri)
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
                    val file = File(context.cacheDir, "pod-${System.currentTimeMillis()}.jpg")
                    val uri = FileProvider.getUriForFile(context, "${context.packageName}.fileprovider", file)
                    pendingUri = uri
                    launcher.launch(uri)
                }) { Text(if (photo == null) "Take delivery photo" else "Retake delivery photo") }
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

@Composable
private fun StockTakeSection(
    vm: AppViewModel,
    session: SessionInfo,
    data: StockCountsResponse,
    onDone: () -> Unit,
) {
    val scope = rememberCoroutineScope()
    var selected by remember { mutableStateOf<StockCountDto?>(null) }
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf("") }
    Column {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Button(enabled = !busy, onClick = {
                busy = true
                scope.launch {
                    val outcome = vm.api.createStockCount(session.apiBase, StockCountCreateRequest())
                    busy = false
                    when (outcome) {
                        is ApiResult.Success -> if (outcome.value.ok) {
                            selected = outcome.value.count
                            onDone()
                        } else error = outcome.value.error ?: "Could not start stock take."
                        is ApiResult.Failure -> error = outcome.message
                    }
                }
            }) { Text("New full stock take") }
            if (error.isNotBlank()) Text(error, color = MaterialTheme.colorScheme.error)
        }
        LazyColumn(verticalArrangement = Arrangement.spacedBy(8.dp)) {
            items(data.counts, key = { it.id }) { count ->
                Card(onClick = { selected = count }, modifier = Modifier.fillMaxWidth()) {
                    Column(Modifier.padding(12.dp)) {
                        Text("${count.name} · ${count.state}", fontWeight = FontWeight.SemiBold)
                        Text("${count.date} · ${count.warehouse} ${count.location}")
                        Text("${count.countedCount}/${count.lineCount} counted, ${count.differenceCount} differences")
                    }
                }
            }
        }
    }
    selected?.let { count ->
        StockTakeDialog(vm, session, count, onDismiss = { selected = null }, onDone = {
            selected = null
            onDone()
        })
    }
}

@Composable
private fun StockTakeDialog(
    vm: AppViewModel,
    session: SessionInfo,
    count: StockCountDto,
    onDismiss: () -> Unit,
    onDone: () -> Unit,
) {
    val scope = rememberCoroutineScope()
    val qtys = remember {
        mutableStateListOf<String>().also { list ->
            count.lines.forEach { list.add(formatQuantity(it.countedQty)) }
        }
    }
    val counted = remember {
        mutableStateListOf<Boolean>().also { list ->
            count.lines.forEach { list.add(it.isCounted) }
        }
    }
    val reasons = remember {
        mutableStateListOf<String>().also { list ->
            count.lines.forEach { list.add(it.reason) }
        }
    }
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf("") }
    val editable = count.state in listOf("draft", "counting")
    val reasonOptions = listOf(
        "shrinkage" to "Shrinkage",
        "damage" to "Damage",
        "expiry" to "Expiry",
        "sample" to "Sample",
        "error" to "Count error",
        "other" to "Other",
    )
    fun qtyAt(index: Int): Double =
        qtys[index].replace(',', '.').toDoubleOrNull() ?: 0.0

    fun updateLines(submit: Boolean) {
        busy = true
        error = ""
        scope.launch {
            val outcome = vm.api.updateStockCount(
                session.apiBase, count.id,
                StockCountUpdateRequest(
                    lines = count.lines.mapIndexed { index, line ->
                        val differs = kotlin.math.abs(
                            qtyAt(index) - line.systemQty,
                        ) > 0.0001
                        StockCountLineUpdate(
                            lineId = line.id,
                            countedQty = qtyAt(index),
                            isCounted = counted[index],
                            reason = reasons[index].takeIf {
                                it.isNotBlank() && counted[index] && differs
                            },
                        )
                    },
                    submit = submit,
                ),
            )
            busy = false
            when (outcome) {
                is ApiResult.Success -> if (outcome.value.ok) onDone()
                    else error = outcome.value.error
                        ?: "Could not save count."
                is ApiResult.Failure -> error = outcome.message
            }
        }
    }

    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Stock Take · ${count.name}") },
        text = {
            Column(
                modifier = Modifier.heightIn(max = 560.dp).verticalScroll(rememberScrollState()),
                verticalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                Text(
                    text = "${count.state.replaceFirstChar { it.uppercase() }} · ${count.warehouse} ${count.location}",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                count.lines.forEachIndexed { index, line ->
                    val countedQty = qtyAt(index)
                    val differs = kotlin.math.abs(countedQty - line.systemQty) > 0.0001
                    Column {
                        Text(line.product, fontWeight = FontWeight.SemiBold)
                        Text("System ${formatQuantity(line.systemQty)} ${line.uom} · ${line.location}")
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            OutlinedTextField(
                                value = qtys[index],
                                onValueChange = { raw ->
                                    val normalized = raw.replace(',', '.')
                                    if (normalized.isBlank() || normalized.toDoubleOrNull() != null) {
                                        qtys[index] = normalized
                                        if (normalized.toDoubleOrNull() != null) {
                                            counted[index] = true
                                        }
                                    }
                                },
                                label = { Text("Counted qty") },
                                singleLine = true,
                                enabled = editable,
                                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal),
                                modifier = Modifier.width(160.dp),
                            )
                            Checkbox(
                                checked = counted[index],
                                onCheckedChange = { counted[index] = it },
                                enabled = editable,
                            )
                            Text("Counted")
                        }
                        if (editable && counted[index] && differs) {
                            Text(
                                text = "Variance ${formatQuantity(countedQty - line.systemQty)} ${line.uom} · choose a reason",
                                style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.error,
                            )
                            Row(
                                modifier = Modifier.horizontalScroll(rememberScrollState()),
                                horizontalArrangement = Arrangement.spacedBy(6.dp),
                            ) {
                                reasonOptions.forEach { (key, label) ->
                                    FilterChip(
                                        selected = reasons[index] == key,
                                        onClick = { reasons[index] = key },
                                        label = { Text(label) },
                                    )
                                }
                            }
                        } else if (counted[index] && line.difference != 0.0) {
                            Text(
                                text = "Counted ${formatQuantity(line.countedQty)} · variance ${formatQuantity(line.difference)} ${line.uom}",
                                style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                        }
                    }
                }
                if (error.isNotBlank()) Text(error, color = MaterialTheme.colorScheme.error)
            }
        },
        confirmButton = {
            Row {
                if (editable) {
                    TextButton(
                        enabled = !busy,
                        onClick = { updateLines(submit = false) },
                    ) { Text("Save") }
                    Button(
                        enabled = !busy,
                        onClick = { updateLines(submit = true) },
                    ) { Text("Submit") }
                }
                if (count.state == "pending") {
                    Button(
                        enabled = !busy,
                        onClick = {
                            busy = true
                            error = ""
                            scope.launch {
                                when (val outcome = vm.api.approveStockCount(
                                    session.apiBase, count.id,
                                )) {
                                    is ApiResult.Success -> if (outcome.value.ok) onDone()
                                        else error = outcome.value.error
                                            ?: "Could not approve stock take."
                                    is ApiResult.Failure -> error = outcome.message
                                }
                                busy = false
                            }
                        },
                    ) { Text("Approve & adjust") }
                }
            }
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
