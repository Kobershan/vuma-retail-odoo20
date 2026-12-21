package com.vumaretail.app.ui

import android.content.Context
import android.content.Intent
import android.net.Uri
import android.webkit.WebView
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.FilterChip
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import com.vumaretail.app.data.RouteDto
import com.vumaretail.app.data.TrackerUserDto
import com.vumaretail.app.data.api.ApiResult
import com.vumaretail.app.data.api.SessionInfo
import com.vumaretail.app.ui.components.PageHeader
import com.vumaretail.app.ui.components.formatQuantity
import com.vumaretail.app.ui.components.formatServerDate
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import java.util.Locale

private fun trackerMapUrl(user: TrackerUserDto): String? {
    if (!user.hasLocation) return null
    val lat = user.latitude
    val lon = user.longitude
    if (lat == 0.0 && lon == 0.0) return null
    val pad = 0.04
    val bbox = listOf(lon - pad, lat - pad, lon + pad, lat + pad)
        .joinToString(",") { String.format(Locale.US, "%.6f", it) }
    return "https://www.openstreetmap.org/export/embed.html?bbox=" +
        Uri.encode(bbox) +
        "&layer=mapnik&marker=" +
        Uri.encode(String.format(Locale.US, "%.6f,%.6f", lat, lon))
}

private fun trackerAge(user: TrackerUserDto): String {
    if (!user.hasLocation) return "No GPS position yet"
    val mins = user.ageMinutes ?: return "Last seen"
    return when {
        mins < 1.0 -> "Just now"
        mins < 60.0 -> "${mins.toInt()} min ago"
        mins < 24 * 60 -> String.format(Locale.US, "%.1f hr ago", mins / 60.0)
        else -> "${(mins / (24 * 60)).toInt()} day(s) ago"
    }
}

private fun trackerTimestamp(raw: String?): String {
    if (raw.isNullOrBlank()) return "Never"
    return raw.replace('T', ' ').take(19).trim()
}

private fun openTrackerMap(context: Context, user: TrackerUserDto) {
    if (!user.hasLocation) return
    val uri = Uri.parse("geo:${user.latitude},${user.longitude}?q=${user.latitude},${user.longitude}")
    try {
        context.startActivity(
            Intent(Intent.ACTION_VIEW, uri).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK),
        )
    } catch (_: Exception) {
        try {
            context.startActivity(
                Intent(
                    Intent.ACTION_VIEW,
                    Uri.parse(
                        "https://www.openstreetmap.org/?mlat=${user.latitude}&mlon=${user.longitude}" +
                            "#map=16/${user.latitude}/${user.longitude}",
                    ),
                ).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK),
            )
        } catch (_: Exception) {
            // No map/browser available.
        }
    }
}

