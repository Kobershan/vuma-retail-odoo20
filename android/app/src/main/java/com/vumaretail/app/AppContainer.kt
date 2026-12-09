package com.vumaretail.app

import android.content.Context
import com.vumaretail.app.data.SyncRepository
import com.vumaretail.app.data.VumaRepository
import com.vumaretail.app.data.api.PersistentCookieJar
import com.vumaretail.app.data.api.SessionStore
import com.vumaretail.app.data.api.VumaApi
import com.vumaretail.app.data.db.VumaDatabase
import com.vumaretail.app.data.work.SyncScheduler

class AppContainer(context: Context) {
    val cookieJar = PersistentCookieJar(context)
    val api = VumaApi(cookieJar)
    val sessionStore = SessionStore(context)
    val database = VumaDatabase.build(context)
    val scheduler = SyncScheduler(context)
    val syncRepository = SyncRepository(api, sessionStore, database)
    val repository = VumaRepository(sessionStore, database, scheduler)
}
