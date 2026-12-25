# Regras ProGuard (nenhuma obfuscação necessária para o app WebView)
-keepclassmembers class br.ufrj.luchm.bancada.MainActivity$OfflineBridge {
    @android.webkit.JavascriptInterface <methods>;
}
