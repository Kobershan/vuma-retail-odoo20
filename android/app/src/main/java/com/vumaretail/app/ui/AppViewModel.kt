package com.vumaretail.app.ui

import android.app.Application
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.vumaretail.app.AppRole
import com.vumaretail.app.VumaApplication
import com.vumaretail.app.data.CheckoutResult
import com.vumaretail.app.data.CustomerDto
import com.vumaretail.app.data.CustomerFilter
import com.vumaretail.app.data.CustomerUpdateRequest
import com.vumaretail.app.data.LocationRequest
import com.vumaretail.app.data.OrderReplayResult
import com.vumaretail.app.data.ProductFilter
import com.vumaretail.app.data.QuickLeadRequest
import com.vumaretail.app.data.SignatureRequest
import com.vumaretail.app.data.SyncStatus
import com.vumaretail.app.data.api.ApiResult
import com.vumaretail.app.data.api.SessionInfo
import com.vumaretail.app.data.api.SessionStore
import com.vumaretail.app.data.db.CartLineEntity
import com.vumaretail.app.data.db.CompanyEntity
import com.vumaretail.app.data.db.CustomerEntity
import com.vumaretail.app.data.db.PriceListEntity
import com.vumaretail.app.data.db.ProductEntity
import com.vumaretail.app.data.db.QueuedActionEntity
import com.vumaretail.app.data.db.QueuedOrderEntity
import com.vumaretail.app.data.db.WarehouseEntity
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asSharedFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.launch

data class CartTotals(
    val exVat: Double = 0.0,
    val incVat: Double = 0.0,
) {
    val vat: Double get() = incVat - exVat
}

class AppViewModel(application: Application) : AndroidViewModel(application) {
    private val container = (application as VumaApplication).container
    private val repository = container.repository
    private val syncRepository = container.syncRepository
    private val sessionStore = container.sessionStore

    /** Shared API client for the warehouse / stock-take screens. */
    val api: com.vumaretail.app.data.api.VumaApi = container.api

    val session: StateFlow<SessionInfo> = repository.session
    val syncStatus: StateFlow<SyncStatus> = syncRepository.status
    val companies: StateFlow<List<CompanyEntity>> = repository.companies
        .stateIn(viewModelScope, SharingStarted.WhileSubscribed(5_000), emptyList())
    val warehouses: StateFlow<List<WarehouseEntity>> = repository.warehouses
        .stateIn(viewModelScope, SharingStarted.WhileSubscribed(5_000), emptyList())
    val priceLists: StateFlow<List<PriceListEntity>> = repository.priceLists
        .stateIn(viewModelScope, SharingStarted.WhileSubscribed(5_000), emptyList())
    val cartLines: StateFlow<List<CartLineEntity>> = repository.cartLines
        .stateIn(viewModelScope, SharingStarted.WhileSubscribed(5_000), emptyList())
    val orders: StateFlow<List<QueuedOrderEntity>> = repository.orders
        .stateIn(viewModelScope, SharingStarted.WhileSubscribed(5_000), emptyList())

    val actions: StateFlow<List<QueuedActionEntity>> = repository.actions
        .stateIn(viewModelScope, SharingStarted.WhileSubscribed(5_000), emptyList())
    val selectedCustomer: StateFlow<CustomerEntity?> = repository.selectedCustomer
        .stateIn(viewModelScope, SharingStarted.WhileSubscribed(5_000), null)
    val attentionCustomers: StateFlow<List<CustomerEntity>> = repository.attentionCustomers
        .stateIn(viewModelScope, SharingStarted.WhileSubscribed(5_000), emptyList())

    val productCount: StateFlow<Int> = repository.productCount
        .stateIn(viewModelScope, SharingStarted.WhileSubscribed(5_000), 0)
    val customerCount: StateFlow<Int> = repository.customerCount
        .stateIn(viewModelScope, SharingStarted.WhileSubscribed(5_000), 0)
    val categories: StateFlow<List<String>> = repository.categories
        .stateIn(viewModelScope, SharingStarted.WhileSubscribed(5_000), emptyList())
    val departments: StateFlow<List<String>> = repository.departments
        .stateIn(viewModelScope, SharingStarted.WhileSubscribed(5_000), emptyList())

