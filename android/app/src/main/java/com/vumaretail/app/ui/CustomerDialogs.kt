package com.vumaretail.app.ui

import android.graphics.Bitmap
import android.graphics.Canvas as AndroidCanvas
import android.graphics.Paint
import android.util.Base64
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.gestures.detectDragGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.FilterChip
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
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.IntSize
import androidx.compose.ui.unit.dp
import com.vumaretail.app.data.CustomerDto
import com.vumaretail.app.data.CustomerUpdateRequest
import com.vumaretail.app.data.DeliveryDto
import java.io.ByteArrayOutputStream

@Composable
fun CustomerEditDialog(
    customer: CustomerDto,
    onDismiss: () -> Unit,
    onSave: (CustomerUpdateRequest) -> Unit,
) {
    var name by remember(customer.id) { mutableStateOf(customer.name) }
    var phone by remember(customer.id) { mutableStateOf(customer.phone) }
    var email by remember(customer.id) { mutableStateOf(customer.email) }
    var vat by remember(customer.id) { mutableStateOf(customer.vat) }
    var street by remember(customer.id) { mutableStateOf(customer.street) }
    var city by remember(customer.id) { mutableStateOf(customer.city) }
    var zip by remember(customer.id) { mutableStateOf(customer.zip) }
    var comment by remember(customer.id) { mutableStateOf(customer.comment) }
    var deliveryContact by remember(customer.id) { mutableStateOf(customer.deliveryContact) }
    var deliveryPhone by remember(customer.id) { mutableStateOf(customer.deliveryPhone) }
    var deliveryWindow by remember(customer.id) { mutableStateOf(customer.deliveryWindow) }
    var deliveryStreet by remember(customer.id) { mutableStateOf(customer.deliveryStreet) }
    var deliveryCity by remember(customer.id) { mutableStateOf(customer.deliveryCity) }
    var deliveryZip by remember(customer.id) { mutableStateOf(customer.deliveryZip) }
    var deliveryInstructions by remember(customer.id) {
        mutableStateOf(customer.deliveryInstructions)
    }
    var error by remember { mutableStateOf("") }

    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Edit customer") },
        text = {
            Column(
                modifier = Modifier
                    .heightIn(max = 520.dp)
                    .verticalScroll(rememberScrollState()),
                verticalArrangement = Arrangement.spacedBy(6.dp),
            ) {
                OutlinedTextField(
                    value = name,
                    onValueChange = { name = it; error = "" },
                    label = { Text("Customer name") },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth(),
                )
                OutlinedTextField(
                    value = phone,
                    onValueChange = { phone = it },
                    label = { Text("Phone / mobile") },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth(),
                )
                OutlinedTextField(
                    value = email,
                    onValueChange = { email = it },
                    label = { Text("Email") },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth(),
                )
                OutlinedTextField(
                    value = vat,
                    onValueChange = { vat = it },
                    label = { Text("VAT number") },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth(),
                )
                OutlinedTextField(
                    value = street,
                    onValueChange = { street = it },
                    label = { Text("Street") },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth(),
                )
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedTextField(
                        value = city,
                        onValueChange = { city = it },
                        label = { Text("City") },
                        singleLine = true,
                        modifier = Modifier.weight(1f),
                    )
                    OutlinedTextField(
                        value = zip,
                        onValueChange = { zip = it },
                        label = { Text("Postal code") },
                        singleLine = true,
                        modifier = Modifier.weight(1f),
                    )
                }
                Text(
                    "Delivery information",
                    style = MaterialTheme.typography.titleSmall,
                    fontWeight = FontWeight.SemiBold,
                )
                OutlinedTextField(
                    value = deliveryContact,
                    onValueChange = { deliveryContact = it },
                    label = { Text("Delivery contact") },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth(),
                )
                OutlinedTextField(
                    value = deliveryPhone,
                    onValueChange = { deliveryPhone = it },
                    label = { Text("Delivery phone") },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth(),
                )
                OutlinedTextField(
                    value = deliveryWindow,
                    onValueChange = { deliveryWindow = it },
                    label = { Text("Delivery window") },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth(),
                )
                OutlinedTextField(
                    value = deliveryStreet,
                    onValueChange = { deliveryStreet = it },
                    label = { Text("Delivery street") },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth(),
                )
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedTextField(
                        value = deliveryCity,
                        onValueChange = { deliveryCity = it },
                        label = { Text("Delivery city") },
                        singleLine = true,
                        modifier = Modifier.weight(1f),
                    )
                    OutlinedTextField(
                        value = deliveryZip,
                        onValueChange = { deliveryZip = it },
                        label = { Text("Delivery postal code") },
                        singleLine = true,
                        modifier = Modifier.weight(1f),
                    )
                }
                OutlinedTextField(
                    value = deliveryInstructions,
                    onValueChange = { deliveryInstructions = it },
                    label = { Text("Delivery instructions") },
                    modifier = Modifier.fillMaxWidth(),
                    minLines = 2,
                )
                OutlinedTextField(
                    value = comment,
                    onValueChange = { comment = it },
                    label = { Text("Customer notes") },
                    modifier = Modifier.fillMaxWidth(),
                    minLines = 2,
                )
                if (error.isNotBlank()) {
                    Text(
                        error,
                        color = MaterialTheme.colorScheme.error,
                        style = MaterialTheme.typography.bodySmall,
                    )
                }
            }
        },
        confirmButton = {
            Button(onClick = {
                if (name.isBlank()) {
                    error = "Customer name is required."
                    return@Button
                }
                onSave(
                    CustomerUpdateRequest(
                        name = name.trim(),
                        phone = phone.trim(),
                        email = email.trim(),
                        vat = vat.trim(),
                        street = street.trim(),
                        city = city.trim(),
                        zip = zip.trim(),
                        comment = comment,
                        deliveryContact = deliveryContact.trim(),
                        deliveryPhone = deliveryPhone.trim(),
                        deliveryWindow = deliveryWindow.trim(),
                        deliveryStreet = deliveryStreet.trim(),
                        deliveryCity = deliveryCity.trim(),
                        deliveryZip = deliveryZip.trim(),
                        deliveryInstructions = deliveryInstructions,
                    ),
                )
            }) { Text("Save changes") }
        },
        dismissButton = {
            TextButton(onClick = onDismiss) { Text("Cancel") }
        },
    )
}

