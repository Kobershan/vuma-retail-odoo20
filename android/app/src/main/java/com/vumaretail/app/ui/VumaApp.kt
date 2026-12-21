package com.vumaretail.app.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.List
import androidx.compose.material.icons.filled.ContentPaste
import androidx.compose.material.icons.filled.Dashboard
import androidx.compose.material.icons.filled.Language
import androidx.compose.material.icons.filled.Map
import androidx.compose.material.icons.filled.People
import androidx.compose.material.icons.filled.Person
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material.icons.filled.ShoppingCart
import androidx.compose.material.icons.filled.Storefront
import androidx.compose.material.icons.filled.Warehouse
import androidx.compose.material.icons.filled.Payments
import androidx.compose.material.icons.filled.Logout
import androidx.compose.material.icons.filled.Sync
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.BadgedBox
import androidx.compose.material3.TextButton
import androidx.compose.material3.Badge
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.NavigationRail
import androidx.compose.material3.NavigationRailItem
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import android.Manifest
import android.content.pm.PackageManager
import androidx.compose.ui.platform.LocalContext
import androidx.core.content.ContextCompat
import kotlinx.coroutines.delay
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.navigation.NavHostController
import androidx.navigation.NavType
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import androidx.navigation.compose.currentBackStackEntryAsState
import androidx.navigation.compose.rememberNavController
import androidx.navigation.navArgument
import com.vumaretail.app.AppRole
import com.vumaretail.app.R
import com.vumaretail.app.data.SyncStatus
import com.vumaretail.app.data.api.SessionInfo
import com.vumaretail.app.ui.components.NavigationBadge
import com.vumaretail.app.ui.theme.VumaYellow
import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll

object Routes {
    const val Dashboard = "dashboard"
    const val Catalogue = "catalogue"
    const val Customers = "customers"
    const val Cart = "cart"
    const val Orders = "orders"
    const val Cash = "cash"
    const val StockTake = "stocktake"
    const val Route = "route"
    const val Settings = "settings"
    const val Web = "web"
    const val Product = "product"
    const val Customer = "customer"
    fun product(id: Long) = "product/$id"
    fun customer(id: Long) = "customer/$id"
}

private data class Destination(
    val route: String,
    val label: String,
    val icon: ImageVector,
    val compact: Boolean = true,
)

private val destinations = listOf(
    Destination(Routes.Dashboard, "Home", Icons.Default.Dashboard),
    Destination(Routes.Catalogue, "Catalogue", Icons.Default.Storefront),
    Destination(Routes.Customers, "Customers", Icons.Default.People),
    Destination(Routes.Cart, "Cart", Icons.Default.ShoppingCart),
    Destination(Routes.Orders, "Orders", Icons.AutoMirrored.Filled.List),
    Destination(Routes.Cash, "Cash", Icons.Default.Payments),
    Destination(Routes.Route, "Route", Icons.Default.Map, compact = false),
    Destination(Routes.Settings, "Settings", Icons.Default.Settings, compact = false),
    Destination(Routes.Web, "Web app", Icons.Default.Language, compact = false),
)

private fun isDestination(route: String?, destination: Destination): Boolean =
    route != null && (route == destination.route || route.startsWith("${destination.route}/"))

