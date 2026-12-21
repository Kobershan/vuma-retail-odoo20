package com.vumaretail.app.ui

import android.Manifest
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.location.Location
import android.location.LocationManager
import android.net.Uri
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.FilterChip
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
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
import androidx.compose.ui.unit.dp
import androidx.core.content.ContextCompat
import com.vumaretail.app.data.RouteActionRequest
import com.vumaretail.app.data.RouteDto
import com.vumaretail.app.data.RouteStopDto
import com.vumaretail.app.data.api.ApiResult
import com.vumaretail.app.data.api.SessionInfo
import com.vumaretail.app.ui.components.PageHeader
import com.vumaretail.app.ui.components.formatServerDate
import kotlinx.coroutines.launch

private fun routeKey(route: RouteDto): String = "${route.kind}-${route.id}"

private fun routeStateLabel(state: String): String = when (state) {
    "draft" -> "Draft"
    "planned" -> "Planned"
    "in_progress" -> "In progress"
    "completed" -> "Completed"
    "cancelled" -> "Cancelled"
    else -> state.replaceFirstChar { it.uppercase() }
}

private fun stopStateLabel(state: String): String = when (state) {
    "pending" -> "Pending"
    "arrived" -> "Arrived"
    "completed" -> "Completed"
    "skipped" -> "Skipped"
    else -> state.replaceFirstChar { it.uppercase() }
}

@Composable
fun RouteScreen(
    vm: AppViewModel,
    session: SessionInfo,
) {
    val scope = rememberCoroutineScope()
    val context = LocalContext.current
    var loading by remember { mutableStateOf(true) }
    var error by remember { mutableStateOf("") }
    var routes by remember { mutableStateOf<List<RouteDto>>(emptyList()) }
    var selectedKey by remember { mutableStateOf<String?>(null) }
    var busyKey by remember { mutableStateOf<String?>(null) }

    fun reload() {
        scope.launch {
            loading = true
            error = ""
            when (val outcome = vm.api.routes(session.apiBase)) {
                is ApiResult.Success -> {
                    if (outcome.value.ok) {
                        routes = outcome.value.routes
                        if (selectedKey == null ||
                            routes.none { routeKey(it) == selectedKey }
                        ) {
                            selectedKey = routes.firstOrNull()?.let(::routeKey)
                        }
                    } else {
                        error = outcome.value.error ?: "Could not load your route."
                    }
                }
                is ApiResult.Failure -> error = outcome.message
            }
            loading = false
        }
    }

    fun applyAction(route: RouteDto, action: String, stopId: Long? = null) {
        scope.launch {
            busyKey = stopId?.let { "stop-$it" } ?: "route-${routeKey(route)}"
            error = ""
            when (val outcome = vm.api.routeAction(
                session.apiBase,
                route.kind,
                route.id,
                RouteActionRequest(action = action, stopId = stopId),
            )) {
                is ApiResult.Success -> {
                    if (outcome.value.ok) {
                        val updated = outcome.value.route
                        if (updated != null) {
                            routes = routes.map {
                                if (routeKey(it) == routeKey(updated)) updated else it
                            }
                        } else {
                            reload()
                        }
                    } else {
                        error = outcome.value.error ?: "Could not update the route."
                    }
                }
                is ApiResult.Failure -> error = outcome.message
            }
            busyKey = null
        }
    }

    fun shareCurrentLocation() {
        val location = currentLastKnownLocation(context)
        if (location != null) {
            vm.shareLocation(
                latitude = location.latitude,
                longitude = location.longitude,
                accuracy = location.accuracy.toDouble(),
            )
        } else {
            vm.emitMessage("No GPS fix yet. Move to an open area and tap again.")
        }
    }

    val locationPermissionLauncher = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.RequestMultiplePermissions(),
    ) { grants ->
        if (grants.values.any { it }) shareCurrentLocation()
        else vm.emitMessage("Location permission is needed to share your position.")
    }

    LaunchedEffect(session.apiBase) { reload() }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .padding(horizontal = 16.dp, vertical = 12.dp),
    ) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            PageHeader(
                title = "My route",
                subtitle = "Follow your assigned stops in order",
                modifier = Modifier.weight(1f),
            )
            OutlinedButton(onClick = {
                val fine = ContextCompat.checkSelfPermission(
                    context, Manifest.permission.ACCESS_FINE_LOCATION,
                ) == PackageManager.PERMISSION_GRANTED
                val coarse = ContextCompat.checkSelfPermission(
                    context, Manifest.permission.ACCESS_COARSE_LOCATION,
                ) == PackageManager.PERMISSION_GRANTED
                if (fine || coarse) {
                    shareCurrentLocation()
                } else {
                    locationPermissionLauncher.launch(
                        arrayOf(
                            Manifest.permission.ACCESS_FINE_LOCATION,
                            Manifest.permission.ACCESS_COARSE_LOCATION,
                        ),
                    )
                }
            }) { Text("Share my position") }
            Spacer(Modifier.padding(horizontal = 3.dp))
            TextButton(onClick = { reload() }, enabled = !loading) {
                Text("Refresh")
            }
        }
        if (error.isNotBlank()) {
            Text(
                error,
                color = MaterialTheme.colorScheme.error,
                modifier = Modifier.padding(vertical = 6.dp),
            )
        }
        if (loading) {
            Spacer(Modifier.height(28.dp))
            CircularProgressIndicator(modifier = Modifier.align(Alignment.CenterHorizontally))
            return@Column
        }
        if (routes.isEmpty()) {
            Text(
                "No route is assigned to you right now. Routes and delivery trips planned by the office will appear here.",
                modifier = Modifier.padding(top = 20.dp),
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            return@Column
        }
        if (routes.size > 1) {
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .horizontalScroll(rememberScrollState())
                    .padding(vertical = 6.dp),
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                routes.forEach { route ->
                    FilterChip(
                        selected = selectedKey == routeKey(route),
                        onClick = { selectedKey = routeKey(route) },
                        label = {
                            Text("${route.name} · ${routeStateLabel(route.state)}")
                        },
                    )
                }
            }
        }
        val route = routes.firstOrNull { routeKey(it) == selectedKey } ?: routes.first()
        Column(
            modifier = Modifier
                .weight(1f)
                .verticalScroll(rememberScrollState()),
            verticalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            RouteSummaryCard(
                route = route,
                busy = busyKey == "route-${routeKey(route)}",
                onAction = { action -> applyAction(route, action) },
            )
            val nextStopId = route.stops
                .filter { it.state == "pending" || it.state == "arrived" }
                .minByOrNull { it.sequence }?.id
            route.stops.sortedWith(
                compareBy<RouteStopDto>({ it.sequence }, { it.id }),
            ).forEach { stop ->
                RouteStopCard(
                    route = route,
                    stop = stop,
                    isNext = stop.id == nextStopId,
                    busy = busyKey == "stop-${stop.id}",
                    onAction = { action -> applyAction(route, action, stop.id) },
                )
            }
            Spacer(Modifier.height(20.dp))
        }
    }
}

