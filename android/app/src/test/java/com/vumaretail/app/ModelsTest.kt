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
    fun `warehouse bootstrap parses company selection and permissions`() {
        val response = VumaJson.decodeFromString<com.vumaretail.app.data.WarehouseBootstrapResponse>(
            """{"ok":true,"permissions":{"receiving":true,"picking":false,"dispatch":false,"stocktake":true},"companies":[{"id":1,"name":"Trade Rite"},{"id":2,"name":"Siyaya DC"}],"current_company_id":2,"can_approve_stocktake":false}""",
        )
        assertTrue(response.permissions.stocktake)
        assertEquals(2, response.companies.size)
        assertEquals(2L, response.currentCompanyId)
        assertTrue(!response.canApproveStocktake)
    }

    @Test
    fun `blind stock count lines parse pack sizes and no system quantities`() {
        val response = VumaJson.decodeFromString<com.vumaretail.app.data.StockCountsResponse>(
            """{"ok":true,"counts":[{"id":7,"name":"SC/0001","state":"counting","company_id":1,"company_name":"Trade Rite","lines":[{"id":11,"product_id":421,"template_id":42,"template_name":"Coke","product":"Coke (6 Pack)","barcode":"6001","pack_name":"6 Pack","units_per_pack":6.0,"counted_qty":0.0,"is_counted":false,"needs_recount":false,"uom":"Units"}]}]}""",
        )
        val line = response.counts.single().lines.single()
        assertEquals("6 Pack", line.packName)
        assertEquals(6.0, line.unitsPerPack, 0.0)
        assertEquals(0.0, line.systemQty, 0.0)
    }

    @Test
    fun `receiving submit request encodes snake case`() {
        val request = com.vumaretail.app.data.ReceivingSubmitRequest(
            lines = listOf(
                com.vumaretail.app.data.ReceivingSubmitLine(
                    moveId = 9,
                    receivedQty = 9.0,
                    damagedQty = 0.0,
                    shortQty = 1.0,
                    reason = "Short delivered",
                    photos = listOf(com.vumaretail.app.data.PhotoUpload("short.jpg", "abc")),
                ),
            ),
        )
        val encoded = VumaJson.encodeToString(request)
        assertTrue(encoded.contains("\"move_id\":9"))
        assertTrue(encoded.contains("\"received_qty\":9.0"))
        assertTrue(encoded.contains("\"short_qty\":1.0"))
        assertTrue(encoded.contains("\"create_return\":true"))
    }

    @Test
    fun `available credit deducts balance and can go over limit`() {
        assertEquals(3750.0, com.vumaretail.app.data.availableCredit(5000.0, 1250.0) ?: 0.0, 0.0)
        assertEquals(-500.0, com.vumaretail.app.data.availableCredit(1000.0, 1500.0) ?: 0.0, 0.0)
        assertTrue(com.vumaretail.app.data.availableCredit(0.0, 1500.0) == null)
        assertEquals(
            500.0,
            com.vumaretail.app.data.overCreditAmount(4500.0, 4000.0),
            0.0,
        )
        assertEquals(
            0.0,
            com.vumaretail.app.data.overCreditAmount(3000.0, 4000.0),
            0.0,
        )
    }

    @Test
    fun `routes response parses ordered stops and coordinates`() {
        val response = VumaJson.decodeFromString<com.vumaretail.app.data.RoutesResponse>(
            """{"ok":true,"routes":[{"kind":"plan","id":5,"plan_id":5,"name":"RT/2026/00001","date":"2026-12-19","state":"in_progress","role":"rep","user_name":"Rep One","vehicle":"VAN-1","total_stops":2,"completed_stops":1,"current_stop_index":2,"stops":[{"id":11,"sequence":1,"customer":"Corner Cafe","address":"1 Main Rd, Pretoria","contact_name":"Jane","contact_phone":"0123","latitude":-25.7,"longitude":28.2,"state":"completed"},{"id":12,"sequence":2,"customer":"Lead Co","address":"2 Church St","state":"pending"}]}]}""",
        )
        val route = response.routes.single()
        assertEquals("plan", route.kind)
        assertEquals(2, route.stops.size)
        assertEquals("Corner Cafe", route.stops.first().customer)
        assertEquals(2, route.currentStopIndex)
    }

    @Test
    fun `order payload carries quick lead details`() {
        val payload = com.vumaretail.app.data.OrderPayload(
            clientUuid = "order-1",
            partnerId = -123,
            companyId = 1,
            priceListId = 2,
            lines = listOf(com.vumaretail.app.data.OrderLinePayload(productId = 421, quantity = 1.0)),
            lead = com.vumaretail.app.data.LeadPayload(
                clientUuid = "lead-1",
                name = "Jane Lead",
                companyName = "Lead Traders",
                phone = "0123456789",
                street = "1 Main Road",
                city = "Pretoria",
                deliveryContact = "Jane",
                deliveryPhone = "0123456789",
            ),
        )
        val encoded = VumaJson.encodeToString(payload)
        assertTrue(encoded.contains("\"lead\":"))
        assertTrue(encoded.contains("\"client_uuid\":\"lead-1\""))
        assertTrue(encoded.contains("\"company_name\":\"Lead Traders\""))
        assertTrue(encoded.contains("\"delivery_contact\":\"Jane\""))
    }

    @Test
    fun `office route plan payloads and tracker parse`() {
        val plans = VumaJson.decodeFromString<com.vumaretail.app.data.OfficeRoutePlansResponse>(
            """{"ok":true,"plans":[{"kind":"plan","id":5,"plan_id":5,"name":"RT/2026/00001","date":"2026-12-21","state":"planned","user_id":9,"user_name":"Rep One","role":"rep","vehicle":"VAN-1","total_stops":1,"completed_stops":0,"stops":[{"id":11,"sequence":10,"partner_id":42,"customer":"Corner Cafe","address":"1 Main Rd","contact_name":"Jane","contact_phone":"0123","state":"pending"}]}],"staff":[{"id":9,"name":"Rep One","login":"rep1","role":"rep"}]}""",
        )
        assertTrue(plans.ok)
        assertEquals("RT/2026/00001", plans.plans.single().name)
        assertEquals(9L, plans.plans.single().userId)
        assertEquals("Rep One", plans.staff.single().name)

        val snapshot = VumaJson.decodeFromString<com.vumaretail.app.data.TrackerSnapshotResponse>(
            """{"ok":true,"generated_at":"2026-12-21T10:00:00","users":[{"id":9,"name":"Rep One","role":"rep","role_label":"Sales Representative","vehicle":"VAN-1","latitude":-26.2,"longitude":28.0,"has_location":true,"accuracy":5.0,"last_seen":"2026-12-21T10:00:00","age_minutes":2.5,"route":{"kind":"plan","id":5,"name":"RT/2026/00001","state":"planned","stops":[]}}]}""",
        )
        assertTrue(snapshot.ok)
        val user = snapshot.users.single()
        assertTrue(user.hasLocation)
        assertEquals(2.5, user.ageMinutes ?: 0.0, 0.0)
        assertEquals("RT/2026/00001", user.route?.name)
    }

    @Test
    fun `lock password must match exactly`() {
        assertTrue(com.vumaretail.app.data.api.SessionStore.canUnlock("1234", "1234"))
        assertTrue(!com.vumaretail.app.data.api.SessionStore.canUnlock("1234", "0000"))
        assertTrue(!com.vumaretail.app.data.api.SessionStore.canUnlock("1234", ""))
    }
}
