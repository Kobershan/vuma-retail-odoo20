package com.vumaretail.app.ui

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
import androidx.compose.ui.unit.dp
import com.vumaretail.app.data.OfficeCustomerDto
import com.vumaretail.app.data.OfficeRoutePlanRequest
import com.vumaretail.app.data.OfficeRouteStopPayload
import com.vumaretail.app.data.OfficeStaffDto
import com.vumaretail.app.data.RouteDto
import com.vumaretail.app.data.RouteStopDto
import com.vumaretail.app.data.api.ApiResult
import com.vumaretail.app.data.api.SessionInfo
import com.vumaretail.app.ui.components.LongSelector
import com.vumaretail.app.ui.components.PageHeader
import com.vumaretail.app.ui.components.SearchField
import com.vumaretail.app.ui.components.formatServerDate
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import java.time.LocalDate

private data class EditableStop(
    val id: Long? = null,
    val partnerId: Long,
    val name: String,
    val address: String,
    val contactName: String,
    val contactPhone: String,
    val plannedTime: String = "",
    val notes: String = "",
)

private fun routePlanStateLabel(state: String): String = when (state) {
    "draft" -> "Draft"
    "planned" -> "Planned"
    "in_progress" -> "In progress"
    "completed" -> "Completed"
    "cancelled" -> "Cancelled"
    else -> state.replaceFirstChar { it.uppercase() }
}

private fun plannedTimeHhMm(raw: String?): String {
    if (raw.isNullOrBlank()) return ""
    val text = raw.trim()
    val tIndex = text.indexOf('T')
    if (tIndex >= 0 && text.length >= tIndex + 6) {
        return text.substring(tIndex + 1, tIndex + 6)
    }
    val space = text.indexOf(' ')
    if (space >= 0 && text.length >= space + 6) {
        return text.substring(space + 1, space + 6)
    }
    return text.take(5)
}