@Composable
private fun RouteSummaryCard(
    route: RouteDto,
    busy: Boolean,
    onAction: (String) -> Unit,
) {
    Card(
        modifier = Modifier.fillMaxWidth(),
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface),
    ) {
        Column(
            modifier = Modifier.padding(14.dp),
            verticalArrangement = Arrangement.spacedBy(6.dp),
        ) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    Text(route.name, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold)
                    Text(
                        listOfNotNull(
                            formatServerDate(route.date).takeIf { it.isNotBlank() },
                            route.vehicle.takeIf { it.isNotBlank() }?.let { "Vehicle $it" },
                            route.town.takeIf { it.isNotBlank() },
                            route.company.takeIf { it.isNotBlank() },
                        ).joinToString(" · "),
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
                Text(
                    routeStateLabel(route.state),
                    style = MaterialTheme.typography.labelLarge,
                    color = MaterialTheme.colorScheme.primary,
                    fontWeight = FontWeight.SemiBold,
                )
            }
            Text(
                "${route.completedStops}/${route.totalStops} stop(s) completed" +
                    if (route.currentStopIndex > 0) " · next stop #${route.currentStopIndex}" else "",
                style = MaterialTheme.typography.bodySmall,
                fontWeight = FontWeight.Medium,
            )
            if (route.notes.isNotBlank()) {
                Text(route.notes, style = MaterialTheme.typography.bodySmall)
            }
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                if (route.state in listOf("draft", "planned")) {
                    Button(enabled = !busy, onClick = { onAction("start") }) {
                        Text(if (busy) "Starting…" else "Start route")
                    }
                } else if (route.kind == "plan" && route.state == "in_progress") {
                    OutlinedButton(enabled = !busy, onClick = { onAction("complete") }) {
                        Text("Complete route")
                    }
                } else if (route.kind == "trip" && route.state == "in_progress") {
                    OutlinedButton(enabled = !busy, onClick = { onAction("return") }) {
                        Text("Return to depot")
                    }
                }
            }
        }
    }
}

