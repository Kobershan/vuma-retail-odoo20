package com.vumaretail.app.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.Inventory2
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.vumaretail.app.AppRole
import com.vumaretail.app.data.ProductDto
import com.vumaretail.app.data.api.SessionInfo
import com.vumaretail.app.data.canSeeCostAndMarkup
import com.vumaretail.app.data.priceFor
import com.vumaretail.app.data.stockForScope
import com.vumaretail.app.data.toProductDto
import com.vumaretail.app.data.visiblePrices
import com.vumaretail.app.ui.components.CompanyScopeSelector
import com.vumaretail.app.ui.components.EmptyState
import com.vumaretail.app.ui.components.KeyValue
import com.vumaretail.app.ui.components.LongSelector
import com.vumaretail.app.ui.components.PageHeader
import com.vumaretail.app.ui.components.ProductThumb
import com.vumaretail.app.ui.components.QuantityStepper
import com.vumaretail.app.ui.components.StockLabel
import com.vumaretail.app.ui.components.formatMoney
import com.vumaretail.app.ui.components.formatQuantity
import com.vumaretail.app.ui.theme.VumaGreen
import java.util.Locale

@Composable
fun ProductDetailScreen(
    vm: AppViewModel,
    session: SessionInfo,
    productId: Long,
    onBack: () -> Unit,
) {
    Column(Modifier.fillMaxSize()) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .padding(start = 6.dp, top = 6.dp, end = 20.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            IconButton(onClick = onBack) {
                Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "Back")
            }
            PageHeader(title = "Product")
        }
        ProductDetailContent(
            vm = vm,
            session = session,
            productId = productId,
            modifier = Modifier
                .weight(1f)
                .fillMaxWidth(),
        )
    }
}

/**
 * Shared product body: used by the single pane route and by the tablet
 * master-detail pane inside the catalogue.
 */
