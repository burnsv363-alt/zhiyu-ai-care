package com.zhiyu.care;

import android.os.Bundle;
import android.speech.tts.TextToSpeech;
import android.speech.tts.UtteranceProgressListener;
import android.webkit.JavascriptInterface;
import android.webkit.WebView;
import com.getcapacitor.BridgeActivity;
import java.util.Locale;

public class MainActivity extends BridgeActivity {
    private TextToSpeech nativeTts;
    private volatile boolean ttsReady = false;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);

        nativeTts = new TextToSpeech(this, status -> {
            if (status == TextToSpeech.SUCCESS) {
                int res = nativeTts.setLanguage(Locale.SIMPLIFIED_CHINESE);
                if (res == TextToSpeech.LANG_MISSING_DATA || res == TextToSpeech.LANG_NOT_SUPPORTED) {
                    nativeTts.setLanguage(Locale.CHINESE);
                }
                ttsReady = true;
            }
        });

        nativeTts.setOnUtteranceProgressListener(new UtteranceProgressListener() {
            @Override
            public void onStart(String utteranceId) {}

            @Override
            public void onDone(String utteranceId) {
                notifyTtsDone(utteranceId);
            }

            @Override
            public void onError(String utteranceId) {
                notifyTtsDone(utteranceId);
            }

            @Override
            public void onError(String utteranceId, int errorCode) {
                notifyTtsDone(utteranceId);
            }
        });

        if (getBridge() != null && getBridge().getWebView() != null) {
            WebView webView = getBridge().getWebView();
            webView.getSettings().setMediaPlaybackRequiresUserGesture(false);
            webView.addJavascriptInterface(new NativeTtsBridge(), "ZhiYuNativeTts");
        }
    }

    private void notifyTtsDone(String utteranceId) {
        if (utteranceId == null || getBridge() == null || getBridge().getWebView() == null) {
            return;
        }
        String safeId = utteranceId.replaceAll("[^A-Za-z0-9_\\-]", "");
        WebView webView = getBridge().getWebView();
        webView.post(() -> webView.evaluateJavascript(
            "window.__zhiyuNativeTtsDone && window.__zhiyuNativeTtsDone('" + safeId + "');",
            null
        ));
    }

    private final class NativeTtsBridge {
        @JavascriptInterface
        public boolean isReady() {
            return ttsReady && nativeTts != null;
        }

        @JavascriptInterface
        public boolean speak(String text, float rate, String utteranceId) {
            if (!ttsReady || nativeTts == null || text == null || text.trim().isEmpty()) {
                return false;
            }
            float clamped = Math.max(0.6f, Math.min(1.5f, rate));
            nativeTts.setSpeechRate(clamped);
            String uid = (utteranceId == null || utteranceId.isEmpty()) ? "u0" : utteranceId;
            int code = nativeTts.speak(text.trim(), TextToSpeech.QUEUE_FLUSH, null, uid);
            return code == TextToSpeech.SUCCESS;
        }

        @JavascriptInterface
        public void stop() {
            if (nativeTts != null) {
                nativeTts.stop();
            }
        }
    }

    @Override
    public void onDestroy() {
        if (nativeTts != null) {
            nativeTts.stop();
            nativeTts.shutdown();
            nativeTts = null;
        }
        super.onDestroy();
    }
}