@Composable
fun OfficeVehicleTrackerScreen(
    vm: AppViewModel,
    session: SessionInfo,
) {
    val scope = rememberCoroutineScope()
    var loading by remember { mutableStateOf(true) }
    var refreshing by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf("") }
    var users by remember { mutableStateOf<List<TrackerUserDto>>(emptyList()) }
    var selectedId by remember { mutableStateOf<Long?>(null) }
    var generatedAt by remember { mutableStateOf<String?>(null) }
    var loadedOnce by remember { mutableStateOf(false) }

    suspend fun fetch(showLoading: Boolean) {
        if (showLoading) loading = true else refreshing = true
        when (val outcome = vm.api.officeTracker(session.apiBase)) {
            is ApiResult.Success -> {
                if (outcome.value.ok) {
                    users = outcome.value.users
                    generatedAt = outcome.value.generatedAt
                    error = ""
                    if (selectedId == null || users.none { it.id == selectedId }) {
                        selectedId = users.firstOrNull { it.hasLocation }?.id
                            ?: users.firstOrNull()?.id
                    }
                    loadedOnce = true
                } else {
                    error = outcome.value.error ?: "Could not load the vehicle tracker."
                }
            }
            is ApiResult.Failure -> error = outcome.message
        }
        loading = false
        refreshing = false
    }

    LaunchedEffect(session.apiBase) {
        while (true) {
            fetch(showLoading = !loadedOnce)
            delay(30_000)
        }
    }

    val selected = users.firstOrNull { it.id == selectedId }
    val located = users.count { it.hasLocation }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .padding(horizontal = 16.dp, vertical = 10.dp),
    ) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            PageHeader(
                title = "Vehicle Tracker",
                subtitle = "$located located · ${users.size} on active routes" +
                    if (refreshing) " · refreshing…" else "",
                modifier = Modifier.weight(1f),
            )
            OutlinedButton(
                enabled = !loading && !refreshing,
                onClick = { scope.launch { fetch(showLoading = false) } },
            ) { Text("Refresh") }
        }
        if (error.isNotBlank()) {
            Text(
                error,
                color = MaterialTheme.colorScheme.error,
                modifier = Modifier.padding(vertical = 6.dp),
            )
        }
        if (loading && users.isEmpty()) {
            Spacer(Modifier.height(28.dp))
            CircularProgressIndicator(modifier = Modifier.align(Alignment.CenterHorizontally))
            return@Column
        }
        if (users.isEmpty()) {
            Text(
                "No drivers or representatives have a live position or active route yet. " +
                    "Drivers and reps appear here once their app shares a location.",
                modifier = Modifier.padding(top = 22.dp),
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            return@Column
        }

        BoxWithConstraints(Modifier.weight(1f).fillMaxWidth()) {
            val wide = maxWidth >= 760.dp
            if (wide) {
                Row(
                    modifier = Modifier.fillMaxSize(),
                    horizontalArrangement = Arrangement.spacedBy(12.dp),
                ) {
                    Column(
                        modifier = Modifier
                            .weight(0.38f)
                            .fillMaxSize()
                            .verticalScroll(rememberScrollState()),
                        verticalArrangement = Arrangement.spacedBy(8.dp),
                    ) {
                        users.forEach { user ->
                            TrackerUserCard(
                                user = user,
                                selected = selectedId == user.id,
                                onClick = { selectedId = user.id },
                            )
                        }
                        Spacer(Modifier.height(16.dp))
                    }
                    Column(
                        modifier = Modifier
                            .weight(0.62f)
                            .fillMaxSize()
                            .verticalScroll(rememberScrollState()),
                    ) {
                        if (selected != null) {
                            TrackerDetail(user = selected)
                        } else {
                            Text("Select a driver or representative.", color = MaterialTheme.colorScheme.onSurfaceVariant)
                        }
                        Spacer(Modifier.height(16.dp))
                    }
                }
            } else {
                Column(
                    modifier = Modifier
                        .fillMaxSize()
                        .verticalScroll(rememberScrollState()),
                    verticalArrangement = Arrangement.spacedBy(10.dp),
                ) {
                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .horizontalScroll(rememberScrollState()),
                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                    ) {
                        users.forEach { user ->
                            FilterChip(
                                selected = selectedId == user.id,
                                onClick = { selectedId = user.id },
                                label = { Text(user.name) },
                            )
                        }
                    }
                    if (selected != null) TrackerDetail(user = selected)
                    Spacer(Modifier.height(16.dp))
                }
            }
        }
        if (generatedAt != null) {
            Text(
                "Updated ${trackerTimestamp(generatedAt)} · auto-refreshes every 30 seconds",
                style = MaterialTheme.typography.labelSmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                modifier = Modifier.padding(top = 4.dp),
            )
        }
    }
}

