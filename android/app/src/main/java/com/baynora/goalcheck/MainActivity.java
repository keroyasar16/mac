package com.baynora.goalcheck;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.graphics.Color;
import android.net.Uri;
import android.os.Bundle;
import android.view.View;
import android.view.WindowInsets;
import android.webkit.CookieManager;
import android.webkit.GeolocationPermissions;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.ProgressBar;

public class MainActivity extends Activity {
    private WebView web;
    private LinearLayout root;
    private ProgressBar progress;
    private LinearLayout errorPanel;
    private final Uri origin = Uri.parse(BuildConfig.BASE_URL);

    private boolean trusted(Uri uri) {
        return "https".equals(uri.getScheme()) && origin.getHost().equals(uri.getHost())
            && (uri.getPort() == -1 || uri.getPort() == 443) && uri.getUserInfo() == null;
    }
    private void showError() {
        web.setVisibility(View.GONE);
        progress.setVisibility(View.GONE);
        errorPanel.setVisibility(View.VISIBLE);
    }
    private void load(String url) {
        errorPanel.setVisibility(View.GONE);
        web.setVisibility(View.VISIBLE);
        web.loadUrl(url);
    }
    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(Color.rgb(18,18,18));
        setContentView(root);
        // API 35/36 enforce edge-to-edge; keep native and web controls outside system bars.
        root.setOnApplyWindowInsetsListener((v, insets) -> {
            if (android.os.Build.VERSION.SDK_INT >= 30) {
                android.graphics.Insets bars = insets.getInsets(WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout() | WindowInsets.Type.ime());
                v.setPadding(bars.left, bars.top, bars.right, bars.bottom);
            } else {
                v.setPadding(insets.getSystemWindowInsetLeft(), insets.getSystemWindowInsetTop(), insets.getSystemWindowInsetRight(), insets.getSystemWindowInsetBottom());
            }
            return insets.consumeSystemWindowInsets();
        });
        root.requestApplyInsets();
        LinearLayout toolbar = new LinearLayout(this);
        Button home = new Button(this); home.setText("Ana sayfa"); home.setOnClickListener(v -> load(BuildConfig.BASE_URL));
        Button refresh = new Button(this); refresh.setText("Yenile"); refresh.setOnClickListener(v -> { String current = web.getUrl(); load(current != null && trusted(Uri.parse(current)) ? current : BuildConfig.BASE_URL); });
        Button privacy = new Button(this); privacy.setText("Gizlilik"); privacy.setOnClickListener(v -> load(BuildConfig.BASE_URL + "gizlilik"));
        toolbar.addView(home, new LinearLayout.LayoutParams(0, -2, 1));
        toolbar.addView(refresh, new LinearLayout.LayoutParams(0, -2, 1));
        toolbar.addView(privacy, new LinearLayout.LayoutParams(0, -2, 1));
        root.addView(toolbar);
        progress = new ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal);
        progress.setIndeterminate(true); root.addView(progress);
        errorPanel = new LinearLayout(this); errorPanel.setOrientation(LinearLayout.VERTICAL);
        Button retry = new Button(this); retry.setText("Ba\u011flant\u0131 kurulamad\u0131. Yeniden dene");
        retry.setOnClickListener(v -> load(BuildConfig.BASE_URL)); errorPanel.addView(retry);
        root.addView(errorPanel); errorPanel.setVisibility(View.GONE);
        web = new WebView(this); root.addView(web, new LinearLayout.LayoutParams(-1, 0, 1));
        WebSettings settings = web.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setAllowFileAccess(false);
        settings.setAllowContentAccess(false);
        settings.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        settings.setSupportMultipleWindows(false);
        settings.setCacheMode(WebSettings.LOAD_DEFAULT);
        settings.setAppCacheEnabled(true);
        settings.setDatabaseEnabled(false);
        settings.setGeolocationEnabled(false);
        settings.setMediaPlaybackRequiresUserGesture(false);
        settings.setUserAgentString(settings.getUserAgentString() + " Goalcheck/Android");
        CookieManager.getInstance().setAcceptThirdPartyCookies(web, false);
        CookieManager.getInstance().setAcceptCookie(true);
        WebView.setWebContentsDebuggingEnabled(BuildConfig.DEBUG);
        web.setWebViewClient(new WebViewClient() {
            @Override public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                Uri uri = request.getUrl();
                if (trusted(uri)) return false;
                if (request.isForMainFrame() && "https".equals(uri.getScheme())) {
                    new AlertDialog.Builder(MainActivity.this).setMessage("Bu ba\u011flant\u0131 harici taray\u0131c\u0131da a\u00e7\u0131lacak.")
                        .setNegativeButton("Vazge\u00e7", null).setPositiveButton("A\u00e7", (d, which) -> {
                            try { startActivity(new Intent(Intent.ACTION_VIEW, uri)); }
                            catch (android.content.ActivityNotFoundException ignored) { }
                        }).show();
                }
                return true;
            }
            @Override public void onPageStarted(WebView view, String url, android.graphics.Bitmap icon) {
                progress.setVisibility(View.VISIBLE);
            }
            @Override public void onPageFinished(WebView view, String url) { progress.setVisibility(View.GONE); }
            @Override public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError error) {
                if (request.isForMainFrame()) showError();
            }
            @Override public void onReceivedHttpError(WebView view, WebResourceRequest request, WebResourceResponse response) {
                if (request.isForMainFrame()) showError();
            }
        });
        web.setWebChromeClient(new WebChromeClient() {
            @Override public void onProgressChanged(WebView view, int newProgress) {
                if (newProgress < 100) progress.setVisibility(View.VISIBLE);
                else progress.setVisibility(View.GONE);
            }
            @Override public void onGeolocationPermissionsShowPrompt(String origin, GeolocationPermissions.Callback callback) {
                callback.invoke(origin, false, false);
            }
            @Override public boolean onShowFileChooser(WebView webView, ValueCallback<Uri[]> filePathCallback, FileChooserParams fileChooserParams) {
                return false;
            }
        });
        if (state == null || web.restoreState(state) == null) load(BuildConfig.BASE_URL);
    }
    @Override public void onSaveInstanceState(Bundle out) { web.saveState(out); super.onSaveInstanceState(out); }
    @Override public void onBackPressed() {
        if (web.canGoBack()) { errorPanel.setVisibility(View.GONE); web.setVisibility(View.VISIBLE); web.goBack(); }
        else super.onBackPressed();
    }
    @Override public void onPause() { web.onPause(); super.onPause(); }
    @Override public void onResume() { super.onResume(); web.onResume(); }
    @Override public void onDestroy() { root.removeView(web); web.destroy(); super.onDestroy(); }
}
