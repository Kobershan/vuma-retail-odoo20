package com.vumaretail.app

import com.vumaretail.app.data.CustomerDto
import com.vumaretail.app.data.OrderLinePayload
import com.vumaretail.app.data.OrderPayload
import com.vumaretail.app.data.ProductDto
import com.vumaretail.app.data.VumaJson
import com.vumaretail.app.data.canSeeCostAndMarkup
import com.vumaretail.app.data.priceFor
import com.vumaretail.app.data.stockForCompany
import com.vumaretail.app.data.visiblePrices
import kotlinx.serialization.encodeToString
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class ModelsTest {

    private val productJson = """
        {
          "id": 42,
          "name": "Coke 500ml",
          "code": "COKE-500",
          "barcode": "6001240100011",
          "category": "Cold drinks",
          "department": "Beverages",
          "uom": "unit",
          "price_ex_vat": 10.0,
          "price_inc_vat": 11.5,
          "tax_rate": 0.15,
          "currency": "R",
          "variants": [
            {
              "id": 421,
              "name": "Default",
              "barcode": "6001240100011",
              "price_ex_vat": 10.0,
              "price_inc_vat": 11.5,
              "uom": "unit",
              "total_stock": 24.0,
              "stock": [{"company_id": 1, "company_name": "Vuma", "quantity": 24.0, "reserved": 4.0}],
              "stock_by_warehouse": [
                {"warehouse_id": 7, "warehouse_name": "Main", "company_id": 1, "company_name": "Vuma", "quantity": 24.0, "reserved": 4.0}
              ],
              "attributes": ["500ml"]
            }
          ],
          "packs": [
            {
              "id": 900,
              "name": "Case of 6",
              "pack_qty": 6,
              "units_per_pack": 6.0,
              "price": 66.0,
              "selling_ex_vat": 60.0,
              "selling_inc_vat": 69.0,
              "vat_percent": 15.0,
              "current_selling_price": 69.0,
              "activate": "now",
              "landed_cost": 50.0,
              "gross_profit_percent": 16.67,
              "markup_percent": 20.0,
              "markup_value": 10.0
            }
          ],
          "prices": [
            {"id": 1, "price_list_id": 5, "price_list_name": "Retail", "min_qty": 1.0, "price_ex_vat": 10.0, "price_inc_vat": 11.5},
            {"id": 2, "price_list_id": 5, "price_list_name": "Retail", "min_qty": 12.0, "price_ex_vat": 9.0, "price_inc_vat": 10.35},
            {"id": 3, "price_list_id": 5, "price_list_name": "Retail", "min_qty": 1.0, "pack_line_id": 900, "price_ex_vat": 55.0, "price_inc_vat": 63.25}
          ],
          "stock": [{"company_id": 1, "company_name": "Vuma", "quantity": 24.0, "reserved": 4.0}],
          "total_stock": 24.0
        }
    """.trimIndent()

    private val customerJson = """
        {
          "id": 17,
          "name": "Corner Cafe",
          "display_name": "Corner Cafe",
          "phone": "0123456789",
          "email": "orders@corner.cafe",
          "vat": "4110123456",
          "city": "Pretoria",
          "credit_limit": 5000.0,
          "balance": 1250.5,
          "overdue": 300.0,
          "on_hold": true,
          "price_list_id": 5,
          "price_list_name": "Retail",
          "allowed_price_lists": [
            {"id": 5, "name": "Retail", "code": "RET"},
            {"id": 6, "name": "Wholesale", "code": "WHS"}
          ],
          "invoices": [
            {"id": 3, "name": "INV/2026/0001", "state": "posted", "payment_state": "partial", "invoice_date": "2026-01-05", "due_date": "2026-02-05", "total": 1000.0, "residual": 400.0, "is_overdue": true}
          ],
          "orders": [
            {"id": 8, "name": "S00012", "date": "2026-01-04", "state": "sale", "total": 900.0}
          ],
          "deliveries": [
            {"id": 4, "name": "WH/OUT/0003", "state": "done", "origin": "S00012"}
          ]
        }
    """.trimIndent()

    @Test
    fun `parses product payload with snake case`() {
        val product = VumaJson.decodeFromString<ProductDto>(productJson)
        assertEquals(42L, product.id)
        assertEquals("COKE-500", product.code)
        assertEquals(1, product.variants.size)
        assertEquals(listOf("500ml"), product.variants[0].attributes)
        assertEquals(1, product.packs.size)
        assertEquals(3, product.prices.size)
        assertEquals(24.0, product.totalStock, 0.0)
    }

    @Test
    fun `price list rows respect min quantity`() {
        val product = VumaJson.decodeFromString<ProductDto>(productJson)
        val single = product.priceFor(priceListId = 5L, packLineId = null, quantity = 1.0)
        assertEquals(11.5, single.priceIncVat, 0.0)
        assertEquals("Retail", single.source)

        val bulk = product.priceFor(priceListId = 5L, packLineId = null, quantity = 12.0)
        assertEquals(10.35, bulk.priceIncVat, 0.0)
        assertEquals(12.0, bulk.minQty, 0.0)
    }

    @Test
    fun `pack price beats single unit price`() {
        val product = VumaJson.decodeFromString<ProductDto>(productJson)
        val pack = product.priceFor(priceListId = 5L, packLineId = 900L, quantity = 2.0)
        assertEquals(63.25, pack.priceIncVat, 0.0)
    }

    @Test
    fun `unknown price list falls back to sales price`() {
        val product = VumaJson.decodeFromString<ProductDto>(productJson)
        val fallback = product.priceFor(priceListId = 999L, packLineId = null, quantity = 1.0)
        assertEquals(11.5, fallback.priceIncVat, 0.0)
        assertEquals("Sales price", fallback.source)
    }

    @Test
    fun `stock resolves per company`() {
        val product = VumaJson.decodeFromString<ProductDto>(productJson)
        assertEquals(24.0, product.stockForCompany(1L), 0.0)
        assertEquals(0.0, product.stockForCompany(404L), 0.0)
    }

    @Test
    fun `parses customer payload with related documents`() {
        val customer = VumaJson.decodeFromString<CustomerDto>(customerJson)
        assertEquals(17L, customer.id)
        assertTrue(customer.onHold)
        assertEquals(300.0, customer.overdue, 0.0)
        assertEquals(2, customer.allowedPriceLists.size)
        assertEquals(1, customer.invoices.size)
        assertTrue(customer.invoices[0].isOverdue)
        assertEquals(1, customer.orders.size)
        assertEquals(1, customer.deliveries.size)
    }

    @Test
    fun `order payload encodes snake case keys`() {
        val payload = OrderPayload(
            clientUuid = "uuid-1",
            partnerId = 17,
            companyId = 1,
            priceListId = 5,
            note = "Deliver before 10:00",
            lines = listOf(OrderLinePayload(productId = 421, packLineId = 900, quantity = 3.0)),
        )
        val encoded = VumaJson.encodeToString(payload)
        assertTrue(encoded.contains("\"client_uuid\""))
        assertTrue(encoded.contains("\"partner_id\""))
        assertTrue(encoded.contains("\"price_list_id\""))
        assertTrue(encoded.contains("\"pack_line_id\""))
        assertTrue(!encoded.contains("\"clientUuid\""))

        val decoded = VumaJson.decodeFromString<OrderPayload>(encoded)
        assertEquals(payload, decoded)
    }

    @Test
    fun `order line carries account or cod price mode`() {
        val codLine = OrderLinePayload(
            productId = 421, quantity = 1.0, priceMode = "cod",
        )
        val encoded = VumaJson.encodeToString(codLine)
        assertTrue(encoded.contains("\"price_mode\":\"cod\""))
        val accountLine = VumaJson.decodeFromString<OrderLinePayload>(
            """{"product_id":421,"quantity":1.0}""",
        )
        assertEquals("account", accountLine.priceMode)
    }

    @Test
    fun `intercompany prices are hidden and never used`() {
        val product = VumaJson.decodeFromString<ProductDto>(productJson).copy(
            prices = listOf(
                com.vumaretail.app.data.PriceDto(
                    id = 10,
                    priceListId = 7,
                    priceListName = "Intercompany Price List",
                    priceListCode = "intercompany",
                    minQty = 1.0,
                    priceExVat = 1.0,
                    priceIncVat = 1.15,
                ),
            ),
        )
        assertTrue(product.visiblePrices.isEmpty())
        val fallback = product.priceFor(7L, null, 1.0)
        assertEquals("Sales price", fallback.source)
        assertEquals(11.5, fallback.priceIncVat, 0.0)
    }

    @Test
    fun `pack pricing table is parsed from the product payload`() {
        val product = VumaJson.decodeFromString<ProductDto>(productJson)
        val pack = product.packs.single()
        assertEquals(60.0, pack.sellingExVat, 0.0)
        assertEquals(69.0, pack.sellingIncVat, 0.0)
        assertEquals(15.0, pack.vatPercent, 0.0)
        assertEquals(69.0, pack.currentSellingPrice, 0.0)
        assertEquals("now", pack.activate)
        assertEquals(50.0, pack.landedCost ?: 0.0, 0.0)
        assertEquals(16.67, pack.grossProfitPercent ?: 0.0, 0.0)
        assertEquals(20.0, pack.markupPercent ?: 0.0, 0.0)
        assertEquals(10.0, pack.markupValue ?: 0.0, 0.0)
    }

    @Test
    fun `reps never see cost and markup`() {
        assertTrue(!canSeeCostAndMarkup(isManager = false, isRepsApp = false))
        assertTrue(!canSeeCostAndMarkup(isManager = true, isRepsApp = true))
        assertTrue(!canSeeCostAndMarkup(isManager = false, isRepsApp = true))
        assertTrue(canSeeCostAndMarkup(isManager = true, isRepsApp = false))
    }

    @Test
    fun `rep payload without cost fields still parses`() {
        val pack = VumaJson.decodeFromString<com.vumaretail.app.data.PackDto>(
            """{"id":900,"name":"Case of 6","selling_ex_vat":60.0,"selling_inc_vat":69.0,"vat_percent":15.0,"current_selling_price":69.0}""",
        )
        assertEquals(60.0, pack.sellingExVat, 0.0)
        assertEquals(69.0, pack.sellingIncVat, 0.0)
        assertTrue(pack.landedCost == null)
        assertTrue(pack.grossProfitPercent == null)
        assertTrue(pack.markupPercent == null)
    }

    @Test
    fun `stock capture response parses snake case quantities`() {
        val response = VumaJson.decodeFromString<com.vumaretail.app.data.StockCaptureResponse>(
            """{"ok":true,"product_id":421,"product":"Kettle","location_id":7,"location":"Main Stock","uom":"Units","before_qty":12.0,"quantity":5.0,"mode":"add","new_qty":17.0}""",
        )
        assertTrue(response.ok)
        assertEquals(421L, response.productId)
        assertEquals(7L, response.locationId)
        assertEquals(12.0, response.beforeQty, 0.0)
        assertEquals(17.0, response.newQty, 0.0)
    }

    @Test
    fun `lock password must match exactly`() {
        assertTrue(com.vumaretail.app.data.api.SessionStore.canUnlock("1234", "1234"))
        assertTrue(!com.vumaretail.app.data.api.SessionStore.canUnlock("1234", "0000"))
        assertTrue(!com.vumaretail.app.data.api.SessionStore.canUnlock("1234", ""))
    }
}
