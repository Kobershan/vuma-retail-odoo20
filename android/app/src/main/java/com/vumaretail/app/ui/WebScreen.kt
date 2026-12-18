package com.vumaretail.app.ui

import android.webkit.CookieManager
import android.webkit.WebChromeClient
import android.webkit.WebView
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.vumaretail.app.VumaApplication
import com.vumaretail.app.data.api.SessionInfo
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import okhttp3.Cookie

/**
 * Embedded Odoo web app.  Cookies are shared with the REST client so the
 * native screens and the web view stay signed in together.
 */
@Composable
fun WebScreen(
    vm: AppViewModel,
    session: SessionInfo,
    initialUrl: String? = null,
) {
    val context = LocalContext.current
    val cookieJar = remember {
        (context.applicationContext as VumaApplication).container.cookieJar
    }

    var progress by remember { mutableIntStateOf(0) }
    var loading by remember { mutableStateOf(true) }
    val targetUrl = initialUrl?.takeIf { it.isNotBlank() } ?: session.webUrl
    var currentUrl by remember(targetUrl) { mutableStateOf(targetUrl) }

    val webView = remember {
        WebView(context).apply {
            settings.javaScriptEnabled = true
            settings.domStorageEnabled = true
            settings.setSupportZoom(true)
            settings.builtInZoomControls = true
            settings.displayZoomControls = false
            settings.loadWithOverviewMode = true
            settings.useWideViewPort = true
            settings.mixedContentMode =
                android.webkit.WebSettings.MIXED_CONTENT_COMPATIBILITY_MODE
            CookieManager.getInstance().setAcceptCookie(true)
            CookieManager.getInstance().setAcceptThirdPartyCookies(this, true)
            webViewClient = object : android.webkit.WebViewClient() {
                override fun doUpdateVisitedHistory(
                    view: WebView?,
                    url: String?,
                    isReload: Boolean,
                ) {
                    if (!url.isNullOrBlank()) currentUrl = url
                }

                override fun onPageStarted(view: WebView?, url: String?, favicon: android.graphics.Bitmap?) {
                    loading = true
                    if (!url.isNullOrBlank()) currentUrl = url
                }

                override fun onPageFinished(view: WebView?, url: String?) {
                    loading = false
                }
            }
            webChromeClient = object : WebChromeClient() {
                override fun onProgressChanged(view: WebView?, newProgress: Int) {
                    progress = newProgress
                    loading = newProgress < 100
                }
            }
        }
    }

    // Push the native session cookies into the web view before loading.
    DisposableEffect(targetUrl, cookieJar) {
        val target = targetUrl
        val url = target.toHttpUrlOrNull()
        if (url != null) {
            val manager = CookieManager.getInstance()
            cookieJar.loadForRequest(url).forEach { cookie ->
                val header = buildString {
                    append(cookie.name).append('=').append(cookie.value)
                    cookie.domain.takeIf { it.isNotBlank() }
                        ?.let { append("; domain=").append(it) }
                    cookie.path.takeIf { it.isNotBlank() }
                        ?.let { append("; path=").append(it) }
                }
                manager.setCookie(target, header)
            }
            manager.flush()
            webView.loadUrl(target)
        }
        onDispose {
            // Keep any sign-in that happened inside the web view.
            val cookies = CookieManager.getInstance().getCookie(target)
                ?: return@onDispose
            val parsed = url ?: return@onDispose
            cookies.split(";").forEach { raw ->
                val trimmed = raw.trim()
                val separator = trimmed.indexOf('=')
                if (separator <= 0) return@forEach
                val cookie = Cookie.Builder()
                    .name(trimmed.substring(0, separator))
                    .value(trimmed.substring(separator + 1))
                    .domain(parsed.host)
                    .path("/")
                    .expiresAt(System.currentTimeMillis() + 8L * 60 * 60 * 1000)
                    .build()
                cookieJar.saveFromResponse(parsed, listOf(cookie))
            }
        }
    }

    BackHandler(enabled = webView.canGoBack()) {
        webView.goBack()
    }

    Column(Modifier.fillMaxSize()) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 20.dp, vertical = 4.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text(
                text = currentUrl.ifBlank { session.webUrl },
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
                modifier = Modifier.weight(1f),
            )
            IconButton(onClick = { webView.reload() }) {
                Icon(Icons.Default.Refresh, contentDescription = "Reload")
            }
        }
        if (loading) {
            LinearProgressIndicator(
                progress = { progress / 100f },
                modifier = Modifier.fillMaxWidth(),
            )
        }
        AndroidView(
            factory = { webView },
            update = { view ->
                if (view.url.isNullOrBlank() && targetUrl.isNotBlank()) {
                    view.loadUrl(targetUrl)
                }
            },
            modifier = Modifier
                .fillMaxSize()
                .padding(bottom = 0.dp),
        )
    }
}