@Composable
fun ProductDetailContent(
    vm: AppViewModel,
    session: SessionInfo,
    productId: Long,
    modifier: Modifier = Modifier,
) {
    val entity by vm.product(productId).collectAsStateWithLifecycle(initialValue = null)
    val priceLists by vm.priceLists.collectAsStateWithLifecycle()
    val companies by vm.companies.collectAsStateWithLifecycle()
    val selectedPriceList by vm.selectedPriceList.collectAsStateWithLifecycle()
    val selectedCompany by vm.selectedCompany.collectAsStateWithLifecycle()
    val companyScopeIds by vm.companyScopeIds.collectAsStateWithLifecycle()
    val cartLines by vm.cartLines.collectAsStateWithLifecycle()

    val product = remember(entity) { entity?.toProductDto() }

    var variantId by remember(product?.id) { mutableStateOf<Long?>(null) }
    var packLineId by remember(product?.id) { mutableStateOf<Long?>(null) }
    var quantity by remember(product?.id) { mutableStateOf(1.0) }
    var priceMode by remember(product?.id) { mutableStateOf("account") }

    LaunchedEffect(product?.id) {
        variantId = product?.variants?.firstOrNull()?.id
        packLineId = null
        quantity = 1.0
        priceMode = "account"
    }

    if (entity == null || product == null) {
        EmptyState(
            icon = Icons.Default.Inventory2,
            title = "Product not available",
            message = "Sync the catalogue to download this product for offline use.",
            actionLabel = if (!session.syncedOnce) "Sync now" else null,
            onAction = if (!session.syncedOnce) ({ vm.syncNow() }) else null,
            modifier = modifier,
        )
        return
    }

    val variant = product.variants.firstOrNull { it.id == variantId }
        ?: product.variants.firstOrNull()
    val globalListId = selectedPriceList?.id
    val accountList = priceLists.firstOrNull {
        it.code.equals("account", ignoreCase = true) ||
            it.name.contains("account", ignoreCase = true)
    }
    val codList = priceLists.firstOrNull {
        it.code.equals("cod", ignoreCase = true) ||
            it.code.equals("cash", ignoreCase = true) ||
            it.name.contains("cod", ignoreCase = true) ||
            it.name.contains("cash", ignoreCase = true)
    }
    val accountListId = accountList?.id ?: globalListId
    val codListId = codList?.id ?: globalListId
    val accountPrice = remember(product.id, accountListId, packLineId, quantity) {
        product.priceFor(accountListId, packLineId, quantity)
    }
    val codPrice = remember(product.id, codListId, packLineId, quantity) {
        product.priceFor(codListId, packLineId, quantity)
    }
    val price = if (priceMode == "cod") codPrice else accountPrice
    val symbol = selectedCompany?.currencySymbol ?: "R"
    val decimals = selectedCompany?.decimalPlaces ?: 2
    val position = selectedCompany?.currencyPosition ?: "before"
    val stock = remember(product.id, companyScopeIds, variant?.id) {
        // Follows the whole scope: on "Both Companies" a rep must see the
        // Trade Rite + Siyaya DC total, not the figure for one of them.
        product.stockForScope(companyScopeIds)
    }
    val inCart = cartLines.filter { it.templateId == product.id }.sumOf { it.quantity }

    Column(
        modifier = modifier
            .verticalScroll(rememberScrollState())
            .padding(horizontal = 20.dp, vertical = 8.dp),
    ) {
        Row {
            ProductThumb(
                product = product,
                session = session,
                modifier = Modifier.size(132.dp),
            )
            Spacer(Modifier.width(16.dp))
            Column(Modifier.weight(1f)) {
                Text(
                    text = product.name,
                    style = MaterialTheme.typography.titleLarge,
                    fontWeight = FontWeight.Bold,
                )
                Spacer(Modifier.height(4.dp))
                Text(
                    text = listOfNotNull(
                        product.code.takeIf { it.isNotBlank() },
                        product.barcode.takeIf { it.isNotBlank() },
                    ).joinToString(" · ").ifBlank { product.uom },
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                val tags = listOfNotNull(
                    product.category.takeIf { it.isNotBlank() },
                    product.department.takeIf { it.isNotBlank() },
                ).joinToString(" · ")
                if (tags.isNotBlank()) {
                    Text(
                        text = tags,
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
                Spacer(Modifier.height(8.dp))
                StockLabel(stock)
                if (inCart > 0.0) {
                    Spacer(Modifier.height(4.dp))
                    Text(
                        text = "${formatQuantity(inCart)} in cart",
                        style = MaterialTheme.typography.labelMedium,
                        color = MaterialTheme.colorScheme.primary,
                        fontWeight = FontWeight.Medium,
                    )
                }
            }
        }

        Spacer(Modifier.height(16.dp))
        Card(
            modifier = Modifier.fillMaxWidth(),
            colors = CardDefaults.cardColors(
                containerColor = MaterialTheme.colorScheme.surface,
            ),
        ) {
            Column(Modifier.padding(16.dp)) {
                Text(
                    text = "Customer chooses how to pay",
                    style = MaterialTheme.typography.titleSmall,
                    fontWeight = FontWeight.SemiBold,
                )
                Spacer(Modifier.height(8.dp))
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(10.dp),
                ) {
                    Column(Modifier.weight(1f)) {
                        Text(
                            text = "Account price",
                            style = MaterialTheme.typography.labelMedium,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                        Text(
                            text = formatMoney(
                                accountPrice.priceIncVat, symbol, decimals, position,
                            ),
                            style = MaterialTheme.typography.titleLarge,
                            fontWeight = FontWeight.Bold,
                        )
                        Text(
                            text = "incl. VAT · ex ${formatMoney(
                                accountPrice.priceExVat, symbol, decimals, position,
                            )}",
                            style = MaterialTheme.typography.labelSmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                    Column(Modifier.weight(1f)) {
                        Text(
                            text = "Cash / COD price",
                            style = MaterialTheme.typography.labelMedium,
                            color = MaterialTheme.colorScheme.primary,
                        )
                        Text(
                            text = formatMoney(
                                codPrice.priceIncVat, symbol, decimals, position,
                            ),
                            style = MaterialTheme.typography.titleLarge,
                            fontWeight = FontWeight.Bold,
                            color = MaterialTheme.colorScheme.primary,
                        )
                        Text(
                            text = "incl. VAT · ex ${formatMoney(
                                codPrice.priceExVat, symbol, decimals, position,
                            )}",
                            style = MaterialTheme.typography.labelSmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                }
                Spacer(Modifier.height(10.dp))
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    FilterChip(
                        selected = priceMode == "account",
                        onClick = { priceMode = "account" },
                        label = { Text("Bill to Account") },
                    )
                    FilterChip(
                        selected = priceMode == "cod",
                        onClick = { priceMode = "cod" },
                        label = { Text("Pay Cash (COD)") },
                    )
                }
                Spacer(Modifier.height(10.dp))
                Text(
                    text = formatMoney(price.priceIncVat, symbol, decimals, position),
                    style = MaterialTheme.typography.headlineMedium,
                    fontWeight = FontWeight.Bold,
                )
                Text(
                    text = "incl. VAT · ex VAT ${formatMoney(price.priceExVat, symbol, decimals, position)}",
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                Text(
                    text = when {
                        price.source.isNotBlank() -> "Price: ${price.source}"
                        else -> ""
                    },
                    style = MaterialTheme.typography.labelMedium,
                    color = MaterialTheme.colorScheme.primary,
                )
                Spacer(Modifier.height(12.dp))
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(12.dp),
                ) {
                    QuantityStepper(
                        value = quantity,
                        onValueChange = { quantity = it },
                        minimum = 1.0,
                    )
                    Button(
                        onClick = {
                            vm.addToCart(
                                templateId = product.id,
                                productId = variant?.id,
                                packLineId = packLineId,
                                quantity = quantity,
                                priceMode = priceMode,
                            )
                        },
                        enabled = session.canOrder,
                    ) {
                        Text(if (priceMode == "cod") "Add COD to cart" else "Add Account to cart")
                    }
                }
                if (!session.canOrder) {
                    Spacer(Modifier.height(6.dp))
                    Text(
                        text = "Your account cannot create quotations.",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.error,
                    )
                }
            }
        }

        if (product.variants.isNotEmpty()) {
            Spacer(Modifier.height(16.dp))
            SectionTitle("Options")
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                product.variants.take(6).forEach { option ->
                    FilterChip(
                        selected = variant?.id == option.id,
                        onClick = { variantId = option.id },
                        label = {
                            Text(
                                text = option.attributes.joinToString(" / ")
                                    .ifBlank { option.name },
                                maxLines = 1,
                            )
                        },
                    )
                }
            }
        }

        if (product.packs.isNotEmpty()) {
            Spacer(Modifier.height(14.dp))
            SectionTitle("Pack Sizes & Pricing")
            val canSeeCost = canSeeCostAndMarkup(
                isManager = session.isManager,
                isRepsApp = AppRole.isReps,
            )
            val packColumns = remember(product.id, canSeeCost) {
                buildPackPricingColumns(product, canSeeCost)
            }
            PackPricingTable(
                columns = packColumns,
                selectedPackId = packLineId,
                onSelectPack = { packLineId = it },
                canSeeCost = canSeeCost,
                symbol = symbol,
                decimals = decimals,
                position = position,
            )
        }

        Spacer(Modifier.height(16.dp))
        SectionTitle("Stock")
        if (product.stock.isEmpty()) {
            Text(
                text = "No stock rows were shared for this product.",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        } else {
            Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                product.stock.forEach { row ->
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.SpaceBetween,
                    ) {
                        Text(row.companyName, style = MaterialTheme.typography.bodyMedium)
                        Text(
                            text = "${formatQuantity(row.quantity)} on hand" +
                                if (row.reserved > 0) " · ${formatQuantity(row.reserved)} reserved" else "",
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                }
            }
            val warehouseRows = variant?.stockByWarehouse.orEmpty()
            if (warehouseRows.isNotEmpty()) {
                Spacer(Modifier.height(10.dp))
                Text(
                    text = "By warehouse",
                    style = MaterialTheme.typography.labelMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                Spacer(Modifier.height(4.dp))
                Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    warehouseRows.forEach { row ->
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.SpaceBetween,
                        ) {
                            Text(
                                text = row.warehouseName,
                                style = MaterialTheme.typography.bodyMedium,
                            )
                            Text(
                                text = formatQuantity(row.quantity),
                                style = MaterialTheme.typography.bodySmall,
                                color = if (row.quantity > 0) {
                                    VumaGreen
                                } else {
                                    MaterialTheme.colorScheme.onSurfaceVariant
                                },
                                fontWeight = FontWeight.Medium,
                            )
                        }
                    }
                }
            }
        }

        val activePriceListId = if (priceMode == "cod") codListId else accountListId
        val priceRows = product.visiblePrices
            .filter { activePriceListId == null || it.priceListId == activePriceListId }
            .sortedBy { it.minQty }
        if (priceRows.isNotEmpty()) {
            Spacer(Modifier.height(16.dp))
            SectionTitle("Price breaks")
            Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                priceRows.take(8).forEach { row ->
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.SpaceBetween,
                    ) {
                        Text(
                            text = "From ${formatQuantity(row.minQty)}",
                            style = MaterialTheme.typography.bodyMedium,
                        )
                        Text(
                            text = formatMoney(row.priceIncVat, symbol, decimals, position),
                            style = MaterialTheme.typography.bodyMedium,
                            fontWeight = FontWeight.SemiBold,
                        )
                    }
                }
            }
        }

        Spacer(Modifier.height(16.dp))
        SectionTitle("Price list")
        if (priceLists.isNotEmpty()) {
            LongSelector(
                label = "Default price list",
                selectedId = selectedPriceList?.id,
                options = priceLists.map { it.id to it.name },
                onSelect = { id ->
                    vm.selectPriceList(id)
                    val picked = priceLists.firstOrNull { it.id == id }
                    priceMode = if (picked?.code.equals("cod", true) == true ||
                        picked?.name?.contains("cod", true) == true ||
                        picked?.name?.contains("cash", true) == true
                    ) {
                        "cod"
                    } else {
                        "account"
                    }
                },
            )
        } else {
            Text(
                text = "No price lists downloaded yet.",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }

        if (companies.isNotEmpty()) {
            Spacer(Modifier.height(12.dp))
            CompanyScopeSelector(
                label = "Company",
                companies = companies,
                scopeIds = companyScopeIds,
                onSelect = { vm.setCompanyScope(it) },
            )
        }

        if (product.description.isNotBlank()) {
            Spacer(Modifier.height(16.dp))
            SectionTitle("Description")
            Text(
                text = product.description,
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }

        Spacer(Modifier.height(8.dp))
        HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
        Spacer(Modifier.height(8.dp))
        Column {
            KeyValue("Internal reference", product.code)
            KeyValue("Barcode", product.barcode)
            KeyValue("Unit of measure", product.uom)
            KeyValue(
                label = "Tax rate",
                value = String.format(Locale.US, "%.0f%%", product.taxRate * 100.0),
            )
            KeyValue(
                label = "Max discount",
                value = String.format(Locale.US, "%.0f%%", product.maxDiscountPercent),
            )
        }
        Spacer(Modifier.height(24.dp))
    }
}

@Composable
private fun SectionTitle(text: String) {
    Text(
        text = text,
        style = MaterialTheme.typography.titleMedium,
        fontWeight = FontWeight.SemiBold,
        modifier = Modifier.padding(bottom = 8.dp),
    )
}

private data class PackPricingColumn(
    val id: Long?,
    val name: String,
    val sellingExVat: Double,
    val sellingIncVat: Double,
    val vatPercent: Double,
    val currentSellingPrice: Double,
    val landedCost: Double?,
    val grossProfitPercent: Double?,
    val markupPercent: Double?,
    val activate: String,
)

private fun buildPackPricingColumns(
    product: ProductDto,
    canSeeCost: Boolean,
): List<PackPricingColumn> {
    val singleEx = product.priceExVat.takeIf { it > 0.0 } ?: product.listPrice
    val singleInc = product.priceIncVat.takeIf { it > 0.0 }
        ?: (product.listPrice * (1.0 + product.taxRate))
    val single = PackPricingColumn(
        id = null,
        name = "Single",
        sellingExVat = singleEx,
        sellingIncVat = singleInc,
        vatPercent = product.taxRate * 100.0,
        currentSellingPrice = singleInc,
        landedCost = if (canSeeCost) product.landedCost else null,
        grossProfitPercent = if (canSeeCost) product.grossProfitPercent else null,
        markupPercent = if (canSeeCost) product.markupPercent else null,
        activate = "",
    )
    val packs = product.packs.sortedBy { it.sequence }.map { pack ->
        val rate = pack.vatPercent.takeIf { it > 0.0 }
            ?: (product.taxRate * 100.0)
        val ex = pack.sellingExVat.takeIf { it > 0.0 } ?: pack.price
        val inc = pack.sellingIncVat.takeIf { it > 0.0 }
            ?: (ex * (1.0 + rate / 100.0))
        val current = pack.currentSellingPrice.takeIf { it > 0.0 } ?: inc
        PackPricingColumn(
            id = pack.id,
            name = pack.name,
            sellingExVat = ex,
            sellingIncVat = inc,
            vatPercent = rate,
            currentSellingPrice = current,
            landedCost = if (canSeeCost) pack.landedCost else null,
            grossProfitPercent = if (canSeeCost) pack.grossProfitPercent else null,
            markupPercent = if (canSeeCost) pack.markupPercent else null,
            activate = pack.activate,
        )
    }
    return listOf(single) + packs
}

@Composable
private fun PackPricingTable(
    columns: List<PackPricingColumn>,
    selectedPackId: Long?,
    onSelectPack: (Long?) -> Unit,
    canSeeCost: Boolean,
    symbol: String,
    decimals: Int,
    position: String,
) {
    val labelWidth = 176.dp
    val valueWidth = 144.dp
    Card(
        modifier = Modifier.fillMaxWidth(),
        colors = CardDefaults.cardColors(
            containerColor = MaterialTheme.colorScheme.surface,
        ),
    ) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .horizontalScroll(rememberScrollState()),
        ) {
            Column(Modifier.padding(vertical = 4.dp)) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text(
                        text = "Pack Size",
                        style = MaterialTheme.typography.labelMedium,
                        fontWeight = FontWeight.SemiBold,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                        modifier = Modifier.width(labelWidth).padding(10.dp),
                    )
                    columns.forEach { column ->
                        val selected = column.id == selectedPackId
                        Box(
                            modifier = Modifier
                                .width(valueWidth)
                                .background(
                                    if (selected) {
                                        MaterialTheme.colorScheme.primaryContainer
                                    } else {
                                        MaterialTheme.colorScheme.surface
                                    },
                                )
                                .clickable { onSelectPack(column.id) }
                                .padding(horizontal = 10.dp, vertical = 8.dp),
                        ) {
                            Column {
                                Text(
                                    text = column.name,
                                    style = MaterialTheme.typography.labelLarge,
                                    fontWeight = FontWeight.Bold,
                                    color = if (selected) {
                                        MaterialTheme.colorScheme.primary
                                    } else {
                                        MaterialTheme.colorScheme.onSurface
                                    },
                                    maxLines = 1,
                                )
                                Text(
                                    text = if (column.id == null) "Base item" else "Tap to select",
                                    style = MaterialTheme.typography.labelSmall,
                                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                                )
                            }
                        }
                    }
                }
                HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
                if (canSeeCost) {
                    PackPricingRow("Landed Cost (Excl)", columns, labelWidth, valueWidth) { column ->
                        column.landedCost?.let {
                            formatMoney(it, symbol, decimals, position)
                        } ?: "—"
                    }
                    PackPricingRow("Gross Profit %", columns, labelWidth, valueWidth) { column ->
                        column.grossProfitPercent?.let { formatPercent(it) } ?: "—"
                    }
                    PackPricingRow("Markup %", columns, labelWidth, valueWidth) { column ->
                        column.markupPercent?.let { formatPercent(it) } ?: "—"
                    }
                }
                PackPricingRow("New Selling Price (Excl)", columns, labelWidth, valueWidth) { column ->
                    formatMoney(column.sellingExVat, symbol, decimals, position)
                }
                PackPricingRow("VAT %", columns, labelWidth, valueWidth) { column ->
                    formatPercent(column.vatPercent)
                }
                PackPricingRow(
                    label = "New Selling Price (Incl)",
                    columns = columns,
                    labelWidth = labelWidth,
                    valueWidth = valueWidth,
                    bold = true,
                ) { column ->
                    formatMoney(column.sellingIncVat, symbol, decimals, position)
                }
                PackPricingRow("Current Selling Price", columns, labelWidth, valueWidth) { column ->
                    formatMoney(column.currentSellingPrice, symbol, decimals, position)
                }
                if (columns.any { it.activate.isNotBlank() }) {
                    PackPricingRow("Activate", columns, labelWidth, valueWidth) { column ->
                        column.activate
                            .replaceFirstChar { it.uppercase() }
                            .ifBlank { "—" }
                    }
                }
            }
        }
    }
}

@Composable
private fun PackPricingRow(
    label: String,
    columns: List<PackPricingColumn>,
    labelWidth: androidx.compose.ui.unit.Dp,
    valueWidth: androidx.compose.ui.unit.Dp,
    bold: Boolean = false,
    value: (PackPricingColumn) -> String,
) {
    Row(
        modifier = Modifier.fillMaxWidth(),
        verticalAlignment = Alignment.Top,
    ) {
        Text(
            text = label,
            style = MaterialTheme.typography.bodySmall,
            fontWeight = if (bold) FontWeight.SemiBold else FontWeight.Normal,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            modifier = Modifier.width(labelWidth).padding(horizontal = 10.dp, vertical = 7.dp),
        )
        columns.forEach { column ->
            Text(
                text = value(column),
                style = MaterialTheme.typography.bodyMedium,
                fontWeight = if (bold) FontWeight.Bold else FontWeight.Medium,
                maxLines = 1,
                modifier = Modifier.width(valueWidth).padding(horizontal = 10.dp, vertical = 7.dp),
            )
        }
    }
}

private fun formatPercent(value: Double): String =
    String.format(Locale.US, "%.2f%%", value)
