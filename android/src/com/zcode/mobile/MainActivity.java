package com.zcode.mobile;

import android.animation.ObjectAnimator;
import android.app.Activity;
import android.app.AlertDialog;
import android.app.Dialog;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.graphics.RectF;
import android.graphics.drawable.ColorDrawable;
import android.graphics.drawable.GradientDrawable;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.text.InputFilter;
import android.text.InputType;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.Window;
import android.view.WindowManager;
import android.webkit.CookieManager;
import android.webkit.JavascriptInterface;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.net.ConnectException;
import java.net.DatagramPacket;
import java.net.DatagramSocket;
import java.net.HttpURLConnection;
import java.net.InetAddress;
import java.net.InterfaceAddress;
import java.net.NetworkInterface;
import java.net.SocketTimeoutException;
import java.net.URL;
import java.net.UnknownHostException;
import java.util.ArrayList;
import java.util.Enumeration;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;

/**
 * ZCode Link 2.0
 *
 * 连接模型参考 WorkBuddy / 豆包手机版：设备身份 + 设备列表 + 配对凭证 + 会话语义。
 * 自建版把「厂商云」换成局域网自动发现 + Tailscale/隧道。
 *
 * 1. 自动发现同一 WiFi 下的电脑（UDP 37020 广播）
 * 2. 6 位配对码换一台手机专属的令牌
 * 3. 记住多台电脑、多个地址，换网络按顺序自动回退
 */
public class MainActivity extends Activity {

    private static final String PREFS = "zcode_link";
    private static final String K_PAIRED = "paired";
    private static final String K_CURRENT = "current";
    private static final String K_LEGACY_BASE = "base";
    private static final String K_LEGACY_TOKEN = "token";
    private static final String K_OFFICIAL_URL = "official_url";
    private static final String K_OFFICIAL_TS = "official_ts";

    private static final int BG = Color.rgb(8, 8, 10);
    private static final int PANEL = Color.rgb(20, 20, 24);
    private static final int PANEL_2 = Color.rgb(27, 27, 32);
    private static final int STROKE = Color.rgb(43, 43, 51);
    private static final int TEXT = Color.rgb(241, 241, 243);
    private static final int DIM = Color.rgb(157, 157, 167);
    private static final int FAINT = Color.rgb(104, 104, 114);
    private static final int ACCENT = Color.rgb(255, 122, 26);
    private static final int GREEN = Color.rgb(78, 201, 138);
    private static final int RED = Color.rgb(240, 106, 106);

    private SharedPreferences prefs;
    private FrameLayout root;
    private WebView web;
    private boolean errorShown;
    private boolean officialMode = false;
    private boolean officialExpiredShown = false;

