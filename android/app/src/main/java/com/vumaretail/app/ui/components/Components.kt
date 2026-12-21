package com.vumaretail.app.ui.components

import androidx.compose.foundation.background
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
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.ArrowDropDown
import androidx.compose.material.icons.filled.Image
import androidx.compose.material.icons.filled.Inventory2
import androidx.compose.material.icons.filled.Remove
import androidx.compose.material.icons.filled.Search
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.FilledTonalIconButton
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.painter.ColorPainter
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import coil.compose.AsyncImage
import com.vumaretail.app.data.CustomerDto
import com.vumaretail.app.data.ProductDto
import com.vumaretail.app.data.api.SessionInfo
import com.vumaretail.app.data.availableCredit
import com.vumaretail.app.data.db.CompanyEntity
import com.vumaretail.app.data.db.CustomerEntity
import com.vumaretail.app.data.db.ProductEntity
import com.vumaretail.app.data.overCreditAmount
import com.vumaretail.app.data.priceFor
import com.vumaretail.app.data.stockForScope
import com.vumaretail.app.data.toCustomerDto
import com.vumaretail.app.data.toProductDto
import com.vumaretail.app.ui.theme.VumaGreen
import com.vumaretail.app.ui.theme.VumaNavy
import com.vumaretail.app.ui.theme.VumaOrange
import java.text.NumberFormat
import java.time.Instant
import java.time.LocalDate
import java.time.OffsetDateTime
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.util.Locale

// --------------------------------------------------------------------- format
fun formatMoney(
    value: Double,
    symbol: String = "R",
    decimals: Int = 2,
    position: String = "before",
): String {
    val format = NumberFormat.getNumberInstance(Locale.US).apply {
        minimumFractionDigits = decimals.coerceIn(0, 4)
        maximumFractionDigits = decimals.coerceIn(0, 4)
    }
    val number = format.format(value)
    val resolved = symbol.ifBlank { "R" }
    return if (position == "after") "$number $resolved" else "$resolved $number"
}

fun formatQuantity(value: Double): String =
    if (value % 1.0 == 0.0) value.toLong().toString() else String.format(Locale.US, "%.2f", value)

fun formatSyncAge(epochMillis: Long): String {
    if (epochMillis <= 0L) return "Never"
    val minutes = ((System.currentTimeMillis() - epochMillis) / 60_000L).coerceAtLeast(0L)
    return when {
        minutes < 1 -> "Just now"
        minutes < 60 -> "$minutes min ago"
        minutes < 24 * 60 -> "${minutes / 60} hr ago"
        minutes < 48 * 60 -> "Yesterday"
        else -> Instant.ofEpochMilli(epochMillis)
            .atZone(ZoneId.systemDefault())
            .format(DateTimeFormatter.ofPattern("dd MMM yyyy", Locale.US))
    }
}

fun formatServerDate(raw: String?): String {
    if (raw.isNullOrBlank()) return ""
    val value = raw.trim()
    val date = runCatching { LocalDate.parse(value.take(10)) }.getOrNull()
        ?: runCatching { OffsetDateTime.parse(value).toLocalDate() }.getOrNull()
        ?: return value
    return date.format(DateTimeFormatter.ofPattern("dd MMM yyyy", Locale.US))
}

fun resolveImageUrl(raw: String, session: SessionInfo): String? {
    if (raw.isBlank()) return null
    if (raw.startsWith("http://") || raw.startsWith("https://")) return raw
    val base = session.webBase.ifBlank { session.serverUrl }.trimEnd('/')
    return when {
        raw.startsWith("/") -> {
            val origin = com.vumaretail.app.data.api.SessionStore.originOf(base)
            origin + raw
        }
        else -> "$base/$raw"
    }
}