    val selectedCompany: StateFlow<CompanyEntity?> = combine(
        session,
        companies,
    ) { session, companies ->
        companies.firstOrNull { it.id == session.selectedCompanyId } ?: companies.firstOrNull()
    }.stateIn(viewModelScope, SharingStarted.WhileSubscribed(5_000), null)

    /**
     * The companies the tablet is working right now.
     *
     * Resolved against the downloaded company list so a stale scope can never
     * name a company the server no longer has, and never empty once anything
     * has been synced. More than one entry is the mixed-basket scope.
     */
    val companyScopeIds: StateFlow<Set<Long>> = combine(
        session,
        companies,
    ) { session, companies ->
        val stored = session.selectedCompanyIds.filter { id -> companies.any { it.id == id } }
        val ids = stored.ifEmpty {
            listOfNotNull(
                companies.firstOrNull { it.id == session.selectedCompanyId }?.id
                    ?: companies.firstOrNull()?.id,
            )
        }
        ids.toSet()
    }.stateIn(viewModelScope, SharingStarted.WhileSubscribed(5_000), emptySet())

    val selectedPriceList: StateFlow<PriceListEntity?> = combine(
        session,
        priceLists,
    ) { session, priceLists ->
        priceLists.firstOrNull { it.id == session.selectedPriceListId }
    }.stateIn(viewModelScope, SharingStarted.WhileSubscribed(5_000), null)

    val cartTotals: StateFlow<CartTotals> = cartLines
        .map { lines ->
            CartTotals(
                exVat = lines.sumOf { it.quantity * it.priceExVat },
                incVat = lines.sumOf { it.quantity * it.priceIncVat },
            )
        }
        .stateIn(viewModelScope, SharingStarted.WhileSubscribed(5_000), CartTotals())

    val pendingOrderCount: StateFlow<Int> = orders
        .map { list -> list.count { it.state != "sent" } }
        .stateIn(viewModelScope, SharingStarted.WhileSubscribed(5_000), 0)

    private val _productQuery = MutableStateFlow("")
    val productQuery: StateFlow<String> = _productQuery.asStateFlow()
    private val _category = MutableStateFlow("")
    val category: StateFlow<String> = _category.asStateFlow()
    private val _department = MutableStateFlow("")
    val department: StateFlow<String> = _department.asStateFlow()

    val products: StateFlow<List<ProductEntity>> = repository.observeProducts(
        combine(_productQuery, _category, _department) { query, category, department ->
            ProductFilter(query = query, category = category, department = department)
        },
    ).stateIn(viewModelScope, SharingStarted.WhileSubscribed(5_000), emptyList())

    private val _customerQuery = MutableStateFlow("")
    val customerQuery: StateFlow<String> = _customerQuery.asStateFlow()
    private val _onlyOnHold = MutableStateFlow(false)
    val onlyOnHold: StateFlow<Boolean> = _onlyOnHold.asStateFlow()
    private val _onlyOverdue = MutableStateFlow(false)
    val onlyOverdue: StateFlow<Boolean> = _onlyOverdue.asStateFlow()

    val customers: StateFlow<List<CustomerEntity>> = repository.observeCustomers(
        combine(_customerQuery, _onlyOnHold, _onlyOverdue) { query, onHold, overdue ->
            CustomerFilter(query = query, onlyOnHold = onHold, onlyOverdue = overdue)
        },
    ).stateIn(viewModelScope, SharingStarted.WhileSubscribed(5_000), emptyList())