@Composable
fun SignatureDialog(
    customer: CustomerDto,
    deliveries: List<DeliveryDto>,
    onDismiss: () -> Unit,
    onSave: (
        pickingId: Long?,
        invoiceId: Long?,
        name: String,
        signatureBase64: String,
        email: String,
        notes: String,
    ) -> Unit,
) {
    val invoices = remember(customer) {
        customer.invoices.filter { it.moveType == "out_invoice" }
    }
    var selectedDeliveryId by remember(customer.id) {
        mutableStateOf(deliveries.firstOrNull()?.id)
    }
    var selectedInvoiceId by remember(customer.id) {
        mutableStateOf(if (deliveries.isEmpty()) invoices.firstOrNull()?.id else null)
    }
    var signerName by remember(customer.id) { mutableStateOf(customer.name) }
    var email by remember(customer.id) { mutableStateOf(customer.email) }
    var notes by remember(customer.id) { mutableStateOf("") }
    var strokes by remember { mutableStateOf<List<List<Offset>>>(emptyList()) }
    var currentStroke by remember { mutableStateOf<List<Offset>>(emptyList()) }
    var padSize by remember { mutableStateOf(IntSize.Zero) }
    var error by remember { mutableStateOf("") }

    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Customer signature") },
        text = {
            Column(
                modifier = Modifier
                    .heightIn(max = 560.dp)
                    .verticalScroll(rememberScrollState()),
                verticalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                if (deliveries.isNotEmpty()) {
                    Text(
                        "Delivery",
                        style = MaterialTheme.typography.labelLarge,
                        fontWeight = FontWeight.SemiBold,
                    )
                    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                        deliveries.take(8).forEach { delivery ->
                            FilterChip(
                                selected = selectedDeliveryId == delivery.id,
                                onClick = {
                                    selectedDeliveryId = delivery.id
                                    selectedInvoiceId = null
                                },
                                label = {
                                    Text(
                                        "${delivery.name} · ${delivery.state}" +
                                            if (delivery.origin.isNotBlank()) " · ${delivery.origin}" else "",
                                    )
                                },
                            )
                        }
                    }
                } else if (invoices.isNotEmpty()) {
                    Text(
                        "Invoice",
                        style = MaterialTheme.typography.labelLarge,
                        fontWeight = FontWeight.SemiBold,
                    )
                    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                        invoices.take(8).forEach { invoice ->
                            FilterChip(
                                selected = selectedInvoiceId == invoice.id,
                                onClick = {
                                    selectedInvoiceId = invoice.id
                                    selectedDeliveryId = null
                                },
                                label = { Text("${invoice.name} · ${invoice.total}") },
                            )
                        }
                    }
                } else {
                    Text(
                        "No open delivery or invoice is available for this customer.",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.error,
                    )
                }
                OutlinedTextField(
                    value = signerName,
                    onValueChange = { signerName = it; error = "" },
                    label = { Text("Received by (name)") },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth(),
                )
                OutlinedTextField(
                    value = email,
                    onValueChange = { email = it },
                    label = { Text("Email signature to customer") },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth(),
                )
                Text(
                    "Customer signs below with a finger",
                    style = MaterialTheme.typography.labelLarge,
                    fontWeight = FontWeight.SemiBold,
                )
                Canvas(
                    modifier = Modifier
                        .fillMaxWidth()
                        .height(200.dp)
                        .border(
                            1.dp,
                            MaterialTheme.colorScheme.outline,
                            RoundedCornerShape(12.dp),
                        )
                        .background(Color.White, RoundedCornerShape(12.dp))
                        .onSizeChanged { padSize = it }
                        .pointerInput(Unit) {
                            detectDragGestures(
                                onDragStart = { offset ->
                                    currentStroke = listOf(offset)
                                },
                                onDrag = { change, _ ->
                                    change.consume()
                                    currentStroke = currentStroke + change.position
                                },
                                onDragEnd = {
                                    if (currentStroke.isNotEmpty()) {
                                        strokes = strokes + listOf(currentStroke)
                                    }
                                    currentStroke = emptyList()
                                    error = ""
                                },
                                onDragCancel = {
                                    if (currentStroke.isNotEmpty()) {
                                        strokes = strokes + listOf(currentStroke)
                                    }
                                    currentStroke = emptyList()
                                },
                            )
                        },
                ) {
                    val allStrokes = if (currentStroke.isNotEmpty()) {
                        strokes + listOf(currentStroke)
                    } else {
                        strokes
                    }
                    allStrokes.forEach { points ->
                        if (points.size == 1) {
                            drawCircle(
                                color = Color.Black,
                                radius = 2.5.dp.toPx(),
                                center = points.first(),
                            )
                        } else if (points.size > 1) {
                            val path = Path().apply {
                                moveTo(points.first().x, points.first().y)
                                points.drop(1).forEach { point ->
                                    lineTo(point.x, point.y)
                                }
                            }
                            drawPath(
                                path = path,
                                color = Color.Black,
                                style = Stroke(
                                    width = 3.5.dp.toPx(),
                                    cap = StrokeCap.Round,
                                    join = StrokeJoin.Round,
                                ),
                            )
                        }
                    }
                }
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                ) {
                    OutlinedButton(onClick = {
                        strokes = emptyList()
                        currentStroke = emptyList()
                    }) { Text("Clear signature") }
                    Text(
                        if (strokes.isEmpty() && currentStroke.isEmpty()) {
                            "Sign inside the box"
                        } else {
                            "${strokes.size + if (currentStroke.isNotEmpty()) 1 else 0} stroke(s)"
                        },
                        style = MaterialTheme.typography.labelSmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
                OutlinedTextField(
                    value = notes,
                    onValueChange = { notes = it },
                    label = { Text("Notes (optional)") },
                    modifier = Modifier.fillMaxWidth(),
                    minLines = 2,
                )
                if (error.isNotBlank()) {
                    Text(
                        error,
                        color = MaterialTheme.colorScheme.error,
                        style = MaterialTheme.typography.bodySmall,
                    )
                }
            }
        },
        confirmButton = {
            Button(onClick = {
                val hasTarget = selectedDeliveryId != null || selectedInvoiceId != null
                if (!hasTarget) {
                    error = "Choose a delivery or invoice to sign."
                    return@Button
                }
                if (signerName.isBlank()) {
                    error = "Enter the name of the person signing."
                    return@Button
                }
                if (strokes.isEmpty() && currentStroke.isEmpty()) {
                    error = "Ask the customer to sign in the box."
                    return@Button
                }
                val allStrokes = if (currentStroke.isNotEmpty()) {
                    strokes + listOf(currentStroke)
                } else {
                    strokes
                }
                val encoded = encodeSignaturePng(allStrokes, padSize.width, padSize.height)
                if (encoded == null) {
                    error = "The signature could not be encoded. Try again."
                    return@Button
                }
                onSave(
                    selectedDeliveryId,
                    selectedInvoiceId,
                    signerName.trim(),
                    encoded,
                    email.trim(),
                    notes.trim(),
                )
            }) { Text("Save & email signature") }
        },
        dismissButton = {
            TextButton(onClick = onDismiss) { Text("Cancel") }
        },
    )
}