@Composable
fun VumaApp(vm: AppViewModel = androidx.lifecycle.viewmodel.compose.viewModel()) {
    val session by vm.session.collectAsStateWithLifecycle()
    val snackbarHostState = remember { SnackbarHostState() }
    val context = LocalContext.current

    LaunchedEffect(vm) {
        vm.messages.collect { message ->
            snackbarHostState.showSnackbar(message)
        }
    }

    // While the driver or rep app is open, send the last known position every
    // two minutes so the back-office vehicle tracker can see who is where.
    LaunchedEffect(session.loggedIn, session.apiBase) {
        if (!session.loggedIn) return@LaunchedEffect
        if (AppRole.current != AppRole.REPS && AppRole.current != AppRole.DISPATCH) {
            return@LaunchedEffect
        }
        while (true) {
            val fine = ContextCompat.checkSelfPermission(
                context, Manifest.permission.ACCESS_FINE_LOCATION,
            ) == PackageManager.PERMISSION_GRANTED
            val coarse = ContextCompat.checkSelfPermission(
                context, Manifest.permission.ACCESS_COARSE_LOCATION,
            ) == PackageManager.PERMISSION_GRANTED
            if (fine || coarse) {
                val location = currentLastKnownLocation(context)
                if (location != null && session.apiBase.isNotBlank()) {
                    vm.shareLocation(
                        latitude = location.latitude,
                        longitude = location.longitude,
                        accuracy = location.accuracy.toDouble(),
                        silent = true,
                    )
                }
            }
            delay(120_000)
        }
    }

    if (!session.loggedIn) {
        LoginScreen(vm)
    } else if (session.isLocked) {
        // Customer mode: the tablet stays on the catalogue screen until the
        // lock password is entered. No navigation shell is composed at all.
        Box(Modifier.fillMaxSize()) {
            CatalogueScreen(
                vm = vm,
                session = session,
                expanded = false,
                onOpenProduct = {},
                locked = true,
            )
            SnackbarHost(
                hostState = snackbarHostState,
                modifier = Modifier
                    .align(Alignment.BottomCenter)
                    .padding(16.dp),
            )
        }
    } else {
        when (AppRole.current) {
            AppRole.OFFICE -> OfficeApp(vm, session, snackbarHostState)
            AppRole.DISPATCH, AppRole.RECEIVING, AppRole.PICKING ->
                WarehouseRoleApp(vm, session, snackbarHostState)
            else -> AppShell(
                vm = vm,
                session = session,
                snackbarHostState = snackbarHostState,
            )
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun WarehouseRoleApp(
    vm: AppViewModel,
    session: SessionInfo,
    snackbarHostState: SnackbarHostState,
) {
    var confirmLogout by remember { mutableStateOf(false) }
    var showRoute by remember { mutableStateOf(false) }
    Scaffold(
        containerColor = MaterialTheme.colorScheme.background,
        snackbarHost = { SnackbarHost(snackbarHostState) },
        topBar = {
            TopAppBar(
                title = {
                    Column {
                        Text(
                            if (showRoute) "My route" else AppRole.title,
                            style = MaterialTheme.typography.titleLarge,
                            fontWeight = FontWeight.SemiBold,
                        )
                        Text(
                            session.userName.ifBlank { session.userLogin } + " · " + session.companyName,
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                },
                colors = TopAppBarDefaults.topAppBarColors(
                    containerColor = MaterialTheme.colorScheme.surface,
                ),
                actions = {
                    if (AppRole.current == AppRole.DISPATCH) {
                        IconButton(onClick = { showRoute = !showRoute }) {
                            Icon(
                                Icons.Default.Map,
                                contentDescription = if (showRoute) "Back to deliveries" else "My route",
                            )
                        }
                    }
                    IconButton(onClick = { confirmLogout = true }) {
                        Icon(Icons.Default.Logout, contentDescription = "Log out")
                    }
                },
            )
        },
    ) { padding ->
        Box(Modifier.fillMaxSize().padding(padding)) {
            if (showRoute && AppRole.current == AppRole.DISPATCH) {
                RouteScreen(vm = vm, session = session)
            } else {
                WarehouseScreen(
                    vm = vm,
                    session = session,
                    allowedTabs = AppRole.warehouseTabs,
                )
            }
        }
    }
    if (confirmLogout) {
        AlertDialog(
            onDismissRequest = { confirmLogout = false },
            title = { Text("Log out?") },
            text = { Text("Log out of ${AppRole.title} on this device?") },
            confirmButton = {
                TextButton(onClick = { confirmLogout = false; vm.logout() }) { Text("Log out") }
            },
            dismissButton = {
                TextButton(onClick = { confirmLogout = false }) { Text("Cancel") }
            },
        )
    }
}

private enum class OfficeTab(val label: String) {
    Dashboard("Dashboard"),
    Stock("Stock"),
    Routes("Routes"),
    Tracker("Tracker"),
    Vuma("Vuma"),
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun OfficeApp(
    vm: AppViewModel,
    session: SessionInfo,
    snackbarHostState: SnackbarHostState,
) {
    var confirmLogout by remember { mutableStateOf(false) }
    var tab by remember { mutableStateOf(OfficeTab.Dashboard) }
    Scaffold(
        containerColor = MaterialTheme.colorScheme.background,
        snackbarHost = { SnackbarHost(snackbarHostState) },
        topBar = {
            TopAppBar(
                title = { Text(AppRole.title, fontWeight = FontWeight.SemiBold) },
                colors = TopAppBarDefaults.topAppBarColors(
                    containerColor = MaterialTheme.colorScheme.surface,
                ),
                actions = {
                    IconButton(onClick = { confirmLogout = true }) {
                        Icon(Icons.Default.Logout, contentDescription = "Log out")
                    }
                },
            )
        },
    ) { padding ->
        Column(Modifier.fillMaxSize().padding(padding)) {
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .horizontalScroll(rememberScrollState())
                    .padding(horizontal = 16.dp, vertical = 4.dp),
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                OfficeTab.entries.forEach { item ->
                    androidx.compose.material3.FilterChip(
                        selected = tab == item,
                        onClick = { tab = item },
                        label = { Text(item.label) },
                    )
                }
            }
            Box(Modifier.weight(1f).fillMaxWidth()) {
                when (tab) {
                    OfficeTab.Dashboard -> WebScreen(
                        vm = vm,
                        session = session,
                        initialUrl = session.officeUrl,
                    )
                    OfficeTab.Stock -> OfficeStockScreen(vm = vm, session = session)
                    OfficeTab.Routes -> OfficeRoutePlannerScreen(vm = vm, session = session)
                    OfficeTab.Tracker -> OfficeVehicleTrackerScreen(vm = vm, session = session)
                    OfficeTab.Vuma -> WebScreen(
                        vm = vm,
                        session = session,
                        initialUrl = session.vumaUrl,
                    )
                }
            }
        }
    }
    if (confirmLogout) {
        AlertDialog(
            onDismissRequest = { confirmLogout = false },
            title = { Text("Log out?") },
            text = { Text("Log out of ${AppRole.title} on this device?") },
            confirmButton = {
                TextButton(onClick = { confirmLogout = false; vm.logout() }) { Text("Log out") }
            },
            dismissButton = {
                TextButton(onClick = { confirmLogout = false }) { Text("Cancel") }
            },
        )
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun AppShell(
    vm: AppViewModel,
    session: SessionInfo,
    snackbarHostState: SnackbarHostState,
) {
    val navController = rememberNavController()
    val backStackEntry by navController.currentBackStackEntryAsState()
    val route = backStackEntry?.destination?.route ?: Routes.Dashboard
    val cartCount by vm.cartLines.collectAsStateWithLifecycle()
    val pendingOrders by vm.pendingOrderCount.collectAsStateWithLifecycle()
    val syncStatus by vm.syncStatus.collectAsStateWithLifecycle()
    val title = titleFor(route)

    BoxWithConstraints(modifier = Modifier.fillMaxSize()) {
        val expanded = this.maxWidth >= 840.dp

        Scaffold(
            containerColor = MaterialTheme.colorScheme.background,
            snackbarHost = { SnackbarHost(snackbarHostState) },
            topBar = {
                TopAppBar(
                    title = {
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Box(
                                modifier = Modifier
                                    .size(30.dp)
                                    .clip(RoundedCornerShape(8.dp))
                                    .background(VumaYellow),
                                contentAlignment = Alignment.Center,
                            ) {
                                Text(
                                    "V",
                                    fontWeight = FontWeight.Black,
                                    color = MaterialTheme.colorScheme.primary,
                                )
                            }
                            Spacer(Modifier.width(10.dp))
                            Text(
                                title,
                                style = MaterialTheme.typography.titleLarge,
                                fontWeight = FontWeight.SemiBold,
                            )
                        }
                    },
                    colors = TopAppBarDefaults.topAppBarColors(
                        containerColor = MaterialTheme.colorScheme.surface,
                    ),
                    actions = {
                        SyncActionButton(
                            status = syncStatus,
                            onClick = { vm.syncNow() },
                        )
                        IconButton(onClick = { navController.navigate(Routes.Web) }) {
                            Icon(Icons.Default.Language, contentDescription = "Web app")
                        }
                        IconButton(onClick = { navController.navigate(Routes.Settings) }) {
                            Icon(Icons.Default.Settings, contentDescription = "Settings")
                        }
                    },
                )
            },
            bottomBar = {
                if (!expanded) {
                    NavigationBar(containerColor = MaterialTheme.colorScheme.surface) {
                        destinations.filter { it.compact }.forEach { destination ->
                            val badgeCount = when (destination.route) {
                                Routes.Cart -> cartCount.size
                                Routes.Orders -> pendingOrders
                                else -> 0
                            }
                            NavigationBarItem(
                                selected = isDestination(route, destination),
                                onClick = {
                                    navController.navigate(destination.route) {
                                        popUpTo(Routes.Dashboard) { saveState = true }
                                        launchSingleTop = true
                                        restoreState = true
                                    }
                                },
                                icon = {
                                    NavigationBadge(badgeCount) {
                                        Icon(destination.icon, contentDescription = destination.label)
                                    }
                                },
                                label = { Text(destination.label) },
                            )
                        }
                    }
                }
            },
        ) { padding ->
            if (expanded) {
                Row(
                    modifier = Modifier
                        .fillMaxSize()
                        .padding(padding),
                ) {
                    AppNavigationRail(
                        route = route,
                        cartCount = cartCount.size,
                        pendingOrders = pendingOrders,
                        onNavigate = { destination ->
                            navController.navigate(destination) {
                                popUpTo(Routes.Dashboard) { saveState = true }
                                launchSingleTop = true
                                restoreState = true
                            }
                        },
                    )
                    HorizontalDivider(
                        modifier = Modifier
                            .fillMaxHeight()
                            .width(1.dp),
                        color = MaterialTheme.colorScheme.outlineVariant,
                    )
                    AppNavHost(
                        navController = navController,
                        vm = vm,
                        session = session,
                        expanded = true,
                        modifier = Modifier
                            .weight(1f)
                            .fillMaxHeight(),
                    )
                }
            } else {
                AppNavHost(
                    navController = navController,
                    vm = vm,
                    session = session,
                    expanded = false,
                    modifier = Modifier
                        .fillMaxSize()
                        .padding(padding),
                )
            }
        }
    }
}

@Composable
private fun AppNavigationRail(
    route: String,
    cartCount: Int,
    pendingOrders: Int,
    onNavigate: (String) -> Unit,
) {
    NavigationRail(modifier = Modifier.fillMaxHeight()) {
        Spacer(Modifier.height(12.dp))
        destinations.forEach { destination ->
            val badgeCount = when (destination.route) {
                Routes.Cart -> cartCount
                Routes.Orders -> pendingOrders
                else -> 0
            }
            NavigationRailItem(
                selected = isDestination(route, destination),
                onClick = { onNavigate(destination.route) },
                icon = {
                    NavigationBadge(badgeCount) {
                        Icon(destination.icon, contentDescription = destination.label)
                    }
                },
                label = { Text(destination.label) },
                alwaysShowLabel = true,
            )
        }
        Spacer(Modifier.weight(1f))
    }
}

@Composable
private fun AppNavHost(
    navController: NavHostController,
    vm: AppViewModel,
    session: SessionInfo,
    expanded: Boolean,
    modifier: Modifier = Modifier,
) {
    NavHost(
        navController = navController,
        startDestination = Routes.Dashboard,
        modifier = modifier,
    ) {
        composable(Routes.Dashboard) {
            DashboardScreen(
                vm = vm,
                session = session,
                expanded = expanded,
                onNavigate = { navController.navigate(it) },
            )
        }
        composable(Routes.Catalogue) {
            CatalogueScreen(
                vm = vm,
                session = session,
                expanded = expanded,
                onOpenProduct = { id -> navController.navigate(Routes.product(id)) },
                onEscape = {
                    navController.navigate(Routes.Dashboard) {
                        popUpTo(Routes.Dashboard)
                        launchSingleTop = true
                    }
                },
            )
        }
        composable(
            route = "${Routes.Product}/{id}",
            arguments = listOf(navArgument("id") { type = NavType.LongType }),
        ) { entry ->
            val id = entry.arguments?.getLong("id") ?: return@composable
            ProductDetailScreen(
                vm = vm,
                session = session,
                productId = id,
                onBack = { navController.popBackStack() },
            )
        }
        composable(Routes.Customers) {
            CustomersScreen(
                vm = vm,
                expanded = expanded,
                onOpenCustomer = { id -> navController.navigate(Routes.customer(id)) },
                onQuickLead = { id ->
                    vm.selectCustomer(id)
                    navController.navigate(Routes.Catalogue) {
                        popUpTo(Routes.Customers)
                        launchSingleTop = true
                    }
                },
            )
        }
        composable(
            route = "${Routes.Customer}/{id}",
            arguments = listOf(navArgument("id") { type = NavType.LongType }),
        ) { entry ->
            val id = entry.arguments?.getLong("id") ?: return@composable
            CustomerDetailScreen(
                vm = vm,
                session = session,
                customerId = id,
                onBack = { navController.popBackStack() },
                onStartOrder = {
                    vm.selectCustomer(id)
                    navController.navigate(Routes.Catalogue) {
                        popUpTo(Routes.Dashboard)
                        launchSingleTop = true
                    }
                },
            )
        }
        composable(Routes.Cart) {
            CartScreen(
                vm = vm,
                session = session,
                onOrderQueued = {
                    navController.navigate(Routes.Orders) {
                        popUpTo(Routes.Cart) { inclusive = true }
                        launchSingleTop = true
                    }
                },
                onBrowseCatalogue = {
                    navController.navigate(Routes.Catalogue) {
                        popUpTo(Routes.Cart) { inclusive = true }
                    }
                },
            )
        }
        composable(Routes.Orders) {
            OrdersScreen(vm = vm)
        }
        composable(Routes.Cash) {
            CashExpenseScreen(
                vm = vm,
                session = session,
                onOpenStockTake = { navController.navigate(Routes.StockTake) },
            )
        }
        composable(Routes.StockTake) {
            WarehouseScreen(vm = vm, session = session, allowedTabs = setOf("stocktake"))
        }
        composable(Routes.Route) {
            RouteScreen(vm = vm, session = session)
        }
        composable(Routes.Settings) {
            SettingsScreen(vm = vm, session = session)
        }
        composable(Routes.Web) {
            WebScreen(vm = vm, session = session)
        }
    }
}

@Composable
private fun SyncActionButton(status: SyncStatus, onClick: () -> Unit) {
    if (status is SyncStatus.Running) {
        CircularProgressIndicator(
            modifier = Modifier
                .padding(horizontal = 14.dp)
                .size(22.dp),
            strokeWidth = 2.dp,
        )
    } else {
        IconButton(onClick = onClick) {
            Icon(Icons.Default.Sync, contentDescription = "Sync now")
        }
    }
}

private fun titleFor(route: String): String = when {
    route.startsWith(Routes.Product) -> "Product"
    route.startsWith(Routes.Customer) -> "Customer"
    route == Routes.StockTake -> "Stock take"
    else -> destinations.firstOrNull { isDestination(route, it) }?.label ?: "Vuma Retail"
}
