package com.vumaretail.app.ui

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
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Inventory2
import androidx.compose.material3.ExperimentalMaterial3Api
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
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.vumaretail.app.data.api.SessionInfo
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
    val selectedCompany by vm.selectedCompany.collectAsStateWithLifecycle()
    val productCount by vm.productCount.collectAsStateWithLifecycle()

    var selectedProductId by remember { mutableStateOf<Long?>(null) }

    Column(Modifier.fillMaxSize()) {
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 20.dp, vertical = 12.dp),
        ) {
            PageHeader(
                title = "Catalogue",
                subtitle = when {
                    productCount == 0 -> "No offline products yet"
                    else -> "$productCount products offline · showing ${products.size}"
                },
                action = {
                    if (priceLists.isNotEmpty()) {
                        LongSelector(
                            label = "Price list",
                            selectedId = selectedPriceList?.id,
                            options = priceLists.map { it.id to it.name },
                            onSelect = { vm.selectPriceList(it) },
                        )
                    }
                },
            )
            Spacer(Modifier.height(10.dp))
            SearchField(
                value = query,
                onValueChange = { vm.setProductQuery(it) },
                placeholder = "Search name, code or barcode",
            )
            if (categories.isNotEmpty() || departments.isNotEmpty()) {
                Spacer(Modifier.height(8.dp))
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
                    Spacer(Modifier.height(6.dp))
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
                Spacer(Modifier.height(8.dp))
                LongSelector(
                    label = "Stock company",
                    selectedId = selectedCompany?.id,
                    options = companies.map { it.id to it.name },
                    onSelect = { vm.selectCompany(it) },
                )
            }
        }

        if (expanded) {
            Row(
                modifier = Modifier
                    .fillMaxSize()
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
                modifier = Modifier.fillMaxSize(),
            )
        }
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
) {
    val priceList by vm.selectedPriceList.collectAsStateWithLifecycle()
    val company by vm.selectedCompany.collectAsStateWithLifecycle()

    if (products.isEmpty()) {
        EmptyState(
            icon = Icons.Default.Inventory2,
            title = "No products",
            message = "Sync the catalogue, or clear your search filters.",
            actionLabel = if (!session.syncedOnce) "Sync now" else null,
            onAction = if (!session.syncedOnce) ({ vm.syncNow() }) else null,
            modifier = modifier,
        )
        return
    }

    LazyVerticalGrid(
        columns = GridCells.Adaptive(minSize = 190.dp),
        modifier = modifier,
        contentPadding = PaddingValues(start = 20.dp, end = 20.dp, bottom = 24.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
        horizontalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        items(products, key = { it.id }) { entity ->
            ProductGridCard(
                entity = entity,
                session = session,
                companyId = company?.id,
                priceListId = priceList?.id,
                symbol = company?.currencySymbol ?: "R",
                decimals = company?.decimalPlaces ?: 2,
                currencyPosition = company?.currencyPosition ?: "before",
                onClick = { onSelect(entity.id) },
                modifier = if (selectedId == entity.id) {
                    Modifier.padding(2.dp)
                } else {
                    Modifier
                },
            )
        }
    }
}