    private val _pickerQuery = MutableStateFlow("")
    val pickerQuery: StateFlow<String> = _pickerQuery.asStateFlow()
    val pickerCustomers: StateFlow<List<CustomerEntity>> = repository.observeCustomers(
        _pickerQuery.map { CustomerFilter(query = it) },
    ).stateIn(viewModelScope, SharingStarted.WhileSubscribed(2_000), emptyList())

    private val _loginLoading = MutableStateFlow(false)
    val loginLoading: StateFlow<Boolean> = _loginLoading.asStateFlow()
    private val _loginError = MutableStateFlow<String?>(null)
    val loginError: StateFlow<String?> = _loginError.asStateFlow()

    private val _orderRefreshing = MutableStateFlow(false)
    val orderRefreshing: StateFlow<Boolean> = _orderRefreshing.asStateFlow()

    private val _messages = MutableSharedFlow<String>(extraBufferCapacity = 8)
    val messages = _messages.asSharedFlow()

    fun product(id: Long): kotlinx.coroutines.flow.Flow<ProductEntity?> =
        repository.observeProduct(id)

    fun customer(id: Long): kotlinx.coroutines.flow.Flow<CustomerEntity?> =
        repository.observeCustomer(id)

    fun setProductQuery(value: String) { _productQuery.value = value }
    fun setCategory(value: String) { _category.value = value }
    fun setDepartment(value: String) { _department.value = value }
    fun setCustomerQuery(value: String) { _customerQuery.value = value }
    fun setOnlyOnHold(value: Boolean) { _onlyOnHold.value = value }
    fun setOnlyOverdue(value: Boolean) { _onlyOverdue.value = value }
    fun setPickerQuery(value: String) { _pickerQuery.value = value }

    fun clearLoginError() { _loginError.value = null }

    fun login(serverUrl: String, database: String, username: String, password: String) {
        if (_loginLoading.value) return
        if (username.isBlank() || password.isBlank()) {
            _loginError.value = "Enter your username and password."
            return
        }
        _loginLoading.value = true
        _loginError.value = null
        viewModelScope.launch {
            val normalized = SessionStore.normalizeServerUrl(serverUrl)
            sessionStore.saveServer(normalized, database)
            val preferred = sessionStore.current.apiBase.takeIf {
                sessionStore.current.serverUrl == normalized
            }
            when (val result = container.api.login(
                serverUrl = normalized,
                database = database,
                username = username,
                password = password,
                preferredApiBase = preferred,
            )) {
                is ApiResult.Success -> {
                    val response = result.value.response
                    if (!response.ok) {
                        _loginError.value = response.error ?: "Sign in failed."
                    } else {
                        sessionStore.saveLogin(
                            serverUrl = normalized,
                            database = database,
                            apiBase = result.value.apiBase,
                            response = response,
                        )
                        container.scheduler.schedulePeriodicSync()
                        if (AppRole.current == AppRole.REPS ||
                            AppRole.current == AppRole.DISPATCH
                        ) {
                            container.scheduler.schedulePeriodicLocation()
                            container.scheduler.requestLocationPing()
                        }
                        container.scheduler.requestDataSync()
                        viewModelScope.launch { syncRepository.replayOrders() }
                    }
                }
                is ApiResult.Failure -> {
                    _loginError.value = result.message
                }
            }
            _loginLoading.value = false
        }
    }

    fun logout() {
        viewModelScope.launch {
            val session = sessionStore.current
            if (session.apiBase.isNotBlank()) {
                container.api.logout(session.apiBase)
            }
            container.cookieJar.clear()
            sessionStore.clearSession()
            sessionStore.setSelectedCustomer(null)
            repository.clearCart()
        }
    }

    fun syncNow() {
        if (syncRepository.isRunning) return
        viewModelScope.launch {
            when (val result = syncRepository.sync()) {
                is SyncStatus.Done -> _messages.emit(
                    "Synced ${result.products} products and ${result.customers} customers.",
                )
                is SyncStatus.Failed -> _messages.emit(result.message)
                else -> Unit
            }
        }
    }