    private LinearLayout foundBox;
    private TextView scanStatus;
    private View scanDot;
    private ObjectAnimator scanAnim;
    private int scanSeq;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        getWindow().setStatusBarColor(BG);
        getWindow().setNavigationBarColor(BG);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_DRAWS_SYSTEM_BAR_BACKGROUNDS);

        prefs = getSharedPreferences(PREFS, Context.MODE_PRIVATE);
        root = new FrameLayout(this);
        root.setBackgroundColor(BG);
        setContentView(root);

        migrateLegacy();
        JSONObject cur = currentDevice();
        if (cur != null && cur.optString("token").length() > 0) {
            connectDevice(cur);
        } else {
            showPairing();
        }
    }

    /* ================= 存储 ================= */

    private void migrateLegacy() {
        if (paired().length() > 0) return;
        String base = prefs.getString(K_LEGACY_BASE, "");
        String token = prefs.getString(K_LEGACY_TOKEN, "");
        if (base.isEmpty() || token.isEmpty()) {
            // 1.x 用的是另一个 prefs 文件，升级后无感接上
            SharedPreferences old = getSharedPreferences("zcode_mobile", Context.MODE_PRIVATE);
            base = old.getString("server", "");
            token = old.getString("token", "");
        }
        if (base.isEmpty() || token.isEmpty()) return;
        JSONObject d = new JSONObject();
        try {
            d.put("pcName", "我的电脑");
            d.put("base", norm(base));
            d.put("token", token);
            d.put("id", "legacy");
            JSONArray eps = new JSONArray();
            eps.put(norm(base));
            d.put("endpoints", eps);
            d.put("addedAt", System.currentTimeMillis());
            JSONArray arr = new JSONArray();
            arr.put(d);
            prefs.edit().putString(K_PAIRED, arr.toString())
                    .putString(K_CURRENT, "legacy").apply();
        } catch (Exception ignored) {
        }
    }

    private JSONArray paired() {
        try {
            return new JSONArray(prefs.getString(K_PAIRED, "[]"));
        } catch (Exception e) {
            return new JSONArray();
        }
    }

    private void savePaired(JSONArray arr) {
        prefs.edit().putString(K_PAIRED, arr.toString()).apply();
    }

    private JSONObject currentDevice() {
        String id = prefs.getString(K_CURRENT, "");
        if (id.isEmpty()) return null;
        JSONArray arr = paired();
        for (int i = 0; i < arr.length(); i++) {
            JSONObject d = arr.optJSONObject(i);
            if (d != null && id.equals(d.optString("id"))) return d;
        }
        return null;
    }

    private void saveDevice(String pcName, String base, String token, String id,
                            List<String> endpoints) {
        try {
            JSONArray arr = paired();
            JSONObject found = null;
            for (int i = 0; i < arr.length(); i++) {
                JSONObject d = arr.optJSONObject(i);
                if (d != null && d.optString("id").equals(id)) {
                    found = d;
                    break;
                }
            }
            if (found == null) {
                found = new JSONObject();
                found.put("id", id);
                found.put("addedAt", System.currentTimeMillis());
                arr.put(found);
            }
            found.put("pcName", pcName);
            found.put("base", base);
            found.put("token", token);
            JSONArray eps = new JSONArray();
            addUnique(eps, base);
            if (endpoints != null) for (String e : endpoints) addUnique(eps, e);
            found.put("endpoints", eps);
            savePaired(arr);
            prefs.edit().putString(K_CURRENT, id)
                    .putString(K_LEGACY_BASE, base)
                    .putString(K_LEGACY_TOKEN, token).apply();
        } catch (Exception e) {
            toast("保存配对信息失败：" + e.getMessage());
        }
    }

    private static void addUnique(JSONArray arr, String value) {
        if (value == null) return;
        String v = value.trim();
        if (v.isEmpty()) return;
        for (int i = 0; i < arr.length(); i++) {
            if (v.equals(arr.optString(i))) return;
        }
        arr.put(v);
    }

    private static void addUnique(List<String> list, String value) {
        if (value == null) return;
        String v = value.trim();
        if (!v.isEmpty() && !list.contains(v)) list.add(v);
    }

    private void updateDeviceEndpoints(String id, String base, JSONArray endpoints) {
        try {
            JSONArray arr = paired();
            for (int i = 0; i < arr.length(); i++) {
                JSONObject d = arr.optJSONObject(i);
                if (d != null && id.equals(d.optString("id"))) {
                    d.put("base", base);
                    d.put("endpoints", endpoints);
                    break;
                }
            }
            savePaired(arr);
        } catch (Exception ignored) {
        }
    }

    private void removeDevice(String id) {
        JSONArray arr = paired();
        JSONArray kept = new JSONArray();
        for (int i = 0; i < arr.length(); i++) {
            JSONObject d = arr.optJSONObject(i);
            if (d != null && !id.equals(d.optString("id"))) kept.put(d);
        }
        savePaired(kept);
        if (id.equals(prefs.getString(K_CURRENT, ""))) {
            String next = kept.length() > 0 ? kept.optJSONObject(0).optString("id") : "";
            prefs.edit().putString(K_CURRENT, next).apply();
        }
    }

    /* ================= 配对首页 ================= */

    private void showPairing() {
        cancelScan();
        releaseWeb();
        errorShown = false;
        officialMode = false;
        officialExpiredShown = false;
        root.removeAllViews();

        LinearLayout scrollBody = new LinearLayout(this);
        scrollBody.setOrientation(LinearLayout.VERTICAL);
        scrollBody.setPadding(dp(22), dp(28), dp(22), dp(30));

        // 品牌行
        LinearLayout brand = new LinearLayout(this);
        brand.setOrientation(LinearLayout.HORIZONTAL);
        brand.setGravity(Gravity.CENTER_VERTICAL);
        brand.addView(logo());
        LinearLayout brandText = new LinearLayout(this);
        brandText.setOrientation(LinearLayout.VERTICAL);
        brandText.setPadding(dp(10), 0, 0, 0);
        TextView brandName = tv("ZCode Link", 16, TEXT);
        brandName.setTypeface(null, android.graphics.Typeface.BOLD);
        brandText.addView(brandName);
        brandText.addView(tv("远程控制台 · v2.4.0", 11, FAINT));
        brand.addView(brandText);
        scrollBody.addView(brand);

        TextView h1 = tv("连接你的电脑", 26, TEXT);
        h1.setTypeface(null, android.graphics.Typeface.BOLD);
        h1.setPadding(0, dp(26), 0, 0);
        scrollBody.addView(h1);

        TextView sub = tv("手机和电脑在同一个 WiFi 时，下面会自动出现。\n不在同一网络？先开 Tailscale 或隧道，再手动填地址。", 13, DIM);
        sub.setLineSpacing(dp(3), 1f);
        sub.setPadding(0, dp(8), 0, 0);
        scrollBody.addView(sub);

        // 扫描状态
        LinearLayout statusRow = new LinearLayout(this);
        statusRow.setOrientation(LinearLayout.HORIZONTAL);
        statusRow.setGravity(Gravity.CENTER_VERTICAL);
        statusRow.setPadding(0, dp(24), 0, dp(8));

        scanDot = new View(this);
        GradientDrawable dotBg = new GradientDrawable();
        dotBg.setShape(GradientDrawable.OVAL);
        dotBg.setColor(ACCENT);
        scanDot.setBackground(dotBg);
        LinearLayout.LayoutParams dotLp = new LinearLayout.LayoutParams(dp(8), dp(8));
        dotLp.rightMargin = dp(8);
        statusRow.addView(scanDot, dotLp);

        scanStatus = tv("正在搜索附近的电脑…", 12, DIM);
        statusRow.addView(scanStatus);
        scrollBody.addView(statusRow);

        foundBox = new LinearLayout(this);
        foundBox.setOrientation(LinearLayout.VERTICAL);
        scrollBody.addView(foundBox);

        // 官方通道：ZCode 4.x 自带的移动端 Web 远程控制
        TextView officialLabel = tv("ZCode 自带", 12, FAINT);
        officialLabel.setPadding(0, dp(22), 0, dp(6));
        scrollBody.addView(officialLabel);
        scrollBody.addView(deviceCard(
                "官方远程",
                currentDevice() != null ? "完整界面 · 首次需登录同一账号" : "先配对一次电脑，才能取到链接",
                "推荐", this::openOfficial));

        // 已配对
        JSONArray arr = paired();
        if (arr.length() > 0) {
            TextView label = tv("已配对", 12, FAINT);
            label.setPadding(0, dp(22), 0, dp(8));
            scrollBody.addView(label);
            for (int i = 0; i < arr.length(); i++) {
                final JSONObject d = arr.optJSONObject(i);
                if (d == null) continue;
                boolean cur = d.optString("id").equals(prefs.getString(K_CURRENT, ""));
                scrollBody.addView(deviceCard(
                        d.optString("pcName", "电脑"),
                        prettyHost(d.optString("base")),
                        cur ? "上次连接" : "",
                        () -> connectDevice(d)));
            }
        }

        // 底部操作
        LinearLayout actions = new LinearLayout(this);
        actions.setOrientation(LinearLayout.HORIZONTAL);
        actions.setPadding(0, dp(24), 0, 0);

        TextView manual = ghostButton("手动输入地址");
        manual.setOnClickListener(v -> showManualDialog());
        actions.addView(manual, new LinearLayout.LayoutParams(0, dp(46), 1f));

        TextView rescan = ghostButton("重新搜索");
        LinearLayout.LayoutParams rlp = new LinearLayout.LayoutParams(0, dp(46), 1f);
        rlp.leftMargin = dp(10);
        rescan.setOnClickListener(v -> startScan());
        actions.addView(rescan, rlp);
        scrollBody.addView(actions);

        TextView tip = tv("配对码显示在电脑控制台窗口里（6 位数字）。\n发现不到电脑时，多半是校园网/酒店 WiFi 开了设备隔离，或 Windows 防火墙拦了 UDP 37020。", 11, Color.rgb(120, 120, 128));
        tip.setLineSpacing(dp(3), 1f);
        tip.setPadding(0, dp(22), 0, 0);
        scrollBody.addView(tip);

        ScrollView sc = new ScrollView(this);
        sc.setFillViewport(true);
        sc.addView(scrollBody);
        root.addView(sc, new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));

        startScan();
    }

    private void startScan() {
        cancelScan();
        if (foundBox == null) return;
        foundBox.removeAllViews();
        scanStatus.setText("正在搜索附近的电脑…");
        startPulse();
        final int seq = ++scanSeq;

        new Thread(() -> {
            List<Found> found = scanLan(3600);
            runOnUiThread(() -> {
                if (seq != scanSeq || isFinishing()) return;
                stopPulse();
                if (found.isEmpty()) {
                    scanStatus.setText("没有发现电脑");
                    TextView empty = tv("同一 WiFi 下仍看不到？点「手动输入地址」直接填电脑 IP（控制台里有）。", 12, FAINT);
                    empty.setLineSpacing(dp(3), 1f);
                    empty.setPadding(dp(2), dp(12), dp(2), 0);
                    foundBox.addView(empty);
                } else {
                    scanStatus.setText("发现 " + found.size() + " 台电脑");
                    for (Found f : found) {
                        foundBox.addView(deviceCard(f.name, f.host + ":" + f.port, "可配对",
                                () -> showCodeDialog("http://" + f.host + ":" + f.port,
                                        f.name, f.endpoints, f.requireCode)));
                    }
                }
            });
        }).start();
    }

    private void cancelScan() {
        scanSeq++;
        stopPulse();
    }

    private void startPulse() {
        if (scanDot == null) return;
        scanAnim = ObjectAnimator.ofFloat(scanDot, "alpha", 1f, 0.25f);
        scanAnim.setDuration(620);
        scanAnim.setRepeatMode(ObjectAnimator.REVERSE);
        scanAnim.setRepeatCount(ObjectAnimator.INFINITE);
        scanAnim.start();
    }

    private void stopPulse() {
        if (scanAnim != null) {
            scanAnim.cancel();
            scanAnim = null;
        }
        if (scanDot != null) scanDot.setAlpha(1f);
    }

    /* ================= 手动输入 ================= */

    private void showManualDialog() {
        Dialog d = baseDialog();
        LinearLayout box = dBox();

        box.addView(dTitle("手动连接"));
        TextView sub = tv("填电脑控制台里打印的地址，例如 192.168.1.5:8787\n如果开了隧道，填 https://xxx.trycloudflare.com", 12, DIM);
        sub.setLineSpacing(dp(3), 1f);
        sub.setPadding(0, dp(8), 0, dp(16));
        box.addView(sub);

        EditText addr = input("电脑地址", "", InputType.TYPE_TEXT_VARIATION_URI);
        addr.setFilters(new InputFilter[]{new InputFilter.LengthFilter(120)});
        box.addView(addr);

        TextView tip = tv("地址里带 ?k= 也没关系，会自动拆开。", 11, FAINT);
        tip.setPadding(dp(4), dp(6), 0, 0);
        box.addView(tip);

        LinearLayout row = new LinearLayout(this);
        row.setOrientation(LinearLayout.HORIZONTAL);
        row.setPadding(0, dp(18), 0, 0);

        TextView cancel = ghostButton("取消");
        cancel.setOnClickListener(v -> d.dismiss());
        row.addView(cancel, new LinearLayout.LayoutParams(0, dp(46), 1f));

        TextView go = accentButton("下一步");
        LinearLayout.LayoutParams glp = new LinearLayout.LayoutParams(0, dp(46), 1f);
        glp.leftMargin = dp(10);
        row.addView(go, glp);
        box.addView(row);

        TextView err = tv("", 12, RED);
        err.setPadding(dp(4), dp(8), 0, 0);
        box.addView(err);

        go.setOnClickListener(v -> {
            String raw = addr.getText().toString().trim();
            if (raw.isEmpty()) {
                err.setText("先填一个地址");
                return;
            }
            String token = null;
            if (raw.contains("/?k=")) {
                String[] parts = raw.split("/\\?k=", 2);
                raw = parts[0];
                token = parts[1];
            }
            final String base = norm(raw);
            final String legacyToken = token;
            go.setEnabled(false);
            err.setText("正在连接…");
            new Thread(() -> {
                String why = probe(base);
                if (why != null) {
                    runOnUiThread(() -> {
                        go.setEnabled(true);
                        err.setText("连不上：" + why);
                    });
                    return;
                }
                try {
                    if (legacyToken != null && legacyToken.length() > 0) {
                        final String t = legacyToken;
                        runOnUiThread(() -> {
                            d.dismiss();
                            saveDevice("我的电脑", base, t, "manual-" + base.hashCode(), one(base));
                            JSONObject dev = currentDevice();
                            if (dev != null) connectDevice(dev);
                        });
                        return;
                    }
                    JSONObject info = httpJson(base + "/api/pair/info", null, null, 6000);
                    List<String> eps = new ArrayList<>();
                    eps.add(base);
                    JSONArray lan = info.optJSONArray("lan");
                    int port = info.optInt("port", 8787);
                    if (lan != null) {
                        for (int i = 0; i < lan.length(); i++) {
                            String ip = lan.optString(i);
                            if (!ip.isEmpty()) eps.add("http://" + ip + ":" + port);
                        }
                    }
                    String pub = info.optString("publicUrl", "");
                    if (!pub.isEmpty()) eps.add(pub);
                    String name = info.optString("deviceName", "我的电脑");
                    boolean requireCode = info.optBoolean("requireCode", true);
                    runOnUiThread(() -> {
                        d.dismiss();
                        showCodeDialog(base, name, eps, requireCode);
                    });
                } catch (Exception e) {
                    runOnUiThread(() -> {
                        go.setEnabled(true);
                        err.setText("连不上：" + e.getMessage());
                    });
                }
            }).start();
        });

        d.setContentView(box);
        showDialog(d);
    }

    /* ================= 6 位配对码 ================= */

    private void showCodeDialog(String base, String pcName, List<String> endpoints, boolean requireCode) {
        Dialog d = baseDialog();
        LinearLayout box = dBox();

        box.addView(dTitle("配对你和电脑"));
        TextView sub = tv(requireCode
                        ? "电脑「" + pcName + "」\n在控制台窗口里找到 6 位配对码"
                        : "电脑「" + pcName + "」\n已开启免配对，点「连接」即可",
                12, DIM);
        sub.setLineSpacing(dp(4), 1f);
        sub.setPadding(0, dp(8), 0, dp(18));
        box.addView(sub);

        final EditText code = new EditText(this);
        code.setHint("000000");
        code.setHintTextColor(Color.rgb(70, 70, 78));
        code.setTextColor(TEXT);
        code.setTextSize(TypedValue.COMPLEX_UNIT_SP, 30);
        code.setGravity(Gravity.CENTER);
        code.setSingleLine(true);
        code.setInputType(InputType.TYPE_CLASS_NUMBER);
        code.setLetterSpacing(0.32f);
        code.setFilters(new InputFilter[]{new InputFilter.LengthFilter(6)});
        code.setBackground(round(Color.rgb(17, 17, 19), 14, STROKE));
        code.setPadding(0, dp(14), 0, dp(14));
        if (!requireCode) code.setVisibility(View.GONE);
        box.addView(code);

        TextView err = tv("", 12, RED);
        err.setPadding(dp(4), dp(8), 0, 0);
        box.addView(err);

        LinearLayout row = new LinearLayout(this);
        row.setOrientation(LinearLayout.HORIZONTAL);
        row.setPadding(0, dp(16), 0, 0);

        TextView cancel = ghostButton("取消");
        cancel.setOnClickListener(v -> d.dismiss());
        row.addView(cancel, new LinearLayout.LayoutParams(0, dp(46), 1f));

        TextView go = accentButton("连接");
        LinearLayout.LayoutParams glp = new LinearLayout.LayoutParams(0, dp(46), 1f);
        glp.leftMargin = dp(10);
        row.addView(go, glp);
        box.addView(row);

        go.setOnClickListener(v -> {
            String c = code.getText().toString().trim();
            if (requireCode && c.length() != 6) {
                err.setText("配对码是 6 位数字");
                return;
            }
            go.setEnabled(false);
            err.setText("正在配对…");
            new Thread(() -> {
                try {
                    JSONObject body = new JSONObject();
                    body.put("code", c);
                    body.put("name", phoneName());
                    body.put("platform", "android");
                    JSONObject resp = httpJson(base + "/api/pair", body, null, 8000);
                    int http = resp.optInt("_http", 0);
                    if (http != 200) {
                        String msg = resp.optString("error", "配对失败（HTTP " + http + "）");
                        runOnUiThread(() -> {
                            go.setEnabled(true);
                            err.setText(msg);
                        });
                        return;
                    }
                    String token = resp.optString("token");
                    String id = resp.optString("id", "d-" + base.hashCode());
                    String name = resp.optString("deviceName", pcName);
                    List<String> eps = new ArrayList<>();
                    eps.add(base);
                    if (endpoints != null) eps.addAll(endpoints);
                    runOnUiThread(() -> {
                        d.dismiss();
                        saveDevice(name, base, token, id, eps);
                        JSONObject dev = currentDevice();
                        if (dev != null) connectDevice(dev);
                    });
                } catch (Exception e) {
                    runOnUiThread(() -> {
                        go.setEnabled(true);
                        err.setText("配对失败：" + e.getMessage());
                    });
                }
            }).start();
        });

        d.setContentView(box);
        showDialog(d);
        code.requestFocus();
    }

    /* ================= 连接 ================= */

    private void connectDevice(JSONObject dev) {
        cancelScan();
        releaseWeb();
        errorShown = false;
        final String pcName = dev.optString("pcName", "电脑");
        final String token = dev.optString("token");
        showLoading(pcName);

        new Thread(() -> {
            List<String> order = new ArrayList<>();
            String base = dev.optString("base", "");
            if (!base.isEmpty()) order.add(base);
            JSONArray eps = dev.optJSONArray("endpoints");
            if (eps != null) {
                for (int i = 0; i < eps.length(); i++) {
                    String e = eps.optString(i);
                    if (!e.isEmpty() && !order.contains(e)) order.add(e);
                }
            }

            String good = null;
            String lastErr = "还没有可用的地址";
            for (String ep : order) {
                String why = probe(ep);
                if (why == null) {
                    good = ep;
                    break;
                }
                lastErr = why;
            }
            final String okBase = good;
            final String failReason = lastErr;
            runOnUiThread(() -> {
                if (isFinishing()) return;
                if (okBase != null) {
                    JSONArray reordered = new JSONArray();
                    addUnique(reordered, okBase);
                    JSONArray cur = dev.optJSONArray("endpoints");
                    if (cur != null) {
                        for (int i = 0; i < cur.length(); i++) addUnique(reordered, cur.optString(i));
                    }
                    updateDeviceEndpoints(dev.optString("id"), okBase, reordered);
                    prefs.edit().putString(K_CURRENT, dev.optString("id"))
                            .putString(K_LEGACY_BASE, okBase)
                            .putString(K_LEGACY_TOKEN, token).apply();
                    attachWeb(okBase, token);
                } else {
                    showError(pcName, failReason);
                }
            });
        }).start();
    }

    /** 返回 null 表示可达；否则返回具体原因。 */
    private static String probe(String base) {
        HttpURLConnection conn = null;
        InputStream in = null;
        try {
            URL u = new URL(norm(base) + "/api/health");
            conn = (HttpURLConnection) u.openConnection();
            conn.setConnectTimeout(4000);
            conn.setReadTimeout(4000);
            conn.setRequestMethod("GET");
            conn.setRequestProperty("Accept", "application/json");
            int code = conn.getResponseCode();
            if (code >= 200 && code < 400) {
                in = conn.getInputStream();
                byte[] buf = new byte[512];
                int n = in.read(buf);
                String body = n > 0 ? new String(buf, 0, n, "UTF-8") : "";
                if (body.contains("zcode-mobile-bridge")) return null;
                return "HTTP " + code + "（端口通了，但不是 ZCode 桥接）";
            }
            if (code == 404) return "HTTP 404（地址后面不要带路径）";
            return "HTTP " + code;
        } catch (SocketTimeoutException e) {
            return "连接超时：电脑没响应（防火墙或 IP 不对）";
        } catch (UnknownHostException e) {
            return "找不到地址：" + base;
        } catch (ConnectException e) {
            return "拒绝连接：电脑端桥接没启动，或端口没放行";
        } catch (Exception e) {
            String m = e.getMessage();
            return e.getClass().getSimpleName() + (m == null ? "" : "：" + m);
        } finally {
            try {
                if (in != null) in.close();
            } catch (Exception ignored) {
            }
            if (conn != null) conn.disconnect();
        }
    }

    /* ================= 控制台 ================= */

    private void openOfficial() {
        JSONObject d = currentDevice();
        if (d == null) {
            if (offerCachedOfficial("还没有配对电脑")) return;
            new AlertDialog.Builder(this)
                    .setTitle("先连接一次电脑")
                    .setMessage("官方远程的链接由电脑端桥接读取。先在下面配对电脑（6 位码），之后就能一键进入。\n\n也可以直接用手机相机扫电脑上「移动端远程控制」的二维码，不需要本 App。")
                    .setPositiveButton("知道了", null)
                    .show();
            return;
        }
        final String base = norm(d.optString("base"));
        final String token = d.optString("token");
        showLoading("ZCode 官方远程");
        new Thread(() -> {
            try {
                JSONObject r = httpJson(base + "/api/remote-link", null, token, 8000);
                if (r.optInt("_http", 0) != 200 || !r.optBoolean("ok")) {
                    throw new Exception(r.optString("error", "HTTP " + r.optInt("_http")));
                }
                final String url = r.optString("url");
                final boolean desktop = r.optBoolean("desktop", false);
                if (url != null && url.startsWith("http")) {
                    prefs.edit().putString(K_OFFICIAL_URL, url)
                            .putLong(K_OFFICIAL_TS, System.currentTimeMillis()).apply();
                }
                runOnUiThread(() -> {
                    if (desktop) {
                        loadOfficial(url);
                        return;
                    }
                    new AlertDialog.Builder(this)
                            .setTitle("电脑端还没开")
                            .setMessage("先打开电脑上的 ZCode，再进「移动端远程控制」，等二维码显示「已就绪」，然后回来点一次。\n\n现在打开的话，页面会提示连接已失效。")
                            .setNegativeButton("取消", (x, y) -> showPairing())
                            .setPositiveButton("仍然打开", (x, y) -> loadOfficial(url))
                            .show();
                });
            } catch (Exception e) {
                final String why = String.valueOf(e.getMessage());
                runOnUiThread(() -> {
                    showPairing();
                    if (offerCachedOfficial(why)) return;
                    new AlertDialog.Builder(this)
                            .setTitle("取不到官方链接")
                            .setMessage(why
                                    + "\n\n确认电脑上的 ZCode 已登录，并打开过「移动端远程控制」。"
                                    + "\n\n也可以直接用手机相机扫电脑上那个二维码：官方远程走的是 ZCode 公网通道，不需要连到电脑所在的网络。")
                            .setPositiveButton("知道了", null)
                            .show();
                });
            }
        }).start();
    }

    /** 桥接取不到链接时，用上次成功的官方链接兜底（官方远程走公网，不依赖局域网）。 */
    private boolean offerCachedOfficial(String reason) {
        final String url = prefs.getString(K_OFFICIAL_URL, "");
        if (url == null || !url.startsWith("http")) return false;
        long ts = prefs.getLong(K_OFFICIAL_TS, 0L);
        String when = "未知时间";
        if (ts > 0) {
            when = new java.text.SimpleDateFormat("MM-dd HH:mm", java.util.Locale.CHINA)
                    .format(new java.util.Date(ts));
        }
        new AlertDialog.Builder(this)
                .setTitle("用上次缓存的链接？")
                .setMessage("现在取不到最新链接：" + reason
                        + "\n\n上次成功是 " + when + "。只要电脑上的 ZCode 还在运行、面板显示「已就绪」，缓存链接通常照样能用。")
                .setNegativeButton("取消", null)
                .setPositiveButton("仍然打开", (x, y) -> loadOfficial(url))
                .show();
        return true;
    }

    private void loadOfficial(String url) {
        officialMode = true;
        officialExpiredShown = false;
        attachWebUrl(url);
    }

    /** 官方页自己会渲染「手机连接已失效」，这里读到后给一个明确的中文提示。 */
    private void checkOfficialExpired(WebView view) {
        if (!officialMode || officialExpiredShown || view == null) return;
        view.evaluateJavascript(
                "(function(){var t=(document.body&&document.body.innerText)||'';"
                        + "return /手机连接已失效|连接已失效/.test(t);})()",
                value -> {
                    if ("true".equals(value) && officialMode && !officialExpiredShown && !isFinishing()) {
                        officialExpiredShown = true;
                        new AlertDialog.Builder(MainActivity.this)
                                .setTitle("连接已失效")
                                .setMessage("电脑端的「移动端远程控制」面板没开，或已经关闭。\n\n"
                                        + "去电脑上打开 ZCode → 左下角「移动端远程控制」→ 等二维码显示「已就绪」，再回来重新进入。")
                                .setPositiveButton("知道了", null)
                                .show();
                    }
                });
    }

    private void attachWeb(String base, String token) {
        officialMode = false;
        attachWebUrl(norm(base) + "/?k=" + Uri.encode(token));
    }

    private void attachWebUrl(String url) {
        root.removeAllViews();
        errorShown = false;

        web = new WebView(this);
        web.setBackgroundColor(BG);
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setDatabaseEnabled(true);
        s.setSupportZoom(false);
        s.setBuiltInZoomControls(false);
        s.setUseWideViewPort(false);
        s.setLoadWithOverviewMode(false);
        s.setTextZoom(100);
        s.setCacheMode(WebSettings.LOAD_DEFAULT);
        s.setMixedContentMode(WebSettings.MIXED_CONTENT_ALWAYS_ALLOW);
        s.setSupportMultipleWindows(false);
        s.setUserAgentString(s.getUserAgentString() + " ZCodeLink/2.4");
        CookieManager.getInstance().setAcceptCookie(true);
        CookieManager.getInstance().setAcceptThirdPartyCookies(web, true);

        web.addJavascriptInterface(new Object() {
            @JavascriptInterface
            public void openSettings() {
                runOnUiThread(MainActivity.this::showSettings);
            }

            @JavascriptInterface
            public void openOfficial() {
                runOnUiThread(MainActivity.this::openOfficial);
            }
        }, "ZCMNative");

        web.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView view, String url) {
                if (url.startsWith("http://") || url.startsWith("https://")) return false;
                try {
                    startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(url)));
                } catch (Exception ignored) {
                }
                return true;
            }

            @Override
            public void onPageFinished(WebView view, String url) {
                super.onPageFinished(view, url);
                // 官方远程页的登录按钮走 window.open，WebView 默认会当弹窗拦掉；
                // 这里把它改成当前页跳转，OAuth 回来才能落回同一个 WebView、复用 Cookie。
                if (officialMode && url != null && url.startsWith("https://zcode.z.ai/")) {
                    view.evaluateJavascript(
                            "(function(){if(window.__zcOpenFix)return;window.__zcOpenFix=1;" +
                                    "var raw=window.open;window.open=function(u){try{" +
                                    "if(typeof u==='string'&&/^https?:\\/\\//i.test(u)){window.location.href=u;return null;}" +
                                    "}catch(e){}return raw.apply(window,arguments);};})();", null);
                    view.postDelayed(() -> checkOfficialExpired(view), 1800);
                    view.postDelayed(() -> checkOfficialExpired(view), 4500);
                }
            }

            @Override
            public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError error) {
                super.onReceivedError(view, request, error);
                if (request != null && request.isForMainFrame()) {
                    if (officialMode) {
                        toast("官方页面加载失败（" + error.getErrorCode() + "）");
                        return;
                    }
                    view.post(() -> showError("电脑", "网页加载失败（" + error.getErrorCode() + "）"));
                }
            }

            @Override
            public void onReceivedError(WebView view, int errorCode, String description, String failingUrl) {
                super.onReceivedError(view, errorCode, description, failingUrl);
                if (officialMode) {
                    toast("官方页面加载失败（" + errorCode + "）");
                    return;
                }
                view.post(() -> showError("电脑", "网页加载失败（" + errorCode + "）"));
            }

            @Override
            public void onReceivedHttpError(WebView view, WebResourceRequest request, WebResourceResponse errorResponse) {
                super.onReceivedHttpError(view, request, errorResponse);
                if (request != null && request.isForMainFrame()) {
                    if (officialMode) {
                        toast("官方页面返回 HTTP " + errorResponse.getStatusCode());
                        return;
                    }
                    view.post(() -> showError("电脑", "HTTP " + errorResponse.getStatusCode()
                            + "（配对可能已失效，重新配对一次）"));
                }
            }
        });
        web.setWebChromeClient(new WebChromeClient());

        web.loadUrl(url);
        root.addView(web, new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
    }

    private void showLoading(String pcName) {
        root.removeAllViews();
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setGravity(Gravity.CENTER);
        box.setBackgroundColor(BG);

        box.addView(logo());
        ProgressBar bar = new ProgressBar(this);
        LinearLayout.LayoutParams blp = new LinearLayout.LayoutParams(dp(26), dp(26));
        blp.topMargin = dp(22);
        box.addView(bar, blp);

        TextView t = tv("正在连接 " + pcName + " …", 13, DIM);
        t.setPadding(0, dp(16), 0, 0);
        box.addView(t);

        root.addView(box, new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
    }

    private void showError(String pcName, String reason) {
        if (errorShown) return;
        errorShown = true;
        releaseWeb();
        root.removeAllViews();

        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setPadding(dp(24), dp(56), dp(24), dp(24));

        TextView mark = tv("连接失败", 21, RED);
        mark.setTypeface(null, android.graphics.Typeface.BOLD);
        box.addView(mark);

        TextView target = tv(pcName, 15, TEXT);
        target.setPadding(0, dp(10), 0, 0);
        box.addView(target);

        TextView why = tv(reason, 13, DIM);
        why.setLineSpacing(dp(2), 1f);
        why.setPadding(0, dp(8), 0, 0);
        box.addView(why);

        TextView tips = tv("排查顺序\n1. 电脑上桥接是否还在跑（控制台有没有被关掉）\n2. 手机和电脑是否在同一 WiFi\n3. 电脑换了网络 → 地址变了，回上一页重新搜索\n4. 手机用流量 → 需要 Tailscale 或隧道\n5. Windows 防火墙是否放行 8787", 12, Color.rgb(130, 130, 138));
        tips.setLineSpacing(dp(3), 1f);
        tips.setPadding(0, dp(24), 0, 0);
        box.addView(tips);

        TextView retry = accentButton("重试");
        LinearLayout.LayoutParams rlp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, dp(48));
        rlp.topMargin = dp(28);
        retry.setLayoutParams(rlp);
        retry.setOnClickListener(v -> {
            JSONObject dev = currentDevice();
            if (dev != null) connectDevice(dev);
            else showPairing();
        });
        box.addView(retry);

        TextView again = ghostButton("重新配对 / 换一台电脑");
        LinearLayout.LayoutParams alp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, dp(46));
        alp.topMargin = dp(10);
        again.setLayoutParams(alp);
        again.setOnClickListener(v -> showPairing());
        box.addView(again);

        JSONObject dev = currentDevice();
        if (dev != null) {
            TextView force = tv("仍然打开页面", 12, FAINT);
            force.setGravity(Gravity.CENTER);
            force.setPadding(0, dp(14), 0, 0);
            force.setOnClickListener(v -> attachWeb(dev.optString("base"), dev.optString("token")));
            box.addView(force);
        }

        ScrollView sc = new ScrollView(this);
        sc.addView(box);
        root.addView(sc, new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
    }

    /* ================= 设备管理 ================= */

    private void showSettings() {
        JSONArray arr = paired();
        final String curId = prefs.getString(K_CURRENT, "");
        final String[] items = new String[arr.length() + 4];
        for (int i = 0; i < arr.length(); i++) {
            JSONObject d = arr.optJSONObject(i);
            String name = d == null ? "电脑" : d.optString("pcName", "电脑");
            items[i] = name + (d != null && curId.equals(d.optString("id")) ? "  ·  当前" : "");
        }
        int n = arr.length();
        items[n] = "＋  配对新的电脑";
        items[n + 1] = "手动输入地址…";
        items[n + 2] = "打开官方远程（ZCode 自带）";
        items[n + 3] = "移除当前设备";

        new AlertDialog.Builder(this)
                .setTitle("连接设置")
                .setItems(items, (dialog, which) -> {
                    if (which < n) {
                        JSONObject d = arr.optJSONObject(which);
                        if (d != null && !curId.equals(d.optString("id"))) {
                            prefs.edit().putString(K_CURRENT, d.optString("id")).apply();
                            connectDevice(d);
                        }
                    } else if (which == n) {
                        showPairing();
                    } else if (which == n + 1) {
                        showManualDialog();
                    } else if (which == n + 2) {
                        openOfficial();
                    } else {
                        confirmRemove();
                    }
                })
                .setNegativeButton("关闭", null)
                .show();
    }

    private void confirmRemove() {
        JSONObject dev = currentDevice();
        if (dev == null) return;
        new AlertDialog.Builder(this)
                .setTitle("移除当前设备")
                .setMessage("会同时吊销这台手机在电脑端的令牌。之后要重新输入配对码。")
                .setPositiveButton("移除", (d, w) -> revokeAndForget(dev))
                .setNegativeButton("取消", null)
                .show();
    }

    private void revokeAndForget(JSONObject dev) {
        final String base = dev.optString("base");
        final String token = dev.optString("token");
        final String id = dev.optString("id");
        new Thread(() -> {
            try {
                JSONObject body = new JSONObject();
                body.put("id", id);
                httpJson(norm(base) + "/api/devices/revoke", body, token, 6000);
            } catch (Exception ignored) {
            }
            runOnUiThread(() -> {
                removeDevice(id);
                toast("已移除");
                showPairing();
            });
        }).start();
    }

    /* ================= 局域网发现 ================= */

    private static class Found {
        String id;
        String name;
        String host;
        int port = 8787;
        boolean requireCode = true;
        List<String> endpoints = new ArrayList<>();
    }

    private List<Found> scanLan(int timeoutMs) {
        Map<String, Found> map = new LinkedHashMap<>();
        DatagramSocket sock = null;
        try {
            sock = new DatagramSocket();
            sock.setBroadcast(true);
            sock.setSoTimeout(360);
            byte[] probe = "ZCM?".getBytes("UTF-8");

            Set<InetAddress> targets = new LinkedHashSet<>();
            targets.add(InetAddress.getByName("255.255.255.255"));
            Enumeration<NetworkInterface> nis = NetworkInterface.getNetworkInterfaces();
            while (nis.hasMoreElements()) {
                NetworkInterface ni = nis.nextElement();
                try {
                    if (!ni.isUp() || ni.isLoopback()) continue;
                } catch (Exception e) {
                    continue;
                }
                for (InterfaceAddress ia : ni.getInterfaceAddresses()) {
                    InetAddress b = ia.getBroadcast();
                    if (b != null) targets.add(b);
                }
            }

            for (int round = 0; round < 3; round++) {
                for (InetAddress t : targets) {
                    try {
                        sock.send(new DatagramPacket(probe, probe.length, t, 37020));
                    } catch (Exception ignored) {
                    }
                }
                Thread.sleep(130);
            }

            long end = System.currentTimeMillis() + timeoutMs;
            byte[] buf = new byte[4096];
            while (System.currentTimeMillis() < end) {
                DatagramPacket pkt = new DatagramPacket(buf, buf.length);
                try {
                    sock.receive(pkt);
                } catch (SocketTimeoutException e) {
                    continue;
                }
                String text = new String(pkt.getData(), 0, pkt.getLength(), "UTF-8");
                JSONObject o;
                try {
                    o = new JSONObject(text);
                } catch (Exception e) {
                    continue;
                }
                if (o.optInt("zcm") != 2) continue;

                Found f = new Found();
                f.id = o.optString("id", pkt.getAddress().getHostAddress());
                f.name = o.optString("name", "电脑");
                f.host = pkt.getAddress().getHostAddress();
                f.port = o.optInt("port", 8787);
                f.requireCode = o.optBoolean("requireCode", true);
                addUnique(f.endpoints, "http://" + f.host + ":" + f.port);

                JSONArray lan = o.optJSONArray("lan");
                if (lan != null) {
                    for (int i = 0; i < lan.length(); i++) {
                        String ip = lan.optString(i);
                        if (!ip.isEmpty()) addUnique(f.endpoints, "http://" + ip + ":" + f.port);
                    }
                }
                String pub = o.optString("publicUrl", "");
                if (!pub.isEmpty()) addUnique(f.endpoints, pub);

                map.put(f.id, f);
            }
        } catch (Exception ignored) {
        } finally {
            if (sock != null) sock.close();
        }
        return new ArrayList<>(map.values());
    }

    /* ================= HTTP ================= */

    private static JSONObject httpJson(String url, JSONObject body, String token, int timeout) throws Exception {
        HttpURLConnection c = null;
        try {
            c = (HttpURLConnection) new URL(url).openConnection();
            c.setConnectTimeout(timeout);
            c.setReadTimeout(timeout);
            c.setRequestProperty("Accept", "application/json");
            if (token != null && !token.isEmpty()) {
                c.setRequestProperty("Authorization", "Bearer " + token);
            }
            if (body != null) {
                c.setRequestMethod("POST");
                c.setDoOutput(true);
                c.setRequestProperty("Content-Type", "application/json; charset=utf-8");
                byte[] data = body.toString().getBytes("UTF-8");
                try (OutputStream os = c.getOutputStream()) {
                    os.write(data);
                }
            }
            int code = c.getResponseCode();
            InputStream in = (code >= 200 && code < 300) ? c.getInputStream() : c.getErrorStream();
            String text = in == null ? "" : readAll(in);
            JSONObject o = text.isEmpty() ? new JSONObject() : new JSONObject(text);
            o.put("_http", code);
            return o;
        } finally {
            if (c != null) c.disconnect();
        }
    }

    private static String readAll(InputStream in) throws Exception {
        BufferedReader r = new BufferedReader(new InputStreamReader(in, "UTF-8"));
        StringBuilder sb = new StringBuilder();
        String line;
        while ((line = r.readLine()) != null) sb.append(line);
        return sb.toString();
    }

    /* ================= 小工具 ================= */

    private static String norm(String s) {
        String v = s == null ? "" : s.trim();
        if (v.isEmpty()) return v;
        if (!v.startsWith("http://") && !v.startsWith("https://")) v = "http://" + v;
        while (v.endsWith("/")) v = v.substring(0, v.length() - 1);
        return v;
    }

    private static String prettyHost(String base) {
        if (base == null) return "";
        String v = base.replace("https://", "").replace("http://", "");
        while (v.endsWith("/")) v = v.substring(0, v.length() - 1);
        return v;
    }

    private static String hostOf(String base) {
        return prettyHost(base);
    }

    private static String phoneName() {
        String m = (Build.MANUFACTURER == null ? "" : Build.MANUFACTURER) + " " + (Build.MODEL == null ? "" : Build.MODEL);
        m = m.trim();
        return m.isEmpty() ? "Android 手机" : m;
    }

    private static List<String> one(String s) {
        List<String> l = new ArrayList<>();
        l.add(s);
        return l;
    }

    private View deviceCard(String title, String subtitle, String badge, Runnable onClick) {
        LinearLayout card = new LinearLayout(this);
        card.setOrientation(LinearLayout.HORIZONTAL);
        card.setGravity(Gravity.CENTER_VERTICAL);
        card.setPadding(dp(14), dp(14), dp(14), dp(14));
        card.setBackground(round(PANEL, 16, STROKE));
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        lp.topMargin = dp(8);
        card.setLayoutParams(lp);

        FrameLayout iconWrap = new FrameLayout(this);
        GradientDrawable iconBg = round(Color.argb(30, 255, 122, 26), 12, Color.TRANSPARENT);
        iconWrap.setBackground(iconBg);
        PcIcon icon = new PcIcon(this, ACCENT);
        FrameLayout.LayoutParams ilp = new FrameLayout.LayoutParams(dp(22), dp(22));
        ilp.gravity = Gravity.CENTER;
        iconWrap.addView(icon, ilp);
        card.addView(iconWrap, new LinearLayout.LayoutParams(dp(42), dp(42)));

        LinearLayout mid = new LinearLayout(this);
        mid.setOrientation(LinearLayout.VERTICAL);
        mid.setPadding(dp(12), 0, dp(8), 0);
        TextView t = tv(title, 15, TEXT);
        t.setTypeface(null, android.graphics.Typeface.BOLD);
        mid.addView(t);
        TextView st = tv(subtitle, 12, DIM);
        st.setPadding(0, dp(3), 0, 0);
        mid.addView(st);
        card.addView(mid, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f));

        if (badge != null && !badge.isEmpty()) {
            TextView b = tv(badge, 10, badge.contains("可配对") || badge.contains("推荐") ? ACCENT : FAINT);
            b.setPadding(dp(8), dp(4), dp(8), dp(4));
            b.setBackground(round(Color.argb(28, 255, 122, 26), 8, Color.TRANSPARENT));
            card.addView(b);
        }

        TextView chev = tv("›", 22, FAINT);
        chev.setPadding(dp(6), 0, 0, 0);
        card.addView(chev);

        card.setOnClickListener(v -> onClick.run());
        card.setClickable(true);
        return card;
    }

    private View logo() {
        FrameLayout wrap = new FrameLayout(this);
        GradientDrawable bg = new GradientDrawable();
        bg.setCornerRadius(dp(11));
        bg.setColor(Color.rgb(19, 19, 22));
        bg.setStroke(dp(1), Color.rgb(48, 48, 56));
        wrap.setBackground(bg);

        ImageView glyph = new ImageView(this);
        glyph.setImageResource(R.drawable.ic_glyph);
        glyph.setScaleType(ImageView.ScaleType.FIT_CENTER);
        FrameLayout.LayoutParams ilp = new FrameLayout.LayoutParams(dp(24), dp(24));
        ilp.gravity = Gravity.CENTER;
        wrap.addView(glyph, ilp);
        wrap.setLayoutParams(new LinearLayout.LayoutParams(dp(42), dp(42)));
        return wrap;
    }

    private TextView tv(String s, float sp, int color) {
        TextView t = new TextView(this);
        t.setText(s);
        t.setTextSize(TypedValue.COMPLEX_UNIT_SP, sp);
        t.setTextColor(color);
        return t;
    }

    private GradientDrawable round(int fill, int radiusDp, int strokeColor) {
        GradientDrawable g = new GradientDrawable();
        g.setColor(fill);
        g.setCornerRadius(dp(radiusDp));
        if (strokeColor != Color.TRANSPARENT) g.setStroke(dp(1), strokeColor);
        return g;
    }

    private TextView accentButton(String label) {
        TextView b = new TextView(this);
        b.setText(label);
        b.setTextColor(Color.rgb(18, 18, 20));
        b.setTextSize(TypedValue.COMPLEX_UNIT_SP, 15);
        b.setTypeface(null, android.graphics.Typeface.BOLD);
        b.setGravity(Gravity.CENTER);
        b.setBackground(round(ACCENT, 13, Color.TRANSPARENT));
        b.setClickable(true);
        b.setFocusable(true);
        return b;
    }

    private TextView ghostButton(String label) {
        TextView b = new TextView(this);
        b.setText(label);
        b.setTextColor(TEXT);
        b.setTextSize(TypedValue.COMPLEX_UNIT_SP, 14);
        b.setGravity(Gravity.CENTER);
        b.setBackground(round(PANEL_2, 13, STROKE));
        b.setClickable(true);
        b.setFocusable(true);
        return b;
    }

    private EditText input(String hint, String value, int type) {
        EditText e = new EditText(this);
        e.setHint(hint);
        e.setHintTextColor(Color.rgb(90, 90, 98));
        e.setText(value);
        e.setTextColor(TEXT);
        e.setTextSize(TypedValue.COMPLEX_UNIT_SP, 15);
        e.setSingleLine(true);
        e.setInputType(type);
        e.setBackground(round(Color.rgb(17, 17, 19), 12, STROKE));
        e.setPadding(dp(14), dp(13), dp(14), dp(13));
        return e;
    }

    private Dialog baseDialog() {
        Dialog d = new Dialog(this);
        d.requestWindowFeature(Window.FEATURE_NO_TITLE);
        return d;
    }

    private LinearLayout dBox() {
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setPadding(dp(22), dp(24), dp(22), dp(22));
        box.setBackground(round(Color.rgb(21, 21, 24), 22, Color.rgb(48, 48, 54)));
        return box;
    }

    private TextView dTitle(String s) {
        TextView t = tv(s, 19, TEXT);
        t.setTypeface(null, android.graphics.Typeface.BOLD);
        return t;
    }

    private void showDialog(Dialog d) {
        d.show();
        Window w = d.getWindow();
        if (w != null) {
            w.setBackgroundDrawable(new ColorDrawable(Color.TRANSPARENT));
            w.setLayout((int) (getResources().getDisplayMetrics().widthPixels * 0.92f),
                    ViewGroup.LayoutParams.WRAP_CONTENT);
            w.setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_STATE_VISIBLE);
        }
    }

    private void toast(String s) {
        Toast.makeText(this, s, Toast.LENGTH_SHORT).show();
    }

    private int dp(int v) {
        return Math.round(TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, v,
                getResources().getDisplayMetrics()));
    }

    private void releaseWeb() {
        if (web != null) {
            try {
                root.removeView(web);
            } catch (Exception ignored) {
            }
            try {
                web.destroy();
            } catch (Exception ignored) {
            }
            web = null;
        }
    }

    @Override
    public void onBackPressed() {
        if (web != null && web.canGoBack()) {
            web.goBack();
            return;
        }
        if (officialMode) {
            showPairing();
            return;
        }
        super.onBackPressed();
    }

    @Override
    protected void onDestroy() {
        cancelScan();
        releaseWeb();
        super.onDestroy();
    }

    /** 简单的显示器图标，避免依赖矢量资源。 */
    private static class PcIcon extends View {
        private final Paint p = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final int color;

        PcIcon(Context c, int color) {
            super(c);
            this.color = color;
        }

        @Override
        protected void onDraw(Canvas canvas) {
            float w = getWidth(), h = getHeight();
            p.setStyle(Paint.Style.STROKE);
            p.setStrokeWidth(Math.max(1f, w * 0.075f));
            p.setStrokeCap(Paint.Cap.ROUND);
            p.setColor(color);
            RectF r = new RectF(w * 0.14f, h * 0.22f, w * 0.86f, h * 0.62f);
            canvas.drawRoundRect(r, w * 0.09f, w * 0.09f, p);
            canvas.drawLine(w * 0.5f, h * 0.62f, w * 0.5f, h * 0.76f, p);
            canvas.drawLine(w * 0.33f, h * 0.78f, w * 0.67f, h * 0.78f, p);
        }
    }
}
