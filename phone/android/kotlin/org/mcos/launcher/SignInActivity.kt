// SPDX-License-Identifier: GPL-3.0-or-later
package org.mcos.launcher

import android.annotation.SuppressLint
import android.net.Uri
import android.os.Bundle
import android.webkit.CookieManager
import android.webkit.WebResourceError
import android.webkit.WebResourceRequest
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.activity.ComponentActivity
import androidx.activity.OnBackPressedCallback
import androidx.core.view.ViewCompat
import androidx.core.view.WindowInsetsCompat

/** Microsoft's own sign-in page. The launcher never sees the password, only the code the page ends with. */
class SignInActivity : ComponentActivity() {
    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val web = WebView(this)
        web.settings.javaScriptEnabled = true
        web.settings.domStorageEnabled = true
        web.webViewClient = object : WebViewClient() {
            override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest) = look(request.url)
            override fun onReceivedError(view: WebView, request: WebResourceRequest, error: WebResourceError) {
                if (!request.isForMainFrame || look(request.url)) return
                Game.told("problem", "Microsoft's sign-in page didn't load. Is the phone connected to the internet?")
                finish()
            }
        }
        setContentView(web)
        ViewCompat.setOnApplyWindowInsetsListener(web) { v, all ->
            val bars = all.getInsets(WindowInsetsCompat.Type.systemBars() or WindowInsetsCompat.Type.displayCutout() or WindowInsetsCompat.Type.ime())
            v.setPadding(bars.left, bars.top, bars.right, bars.bottom)
            WindowInsetsCompat.CONSUMED
        }
        onBackPressedDispatcher.addCallback(this, object : OnBackPressedCallback(true) {
            override fun handleOnBackPressed() = if (web.canGoBack()) web.goBack() else finish()
        })
        if (savedInstanceState != null) web.restoreState(savedInstanceState)
        else CookieManager.getInstance().removeAllCookies {
            web.loadUrl("https://login.live.com/oauth20_authorize.srf?client_id=00000000402b5328&response_type=code" +
                "&scope=service%3A%3Auser.auth.xboxlive.com%3A%3AMBI_SSL&redirect_url=https%3A%2F%2Flogin.live.com%2Foauth20_desktop.srf")
        }
        this.web = web
    }

    private lateinit var web: WebView
    override fun onSaveInstanceState(outState: Bundle) { super.onSaveInstanceState(outState); web.saveState(outState) }

    private fun look(url: Uri): Boolean {
        val code = if (url.scheme.orEmpty().startsWith("ms-xal-")) url.toString().substringAfter("code=", "").substringBefore('&') else ""
        if (code.isNotEmpty()) { Game.told("busy", "Signing in"); Game.signedIn(Uri.decode(code)) }
        else if (!url.toString().contains("res=cancel") && !url.scheme.orEmpty().startsWith("ms-xal-")) return false
        finish()
        return true
    }
}