    fun addToCart(
        templateId: Long,
        productId: Long?,
        packLineId: Long?,
        quantity: Double,
        priceMode: String? = null,
    ) {
        viewModelScope.launch {
            val refused = repository.addToCart(
                templateId, productId, packLineId, quantity, priceMode,
            )
            _messages.emit(refused ?: "Added to cart.")
        }
    }

    fun setCartLinePriceMode(lineId: Long, priceMode: String) {
        viewModelScope.launch {
            val error = repository.setCartLinePriceMode(lineId, priceMode)
            if (error != null) {
                _messages.emit(error)
            }
        }
    }

    // ---------------------------------------------------------- customer lock
    /** Locks the tablet onto the customer catalogue. */
    fun lockForCustomer() {
        sessionStore.setLocked(true)
    }

    /**
     * Customer mode can only be left with the lock password. Returns true
     * when unlocked; a wrong password leaves the tablet locked.
     */
    fun unlockWithPassword(password: String): Boolean {
        val current = sessionStore.current
        if (!SessionStore.canUnlock(current.lockCode, password)) return false
        sessionStore.setLocked(false)
        return true
    }

    fun setLockCode(code: String) {
        if (code.trim().length < 4) {
            _messages.tryEmit("Choose a lock password of at least 4 characters.")
            return
        }
        sessionStore.setLockCode(code)
        _messages.tryEmit("Customer lock password changed.")
    }

    // -------------------------------------------------------- customer update
    fun updateCustomer(customerId: Long, request: CustomerUpdateRequest) {
        viewModelScope.launch {
            val session = sessionStore.current
            if (session.apiBase.isBlank()) {
                _messages.emit("Connect to the server before updating a customer.")
                return@launch
            }
            when (val result = container.api.updateCustomer(
                session.apiBase, customerId, request,
            )) {
                is ApiResult.Success -> {
                    val response = result.value
                    if (response.ok && response.customer != null) {
                        repository.applyCustomerEdit(customerId, response.customer)
                        _messages.emit("Customer updated.")
                    } else {
                        _messages.emit(response.error ?: "The customer could not be updated.")
                    }
                }
                is ApiResult.Failure -> _messages.emit(result.message)
            }
        }
    }

    // ---------------------------------------------------- signature & tracking
    fun captureSignature(
        pickingId: Long?,
        invoiceId: Long?,
        name: String,
        signatureBase64: String,
        email: String?,
        notes: String?,
        result: String = "full",
        onDone: (Boolean) -> Unit = {},
    ) {
        viewModelScope.launch {
            val session = sessionStore.current
            if (session.apiBase.isBlank()) {
                _messages.emit("Connect to the server before capturing a signature.")
                onDone(false)
                return@launch
            }
            val request = SignatureRequest(
                pickingId = pickingId,
                invoiceId = invoiceId,
                signature = signatureBase64,
                name = name,
                email = email?.takeIf { it.isNotBlank() },
                notes = notes?.takeIf { it.isNotBlank() },
                result = result,
                sendEmail = true,
            )
            when (val outcome = container.api.captureSignature(session.apiBase, request)) {
                is ApiResult.Success -> {
                    val response = outcome.value
                    if (response.ok) {
                        val summary = buildString {
                            append("Signature saved")
                            if (response.emailed) {
                                append(" and emailed to ")
                                append(response.emailTo.ifBlank { "the customer" })
                            } else if (response.emailError.isNotBlank()) {
                                append(". Email: ")
                                append(response.emailError)
                            }
                        }
                        _messages.emit(summary)
                        onDone(true)
                    } else {
                        _messages.emit(response.error ?: "The signature could not be saved.")
                        onDone(false)
                    }
                }
                is ApiResult.Failure -> {
                    _messages.emit(outcome.message)
                    onDone(false)
                }
            }
        }
    }