@Composable
private fun TrackerUserCard(
    user: TrackerUserDto,
    selected: Boolean,
    onClick: () -> Unit,
) {
    Card(
        onClick = onClick,
        modifier = Modifier.fillMaxWidth(),
        colors = CardDefaults.cardColors(
            containerColor = if (selected) {
                MaterialTheme.colorScheme.primaryContainer
            } else {
                MaterialTheme.colorScheme.surface
            },
        ),
    ) {
        Column(
            modifier = Modifier.padding(12.dp),
            verticalArrangement = Arrangement.spacedBy(4.dp),
        ) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    Text(user.name, fontWeight = FontWeight.SemiBold)
                    Text(
                        user.roleLabel.ifBlank { user.role },
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
                Text(
                    if (user.hasLocation) trackerAge(user) else "No GPS",
                    style = MaterialTheme.typography.labelSmall,
                    fontWeight = FontWeight.Medium,
                    color = if (user.hasLocation && (user.ageMinutes ?: 999.0) <= 30.0) {
                        MaterialTheme.colorScheme.secondary
                    } else {
                        MaterialTheme.colorScheme.onSurfaceVariant
                    },
                )
            }
            if (user.vehicle.isNotBlank()) {
                Text("Vehicle: ${user.vehicle}", style = MaterialTheme.typography.bodySmall)
            }
            if (user.route != null) {
                Text(
                    "${user.route.name} · ${user.route.completedStops}/${user.route.totalStops} stops",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.primary,
                )
            }
            if (user.hasLocation) {
                Text(
                    String.format(Locale.US, "%.5f, %.5f", user.latitude, user.longitude),
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        }
    }
}

@Composable
private fun TrackerDetail(user: TrackerUserDto) {
    val context = LocalContext.current
    val mapUrl = remember(user.latitude, user.longitude, user.hasLocation) {
        trackerMapUrl(user)
    }
    Column(
        modifier = Modifier.fillMaxWidth(),
        verticalArrangement = Arrangement.spacedBy(10.dp),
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
                        Text(
                            user.name,
                            style = MaterialTheme.typography.titleMedium,
                            fontWeight = FontWeight.Bold,
                        )
                        Text(
                            listOfNotNull(
                                user.roleLabel.takeIf { it.isNotBlank() },
                                user.vehicle.takeIf { it.isNotBlank() }?.let { "Vehicle $it" },
                            ).joinToString(" · "),
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                    if (user.hasLocation) {
                        Button(onClick = { openTrackerMap(context, user) }) {
                            Text("Open map")
                        }
                    }
                }
                if (user.hasLocation) {
                    Row(
                        modifier = Modifier.horizontalScroll(rememberScrollState()),
                        horizontalArrangement = Arrangement.spacedBy(14.dp),
                    ) {
                        TrackerStat("Latitude", String.format(Locale.US, "%.5f", user.latitude))
                        TrackerStat("Longitude", String.format(Locale.US, "%.5f", user.longitude))
                        TrackerStat("Accuracy", "${formatQuantity(user.accuracy)} m")
                        TrackerStat("Speed", "${formatQuantity(user.speed)} m/s")
                        TrackerStat("Last update", trackerTimestamp(user.lastSeen))
                    }
                } else {
                    Text(
                        "No GPS position received yet for this person.",
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
            }
        }
        if (mapUrl != null) {
            AndroidView(
                factory = { ctx ->
                    WebView(ctx).apply {
                        settings.javaScriptEnabled = true
                        settings.domStorageEnabled = true
                        setBackgroundColor(android.graphics.Color.TRANSPARENT)
                    }
                },
                update = { webView ->
                    if (webView.url != mapUrl) webView.loadUrl(mapUrl)
                },
                modifier = Modifier
                    .fillMaxWidth()
                    .height(280.dp)
                    .clip(RoundedCornerShape(12.dp)),
            )
        }
        val route = user.route
        if (route != null) {
            Card(
                modifier = Modifier.fillMaxWidth(),
                colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface),
            ) {
                Column(
                    modifier = Modifier.padding(14.dp),
                    verticalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Column(Modifier.weight(1f)) {
                            Text(route.name, style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.Bold)
                            Text(
                                "${route.completedStops}/${route.totalStops} stops complete · ${route.state.replace('_', ' ')}",
                                style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                        }
                    }
                    route.stops.sortedWith(
                        compareBy({ it.sequence }, { it.id }),
                    ).forEach { stop ->
                        Card(
                            modifier = Modifier.fillMaxWidth(),
                            colors = CardDefaults.cardColors(
                                containerColor = MaterialTheme.colorScheme.surfaceVariant,
                            ),
                        ) {
                            Column(
                                modifier = Modifier.padding(10.dp),
                                verticalArrangement = Arrangement.spacedBy(3.dp),
                            ) {
                                Row(verticalAlignment = Alignment.CenterVertically) {
                                    Text(
                                        "#${stop.sequence} ${stop.customer}",
                                        fontWeight = FontWeight.SemiBold,
                                        modifier = Modifier.weight(1f),
                                    )
                                    Text(
                                        stop.state.replaceFirstChar { it.uppercase() },
                                        style = MaterialTheme.typography.labelSmall,
                                        color = when (stop.state) {
                                            "completed" -> MaterialTheme.colorScheme.secondary
                                            "arrived" -> MaterialTheme.colorScheme.tertiary
                                            else -> MaterialTheme.colorScheme.onSurfaceVariant
                                        },
                                        fontWeight = FontWeight.Medium,
                                    )
                                }
                                if (stop.address.isNotBlank()) {
                                    Text(stop.address, style = MaterialTheme.typography.bodySmall)
                                }
                                val contact = listOf(stop.contactName, stop.contactPhone)
                                    .filter { it.isNotBlank() }.joinToString(" · ")
                                if (contact.isNotBlank()) {
                                    Text(
                                        contact,
                                        style = MaterialTheme.typography.bodySmall,
                                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                                    )
                                }
                                if (!stop.plannedTime.isNullOrBlank()) {
                                    val rawPlanned = stop.plannedTime.replace('T', ' ')
                                    val plannedDate = formatServerDate(rawPlanned)
                                    val plannedClock = rawPlanned
                                        .substringAfter(' ', "")
                                        .take(5)
                                    Text(
                                        "Planned $plannedDate" +
                                            if (plannedClock.length == 5) " $plannedClock" else "",
                                        style = MaterialTheme.typography.bodySmall,
                                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                                    )
                                }
                                if (stop.notes.isNotBlank()) {
                                    Text(stop.notes, style = MaterialTheme.typography.bodySmall)
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun TrackerStat(label: String, value: String) {
    Column {
        Text(
            label.uppercase(Locale.US),
            style = MaterialTheme.typography.labelSmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
        Text(value, style = MaterialTheme.typography.bodyMedium, fontWeight = FontWeight.SemiBold)
    }
}