/**
 * Rasterises the finger strokes into a small transparent-background PNG and
 * returns it as Base64 for the mobile signature API.
 */
fun encodeSignaturePng(
    strokes: List<List<Offset>>,
    viewWidth: Int,
    viewHeight: Int,
): String? {
    if (strokes.isEmpty() || viewWidth <= 0 || viewHeight <= 0) return null
    return runCatching {
        val width = 600
        val height = 220
        val bitmap = Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888)
        val canvas = AndroidCanvas(bitmap)
        val paint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            color = android.graphics.Color.BLACK
            style = Paint.Style.STROKE
            strokeWidth = 6f
            strokeCap = Paint.Cap.ROUND
            strokeJoin = Paint.Join.ROUND
        }
        val scaleX = width.toFloat() / viewWidth.toFloat()
        val scaleY = height.toFloat() / viewHeight.toFloat()
        strokes.forEach { points ->
            if (points.size == 1) {
                val point = points.first()
                canvas.drawCircle(
                    point.x * scaleX,
                    point.y * scaleY,
                    3f,
                    paint,
                )
            } else if (points.size > 1) {
                val path = android.graphics.Path()
                path.moveTo(points.first().x * scaleX, points.first().y * scaleY)
                points.drop(1).forEach { point ->
                    path.lineTo(point.x * scaleX, point.y * scaleY)
                }
                canvas.drawPath(path, paint)
            }
        }
        val stream = ByteArrayOutputStream()
        bitmap.compress(Bitmap.CompressFormat.PNG, 100, stream)
        bitmap.recycle()
        Base64.encodeToString(stream.toByteArray(), Base64.NO_WRAP)
    }.getOrNull()
}
