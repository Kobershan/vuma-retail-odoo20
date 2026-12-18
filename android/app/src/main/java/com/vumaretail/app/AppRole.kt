package com.vumaretail.app

/**
 * Which role-specific app this build is. Each flavour has its own package id,
 * launcher name and entry screen; the shared code still backs them so fixes
 * apply everywhere.
 */
object AppRole {
    const val REPS = "reps"
    const val DISPATCH = "dispatch"
    const val RECEIVING = "receiving"
    const val PICKING = "picking"
    const val OFFICE = "office"

    val current: String get() = BuildConfig.APP_ROLE

    val isReps: Boolean get() = current == REPS
    val isOffice: Boolean get() = current == OFFICE
    val isWarehouse: Boolean
        get() = current == DISPATCH || current == RECEIVING || current == PICKING

    val title: String
        get() = when (current) {
            REPS -> "Vuma Field"
            DISPATCH -> "Vuma Dispatch"
            RECEIVING -> "Vuma Receiving"
            PICKING -> "Vuma Picking"
            OFFICE -> "Vuma Office"
            else -> "Vuma Retail"
        }

    val warehouseTabs: Set<String>
        get() = when (current) {
            RECEIVING -> setOf("receiving", "stocktake")
            PICKING -> setOf("picking", "stocktake")
            DISPATCH -> setOf("dispatch", "stocktake")
            else -> emptySet()
        }
}