@Composable
private fun RouteStopCard(
    route: RouteDto,
    stop: RouteStopDto,
    isNext: Boolean,
    busy: Boolean,
    onAction: (String) -> Unit,
) {
    val context = LocalContext.current
    val cardColor = when {
        isNext -> MaterialTheme.colorScheme.primaryContainer
        stop.state == "completed" -> MaterialTheme.colorScheme.surfaceVariant
        else -> MaterialTheme.colorScheme.surface
    }
    Card(
        modifier = Modifier.fillMaxWidth(),
        colors = CardDefaults.cardColors(containerColor = cardColor),
    ) {
        Column(
            modifier = Modifier.padding(14.dp),
            verticalArrangement = Arrangement.spacedBy(6.dp),
        ) {
            Row(verticalAlignment = Alignment.Top) {
                Column(Modifier.weight(1f)) {
                    Text(
                        "#${stop.sequence}${if (isNext) " · NEXT STOP" else ""}",
                        style = MaterialTheme.typography.labelSmall,
                        color = MaterialTheme.colorScheme.primary,
                        fontWeight = FontWeight.Bold,
                    )
                    Text(stop.customer, style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.Bold)
                }
                Text(
                    stopStateLabel(stop.state),
                    style = MaterialTheme.typography.labelMedium,
                    fontWeight = FontWeight.SemiBold,
                )
            }
            if (stop.address.isNotBlank()) Text(stop.address)
            if (stop.contactName.isNotBlank()) {
                Text(
                    "Contact: ${stop.contactName}" +
                        if (stop.contactPhone.isNotBlank()) " · ${stop.contactPhone}" else "",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
            if (!stop.plannedTime.isNullOrBlank()) {
                Text(
                    "Planned ${formatServerDate(stop.plannedTime)}",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
            if (stop.notes.isNotBlank()) {
                Text(stop.notes, style = MaterialTheme.typography.bodySmall)
            }
            Row(
                modifier = Modifier.horizontalScroll(rememberScrollState()),
                horizontalArrangement = Arrangement.spacedBy(8.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                if (stop.address.isNotBlank() || stop.latitude != 0.0 || stop.longitude != 0.0) {
                    OutlinedButton(onClick = { openStopNavigation(context, stop) }) {
                        Text("Navigate")
                    }
                }
                if (stop.contactPhone.isNotBlank()) {
                    OutlinedButton(onClick = { openDialer(context, stop.contactPhone) }) {
                        Text("Call")
                    }
                }
                if (route.kind == "plan") {
                    when (stop.state) {
                        "pending" -> {
                            Button(enabled = !busy, onClick = { onAction("arrive") }) {
                                Text(if (busy) "Saving…" else "Arrived")
                            }
                            TextButton(enabled = !busy, onClick = { onAction("skip") }) {
                                Text("Skip")
                            }
                        }
                        "arrived" -> {
                            Button(enabled = !busy, onClick = { onAction("complete") }) {
                                Text(if (busy) "Saving…" else "Complete")
                            }
                            TextButton(enabled = !busy, onClick = { onAction("skip") }) {
                                Text("Skip")
                            }
                        }
                    }
                } else if (route.kind == "trip" && stop.pickingId != null) {
                    if (stop.state == "pending") {
                        Button(enabled = !busy, onClick = { onAction("arrive") }) {
                            Text(if (busy) "Starting…" else "Start delivery")
                        }
                    } else if (stop.state == "arrived") {
                        Text(
                            "Delivery in progress — capture POD in the Dispatch tab to complete this stop.",
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.primary,
                            fontWeight = FontWeight.Medium,
                        )
                    }
                }
            }
        }
    }
}

private fun openStopNavigation(context: Context, stop: RouteStopDto) {
    val label = Uri.encode(stop.customer.ifBlank { stop.address })
    val query = Uri.encode(
        listOf(stop.address, stop.customer)
            .filter { it.isNotBlank() }
            .joinToString(", "),
    )
    val geoUri = if (stop.latitude != 0.0 || stop.longitude != 0.0) {
        Uri.parse("geo:${stop.latitude},${stop.longitude}?q=${stop.latitude},${stop.longitude}($label)")
    } else {
        Uri.parse("geo:0,0?q=$query")
    }
    try {
        context.startActivity(
            Intent(Intent.ACTION_VIEW, geoUri).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK),
        )
    } catch (_: Exception) {
        val webQuery = if (stop.latitude != 0.0 || stop.longitude != 0.0) {
            "${stop.latitude},${stop.longitude}"
        } else {
            Uri.encode(
                listOf(stop.address, stop.customer)
                    .filter { it.isNotBlank() }
                    .joinToString(", "),
            )
        }
        try {
            context.startActivity(
                Intent(
                    Intent.ACTION_VIEW,
                    Uri.parse("https://www.google.com/maps/dir/?api=1&destination=$webQuery"),
                ).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK),
            )
        } catch (_: Exception) {
            // No map application or browser available.
        }
    }
}

private fun openDialer(context: Context, phone: String) {
    try {
        context.startActivity(
            Intent(Intent.ACTION_DIAL, Uri.parse("tel:${Uri.encode(phone)}"))
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK),
        )
    } catch (_: Exception) {
        // No dialer available on this device.
    }
}

fun currentLastKnownLocation(context: Context): Location? {
    val manager = context.getSystemService(Context.LOCATION_SERVICE) as? LocationManager
        ?: return null
    var best: Location? = null
    for (provider in listOf(
        LocationManager.GPS_PROVIDER,
        LocationManager.NETWORK_PROVIDER,
        LocationManager.PASSIVE_PROVIDER,
    )) {
        val location = try {
            manager.getLastKnownLocation(provider)
        } catch (_: SecurityException) {
            null
        } catch (_: Exception) {
            null
        }
        if (location != null && (best == null || location.time > best!!.time)) {
            best = location
        }
    }
    return best
}