// ------------------------------------------------------------------ primitives
@Composable
fun PageHeader(
    title: String,
    subtitle: String? = null,
    action: (@Composable () -> Unit)? = null,
    modifier: Modifier = Modifier,
) {
    Row(
        modifier = modifier.fillMaxWidth(),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Column(modifier = Modifier.weight(1f)) {
            Text(
                text = title,
                style = MaterialTheme.typography.headlineSmall,
                fontWeight = FontWeight.Bold,
            )
            if (!subtitle.isNullOrBlank()) {
                Spacer(Modifier.height(2.dp))
                Text(
                    text = subtitle,
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        }
        action?.invoke()
    }
}

@Composable
fun SearchField(
    value: String,
    onValueChange: (String) -> Unit,
    placeholder: String = "Search",
    modifier: Modifier = Modifier,
) {
    OutlinedTextField(
        value = value,
        onValueChange = onValueChange,
        modifier = modifier.fillMaxWidth(),
        singleLine = true,
        shape = RoundedCornerShape(14.dp),
        leadingIcon = { Icon(Icons.Default.Search, contentDescription = null) },
        trailingIcon = {
            if (value.isNotEmpty()) {
                IconButton(onClick = { onValueChange("") }) {
                    Text("×", style = MaterialTheme.typography.titleLarge)
                }
            }
        },
        placeholder = { Text(placeholder) },
    )
}

@Composable
fun StatTile(
    label: String,
    value: String,
    icon: androidx.compose.ui.graphics.vector.ImageVector,
    modifier: Modifier = Modifier,
    tint: Color = MaterialTheme.colorScheme.primary,
) {
    Card(
        modifier = modifier,
        colors = CardDefaults.cardColors(
            containerColor = MaterialTheme.colorScheme.surface,
        ),
    ) {
        Column(Modifier.padding(16.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Box(
                    Modifier
                        .size(38.dp)
                        .clip(RoundedCornerShape(10.dp))
                        .background(tint.copy(alpha = 0.12f)),
                    contentAlignment = Alignment.Center,
                ) {
                    Icon(icon, contentDescription = null, tint = tint, modifier = Modifier.size(21.dp))
                }
                Spacer(Modifier.width(10.dp))
                Text(
                    text = label,
                    style = MaterialTheme.typography.labelLarge,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
            }
            Spacer(Modifier.height(12.dp))
            Text(
                text = value,
                style = MaterialTheme.typography.headlineSmall,
                fontWeight = FontWeight.Bold,
            )
        }
    }
}

@Composable
fun EmptyState(
    icon: androidx.compose.ui.graphics.vector.ImageVector,
    title: String,
    message: String,
    modifier: Modifier = Modifier,
    actionLabel: String? = null,
    onAction: (() -> Unit)? = null,
) {
    Column(
        modifier = modifier
            .fillMaxSize()
            .padding(32.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.Center,
    ) {
        Icon(
            icon,
            contentDescription = null,
            modifier = Modifier.size(56.dp),
            tint = MaterialTheme.colorScheme.onSurfaceVariant.copy(alpha = 0.7f),
        )
        Spacer(Modifier.height(16.dp))
        Text(title, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
        Spacer(Modifier.height(6.dp))
        Text(
            message,
            style = MaterialTheme.typography.bodyMedium,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
        if (actionLabel != null && onAction != null) {
            Spacer(Modifier.height(18.dp))
            Button(onClick = onAction) { Text(actionLabel) }
        }
    }
}

@Composable
fun QuantityStepper(
    value: Double,
    onValueChange: (Double) -> Unit,
    modifier: Modifier = Modifier,
    step: Double = 1.0,
    minimum: Double = 0.0,
) {
    var text by remember(value) { mutableStateOf(formatQuantity(value)) }
    Row(modifier = modifier, verticalAlignment = Alignment.CenterVertically) {
        FilledTonalIconButton(
            onClick = { onValueChange((value - step).coerceAtLeast(minimum)) },
            enabled = value > minimum,
        ) {
            Icon(Icons.Default.Remove, contentDescription = "Decrease")
        }
        OutlinedTextField(
            value = text,
            onValueChange = { newText ->
                text = newText
                newText.replace(',', '.').toDoubleOrNull()?.let { parsed ->
                    if (parsed >= minimum) onValueChange(parsed)
                }
            },
            modifier = Modifier
                .padding(horizontal = 6.dp)
                .width(84.dp),
            singleLine = true,
            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal),
        )
        FilledTonalIconButton(onClick = { onValueChange(value + step) }) {
            Icon(Icons.Default.Add, contentDescription = "Increase")
        }
    }
}

@Composable
fun LongSelector(
    label: String,
    selectedId: Long?,
    options: List<Pair<Long, String>>,
    onSelect: (Long) -> Unit,
    modifier: Modifier = Modifier,
) {
    var expanded by remember { mutableStateOf(false) }
    val selectedLabel = options.firstOrNull { it.first == selectedId }?.second
        ?: options.firstOrNull()?.second
        ?: "None"
    Box(modifier = modifier) {
        OutlinedButton(onClick = { expanded = true }) {
            Text(
                text = "$label: $selectedLabel",
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
            )
            Icon(Icons.Default.ArrowDropDown, contentDescription = null)
        }
        DropdownMenu(expanded = expanded, onDismissRequest = { expanded = false }) {
            options.forEach { (id, name) ->
                DropdownMenuItem(
                    text = { Text(name) },
                    onClick = {
                        expanded = false
                        onSelect(id)
                    },
                )
            }
        }
    }
}

/**
 * The ONE place the tablet chooses the company it is working.
 *
 * A scope of more than one company is offered as a single "Both Companies"
 * entry rather than as two ticked rows, so it is impossible to end up reading
 * "Both Companies" in one place and a single company in another. Id [BOTH_COMPANIES]
 * is used for that entry because no real company can have id 0.
 */
@Composable
fun CompanyScopeSelector(
    companies: List<CompanyEntity>,
    scopeIds: Set<Long>,
    label: String = "Company",
    onSelect: (Set<Long>) -> Unit,
    modifier: Modifier = Modifier,
) {
    if (companies.isEmpty()) return
    val options = buildList {
        if (companies.size > 1) add(BOTH_COMPANIES to "Both Companies")
        addAll(companies.map { it.id to it.name })
    }
    val selectedId = if (scopeIds.size > 1) {
        BOTH_COMPANIES
    } else {
        scopeIds.firstOrNull() ?: companies.first().id
    }
    LongSelector(
        label = label,
        selectedId = selectedId,
        options = options,
        onSelect = { id ->
            onSelect(
                if (id == BOTH_COMPANIES) {
                    companies.map { it.id }.toSet()
                } else {
                    setOf(id)
                },
            )
        },
        modifier = modifier,
    )
}

private const val BOTH_COMPANIES = 0L

// -------------------------------------------------------------------- product
@Composable
fun ProductThumb(
    product: ProductDto,
    session: SessionInfo,
    modifier: Modifier = Modifier,
) {
    val model = resolveImageUrl(product.imageUrl, session)
    Box(
        modifier = modifier
            .clip(RoundedCornerShape(12.dp))
            .background(MaterialTheme.colorScheme.surfaceVariant),
        contentAlignment = Alignment.Center,
    ) {
        if (model != null) {
            AsyncImage(
                model = model,
                contentDescription = product.name,
                contentScale = ContentScale.Crop,
                placeholder = ColorPainter(MaterialTheme.colorScheme.surfaceVariant),
                error = ColorPainter(MaterialTheme.colorScheme.surfaceVariant),
                modifier = Modifier.fillMaxSize(),
            )
        } else {
            Icon(
                Icons.Default.Inventory2,
                contentDescription = null,
                tint = MaterialTheme.colorScheme.onSurfaceVariant,
                modifier = Modifier.size(28.dp),
            )
        }
    }
}

@Composable
fun ProductRow(
    entity: ProductEntity,
    session: SessionInfo,
    companyScope: Set<Long>,
    priceListId: Long?,
    symbol: String,
    decimals: Int,
    currencyPosition: String,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val product = remember(entity.id, entity.payload) { entity.toProductDto() }
    val price = remember(product?.id, priceListId) {
        product?.priceFor(priceListId, null, 1.0)
    }
    val stock = remember(product?.id, companyScope) {
        product?.stockForScope(companyScope) ?: 0.0
    }
    Card(
        modifier = modifier.fillMaxWidth(),
        onClick = onClick,
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface),
    ) {
        Row(Modifier.padding(12.dp), verticalAlignment = Alignment.CenterVertically) {
            if (product != null) {
                ProductThumb(product, session, Modifier.size(64.dp))
            } else {
                Box(
                    Modifier
                        .size(64.dp)
                        .clip(RoundedCornerShape(12.dp))
                        .background(MaterialTheme.colorScheme.surfaceVariant),
                )
            }
            Spacer(Modifier.width(12.dp))
            Column(Modifier.weight(1f)) {
                Text(
                    text = entity.name,
                    style = MaterialTheme.typography.titleSmall,
                    fontWeight = FontWeight.SemiBold,
                    maxLines = 2,
                    overflow = TextOverflow.Ellipsis,
                )
                val meta = listOfNotNull(
                    // On "Both Companies" say whose goods this is, so a rep
                    // can tell the two catalogues apart while searching.
                    product?.companyName?.takeIf {
                        companyScope.size > 1 && it.isNotBlank()
                    },
                    entity.code.takeIf { it.isNotBlank() },
                    entity.category.takeIf { it.isNotBlank() },
                ).joinToString(" · ")
                if (meta.isNotBlank()) {
                    Text(
                        text = meta,
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                    )
                }
                Spacer(Modifier.height(4.dp))
                StockLabel(stock)
            }
            Spacer(Modifier.width(8.dp))
            Column(horizontalAlignment = Alignment.End) {
                Text(
                    text = formatMoney(
                        price?.priceIncVat ?: entity.priceIncVat,
                        symbol,
                        decimals,
                        currencyPosition,
                    ),
                    style = MaterialTheme.typography.titleSmall,
                    fontWeight = FontWeight.Bold,
                )
                Text(
                    text = "ex VAT ${formatMoney(price?.priceExVat ?: entity.priceExVat, symbol, decimals, currencyPosition)}",
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        }
    }
}

@Composable
fun ProductGridCard(
    entity: ProductEntity,
    session: SessionInfo,
    companyScope: Set<Long>,
    priceListId: Long?,
    symbol: String,
    decimals: Int,
    currencyPosition: String,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    accountPriceListId: Long? = priceListId,
    cashPriceListId: Long? = null,
    showPaymentActions: Boolean = false,
    onAddAccount: (() -> Unit)? = null,
    onAddCash: (() -> Unit)? = null,
    accountQuantity: Double = 0.0,
    cashQuantity: Double = 0.0,
    onChangeAccountQuantity: ((Double) -> Unit)? = null,
    onChangeCashQuantity: ((Double) -> Unit)? = null,
) {
    val product = remember(entity.id, entity.payload) { entity.toProductDto() }
    val price = remember(product?.id, priceListId) {
        product?.priceFor(priceListId, null, 1.0)
    }
    val accountPrice = remember(product?.id, accountPriceListId, priceListId) {
        product?.priceFor(accountPriceListId ?: priceListId, null, 1.0)
    }
    val codPrice = remember(product?.id, cashPriceListId, priceListId) {
        product?.priceFor(cashPriceListId ?: priceListId, null, 1.0)
    }
    val stock = remember(product?.id, companyScope) {
        product?.stockForScope(companyScope) ?: 0.0
    }
    val hasCashPriceList = cashPriceListId != null &&
        cashPriceListId != (accountPriceListId ?: priceListId)
    Card(
        modifier = modifier.fillMaxWidth(),
        onClick = onClick,
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface),
    ) {
        Column {
            if (product != null) {
                ProductThumb(
                    product,
                    session,
                    Modifier
                        .fillMaxWidth()
                        .height(120.dp),
                )
            }
            Column(Modifier.padding(12.dp)) {
                Text(
                    text = entity.name,
                    style = MaterialTheme.typography.titleSmall,
                    fontWeight = FontWeight.SemiBold,
                    maxLines = 2,
                    overflow = TextOverflow.Ellipsis,
                )
                if (entity.code.isNotBlank()) {
                    Text(
                        text = entity.code,
                        style = MaterialTheme.typography.labelSmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
                Spacer(Modifier.height(6.dp))
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.Top,
                ) {
                    Column(Modifier.weight(1f)) {
                        Text(
                            text = "Account",
                            style = MaterialTheme.typography.labelSmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                        Text(
                            text = formatMoney(
                                (accountPrice ?: price)?.priceIncVat ?: entity.priceIncVat,
                                symbol,
                                decimals,
                                currencyPosition,
                            ),
                            style = MaterialTheme.typography.titleSmall,
                            fontWeight = FontWeight.Bold,
                        )
                    }
                    if (hasCashPriceList) {
                        Column(horizontalAlignment = Alignment.End) {
                            Text(
                                text = "Cash / COD",
                                style = MaterialTheme.typography.labelSmall,
                                color = MaterialTheme.colorScheme.primary,
                            )
                            Text(
                                text = formatMoney(
                                    codPrice?.priceIncVat ?: entity.priceIncVat,
                                    symbol,
                                    decimals,
                                    currencyPosition,
                                ),
                                style = MaterialTheme.typography.titleSmall,
                                fontWeight = FontWeight.Bold,
                                color = MaterialTheme.colorScheme.primary,
                            )
                        }
                    }
                }
                Text(
                    text = "ex VAT ${formatMoney(
                        (accountPrice ?: price)?.priceExVat ?: entity.priceExVat,
                        symbol,
                        decimals,
                        currencyPosition,
                    )}" + if (hasCashPriceList && codPrice != null) {
                        " · cash ex VAT ${formatMoney(
                            codPrice.priceExVat, symbol, decimals, currencyPosition,
                        )}"
                    } else {
                        ""
                    },
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    maxLines = 2,
                    overflow = TextOverflow.Ellipsis,
                )
                Spacer(Modifier.height(4.dp))
                StockLabel(stock)
                if (showPaymentActions) {
                    Spacer(Modifier.height(8.dp))
                    if (onChangeAccountQuantity != null) {
                        CustomerQuantityRow(
                            label = "Account",
                            quantity = accountQuantity,
                            enabled = session.canOrder,
                            onQuantityChange = onChangeAccountQuantity,
                        )
                        if (hasCashPriceList && onChangeCashQuantity != null) {
                            Spacer(Modifier.height(4.dp))
                            CustomerQuantityRow(
                                label = "Cash / COD",
                                quantity = cashQuantity,
                                enabled = session.canOrder,
                                onQuantityChange = onChangeCashQuantity,
                            )
                        }
                    } else if (onAddAccount != null && onAddCash != null) {
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.spacedBy(6.dp),
                        ) {
                            OutlinedButton(
                                onClick = onAddAccount,
                                enabled = session.canOrder,
                                modifier = Modifier.weight(1f),
                                contentPadding = androidx.compose.foundation.layout.PaddingValues(
                                    horizontal = 4.dp, vertical = 6.dp,
                                ),
                            ) {
                                Text("Account", maxLines = 1, style = MaterialTheme.typography.labelMedium)
                            }
                            Button(
                                onClick = onAddCash,
                                enabled = session.canOrder,
                                modifier = Modifier.weight(1f),
                                contentPadding = androidx.compose.foundation.layout.PaddingValues(
                                    horizontal = 4.dp, vertical = 6.dp,
                                ),
                            ) {
                                Text("Cash", maxLines = 1, style = MaterialTheme.typography.labelMedium)
                            }
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun CustomerQuantityRow(
    label: String,
    quantity: Double,
    enabled: Boolean,
    onQuantityChange: (Double) -> Unit,
) {
    Row(
        modifier = Modifier.fillMaxWidth(),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.SpaceBetween,
    ) {
        Text(
            text = label,
            style = MaterialTheme.typography.labelMedium,
            fontWeight = FontWeight.Medium,
            maxLines = 1,
            overflow = TextOverflow.Ellipsis,
        )
        Row(verticalAlignment = Alignment.CenterVertically) {
            FilledTonalIconButton(
                onClick = { onQuantityChange((quantity - 1.0).coerceAtLeast(0.0)) },
                enabled = enabled && quantity > 0.0,
                modifier = Modifier.size(32.dp),
            ) {
                Icon(
                    Icons.Default.Remove,
                    contentDescription = "Decrease $label quantity",
                    modifier = Modifier.size(16.dp),
                )
            }
            Text(
                text = formatQuantity(quantity),
                modifier = Modifier.padding(horizontal = 6.dp),
                style = MaterialTheme.typography.titleSmall,
                fontWeight = FontWeight.Bold,
            )
            FilledTonalIconButton(
                onClick = { onQuantityChange(quantity + 1.0) },
                enabled = enabled,
                modifier = Modifier.size(32.dp),
            ) {
                Icon(
                    Icons.Default.Add,
                    contentDescription = "Increase $label quantity",
                    modifier = Modifier.size(16.dp),
                )
            }
        }
    }
}

/**
 * Credit limit, available credit and balance. When an on-account estimate is
 * passed, it warns if the estimate is over the limit but never blocks the
 * quote: the customer can pay the difference.
 */
@Composable
fun CreditSummary(
    creditLimit: Double,
    balance: Double,
    symbol: String,
    decimals: Int,
    position: String,
    modifier: Modifier = Modifier,
    accountEstimate: Double? = null,
) {
    val available = availableCredit(creditLimit, balance)
    val over = overCreditAmount(accountEstimate ?: 0.0, available)
    Column(
        modifier = modifier.fillMaxWidth(),
        verticalArrangement = Arrangement.spacedBy(2.dp),
    ) {
        CreditSummaryLine(
            label = "Credit limit",
            value = if (creditLimit > 0.0) {
                formatMoney(creditLimit, symbol, decimals, position)
            } else {
                "Not set"
            },
        )
        CreditSummaryLine(
            label = "Available credit",
            value = when {
                available == null -> "No limit set"
                available < 0.0 -> "Over by ${formatMoney(-available, symbol, decimals, position)}"
                else -> formatMoney(available, symbol, decimals, position)
            },
            valueColor = when {
                available == null -> MaterialTheme.colorScheme.onSurfaceVariant
                available < 0.0 -> MaterialTheme.colorScheme.error
                else -> VumaGreen
            },
        )
        CreditSummaryLine(
            label = "Outstanding balance",
            value = formatMoney(balance, symbol, decimals, position),
        )
        if (accountEstimate != null && available != null) {
            Spacer(Modifier.height(2.dp))
            if (over > 0.0) {
                val text = if (accountEstimate > 0.0) {
                    "On-account estimate is ${formatMoney(over, symbol, decimals, position)} " +
                        "above available credit. You can still save or quote it — the customer " +
                        "can pay the difference."
                } else {
                    "Customer is already ${formatMoney(over, symbol, decimals, position)} over " +
                        "available credit. You can still save or quote this estimate."
                }
                Text(
                    text = text,
                    style = MaterialTheme.typography.bodySmall,
                    color = VumaOrange,
                    fontWeight = FontWeight.Medium,
                )
            } else {
                Text(
                    text = "Within available credit",
                    style = MaterialTheme.typography.bodySmall,
                    color = VumaGreen,
                )
            }
        }
    }
}

@Composable
private fun CreditSummaryLine(
    label: String,
    value: String,
    valueColor: Color = Color.Unspecified,
) {
    Row(
        modifier = Modifier.fillMaxWidth(),
        horizontalArrangement = Arrangement.SpaceBetween,
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Text(
            text = label,
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
        Text(
            text = value,
            style = MaterialTheme.typography.bodySmall,
            fontWeight = FontWeight.SemiBold,
            color = if (valueColor == Color.Unspecified) {
                MaterialTheme.colorScheme.onSurface
            } else {
                valueColor
            },
        )
    }
}

@Composable
fun StockLabel(quantity: Double) {
    val color = when {
        quantity > 0 -> VumaGreen
        quantity == 0.0 -> MaterialTheme.colorScheme.onSurfaceVariant
        else -> MaterialTheme.colorScheme.error
    }
    Text(
        text = if (quantity > 0) {
            "In stock: ${formatQuantity(quantity)}"
        } else {
            "Out of stock"
        },
        style = MaterialTheme.typography.labelSmall,
        color = color,
        fontWeight = FontWeight.Medium,
    )
}

@Composable
fun CustomerRow(
    entity: CustomerEntity,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val customer = remember(entity.id, entity.payload) { entity.toCustomerDto() }
    Card(
        modifier = modifier.fillMaxWidth(),
        onClick = onClick,
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface),
    ) {
        Column(Modifier.padding(14.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    Text(
                        text = entity.name,
                        style = MaterialTheme.typography.titleSmall,
                        fontWeight = FontWeight.SemiBold,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                    )
                    val contact = listOfNotNull(
                        customer?.phone?.takeIf { it.isNotBlank() },
                        customer?.mobile?.takeIf { it.isNotBlank() },
                        entity.city.takeIf { it.isNotBlank() },
                    ).joinToString(" · ")
                    if (contact.isNotBlank()) {
                        Text(
                            text = contact,
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                            maxLines = 1,
                            overflow = TextOverflow.Ellipsis,
                        )
                    }
                }
                Column(horizontalAlignment = Alignment.End) {
                    Text(
                        text = formatMoney(entity.balance),
                        style = MaterialTheme.typography.titleSmall,
                        fontWeight = FontWeight.Bold,
                    )
                    Text(
                        text = "balance",
                        style = MaterialTheme.typography.labelSmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
            }
            if (entity.onHold || entity.overdue > 0.0) {
                Spacer(Modifier.height(8.dp))
                Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    if (entity.onHold) {
                        StatusPill(
                            text = "On hold",
                            color = MaterialTheme.colorScheme.error,
                        )
                    }
                    if (entity.overdue > 0.0) {
                        StatusPill(
                            text = "Overdue ${formatMoney(entity.overdue)}",
                            color = MaterialTheme.colorScheme.tertiary,
                        )
                    }
                }
            }
            if (entity.creditLimit > 0.0) {
                val available = availableCredit(entity.creditLimit, entity.balance)
                Spacer(Modifier.height(4.dp))
                Text(
                    text = if (available != null && available < 0.0) {
                        "Over credit limit ${formatMoney(-available)}"
                    } else {
                        "Available credit ${formatMoney(available ?: 0.0)}"
                    },
                    style = MaterialTheme.typography.labelSmall,
                    color = if (available != null && available < 0.0) {
                        MaterialTheme.colorScheme.error
                    } else {
                        VumaGreen
                    },
                    fontWeight = FontWeight.Medium,
                )
            }
            if (entity.priceListName.isNotBlank()) {
                Spacer(Modifier.height(6.dp))
                Text(
                    text = entity.priceListName,
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.primary,
                )
            }
        }
    }
}

@Composable
fun StatusPill(text: String, color: Color, modifier: Modifier = Modifier) {
    Box(
        modifier = modifier
            .clip(RoundedCornerShape(50))
            .background(color.copy(alpha = 0.12f))
            .padding(horizontal = 9.dp, vertical = 4.dp),
    ) {
        Text(
            text = text,
            style = MaterialTheme.typography.labelSmall,
            color = color,
            fontWeight = FontWeight.Medium,
        )
    }
}

@Composable
fun KeyValue(label: String, value: String, modifier: Modifier = Modifier) {
    if (value.isBlank()) return
    Column(modifier = modifier.padding(vertical = 4.dp)) {
        Text(
            text = label,
            style = MaterialTheme.typography.labelSmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
        Text(text = value, style = MaterialTheme.typography.bodyMedium)
    }
}

@Composable
fun NavigationBadge(count: Int, content: @Composable () -> Unit) {
    if (count <= 0) {
        content()
        return
    }
    androidx.compose.material3.BadgedBox(
        badge = {
            androidx.compose.material3.Badge(
                containerColor = MaterialTheme.colorScheme.tertiary,
                contentColor = VumaNavy,
            ) {
                Text(if (count > 99) "99+" else count.toString())
            }
        },
        content = { content() },
    )
}