    fun shareLocation(
        latitude: Double,
        longitude: Double,
        accuracy: Double = 0.0,
        silent: Boolean = false,
    ) {
        viewModelScope.launch {
            val session = sessionStore.current
            if (session.apiBase.isBlank()) {
                if (!silent) {
                    _messages.emit("Connect to the server before sharing your location.")
                }
                return@launch
            }
            val request = LocationRequest(
                latitude = latitude,
                longitude = longitude,
                accuracy = accuracy,
                source = "android",
            )
            when (val result = container.api.postLocation(session.apiBase, request)) {
                is ApiResult.Success -> {
                    if (result.value.ok) {
                        container.scheduler.schedulePeriodicLocation()
                        container.scheduler.requestLocationPing()
                        if (!silent) _messages.emit("Location shared.")
                    } else if (!silent) {
                        _messages.emit(result.value.error ?: "Location could not be shared.")
                    }
                }
                is ApiResult.Failure -> if (!silent) _messages.emit(result.message)
            }
        }
    }

    fun startDelivery(pickingId: Long) {
        viewModelScope.launch {
            val session = sessionStore.current
            if (session.apiBase.isBlank()) {
                _messages.emit("Connect to the server before starting a delivery.")
                return@launch
            }
            when (val result = container.api.startDelivery(session.apiBase, pickingId)) {
                is ApiResult.Success -> {
                    if (result.value.ok) {
                        repository.applyDeliveryStarted(
                            pickingId = pickingId,
                            startedAt = result.value.deliveryStarted,
                            durationMinutes = result.value.durationMinutes,
                            durationHours = result.value.durationHours,
                        )
                        _messages.emit("Delivery started: ${result.value.delivery}.")
                    } else {
                        _messages.emit(result.value.error ?: "The delivery could not be started.")
                    }
                }
                is ApiResult.Failure -> _messages.emit(result.message)
            }
        }
    }

    fun updateCartQuantity(lineId: Long, quantity: Double) {
        viewModelScope.launch { repository.updateCartQuantity(lineId, quantity) }
    }

    fun removeCartLine(lineId: Long) {
        viewModelScope.launch { repository.removeCartLine(lineId) }
    }

    fun clearCart() {
        viewModelScope.launch {
            repository.clearCart()
            _messages.emit("Cart cleared.")
        }
    }

    fun selectCustomer(customerId: Long?) {
        viewModelScope.launch {
            repository.selectCustomer(customerId)
            _pickerQuery.value = ""
        }
    }

    /** Create a local quick lead and select it so a quote can be built now. */
    fun createQuickLead(request: QuickLeadRequest, onCreated: (Long) -> Unit) {
        viewModelScope.launch {
            val id = repository.createLocalLead(request)
            if (id == null) {
                _messages.emit("Sync once before creating a new lead.")
            } else {
                _pickerQuery.value = ""
                _messages.emit("Lead ready. Add items to quote immediately.")
                onCreated(id)
            }
        }
    }

    fun selectPriceList(priceListId: Long?) {
        viewModelScope.launch { repository.setSelectedPriceList(priceListId) }
    }

    fun selectCompany(companyId: Long?) {
        viewModelScope.launch { repository.setSelectedCompany(companyId) }
    }

    /**
     * Chooses the whole scope at once -- one company id for a single-company
     * quote, or every company for a mixed basket. This is the only way the
     * tablet changes company, so the selector and the data can never disagree.
     */
    fun setCompanyScope(companyIds: Collection<Long>) {
        viewModelScope.launch { repository.setCompanyScope(companyIds) }
    }

    fun submitOrder(note: String, onQueued: (QueuedOrderEntity) -> Unit) {
        viewModelScope.launch {
            when (val result = repository.submitOrder(note)) {
                is CheckoutResult.Queued -> {
                    _messages.emit("Quotation queued for ${result.order.customerName}.")
                    onQueued(result.order)
                    viewModelScope.launch { syncRepository.replayOrders() }
                }
                is CheckoutResult.ActionQueued -> Unit
                is CheckoutResult.Error -> _messages.emit(result.message)
            }
        }
    }

