package com.vumaretail.app.ui

import androidx.activity.compose.BackHandler
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.ExpandLess
import androidx.compose.material.icons.filled.ExpandMore
import androidx.compose.material.icons.filled.Inventory2
import androidx.compose.material.icons.filled.Lock
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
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
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.vumaretail.app.data.api.SessionInfo
import com.vumaretail.app.data.toProductDto
import com.vumaretail.app.ui.components.CompanyScopeSelector
import com.vumaretail.app.ui.components.EmptyState
import com.vumaretail.app.ui.components.LongSelector
import com.vumaretail.app.ui.components.PageHeader
import com.vumaretail.app.ui.components.ProductGridCard
import com.vumaretail.app.ui.components.SearchField

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun CatalogueScreen(
    vm: AppViewModel,
    session: SessionInfo,
    expanded: Boolean,
    onOpenProduct: (Long) -> Unit,
    locked: Boolean = false,
    onEscape: () -> Unit = {},
) {
    val products by vm.products.collectAsStateWithLifecycle()
    val query by vm.productQuery.collectAsStateWithLifecycle()
    val category by vm.category.collectAsStateWithLifecycle()
    val department by vm.department.collectAsStateWithLifecycle()
    val categories by vm.categories.collectAsStateWithLifecycle()
    val departments by vm.departments.collectAsStateWithLifecycle()
    val priceLists by vm.priceLists.collectAsStateWithLifecycle()
    val companies by vm.companies.collectAsStateWithLifecycle()
    val selectedPriceList by vm.selectedPriceList.collectAsStateWithLifecycle()
    val companyScopeIds by vm.companyScopeIds.collectAsStateWithLifecycle()
    val productCount by vm.productCount.collectAsStateWithLifecycle()

    // The top area collapses so products get almost the whole screen.
    var topExpanded by remember { mutableStateOf(false) }
    var selectedProductId by remember { mutableStateOf<Long?>(null) }
    var showUnlock by remember { mutableStateOf(false) }
    var unlockPassword by remember { mutableStateOf("") }
    var unlockError by remember { mutableStateOf("") }

    if (locked) {
        BackHandler {
            showUnlock = true
            unlockPassword = ""
            unlockError = ""
        }
    }

    Column(Modifier.fillMaxSize()) {
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 10.dp, vertical = 4.dp),
        ) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                IconButton(onClick = { topExpanded = !topExpanded }) {
                    Icon(
                        if (topExpanded) Icons.Default.ExpandLess else Icons.Default.ExpandMore,
                        contentDescription = if (topExpanded) "Collapse top section" else "Expand top section",
                    )
                }
                Box(Modifier.weight(1f)) {
                    SearchField(
                        value = query,
                        onValueChange = { vm.setProductQuery(it) },
                        placeholder = "Search name, code or barcode",
                    )
                }
                if (!locked) {
                    IconButton(onClick = { vm.lockForCustomer() }) {
                        Icon(Icons.Default.Lock, contentDescription = "Lock customer screen")
                    }
                } else {
                    Icon(Icons.Default.Lock, contentDescription = "Customer mode locked",
                        tint = MaterialTheme.colorScheme.primary,
                        modifier = Modifier.padding(horizontal = 6.dp))
                }
                OutlinedButton(
                    onClick = {
                        if (locked) {
                            showUnlock = true
                            unlockPassword = ""
                            unlockError = ""
                        } else {
                            onEscape()
                        }
                    },
                    contentPadding = PaddingValues(horizontal = 10.dp, vertical = 6.dp),
                ) {
                    Icon(Icons.Default.Close, contentDescription = null)
                    Text("Escape")
                }
            }

            AnimatedVisibility(visible = topExpanded) {
                Column(Modifier.padding(horizontal = 6.dp, vertical = 4.dp)) {
                    PageHeader(
                        title = "Catalogue",
                        subtitle = when {
                            productCount == 0 -> "No offline products yet"
                            else -> "$productCount products offline · showing ${products.size}"
                        },
                        action = {
                            if (priceLists.isNotEmpty()) {
                                LongSelector(
                                    label = "Default",
                                    selectedId = selectedPriceList?.id,
                                    options = priceLists.map { it.id to it.name },
                                    onSelect = { vm.selectPriceList(it) },
                                )
                            }
                        },
                    )
                    if (categories.isNotEmpty() || departments.isNotEmpty()) {
                        Spacer(Modifier.height(6.dp))
                        if (categories.isNotEmpty()) {
                            LazyRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                item(key = "all-categories") {
                                    FilterChip(
                                        selected = category.isEmpty(),
                                        onClick = { vm.setCategory("") },
                                        label = { Text("All categories") },
                                    )
                                }
                                items(categories, key = { "cat-$it" }) { value ->
                                    FilterChip(
                                        selected = category == value,
                                        onClick = {
                                            vm.setCategory(if (category == value) "" else value)
                                        },
                                        label = { Text(value) },
                                    )
                                }
                            }
                        }
                        if (departments.isNotEmpty()) {
                            Spacer(Modifier.height(4.dp))
                            LazyRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                item(key = "all-departments") {
                                    FilterChip(
                                        selected = department.isEmpty(),
                                        onClick = { vm.setDepartment("") },
                                        label = { Text("All departments") },
                                    )
                                }
                                items(departments, key = { "dep-$it" }) { value ->
                                    FilterChip(
                                        selected = department == value,
                                        onClick = {
                                            vm.setDepartment(if (department == value) "" else value)
                                        },
                                        label = { Text(value) },
                                    )
                                }
                            }
                        }
                    }
                    if (companies.isNotEmpty()) {
                        Spacer(Modifier.height(4.dp))
                        CompanyScopeSelector(
                            label = "Stock company",
                            companies = companies,
                            scopeIds = companyScopeIds,
                            onSelect = { vm.setCompanyScope(it) },
                        )
                    }
                }
            }
        }

        if (locked) {
            // Customer mode: stay on this catalogue and add items directly;
            // only the unlock password can leave.
            ProductGrid(
                vm = vm,
                session = session,
                products = products,
                onSelect = {},
                selectedId = null,
                locked = true,
                onQuickAdd = { entity, mode ->
                    val dto = entity.toProductDto()
                    vm.addToCart(
                        templateId = entity.id,
                        productId = dto?.variants?.firstOrNull()?.id,
                        packLineId = null,
                        quantity = 1.0,
                        priceMode = mode,
                    )
                },
                modifier = Modifier
                    .weight(1f)
                    .fillMaxWidth(),
            )
        } else if (expanded) {
            Row(
                modifier = Modifier
                    .weight(1f)
                    .fillMaxWidth()
                    .padding(start = 20.dp),
            ) {
                Box(Modifier.weight(1f)) {
                    ProductGrid(
                        vm = vm,
                        session = session,
                        products = products,
                        onSelect = { selectedProductId = it },
                        selectedId = selectedProductId,
                        modifier = Modifier.fillMaxSize(),
                    )
                }
                HorizontalDivider(
                    modifier = Modifier
                        .fillMaxHeight()
                        .width(1.dp),
                    color = MaterialTheme.colorScheme.outlineVariant,
                )
                Box(
                    modifier = Modifier
                        .weight(1f)
                        .fillMaxSize()
                        .padding(start = 16.dp, end = 20.dp),
                ) {
                    val id = selectedProductId ?: products.firstOrNull()?.id
                    if (id == null) {
                        EmptyState(
                            icon = Icons.Default.Inventory2,
                            title = "Choose a product",
                            message = "Select a product to see prices, stock and pack options.",
                        )
                    } else {
                        selectedProductId = id
                        ProductDetailContent(
                            vm = vm,
                            session = session,
                            productId = id,
                        )
                    }
                }
            }
        } else {
            ProductGrid(
                vm = vm,
                session = session,
                products = products,
                onSelect = onOpenProduct,
                selectedId = null,
                modifier = Modifier
                    .weight(1f)
                    .fillMaxWidth(),
            )
        }
    }

    if (showUnlock) {
        AlertDialog(
            onDismissRequest = { showUnlock = false },
            title = { Text("Unlock customer screen") },
            text = {
                Column {
                    Text(
                        "Enter the password to leave customer mode.",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                    Spacer(Modifier.height(8.dp))
                    OutlinedTextField(
                        value = unlockPassword,
                        onValueChange = {
                            unlockPassword = it
                            unlockError = ""
                        },
                        singleLine = true,
                        label = { Text("Password") },
                        visualTransformation = PasswordVisualTransformation(),
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.NumberPassword),
                    )
                    if (unlockError.isNotBlank()) {
                        Spacer(Modifier.height(6.dp))
                        Text(
                            unlockError,
                            color = MaterialTheme.colorScheme.error,
                            style = MaterialTheme.typography.bodySmall,
                        )
                    }
                }
            },
            confirmButton = {
                Button(onClick = {
                    if (vm.unlockWithPassword(unlockPassword)) {
                        showUnlock = false
                        unlockPassword = ""
                        unlockError = ""
                    } else {
                        unlockError = "Incorrect password. Customer mode stays locked."
                    }
                }) { Text("Unlock") }
            },
            dismissButton = {
                TextButton(onClick = { showUnlock = false }) { Text("Stay locked") }
            },
        )
    }
}

