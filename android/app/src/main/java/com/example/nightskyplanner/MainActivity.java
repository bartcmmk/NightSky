package com.example.nightskyplanner;

import android.Manifest;
import android.annotation.SuppressLint;
import android.app.Activity;
import android.content.pm.PackageManager;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.view.ViewGroup;
import android.webkit.GeolocationPermissions;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;
import android.widget.TextView;

import com.chaquo.python.PyObject;
import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;

import java.io.IOException;
import java.net.HttpURLConnection;
import java.net.URL;

public class MainActivity extends Activity {
    private static final String LOCAL_URL = "http://127.0.0.1:8765/";
    private static final String HEALTH_URL = "http://127.0.0.1:8765/api/config";
    private static final int MAX_STARTUP_ATTEMPTS = 90;
    private static final int LOCATION_PERMISSION_REQUEST = 4201;
    private final Handler handler = new Handler(Looper.getMainLooper());
    private WebView webView;
    private TextView loadingText;
    private int startupAttempts = 0;
    private GeolocationPermissions.Callback pendingGeolocationCallback;
    private String pendingGeolocationOrigin;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        buildLayout();
        startPythonServer();
        waitForServerThenLoad();
    }

    @SuppressLint("SetJavaScriptEnabled")
    private void buildLayout() {
        FrameLayout root = new FrameLayout(this);

        loadingText = new TextView(this);
        loadingText.setText(R.string.loading_text);
        loadingText.setTextSize(16);
        loadingText.setPadding(32, 32, 32, 32);
        root.addView(
            loadingText,
            new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.WRAP_CONTENT
            )
        );

        webView = new WebView(this);
        WebSettings settings = webView.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setBuiltInZoomControls(false);
        settings.setDisplayZoomControls(false);
        settings.setLoadWithOverviewMode(true);
        settings.setUseWideViewPort(true);
        settings.setGeolocationEnabled(true);
        webView.setWebChromeClient(new WebChromeClient() {
            @Override
            public void onGeolocationPermissionsShowPrompt(
                String origin,
                GeolocationPermissions.Callback callback
            ) {
                handleGeolocationRequest(origin, callback);
            }
        });
        webView.setWebViewClient(new WebViewClient() {
            @Override
            public void onPageFinished(WebView view, String url) {
                loadingText.setText("");
            }

            @Override
            public void onReceivedError(
                WebView view,
                WebResourceRequest request,
                WebResourceError error
            ) {
                if (request.isForMainFrame()) {
                    loadingText.setText(R.string.retrying_text);
                    handler.postDelayed(MainActivity.this::waitForServerThenLoad, 750);
                }
            }
        });
        root.addView(
            webView,
            new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.MATCH_PARENT
            )
        );

        setContentView(root);
    }

    private boolean hasLocationPermission() {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.M) {
            return true;
        }
        return checkSelfPermission(Manifest.permission.ACCESS_FINE_LOCATION)
                == PackageManager.PERMISSION_GRANTED
            || checkSelfPermission(Manifest.permission.ACCESS_COARSE_LOCATION)
                == PackageManager.PERMISSION_GRANTED;
    }

    private void handleGeolocationRequest(
        String origin,
        GeolocationPermissions.Callback callback
    ) {
        // Only the app's own local page may use the phone's location.
        if (origin == null || !origin.startsWith("http://127.0.0.1:8765")) {
            callback.invoke(origin, false, false);
            return;
        }
        if (hasLocationPermission()) {
            callback.invoke(origin, true, false);
            return;
        }
        pendingGeolocationOrigin = origin;
        pendingGeolocationCallback = callback;
        requestPermissions(
            new String[] {
                Manifest.permission.ACCESS_FINE_LOCATION,
                Manifest.permission.ACCESS_COARSE_LOCATION
            },
            LOCATION_PERMISSION_REQUEST
        );
    }

    @Override
    public void onRequestPermissionsResult(
        int requestCode,
        String[] permissions,
        int[] grantResults
    ) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults);
        if (requestCode != LOCATION_PERMISSION_REQUEST || pendingGeolocationCallback == null) {
            return;
        }
        boolean granted = false;
        for (int result : grantResults) {
            if (result == PackageManager.PERMISSION_GRANTED) {
                granted = true;
                break;
            }
        }
        pendingGeolocationCallback.invoke(pendingGeolocationOrigin, granted, false);
        pendingGeolocationCallback = null;
        pendingGeolocationOrigin = null;
    }

    private void startPythonServer() {
        Thread serverThread = new Thread(() -> {
            try {
                if (!Python.isStarted()) {
                    Python.start(new AndroidPlatform(this));
                }
                Python python = Python.getInstance();
                PyObject module = python.getModule("android_entry");
                module.callAttr("start_server");
            } catch (Exception error) {
                runOnUiThread(() -> loadingText.setText(
                    getString(R.string.server_failed_text, error.getMessage())
                ));
            }
        });
        serverThread.setName("nightsky-python-server");
        serverThread.setDaemon(true);
        serverThread.start();
    }

    private void waitForServerThenLoad() {
        startupAttempts += 1;
        loadingText.setText(getString(R.string.starting_text, startupAttempts));

        Thread healthThread = new Thread(() -> {
            if (serverIsReady()) {
                runOnUiThread(() -> webView.loadUrl(LOCAL_URL));
                return;
            }

            runOnUiThread(() -> {
                if (startupAttempts < MAX_STARTUP_ATTEMPTS) {
                    handler.postDelayed(this::waitForServerThenLoad, 750);
                } else {
                    loadingText.setText(R.string.server_timeout_text);
                }
            });
        });
        healthThread.setName("nightsky-server-health-check");
        healthThread.setDaemon(true);
        healthThread.start();
    }

    private boolean serverIsReady() {
        HttpURLConnection connection = null;
        try {
            URL url = new URL(HEALTH_URL);
            connection = (HttpURLConnection) url.openConnection();
            connection.setConnectTimeout(500);
            connection.setReadTimeout(500);
            connection.setRequestMethod("GET");
            return connection.getResponseCode() == 200;
        } catch (IOException error) {
            return false;
        } finally {
            if (connection != null) {
                connection.disconnect();
            }
        }
    }

    @Override
    public void onBackPressed() {
        if (webView != null && webView.canGoBack()) {
            webView.goBack();
        } else {
            super.onBackPressed();
        }
    }
}
