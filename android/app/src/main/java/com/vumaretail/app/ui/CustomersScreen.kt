package com.vumaretail.app.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.People
import androidx.compose.material3.Button
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.vumaretail.app.data.api.SessionInfo
import com.vumaretail.app.ui.components.CustomerRow
import com.vumaretail.app.ui.components.EmptyState
import com.vumaretail.app.ui.components.PageHeader
import com.vumaretail.app.ui.components.SearchField

@Composable
fun CustomersScreen(
    vm: AppViewModel,
    expanded: Boolean,
    onOpenCustomer: (Long) -> Unit,
    onQuickLead: (Long) -> Unit = {},
) {
    val customers by vm.customers.collectAsStateWithLifecycle()
    val query by vm.customerQuery.collectAsStateWithLifecycle()
    val onlyOnHold by vm.onlyOnHold.collectAsStateWithLifecycle()
    val onlyOverdue by vm.onlyOverdue.collectAsStateWithLifecycle()
    val customerCount by vm.customerCount.collectAsStateWithLifecycle()

    var selectedId by remember { mutableStateOf<Long?>(null) }
    var showQuickLead by remember { mutableStateOf(false) }

    Column(Modifier.fillMaxSize()) {
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 20.dp, vertical = 12.dp),
        ) {
            PageHeader(
                title = "Customers",
                subtitle = when {
                    customerCount == 0 -> "No offline customers yet"
                    else -> "$customerCount customers offline · showing ${customers.size}"
                },
                action = {
                    Button(onClick = { showQuickLead = true }) {
                        Text("New lead / quote")
                    }
                },
            )
            Spacer(Modifier.height(10.dp))
            SearchField(
                value = query,
                onValueChange = { vm.setCustomerQuery(it) },
                placeholder = "Search name, contact, phone or city",
            )
            Spacer(Modifier.height(8.dp))
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                FilterChip(
                    selected = !onlyOnHold && !onlyOverdue,
                    onClick = {
                        vm.setOnlyOnHold(false)
                        vm.setOnlyOverdue(false)
                    },
                    label = { Text("All") },
                )
                FilterChip(
                    selected = onlyOnHold,
                    onClick = {
                        vm.setOnlyOnHold(!onlyOnHold)
                        vm.setOnlyOverdue(false)
                    },
                    label = { Text("On hold") },
                )
                FilterChip(
                    selected = onlyOverdue,
                    onClick = {
                        vm.setOnlyOverdue(!onlyOverdue)
                        vm.setOnlyOnHold(false)
                    },
                    label = { Text("Overdue") },
                )
            }
        }

        if (expanded) {
            Row(
                modifier = Modifier
                    .fillMaxSize()
                    .padding(start = 20.dp),
            ) {
                CustomerList(
                    customers = customers,
                    selectedId = selectedId,
                    onSelect = { selectedId = it },
                    modifier = Modifier
                        .weight(1f)
                        .fillMaxHeight(),
                )
                HorizontalDivider(
                    modifier = Modifier
                        .fillMaxHeight()
                        .width(1.dp),
                    color = MaterialTheme.colorScheme.outlineVariant,
                )
                Column(
                    modifier = Modifier
                        .weight(1f)
                        .fillMaxHeight()
                        .padding(start = 16.dp, end = 20.dp),
                ) {
                    val id = selectedId
                    if (id == null) {
                        EmptyState(
                            icon = Icons.Default.People,
                            title = "Choose a customer",
                            message = "Select a customer to see credit, invoices and delivery details.",
                        )
                    } else {
                        CustomerDetailContent(
                            vm = vm,
                            customerId = id,
                            onStartOrder = {
                                vm.selectCustomer(id)
                                vm.emitMessage("Customer selected. Add products from the catalogue.")
                            },
                        )
                    }
                }
            }
        } else {
            CustomerList(
                customers = customers,
                selectedId = null,
                onSelect = onOpenCustomer,
                modifier = Modifier.fillMaxSize(),
            )
        }
    }

    if (showQuickLead) {
        QuickLeadDialog(
            onDismiss = { showQuickLead = false },
            onSave = { request ->
                vm.createQuickLead(request) { id ->
                    showQuickLead = false
                    onQuickLead(id)
                }
            },
        )
    }
}

@Composable
private fun CustomerList(
    customers: List<com.vumaretail.app.data.db.CustomerEntity>,
    selectedId: Long?,
    onSelect: (Long) -> Unit,
    modifier: Modifier = Modifier,
) {
    if (customers.isEmpty()) {
        EmptyState(
            icon = Icons.Default.People,
            title = "No customers",
            message = "Sync to download customers, or clear your search filters.",
            modifier = modifier,
        )
        return
    }
    LazyColumn(
        modifier = modifier,
        contentPadding = androidx.compose.foundation.layout.PaddingValues(
            start = 20.dp,
            end = 20.dp,
            bottom = 24.dp,
        ),
        verticalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        items(customers, key = { it.id }) { customer ->
            CustomerRow(entity = customer, onClick = { onSelect(customer.id) })
        }
    }
}