@Composable
fun OfficeRoutePlannerScreen(
    vm: AppViewModel,
    session: SessionInfo,
) {
    val scope = rememberCoroutineScope()
    var loading by remember { mutableStateOf(true) }
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf("") }
    var plans by remember { mutableStateOf<List<RouteDto>>(emptyList()) }
    var staff by remember { mutableStateOf<List<OfficeStaffDto>>(emptyList()) }
    var editorOpen by remember { mutableStateOf(false) }

    var planId by remember { mutableStateOf<Long?>(null) }
    var planName by remember { mutableStateOf("") }
    var dateText by remember { mutableStateOf(LocalDate.now().toString()) }
    var userId by remember { mutableStateOf<Long?>(null) }
    var role by remember { mutableStateOf("rep") }
    var vehicle by remember { mutableStateOf("") }
    var town by remember { mutableStateOf("") }
    var notes by remember { mutableStateOf("") }
    var stops by remember { mutableStateOf<List<EditableStop>>(emptyList()) }

    var customerQuery by remember { mutableStateOf("") }
    var customers by remember { mutableStateOf<List<OfficeCustomerDto>>(emptyList()) }
    var loadingCustomers by remember { mutableStateOf(false) }
    var formError by remember { mutableStateOf("") }

    fun loadPlans() {
        scope.launch {
            loading = true
            error = ""
            when (val outcome = vm.api.officeRoutePlans(session.apiBase)) {
                is ApiResult.Success -> {
                    if (outcome.value.ok) {
                        plans = outcome.value.plans
                        staff = outcome.value.staff
                    } else {
                        error = outcome.value.error ?: "Could not load route plans."
                    }
                }
                is ApiResult.Failure -> error = outcome.message
            }
            loading = false
        }
    }

    fun openEditor(plan: RouteDto?) {
        planId = plan?.planId ?: plan?.id
        planName = plan?.name.orEmpty()
        dateText = if (plan?.date.isNullOrBlank()) LocalDate.now().toString()
        else formatServerDate(plan.date).let { raw ->
            // Prefer the server ISO date when available.
            plan.date.take(10).takeIf { it.length == 10 && it[4] == '-' && it[7] == '-' }
                ?: raw
        }
        userId = plan?.userId?.takeIf { it > 0L }
            ?: staff.firstOrNull()?.id
        role = plan?.role?.takeIf { it.isNotBlank() }
            ?: staff.firstOrNull()?.role
            ?: "rep"
        vehicle = plan?.vehicle.orEmpty()
        town = plan?.town.orEmpty()
        notes = plan?.notes.orEmpty()
        stops = plan?.stops.orEmpty().sortedWith(
            compareBy<RouteStopDto>({ it.sequence }, { it.id }),
        ).map { stop ->
            EditableStop(
                id = stop.id,
                partnerId = stop.partnerId,
                name = stop.customer,
                address = stop.address,
                contactName = stop.contactName,
                contactPhone = stop.contactPhone,
                plannedTime = plannedTimeHhMm(stop.plannedTime),
                notes = stop.notes,
            )
        }
        customerQuery = ""
        customers = emptyList()
        formError = ""
        editorOpen = true
    }

    LaunchedEffect(session.apiBase) { loadPlans() }

    LaunchedEffect(editorOpen, customerQuery) {
        if (!editorOpen) return@LaunchedEffect
        if (customerQuery.trim().length < 2) {
            customers = emptyList()
            return@LaunchedEffect
        }
        delay(250)
        loadingCustomers = true
        when (val outcome = vm.api.officeCustomers(session.apiBase, customerQuery)) {
            is ApiResult.Success -> {
                if (outcome.value.ok) customers = outcome.value.customers
                else formError = outcome.value.error ?: "Could not search customers."
            }
            is ApiResult.Failure -> formError = outcome.message
        }
        loadingCustomers = false
    }

    fun addCustomerStop(customer: OfficeCustomerDto) {
        if (stops.any { it.partnerId == customer.id }) {
            formError = "${customer.name} is already on this route."
            return
        }
        stops = stops + EditableStop(
            partnerId = customer.id,
            name = customer.name,
            address = customer.address,
            contactName = customer.contactName.ifBlank { customer.name },
            contactPhone = customer.contactPhone.ifBlank { customer.phone },
        )
        formError = ""
    }

    fun savePlan() {
        val selectedUser = userId
        if (dateText.isBlank()) {
            formError = "Enter the route date as YYYY-MM-DD."
            return
        }
        if (selectedUser == null) {
            formError = "Choose the driver or representative."
            return
        }
        if (stops.isEmpty()) {
            formError = "Add at least one customer stop."
            return
        }
        busy = true
        formError = ""
        scope.launch {
            val request = OfficeRoutePlanRequest(
                id = planId,
                date = dateText.trim(),
                userId = selectedUser,
                role = role,
                vehicle = vehicle.trim(),
                town = town.trim(),
                notes = notes.trim(),
                stops = stops.mapIndexed { index, stop ->
                    val time = stop.plannedTime.trim()
                    OfficeRouteStopPayload(
                        id = stop.id,
                        partnerId = stop.partnerId,
                        plannedTime = if (time.isBlank()) null
                        else "${dateText.trim()}T${time.take(5)}:00",
                        notes = stop.notes.trim(),
                    )
                },
            )
            when (val outcome = vm.api.saveOfficeRoutePlan(session.apiBase, request)) {
                is ApiResult.Success -> {
                    if (outcome.value.ok) {
                        val saved = outcome.value.plan
                        if (saved != null) {
                            plans = if (plans.any { it.id == saved.id }) {
                                plans.map { if (it.id == saved.id) saved else it }
                            } else {
                                listOf(saved) + plans
                            }
                        } else {
                            loadPlans()
                        }
                        // Reload so ordering/sequence and server dates are exact.
                        loadPlans()
                        editorOpen = false
                        vm.emitMessage("Route saved.")
                    } else {
                        formError = outcome.value.error ?: "Could not save route."
                    }
                }
                is ApiResult.Failure -> formError = outcome.message
            }
            busy = false
        }
    }

    fun applyPlanAction(plan: RouteDto, action: String) {
        scope.launch {
            busy = true
            error = ""
            when (val outcome = vm.api.officeRoutePlanAction(
                session.apiBase, plan.planId ?: plan.id, action,
            )) {
                is ApiResult.Success -> {
                    if (outcome.value.ok) {
                        val updated = outcome.value.plan
                        if (updated != null) {
                            plans = plans.map { if (it.id == updated.id) updated else it }
                        } else {
                            loadPlans()
                        }
                    } else {
                        error = outcome.value.error ?: "Could not update route."
                    }
                }
                is ApiResult.Failure -> error = outcome.message
            }
            busy = false
        }
    }

    if (editorOpen) {
        Column(
            modifier = Modifier
                .fillMaxSize()
                .verticalScroll(rememberScrollState())
                .padding(horizontal = 16.dp, vertical = 10.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                PageHeader(
                    title = if (planId == null) "New route plan" else "Edit $planName",
                    subtitle = "Build the ordered customer stops for the driver or rep",
                    modifier = Modifier.weight(1f),
                )
                TextButton(enabled = !busy, onClick = { editorOpen = false }) {
                    Text("Cancel")
                }
            }
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedTextField(
                    value = dateText,
                    onValueChange = { dateText = it; formError = "" },
                    label = { Text("Date (YYYY-MM-DD)") },
                    singleLine = true,
                    modifier = Modifier.weight(1f),
                )
                OutlinedTextField(
                    value = vehicle,
                    onValueChange = { vehicle = it },
                    label = { Text("Vehicle") },
                    singleLine = true,
                    modifier = Modifier.weight(1f),
                )
            }
            if (staff.isNotEmpty()) {
                LongSelector(
                    label = "Driver / Rep",
                    selectedId = userId,
                    options = staff.map { user ->
                        user.id to "${user.name} (${user.role})"
                    },
                    onSelect = { selected ->
                        userId = selected
                        staff.firstOrNull { it.id == selected }?.let { role = it.role }
                        formError = ""
                    },
                )
            } else {
                Text("No active staff users found.", color = MaterialTheme.colorScheme.error)
            }
            Row(
                modifier = Modifier.horizontalScroll(rememberScrollState()),
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                FilterChip(
                    selected = role == "rep",
                    onClick = { role = "rep" },
                    label = { Text("Sales Representative") },
                )
                FilterChip(
                    selected = role == "driver",
                    onClick = { role = "driver" },
                    label = { Text("Driver") },
                )
            }
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedTextField(
                    value = town,
                    onValueChange = { town = it },
                    label = { Text("Town / area") },
                    singleLine = true,
                    modifier = Modifier.weight(1f),
                )
                OutlinedTextField(
                    value = notes,
                    onValueChange = { notes = it },
                    label = { Text("Route notes") },
                    singleLine = true,
                    modifier = Modifier.weight(1f),
                )
            }

            Card(
                modifier = Modifier.fillMaxWidth(),
                colors = CardDefaults.cardColors(
                    containerColor = MaterialTheme.colorScheme.surfaceVariant,
                ),
            ) {
                Column(
                    modifier = Modifier.padding(12.dp),
                    verticalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    Text("Add customer stops", fontWeight = FontWeight.SemiBold)
                    SearchField(
                        value = customerQuery,
                        onValueChange = { customerQuery = it; formError = "" },
                        placeholder = "Search customer by name, phone, email, city or VAT",
                    )
                    if (loadingCustomers) {
                        CircularProgressIndicator(Modifier.height(22.dp))
                    }
                    customers.take(12).forEach { customer ->
                        Card(
                            onClick = { addCustomerStop(customer) },
                            modifier = Modifier.fillMaxWidth(),
                        ) {
                            Column(Modifier.padding(10.dp)) {
                                Text(customer.name, fontWeight = FontWeight.SemiBold)
                                val meta = listOfNotNull(
                                    customer.companyName.takeIf { it.isNotBlank() },
                                    customer.address.takeIf { it.isNotBlank() },
                                    customer.contactPhone.takeIf { it.isNotBlank() },
                                ).joinToString(" · ")
                                if (meta.isNotBlank()) {
                                    Text(
                                        meta,
                                        style = MaterialTheme.typography.bodySmall,
                                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                                    )
                                }
                            }
                        }
                    }
                    if (town.isNotBlank()) {
                        OutlinedButton(
                            enabled = !loadingCustomers,
                            onClick = {
                                scope.launch {
                                    loadingCustomers = true
                                    when (val outcome = vm.api.officeCustomers(
                                        session.apiBase, town.trim(),
                                    )) {
                                        is ApiResult.Success -> {
                                            if (outcome.value.ok) {
                                                outcome.value.customers.forEach {
                                                    addCustomerStop(it)
                                                }
                                            } else {
                                                formError = outcome.value.error
                                                    ?: "Could not load customers for the town."
                                            }
                                        }
                                        is ApiResult.Failure -> formError = outcome.message
                                    }
                                    loadingCustomers = false
                                }
                            },
                        ) { Text("Add all customers matching \"${town.trim()}\"") }
                    }
                }
            }

            Text("Route stops (${stops.size})", fontWeight = FontWeight.SemiBold)
            if (stops.isEmpty()) {
                Text(
                    "Search above and tap customers to add them in order.",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
            stops.forEachIndexed { index, stop ->
                Card(
                    modifier = Modifier.fillMaxWidth(),
                    colors = CardDefaults.cardColors(
                        containerColor = MaterialTheme.colorScheme.surface,
                    ),
                ) {
                    Column(
                        modifier = Modifier.padding(12.dp),
                        verticalArrangement = Arrangement.spacedBy(6.dp),
                    ) {
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Text(
                                "#${index + 1} ${stop.name}",
                                fontWeight = FontWeight.SemiBold,
                                modifier = Modifier.weight(1f),
                            )
                            TextButton(
                                enabled = index > 0,
                                onClick = {
                                    val list = stops.toMutableList()
                                    val item = list.removeAt(index)
                                    list.add(index - 1, item)
                                    stops = list
                                },
                            ) { Text("↑") }
                            TextButton(
                                enabled = index < stops.lastIndex,
                                onClick = {
                                    val list = stops.toMutableList()
                                    val item = list.removeAt(index)
                                    list.add(index + 1, item)
                                    stops = list
                                },
                            ) { Text("↓") }
                            TextButton(onClick = {
                                stops = stops.filterIndexed { i, _ -> i != index }
                            }) { Text("Remove") }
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
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            OutlinedTextField(
                                value = stop.plannedTime,
                                onValueChange = { value ->
                                    stops = stops.toMutableList().also { list ->
                                        list[index] = stop.copy(plannedTime = value)
                                    }
                                },
                                label = { Text("Time (HH:MM)") },
                                singleLine = true,
                                modifier = Modifier.weight(1f),
                            )
                            OutlinedTextField(
                                value = stop.notes,
                                onValueChange = { value ->
                                    stops = stops.toMutableList().also { list ->
                                        list[index] = stop.copy(notes = value)
                                    }
                                },
                                label = { Text("Stop notes") },
                                singleLine = true,
                                modifier = Modifier.weight(2f),
                            )
                        }
                    }
                }
            }
            if (formError.isNotBlank()) {
                Text(formError, color = MaterialTheme.colorScheme.error)
            }
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Button(enabled = !busy, onClick = { savePlan() }) {
                    Text(if (busy) "Saving…" else "Save route")
                }
                TextButton(enabled = !busy, onClick = { editorOpen = false }) {
                    Text("Close")
                }
            }
            Spacer(Modifier.height(20.dp))
        }
        return
    }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .padding(horizontal = 16.dp, vertical = 10.dp),
    ) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            PageHeader(
                title = "Route Planner",
                subtitle = "Plan ordered customer routes for drivers and reps",
                modifier = Modifier.weight(1f),
            )
            OutlinedButton(enabled = !loading, onClick = { loadPlans() }) {
                Text("Refresh")
            }
            Spacer(Modifier.padding(horizontal = 3.dp))
            Button(enabled = !loading, onClick = { openEditor(null) }) {
                Text("New route")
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
        if (plans.isEmpty()) {
            Text(
                "No route plans yet. Tap New route to build one for a driver or rep.",
                modifier = Modifier.padding(top = 22.dp),
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            return@Column
        }
        Column(
            modifier = Modifier
                .fillMaxSize()
                .verticalScroll(rememberScrollState()),
            verticalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            plans.forEach { plan ->
                Card(
                    modifier = Modifier.fillMaxWidth(),
                    colors = CardDefaults.cardColors(
                        containerColor = MaterialTheme.colorScheme.surface,
                    ),
                ) {
                    Column(
                        modifier = Modifier.padding(14.dp),
                        verticalArrangement = Arrangement.spacedBy(6.dp),
                    ) {
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Column(Modifier.weight(1f)) {
                                Text(
                                    plan.name,
                                    style = MaterialTheme.typography.titleSmall,
                                    fontWeight = FontWeight.Bold,
                                )
                                Text(
                                    listOfNotNull(
                                        formatServerDate(plan.date).takeIf { it.isNotBlank() },
                                        plan.userName.takeIf { it.isNotBlank() },
                                        plan.role.takeIf { it.isNotBlank() },
                                    ).joinToString(" · "),
                                    style = MaterialTheme.typography.bodySmall,
                                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                                )
                            }
                            Text(
                                routePlanStateLabel(plan.state),
                                style = MaterialTheme.typography.labelLarge,
                                fontWeight = FontWeight.SemiBold,
                                color = MaterialTheme.colorScheme.primary,
                            )
                        }
                        Text(
                            "${plan.completedStops}/${plan.totalStops} stop(s) complete" +
                                if (plan.vehicle.isNotBlank()) " · ${plan.vehicle}" else "" +
                                if (plan.town.isNotBlank()) " · ${plan.town}" else "",
                            style = MaterialTheme.typography.bodySmall,
                        )
                        if (plan.stops.isNotEmpty()) {
                            val preview = plan.stops.sortedBy { it.sequence }.take(4)
                                .joinToString(" → ") { it.customer }
                            Text(
                                preview,
                                style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                        }
                        Row(
                            modifier = Modifier.horizontalScroll(rememberScrollState()),
                            horizontalArrangement = Arrangement.spacedBy(6.dp),
                        ) {
                            OutlinedButton(
                                enabled = !busy,
                                onClick = { openEditor(plan) },
                            ) { Text("Edit") }
                            if (plan.state == "draft") {
                                TextButton(
                                    enabled = !busy,
                                    onClick = { applyPlanAction(plan, "plan") },
                                ) { Text("Mark planned") }
                            }
                            if (plan.state in listOf("draft", "planned")) {
                                TextButton(
                                    enabled = !busy,
                                    onClick = { applyPlanAction(plan, "start") },
                                ) { Text("Start route") }
                            }
                            if (plan.state in listOf("draft", "planned", "in_progress")) {
                                TextButton(
                                    enabled = !busy,
                                    onClick = { applyPlanAction(plan, "complete") },
                                ) { Text("Complete") }
                                TextButton(
                                    enabled = !busy,
                                    onClick = { applyPlanAction(plan, "cancel") },
                                ) { Text("Cancel") }
                            }
                            if (plan.state in listOf("completed", "cancelled")) {
                                TextButton(
                                    enabled = !busy,
                                    onClick = { applyPlanAction(plan, "reset") },
                                ) { Text("Reopen") }
                            }
                        }
                    }
                }
            }
            Spacer(Modifier.height(20.dp))
        }
    }
}
