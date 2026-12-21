package com.vumaretail.app

import android.app.Application
import coil.ImageLoader
import coil.ImageLoaderFactory
import com.vumaretail.app.data.api.SessionStore

class VumaApplication : Application(), ImageLoaderFactory {
    lateinit var container: AppContainer
        private set

    override fun onCreate() {
        super.onCreate()
        container = AppContainer(this)
        container.scheduler.schedulePeriodicSync()
        if (container.sessionStore.current.loggedIn) {
            container.scheduler.requestDataSync()
            container.scheduler.requestOrderReplay()
            if (AppRole.current == AppRole.REPS || AppRole.current == AppRole.DISPATCH) {
                container.scheduler.schedulePeriodicLocation()
                container.scheduler.requestLocationPing()
            }
        }
    }

    override fun newImageLoader(): ImageLoader = ImageLoader.Builder(this)
        .okHttpClient(container.api.client)
        .crossfade(true)
        .build()

    val sessionStore: SessionStore
        get() = container.sessionStore
}
