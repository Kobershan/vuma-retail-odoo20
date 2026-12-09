package com.vumaretail.app

import com.vumaretail.app.data.ActionsListResponse
import com.vumaretail.app.data.BootstrapResponse
import com.vumaretail.app.data.CustomersPageResponse
import com.vumaretail.app.data.LoginResponse
import com.vumaretail.app.data.OrdersResponse
import com.vumaretail.app.data.ProductsPageResponse
import com.vumaretail.app.data.VumaJson
import kotlinx.serialization.decodeFromString
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Contract test: decodes real payloads captured from the live Vuma server
 * with the exact [VumaJson] configuration the app uses at runtime.
 *
 * Odoo serialises missing relational fields as JSON `false`, which the app's
 * DTOs must tolerate (String/Long fields receive `false` unless the server
 * emits `null`/`""`). If the server or the DTOs drift apart, sync breaks with
 * "The server returned an unexpected response" — this test catches that
 * before it reaches a device.
 */
class LivePayloadContractTest {

    private fun payload(name: String): String =
        checkNotNull(javaClass.classLoader?.getResource("live/$name")) {
            "missing test resource live/$name"
        }.readText()

    private inline fun <reified T> assertDecodes(name: String) {
        val result = runCatching { VumaJson.decodeFromString<T>(payload(name)) }
        assertTrue(
            "live/$name failed to decode: ${result.exceptionOrNull()?.message}",
            result.isSuccess,
        )
    }

    @Test
    fun login() = assertDecodes<LoginResponse>("login.json")

    @Test
    fun bootstrap() = assertDecodes<BootstrapResponse>("bootstrap.json")

    @Test
    fun products() = assertDecodes<ProductsPageResponse>("products.json")

    @Test
    fun customers() = assertDecodes<CustomersPageResponse>("customers.json")

    @Test
    fun orders() = assertDecodes<OrdersResponse>("orders.json")

    @Test
    fun actions() = assertDecodes<ActionsListResponse>("actions.json")
}
