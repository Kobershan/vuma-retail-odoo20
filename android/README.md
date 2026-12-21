# Vuma Retail Android app

Native Kotlin/Jetpack Compose client for the Vuma Retail Odoo system. It is
designed **tablet first**, collapses to a phone layout below 840 dp, and keeps
prices, stock, customers and related documents available offline.

Package: `com.vumaretail.app` · minSdk 26 · target/compileSdk 36

## What it does

| Area | Behaviour |
| --- | --- |
| Sign in | Against the Odoo server through the `vuma_mobile_api` add-on (`/vuma/mobile/login`). The API base is auto-discovered by probing `/vuma/mobile/health` under a few common path prefixes and is then cached. |
| Sync | Products/variants/packs, Vuma price lists, stock by company and warehouse, customers (with invoices, orders, deliveries), companies and warehouses are downloaded into Room. |
| Offline | Everything above is readable without a connection. A generation number stages each download, so a failed sync never replaces the last good data set. |
| Pricing | Unit prices come from `vuma.price.list` / `vuma.product.price.line` for the selected price list and quantity (including pack pricing). The product page shows the pack-size price table: pack sizes, new selling prices excluding and including VAT, VAT % and current selling price. Cost, gross profit and markup are shown only to managers and never in the field-rep app. The server stays authoritative when an order is submitted. |
| Cart & quotes | Lines are stored locally with their price. Checkout creates a queued quotation with a client UUID and is replayed idempotently by WorkManager. |
| Payments & credit notes | From a customer's invoices: record a payment against one or more of them, or raise a credit note (full or a chosen amount). Both queue offline with a client UUID and replay through `POST /vuma/mobile/actions`. |
| Orders | The queue shows `queued → sending → sent` (or `failed` with retry), and statuses can be refreshed from the server. Payments and credit notes appear in the same queue. |
| Receiving | Goods receipts keep each line's accepted, damaged and short quantities while moving between lines, ask for camera permission before taking damage photos, and support barcode scanning. |
| Stock take | Blind counting (system stock values stay hidden), barcode scanning, reset count, per-user stock-take permission, filters by company, location, supplier, department, subcategory, single item or lot, and spreadsheet-style loose / pack-size quantities. A difference requires a second count before manager approval. |
| Customer mode | Quantity + / − controls on each catalogue card, a live estimate total, the selected customer's credit limit / available credit / balance, and a Customer Details view with billing and delivery addresses, contact names and numbers. An estimate can exceed available credit; the app warns that the customer can pay the difference and still allows the quotation. |
| Quick lead quote | From Customers tap **New lead / quote**, capture the lead's contact, address and delivery details, and go straight to the catalogue. The lead is stored offline and the server creates the customer when the quotation replays. |
| Routes | **My route** shows the rep's planned customer visits and the driver's delivery trip in stop order with addresses, contacts, planned times, Navigate (map directions) and Call buttons, start/arrived/complete/skip updates and route progress. |
| Live vehicle tracking | Driver and rep apps send their last known GPS position every couple of minutes while open and periodically in the background. The back-office **Dispatch → Vehicle Tracker** shows live positions, vehicles, active routes and the selected person's map. |
| Office app | Native **Routes** tab plans ordered customer routes for drivers/reps (assignee, vehicle, date, stops, times, reordering, status actions). Native **Tracker** tab shows live people/vehicles, embedded OpenStreetMap map, coordinates, speed/accuracy and the selected route with stops. |
| Warehouse apps | Each warehouse app (Receiving, Picking, Dispatch, Office) has a company selector when the signed-in user can work in more than one company. |
| Web app | An embedded WebView shares the same session cookies, so the full Odoo web client stays signed in. |

## Layout behaviour

* **≥ 840 dp (tablets/landscape):** navigation rail on the left, and
  master-detail panes — catalogue list beside product detail, customer list
  beside customer detail.
* **< 840 dp (phones):** bottom navigation bar and single-pane screens with a
  back arrow on detail routes.

## Building

Requirements: JDK 17+ (21 recommended), Android SDK with platform 36 and
build-tools 36, network access to Google/Maven the first time.

```bash
cd android
JAVA_HOME=/usr/lib/jvm/java-21-openjdk-amd64 ./gradlew :app:assembleDebug
# APK: app/build/outputs/apk/debug/app-debug.apk
```

Install on a connected device or tablet:

```bash
adb install -r app/build/outputs/apk/debug/app-debug.apk
```

Unit tests:

```bash
JAVA_HOME=/usr/lib/jvm/java-21-openjdk-amd64 ./gradlew :app:testDebugUnitTest
```

### Default server

The default server URL and database come from Gradle properties and can be
overridden in `gradle.properties`:

```properties
vuma.defaultServer=https://102-68-97-93.sslip.io/vuma
vuma.defaultDatabase=vuma_retail
```

They are pre-filled on the sign-in screen and remain editable there.

### Release build

Signing material is read from `android/keystore.properties` (gitignored,
together with `android/keystore/`):

```properties
storeFile=../keystore/vuma-release.jks
storePassword=...
keyAlias=vuma
keyPassword=...
```

A keystore has already been generated at `android/keystore/vuma-release.jks`
with the password in that file. **Back both up** — without the key no future
version can be installed over an existing one. To make your own:

```bash
keytool -genkeypair -v -keystore keystore/vuma-release.jks -alias vuma \
  -keyalg RSA -keysize 2048 -validity 10000
```

Then sign the APK:

```bash
JAVA_HOME=/usr/lib/jvm/java-21-openjdk-amd64 ./gradlew :app:assembleRelease
# APK: app/build/outputs/apk/release/app-release.apk
```

If `keystore.properties` is missing the release build still succeeds but is
unsigned. `lintVital` is disabled for release builds because it downloads its
own artifacts; run `./gradlew :app:lint` explicitly when you want it.

Release builds are signed with the APK Signature Scheme v2 and v3. When a
tablet downloads an APK through a browser or file manager, Android asks for
"Install unknown apps" permission for that browser / file manager. Installing
directly from Google Drive uses Drive's own permission instead. Both paths
work; the APK itself is the same signed file.

Current shared distribution: `android/dist/Vuma-All-Apps-1.3.0-release.zip`
(individual APKs also in `android/dist/`).

Cleartext HTTP is allowed by the network security config so LAN deployments
(`http://192.168.x.x`) work; hosted HTTPS servers are unaffected.

## Project layout

```
app/src/main/java/com/vumaretail/app/
├── AppContainer.kt          # manual dependency wiring
├── VumaApplication.kt       # WorkManager scheduling + Coil client
├── MainActivity.kt
├── data/
│   ├── Models.kt            # DTOs (snake_case) + price/stock helpers
│   ├── SyncRepository.kt    # generation-staged download, order/action replay
│   ├── VumaRepository.kt    # flows, cart, checkout, queued payments/credits
│   ├── db/                  # Room entities, DAOs, database (v1 → v2 migration)
│   ├── api/                 # OkHttp client, cookie jar, session store
│   └── work/                # SyncWorker, OrderReplayWorker, ActionReplayWorker
└── ui/
    ├── VumaApp.kt           # responsive shell + navigation
    ├── AppViewModel.kt
    ├── LoginScreen.kt, DashboardScreen.kt, CatalogueScreen.kt,
    │   ProductDetailScreen.kt, CustomersScreen.kt, CustomerDetailScreen.kt,
    │   CartScreen.kt, OrdersScreen.kt, SettingsScreen.kt, WebScreen.kt,
    │   WarehouseScreen.kt, StockTakeScreen.kt, OfficeStockScreen.kt,
    │   InvoiceActions.kt    # record-payment / credit-note dialogs
    ├── components/Components.kt
    └── theme/Theme.kt       # navy #0F1E2B / yellow #FFDD00 / green #1F7A54
```

## Offline data and sync details

* `SessionInfo` (SharedPreferences) stores server, database, API/web base,
  user/company, selections (company, price list, customer), the active sync
  generation and last-sync metadata.
* Products and customers are keyed by `(id, generation)`; queries always filter
  by the active generation, so a half-finished download is invisible until it
  commits.
* Cookies live in `PersistentCookieJar` (SharedPreferences) and are shared by
  the REST client, Coil image loading and the embedded WebView.
* WorkManager runs an immediate sync after sign-in, a periodic sync every six
  hours, and an order replay worker with backoff. Failed replays keep the
  queued row; a 401 marks the session as expired instead of retrying forever.
* The database is at schema v2: `MIGRATION_1_2` adds `queued_actions` so an
  upgrade keeps already-queued quotations instead of wiping them.
* Payments and credit notes are replayed by `ActionReplayWorker`, which posts
  one action at a time and stops on a 401. A server-side `duplicate` result
  marks the row `sent` with the receipt or credit note name, so a retry can
  never post the same document twice.

## Server add-on

The endpoints used by this app live in `custom-addons/vuma_mobile_api` — see
that directory's README for installation and curl examples.
