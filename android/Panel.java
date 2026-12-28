package gol.pusulasi;

import android.app.Activity;
import android.content.Intent;
import android.graphics.Color;
import android.net.Uri;
import android.os.Bundle;
import android.os.SystemClock;
import android.webkit.*;

/** Yayindaki paneli tam ekran acar. Parola ve sanal kuponlar yalniz telefonda, uygulamanin kendi alaninda kalir. */
public class Panel extends Activity {
    static final String SITE = "ugurk26.github.io", YOL = "/gol-pusulasi/", ADRES = "https://" + SITE + YOL;
    static final int CAM = Color.rgb(11, 93, 85), ZEMIN = Color.rgb(233, 241, 238);
    WebView w; long yuklendi;

    @Override protected void onCreate(Bundle b) {
        super.onCreate(b);
        getWindow().setStatusBarColor(CAM); getWindow().setNavigationBarColor(CAM);
        w = new WebView(this); w.setBackgroundColor(ZEMIN); setContentView(w);
        WebSettings s = w.getSettings(); s.setJavaScriptEnabled(true); s.setDomStorageEnabled(true); s.setAllowFileAccess(false); s.setAllowContentAccess(false);
        w.setWebViewClient(new WebViewClient() {
            @Override public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest r) {
                Uri u = r.getUrl();
                if ("https".equals(u.getScheme()) && SITE.equals(u.getHost()) && u.getPath() != null && u.getPath().startsWith(YOL)) return false;
                if ("https".equals(u.getScheme())) try { startActivity(new Intent(Intent.ACTION_VIEW, u)); } catch (android.content.ActivityNotFoundException e) { }
                return true;
            }
            @Override public void onReceivedError(WebView v, WebResourceRequest r, WebResourceError e) {
                if (r.isForMainFrame()) { yuklendi = 0; v.loadDataWithBaseURL(null, "<meta name=viewport content='width=device-width'><body style='background:#e9f1ee;color:#12312c;font:18px sans-serif;padding:30px'><h2>Panel açılamadı</h2><p>İnternet bağlantını kontrol et.</p><p><a style='color:#0b5d55' href='" + ADRES + "'>Yeniden dene</a></p>", "text/html", "utf-8", null); }
            }
            @Override public boolean onRenderProcessGone(WebView v, RenderProcessGoneDetail d) { recreate(); return true; }
        });
        ac();
    }

    void ac() { yuklendi = SystemClock.elapsedRealtime(); w.loadUrl(ADRES); }

    // uygulama arka planda kaldiysa eski oran gosterilmesin
    @Override protected void onStart() { super.onStart(); if (SystemClock.elapsedRealtime() - yuklendi > 15 * 60_000) ac(); }

    @Override public void onBackPressed() { if (w.canGoBack()) w.goBack(); else super.onBackPressed(); }

    @Override protected void onDestroy() { w.destroy(); super.onDestroy(); }
}