    fun retryOrder(clientUuid: String) {
        viewModelScope.launch {
            repository.retryOrder(clientUuid)
            _messages.emit("Order queued for another attempt.")
            syncRepository.replayOrders()
        }
    }

    fun recordPayment(
        customer: CustomerDto,
        invoiceIds: List<Long>,
        amount: Double,
        reference: String,
        notes: String,
        onQueued: (QueuedActionEntity) -> Unit,
    ) {
        viewModelScope.launch {
            when (val result = repository.queuePayment(
                customer, invoiceIds, amount, reference, notes,
            )) {
                is CheckoutResult.ActionQueued -> {
                    _messages.emit("Payment queued for ${result.action.customerName}.")
                    onQueued(result.action)
                    syncRepository.replayActions()
                }
                is CheckoutResult.Error -> _messages.emit(result.message)
                is CheckoutResult.Queued -> Unit
            }
        }
    }

    fun queueCashCollection(
        customer: CustomerDto,
        invoiceIds: List<Long>,
        amount: Double,
        payerName: String,
        photoBase64: String,
        reference: String,
        notes: String,
    ) {
        viewModelScope.launch {
            when (val result = repository.queueCashCollection(
                customer, invoiceIds, amount, payerName, photoBase64, reference, notes,
            )) {
                is CheckoutResult.ActionQueued -> {
                    _messages.emit("Cash payment queued for ${result.action.customerName}.")
                    syncRepository.replayActions()
                }
                is CheckoutResult.Error -> _messages.emit(result.message)
                is CheckoutResult.Queued -> Unit
            }
        }
    }

    fun queueExpense(
        tripId: Long?,
        tripName: String,
        category: String,
        description: String,
        amount: Double,
        receiptBase64: String,
        notes: String,
    ) {
        viewModelScope.launch {
            when (val result = repository.queueExpense(
                tripId, tripName, category, description, amount, receiptBase64, notes,
            )) {
                is CheckoutResult.ActionQueued -> {
                    _messages.emit("Expense queued.")
                    syncRepository.replayActions()
                }
                is CheckoutResult.Error -> _messages.emit(result.message)
                is CheckoutResult.Queued -> Unit
            }
        }
    }

    fun issueCreditNote(
        customer: CustomerDto,
        invoiceId: Long,
        amount: Double,
        reason: String,
        onQueued: (QueuedActionEntity) -> Unit,
    ) {
        viewModelScope.launch {
            when (val result = repository.queueCreditNote(customer, invoiceId, amount, reason)) {
                is CheckoutResult.ActionQueued -> {
                    _messages.emit("Credit note queued for ${result.action.customerName}.")
                    onQueued(result.action)
                    syncRepository.replayActions()
                }
                is CheckoutResult.Error -> _messages.emit(result.message)
                is CheckoutResult.Queued -> Unit
            }
        }
    }

    fun retryAction(clientUuid: String) {
        viewModelScope.launch {
            repository.retryAction(clientUuid)
            _messages.emit("Action queued for another attempt.")
            syncRepository.replayActions()
        }
    }

    fun refreshOrders() {
        if (_orderRefreshing.value) return
        _orderRefreshing.value = true
        viewModelScope.launch {
            when (val result = syncRepository.refreshOrderStatuses()) {
                is ApiResult.Success -> _messages.emit(
                    if (result.value == 0) {
                        "No server updates found."
                    } else {
                        "Updated ${result.value} order${if (result.value == 1) "" else "s"}."
                    },
                )
                is ApiResult.Failure -> _messages.emit(result.message)
            }
            _orderRefreshing.value = false
        }
    }

    fun clearOfflineData() {
        viewModelScope.launch {
            repository.clearOfflineData()
            _messages.emit("Offline catalogue and customer data cleared.")
        }
    }

    fun emitMessage(message: String) {
        _messages.tryEmit(message)
    }
}
