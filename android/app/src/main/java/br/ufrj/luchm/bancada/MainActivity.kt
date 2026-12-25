package br.ufrj.luchm.bancada

import android.annotation.SuppressLint
import android.content.Context
import android.content.Intent
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import android.net.Uri
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.webkit.JavascriptInterface
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.Toast
import androidx.activity.OnBackPressedCallback
import androidx.appcompat.app.AppCompatActivity
import org.json.JSONObject
import java.io.File
import java.io.FileInputStream
import java.io.FileOutputStream
import java.net.HttpURLConnection
import java.net.URL
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.TimeZone
import java.util.concurrent.Executors

class MainActivity : AppCompatActivity() {

    companion object {
        const val BASE_URL = "https://fabiomg-pixel.github.io/bancada-comentada/"
        const val BASE_HOST = "fabiomg-pixel.github.io"
        const val BASE_PATH_PREFIX = "/bancada-comentada/"
        private const val PREFS = "bancada_offline_prefs"
        private const val KEY_UPDATED_AT = "atualizado_em"
        private const val KEY_FILE_COUNT = "arquivos"
    }

    private lateinit var webView: WebView
    private val mainHandler = Handler(Looper.getMainLooper())
    private val executor = Executors.newSingleThreadExecutor()
    private lateinit var offlineDir: File

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)

        offlineDir = File(filesDir, "offline_site")
        if (!offlineDir.exists()) offlineDir.mkdirs()

        webView = WebView(this)
        setContentView(webView)

        val settings = webView.settings
        settings.javaScriptEnabled = true
        settings.domStorageEnabled = true
        settings.databaseEnabled = true
        settings.allowFileAccess = true
        settings.mediaPlaybackRequiresUserGesture = false
        settings.cacheMode = if (isOnline()) WebSettings.LOAD_DEFAULT else WebSettings.LOAD_CACHE_ELSE_NETWORK
        settings.userAgentString = "${settings.userAgentString} BancadaComentadaAPK/1.0"

        webView.addJavascriptInterface(OfflineBridge(), "BancadaNative")
        webView.webChromeClient = WebChromeClient()
        webView.webViewClient = object : WebViewClient() {
            override fun shouldInterceptRequest(
                view: WebView?,
                request: WebResourceRequest?
            ): WebResourceResponse? {
                val url = request?.url ?: return null
                if (url.host != BASE_HOST) return null
                val rawPath = url.path ?: return null
                if (!rawPath.startsWith(BASE_PATH_PREFIX)) return null

                var rel = rawPath.removePrefix(BASE_PATH_PREFIX).trimStart('/')
                if (rel.isEmpty()) rel = "index.html"
                if (rel.contains("..")) return null

                val mime = guessMime(rel)
                val encoding = if (mime.startsWith("text/") || mime == "application/json" || mime == "application/javascript") "UTF-8" else null

                // 1. Se o arquivo já foi baixado no armazenamento offline do app, serve instantaneamente
                val localFile = File(offlineDir, rel)
                if (localFile.exists() && localFile.isFile && localFile.length() > 0) {
                    return try {
                        val headers = mutableMapOf(
                            "Access-Control-Allow-Origin" to "*",
                            "Cache-Control" to "no-cache"
                        )
                        if (rel.endsWith(".mp3", ignoreCase = true)) {
                            headers["Accept-Ranges"] = "bytes"
                        }
                        WebResourceResponse(mime, encoding, 200, "OK", headers, FileInputStream(localFile))
                    } catch (_: Exception) {
                        null
                    }
                }

                // 2. Se estiver offline, tenta o snapshot pré-embutido no APK (assets/www/)
                if (!isOnline()) {
                    try {
                        val assetStream = assets.open("www/$rel")
                        return WebResourceResponse(
                            mime, encoding, 200, "OK",
                            mapOf("Access-Control-Allow-Origin" to "*"),
                            assetStream
                        )
                    } catch (_: Exception) {
                        // segue nulo se não houver asset
                    }
                }

                return null
            }

            override fun shouldOverrideUrlLoading(view: WebView?, request: WebResourceRequest?): Boolean {
                val uri = request?.url ?: return false
                val scheme = uri.scheme?.lowercase(Locale.ROOT) ?: return false

                // Mantém navegação interna dentro da WebView
                if ((scheme == "https" || scheme == "http") && uri.host == BASE_HOST && (uri.path ?: "").startsWith(BASE_PATH_PREFIX)) {
                    return false
                }

                // Abre obsidian:// (notas do LUCHM_Brain) ou links externos (DOI, PubMed, Drive)
                return try {
                    val intent = Intent(Intent.ACTION_VIEW, uri)
                    intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                    startActivity(intent)
                    true
                } catch (_: Exception) {
                    if (scheme == "obsidian") {
                        Toast.makeText(
                            this@MainActivity,
                            "App Obsidian não encontrado neste aparelho.",
                            Toast.LENGTH_SHORT
                        ).show()
                    }
                    true
                }
            }
        }

        onBackPressedDispatcher.addCallback(this, object : OnBackPressedCallback(true) {
            override fun handleOnBackPressed() {
                if (webView.canGoBack()) webView.goBack() else finish()
            }
        })

        // Sempre carrega pela URL canônica; o interceptor serve do disco/assets quando offline
        webView.loadUrl(BASE_URL)
    }

    override fun onDestroy() {
        super.onDestroy()
        executor.shutdownNow()
    }

    private fun isOnline(): Boolean {
        val cm = getSystemService(Context.CONNECTIVITY_SERVICE) as? ConnectivityManager ?: return false
        val net = cm.activeNetwork ?: return false
        val caps = cm.getNetworkCapabilities(net) ?: return false
        return caps.hasCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET)
    }

    private fun guessMime(path: String): String {
        val p = path.lowercase(Locale.ROOT)
        return when {
            p.endsWith(".html") -> "text/html"
            p.endsWith(".json") -> "application/json"
            p.endsWith(".js") -> "application/javascript"
            p.endsWith(".css") -> "text/css"
            p.endsWith(".webmanifest") -> "application/manifest+json"
            p.endsWith(".png") -> "image/png"
            p.endsWith(".jpg") || p.endsWith(".jpeg") -> "image/jpeg"
            p.endsWith(".svg") -> "image/svg+xml"
            p.endsWith(".mp3") -> "audio/mpeg"
            p.endsWith(".txt") -> "text/plain"
            p.endsWith(".epub") -> "application/epub+zip"
            else -> "application/octet-stream"
        }
    }

    private fun dirSize(dir: File): Long {
        if (!dir.exists()) return 0L
        var sum = 0L
        dir.walkTopDown().forEach { if (it.isFile) sum += it.length() }
        return sum
    }

    private fun isoNow(): String {
        val sdf = SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss'Z'", Locale.US)
        sdf.timeZone = TimeZone.getTimeZone("UTC")
        return sdf.format(Date())
    }

    private fun emitProgress(pct: Int, label: String, done: Boolean, total: Int) {
        val safeLabel = JSONObject.quote(label)
        val js = "window.__onOfflineProgress && window.__onOfflineProgress($pct, $safeLabel, $done, $total);"
        mainHandler.post { webView.evaluateJavascript(js, null) }
    }

    inner class OfflineBridge {

        @JavascriptInterface
        fun getOfflineStatus(): String {
            val prefs = getSharedPreferences(PREFS, Context.MODE_PRIVATE)
            val bytes = dirSize(offlineDir)
            val updatedAt = prefs.getString(KEY_UPDATED_AT, "") ?: ""
            val count = prefs.getInt(KEY_FILE_COUNT, 0)
            val obj = JSONObject()
            obj.put("pronto", bytes > 100_000L && File(offlineDir, "index.html").exists())
            obj.put("bytes", bytes)
            obj.put("atualizado_em", updatedAt)
            obj.put("arquivos", count)
            return obj.toString()
        }

        @JavascriptInterface
        fun downloadOfflineBundle(includeAudio: Boolean) {
            executor.execute {
                val files = mutableListOf(
                    "index.html",
                    "manifest.webmanifest",
                    "icons/icon-192.png",
                    "icons/icon-512.png",
                    "data/edicao_atual.json",
                    "data/revisoes.json",
                    "data/obsidian_conexoes.json",
                    "data/interacoes.json",
                    "data/importados.json",
                    "audio/briefing_atual.txt",
                    "leitura/leitura_atual.epub"
                )
                if (includeAudio) {
                    files.add("audio/briefing_atual.mp3")
                }

                var ok = 0
                val total = files.size
                emitProgress(2, "Iniciando download do pacote offline…", false, total)

                files.forEachIndexed { idx, rel ->
                    val pctBase = ((idx.toFloat() / total) * 96f).toInt()
                    emitProgress(pctBase, "Baixando (${idx + 1}/$total): $rel", false, total)
                    val target = File(offlineDir, rel)
                    target.parentFile?.mkdirs()
                    val tmp = File(target.parentFile, "${target.name}.tmp")
                    try {
                        val conn = URL("$BASE_URL$rel?offline=${System.currentTimeMillis()}").openConnection() as HttpURLConnection
                        conn.connectTimeout = 15000
                        conn.readTimeout = 60000
                        conn.instanceFollowRedirects = true
                        conn.requestMethod = "GET"
                        if (conn.responseCode in 200..299) {
                            conn.inputStream.use { input ->
                                FileOutputStream(tmp).use { output ->
                                    input.copyTo(output, bufferSize = 16 * 1024)
                                }
                            }
                            if (tmp.length() > 0) {
                                if (target.exists()) target.delete()
                                tmp.renameTo(target)
                                ok++
                            } else {
                                tmp.delete()
                            }
                        } else {
                            tmp.delete()
                        }
                        conn.disconnect()
                    } catch (_: Exception) {
                        if (tmp.exists()) tmp.delete()
                    }
                }

                val prefs = getSharedPreferences(PREFS, Context.MODE_PRIVATE)
                prefs.edit()
                    .putString(KEY_UPDATED_AT, isoNow())
                    .putInt(KEY_FILE_COUNT, ok)
                    .apply()

                val msg = "✅ Pronto para offline: $ok/$total arquivos salvos no aparelho."
                emitProgress(100, msg, true, total)
            }
        }

        @JavascriptInterface
        fun clearOfflineCache() {
            executor.execute {
                offlineDir.deleteRecursively()
                offlineDir.mkdirs()
                getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit().clear().apply()
                emitProgress(0, "Cache offline removido.", true, 0)
            }
        }
    }
}