@Composable
private fun ProductGrid(
    vm: AppViewModel,
    session: SessionInfo,
    products: List<com.vumaretail.app.data.db.ProductEntity>,
    onSelect: (Long) -> Unit,
    selectedId: Long?,
    modifier: Modifier = Modifier,
    locked: Boolean = false,
    onQuickAdd: ((com.vumaretail.app.data.db.ProductEntity, String) -> Unit)? = null,
) {
    val priceList by vm.selectedPriceList.collectAsStateWithLifecycle()
    val company by vm.selectedCompany.collectAsStateWithLifecycle()
    val companyScope by vm.companyScopeIds.collectAsStateWithLifecycle()
    val allCompanies by vm.companies.collectAsStateWithLifecycle()
    val priceLists by vm.priceLists.collectAsStateWithLifecycle()

    val accountList = priceLists.firstOrNull {
        it.code.equals("account", true) || it.name.contains("account", true)
    } ?: priceList
    val codList = priceLists.firstOrNull {
        it.code.equals("cod", true) || it.code.equals("cash", true) ||
            it.name.contains("cod", true) || it.name.contains("cash", true)
    }
    val accountPriceListId = accountList?.id ?: priceList?.id
    val cashPriceListId = codList?.id?.takeIf { it != accountPriceListId }

    if (products.isEmpty()) {
        EmptyState(
            icon = Icons.Default.Inventory2,
            title = "No products",
            message = if (session.syncedOnce && companyScope.size == 1 &&
                allCompanies.size > 1
            ) {
                "Nothing in ${company?.name ?: "this company"} matches. " +
                    "Switch the company selector to Both Companies to search " +
                    "the other company's goods."
            } else {
                "Sync the catalogue, or clear your search filters."
            },
            actionLabel = if (!session.syncedOnce) "Sync now" else null,
            onAction = if (!session.syncedOnce) ({ vm.syncNow() }) else null,
            modifier = modifier,
        )
        return
    }

    LazyVerticalGrid(
        columns = GridCells.Adaptive(minSize = 190.dp),
        modifier = modifier,
        contentPadding = PaddingValues(start = 14.dp, end = 14.dp, bottom = 24.dp, top = 4.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
        horizontalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        items(products, key = { it.id }) { entity ->
            ProductGridCard(
                entity = entity,
                session = session,
                companyScope = companyScope,
                priceListId = priceList?.id,
                accountPriceListId = accountPriceListId,
                cashPriceListId = cashPriceListId,
                symbol = company?.currencySymbol ?: "R",
                decimals = company?.decimalPlaces ?: 2,
                currencyPosition = company?.currencyPosition ?: "before",
                onClick = { if (!locked) onSelect(entity.id) },
                showPaymentActions = locked && onQuickAdd != null,
                onAddAccount = if (locked && onQuickAdd != null) {
                    { onQuickAdd(entity, "account") }
                } else {
                    null
                },
                onAddCash = if (locked && onQuickAdd != null) {
                    { onQuickAdd(entity, "cod") }
                } else {
                    null
                },
                modifier = if (selectedId == entity.id) {
                    Modifier.padding(2.dp)
                } else {
                    Modifier
                },
            )
        }
    }
}
