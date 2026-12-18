package com.aoxia.glasses;

import android.Manifest;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.location.Location;
import android.location.LocationListener;
import android.location.LocationManager;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;

import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.util.Locale;

/** 前台服务：持续把手机/眼镜定位上报给 Tailscale 网关，供远程控制台查询。 */
public class LocationService extends Service {

    private static final String PREFS = "glasses";
    private static final String CHANNEL = "aoxia_location";
    private static final long INTERVAL_MS = 15000L;

    private final Handler handler = new Handler(Looper.getMainLooper());
    private LocationManager lm;
    private SharedPreferences prefs;
    private volatile boolean running = true;

    private final LocationListener listener = new LocationListener() {
        public void onLocationChanged(Location loc) {
            if (loc != null) report(loc);
        }
        public void onStatusChanged(String provider, int status, Bundle extras) { }
        public void onProviderEnabled(String provider) { }
        public void onProviderDisabled(String provider) { }
    };

    private final Runnable tick = new Runnable() {
        public void run() {
            if (!running) return;
            reportLastKnown();
            handler.postDelayed(this, INTERVAL_MS);
        }
    };

    @Override
    public void onCreate() {
        super.onCreate();
        prefs = getSharedPreferences(PREFS, MODE_PRIVATE);
        createChannel();
        try {
            startForeground(1, buildNotification());
        } catch (Exception ignored) { }
        lm = (LocationManager) getSystemService(Context.LOCATION_SERVICE);
        startUpdates();
        handler.postDelayed(tick, 3000);
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        return START_STICKY;
    }

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }

    @Override
    public void onDestroy() {
        running = false;
        handler.removeCallbacks(tick);
        if (lm != null) {
            try { lm.removeUpdates(listener); } catch (Exception ignored) { }
        }
        super.onDestroy();
    }

    private void createChannel() {
        if (Build.VERSION.SDK_INT >= 26) {
            NotificationManager nm = (NotificationManager) getSystemService(NOTIFICATION_SERVICE);
            if (nm != null && nm.getNotificationChannel(CHANNEL) == null) {
                NotificationChannel c = new NotificationChannel(
                        CHANNEL, "鳌虾定位上报", NotificationManager.IMPORTANCE_LOW);
                c.setDescription("持续把眼镜定位上报到 Tailscale 网关");
                nm.createNotificationChannel(c);
            }
        }
    }

    private Notification buildNotification() {
        Intent i = new Intent(this, MainActivity.class);
        PendingIntent pi = PendingIntent.getActivity(this, 0, i,
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
        Notification.Builder b;
        if (Build.VERSION.SDK_INT >= 26) {
            b = new Notification.Builder(this, CHANNEL);
        } else {
            b = new Notification.Builder(this);
        }
        return b.setSmallIcon(android.R.drawable.ic_dialog_info)
                .setContentTitle("鳌虾眼镜助手")
                .setContentText("定位上报中 · Tailscale 远程可查询")
                .setContentIntent(pi)
                .setOngoing(true)
                .build();
    }

    private boolean hasLocationPermission() {
        return checkSelfPermission(Manifest.permission.ACCESS_FINE_LOCATION)
                == PackageManager.PERMISSION_GRANTED
                || checkSelfPermission(Manifest.permission.ACCESS_COARSE_LOCATION)
                == PackageManager.PERMISSION_GRANTED;
    }

    private void startUpdates() {
        if (lm == null || !hasLocationPermission()) return;
        try {
            if (lm.isProviderEnabled(LocationManager.GPS_PROVIDER)) {
                lm.requestLocationUpdates(LocationManager.GPS_PROVIDER, INTERVAL_MS, 0, listener);
            }
        } catch (Exception ignored) { }
        try {
            if (lm.isProviderEnabled(LocationManager.NETWORK_PROVIDER)) {
                lm.requestLocationUpdates(LocationManager.NETWORK_PROVIDER, INTERVAL_MS, 0, listener);
            }
        } catch (Exception ignored) { }
    }

    private void reportLastKnown() {
        if (lm == null || !hasLocationPermission()) return;
        Location best = null;
        String[] providers = new String[]{LocationManager.GPS_PROVIDER, LocationManager.NETWORK_PROVIDER};
        for (String p : providers) {
            try {
                Location l = lm.getLastKnownLocation(p);
                if (l != null && (best == null || l.getTime() > best.getTime())) best = l;
            } catch (Exception ignored) { }
        }
        if (best != null) report(best);
    }

    private void report(Location loc) {
        try {
            JSONObject o = new JSONObject();
            o.put("lat", loc.getLatitude());
            o.put("lon", loc.getLongitude());
            o.put("accuracy", loc.hasAccuracy() ? loc.getAccuracy() : JSONObject.NULL);
            o.put("altitude", loc.hasAltitude() ? loc.getAltitude() : JSONObject.NULL);
            o.put("speed", loc.hasSpeed() ? loc.getSpeed() : JSONObject.NULL);
            o.put("bearing", loc.hasBearing() ? loc.getBearing() : JSONObject.NULL);
            o.put("provider", loc.getProvider());
            o.put("device", "aoxia-glasses-redmi");
            o.put("app", "v11");
            o.put("ts", loc.getTime() / 1000L);

            String body = o.toString();
            String[] candidates = new String[]{
                    prefs.getString("hub", "http://192.168.4.2:19097"),
                    "http://100.90.136.43:19097",
                    "http://192.168.1.71:19097",
                    "http://192.168.4.2:19097"
            };
            for (String hub : candidates) {
                if (hub == null || hub.length() == 0) continue;
                if (!hub.endsWith("/")) hub += "/";
                try {
                    String resp = postJson(hub + "api/location/report", body);
                    prefs.edit()
                            .putString("last_loc_report", resp)
                            .putLong("last_loc_ts", System.currentTimeMillis())
                            .apply();
                    return;
                } catch (Exception ignored) { }
            }
            prefs.edit().putString("last_loc_report", "上报失败：所有网关不可达").apply();
        } catch (Exception ignored) { }
    }

    private String postJson(String url, String json) throws Exception {
        HttpURLConnection c = (HttpURLConnection) new URL(url).openConnection();
        try {
            byte[] data = json.getBytes("UTF-8");
            c.setConnectTimeout(2500);
            c.setReadTimeout(6000);
            c.setRequestMethod("POST");
            c.setDoOutput(true);
            c.setFixedLengthStreamingMode(data.length);
            c.setRequestProperty("Content-Type", "application/json; charset=utf-8");
            OutputStream out = c.getOutputStream();
            out.write(data);
            out.flush();
            out.close();
            int code = c.getResponseCode();
            InputStream in = code >= 400 ? c.getErrorStream() : c.getInputStream();
            String text = readString(in);
            if (code >= 400) throw new Exception("HTTP " + code + " " + text);
            return text.length() > 180 ? text.substring(0, 180) : text;
        } finally {
            c.disconnect();
        }
    }

    private String readString(InputStream in) throws Exception {
        if (in == null) return "";
        BufferedReader r = new BufferedReader(new InputStreamReader(in, "UTF-8"));
        StringBuilder sb = new StringBuilder();
        String line;
        while ((line = r.readLine()) != null) sb.append(line);
        r.close();
        return sb.toString();
    }
}
