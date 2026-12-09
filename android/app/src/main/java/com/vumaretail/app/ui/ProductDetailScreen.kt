package com.vumaretail.app.ui

import androidx.compose.foundation.layout.Arrangement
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
import com.vumaretail.app.data.api.SessionInfo
import com.vumaretail.app.data.priceFor
import com.vumaretail.app.data.stockForCompany
import com.vumaretail.app.data.toProductDto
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
    val cartLines by vm.cartLines.collectAsStateWithLifecycle()

    val product = remember(entity) { entity?.toProductDto() }

    var variantId by remember(product?.id) { mutableStateOf<Long?>(null) }
    var packLineId by remember(product?.id) { mutableStateOf<Long?>(null) }
    var quantity by remember(product?.id) { mutableStateOf(1.0) }

    LaunchedEffect(product?.id) {
        variantId = product?.variants?.firstOrNull()?.id
        packLineId = null
        quantity = 1.0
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
    val priceListId = selectedPriceList?.id
    val price = remember(product.id, priceListId, packLineId, quantity) {
        product.priceFor(priceListId, packLineId, quantity)
    }
    val symbol = selectedCompany?.currencySymbol ?: "R"
    val decimals = selectedCompany?.decimalPlaces ?: 2
    val position = selectedCompany?.currencyPosition ?: "before"
    val stock = remember(product.id, selectedCompany?.id, variant?.id) {
        product.stockForCompany(selectedCompany?.id ?: session.companyId)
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
                            )
                        },
                        enabled = session.canOrder,
                    ) {
                        Text("Add to cart")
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
            SectionTitle("Packs")
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                FilterChip(
                    selected = packLineId == null,
                    onClick = { packLineId = null },
                    label = { Text("Single") },
                )
                product.packs.take(6).forEach { pack ->
                    FilterChip(
                        selected = packLineId == pack.id,
                        onClick = {
                            packLineId = if (packLineId == pack.id) null else pack.id
                        },
                        label = { Text(pack.name, maxLines = 1) },
                    )
                }
            }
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

        val priceRows = product.prices
            .filter { priceListId == null || it.priceListId == priceListId }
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
                label = "Price list",
                selectedId = priceListId,
                options = priceLists.map { it.id to it.name },
                onSelect = { vm.selectPriceList(it) },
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
            LongSelector(
                label = "Stock company",
                selectedId = selectedCompany?.id,
                options = companies.map { it.id to it.name },
                onSelect = { vm.selectCompany(it) },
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
