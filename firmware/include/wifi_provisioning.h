#pragma once

#include <Arduino.h>
#include <DNSServer.h>
#include <Preferences.h>
#include <WebServer.h>
#include <WiFi.h>
#include <aquarium_core.h>
#include <esp_system.h>
#include <esp_wifi.h>

class WifiProvisioning {
public:
    void begin(const char* fallbackSsid, const char* fallbackPassword,
               const char* deviceId, const char* portalPassword,
               std::uint32_t retryMs) {
        deviceId_ = deviceId;
        portalPassword_ = portalPassword;
        configRetryMs_ = retryMs;
        WiFi.persistent(false);
        WiFi.onEvent([this](arduino_event_id_t, arduino_event_info_t info) {
            lastDisconnectReason_ = info.wifi_sta_disconnected.reason;
        }, ARDUINO_EVENT_WIFI_STA_DISCONNECTED);
        loadStoredCredentials();
        if (hasStoredCredentials_) {
            activeSsid_ = storedSsid_;
            activePassword_ = storedPassword_;
        } else {
            activeSsid_ = fallbackSsid;
            activePassword_ = fallbackPassword;
        }
        if (forcePortal_ || activeSsid_.isEmpty()) startPortal(millis());
        else beginStation(millis());
    }

    void loop(std::uint32_t now) {
        if (portalActive_) {
            dns_.processNextRequest();
            server_.handleClient();
            pollCandidate(now);
            if (candidateState_ == CandidateState::Success &&
                aquarium::elapsed(now, candidateFinishedAt_, 2500)) {
                ESP.restart();
            }
            if (aquarium::shouldRetryStoredWifi(
                    hasStoredCredentials_, candidateState_ == CandidateState::Connecting,
                    now, portalStartedAt_)) {
                Serial.println("[PROV] portal timeout; retrying stored Wi-Fi");
                stopPortal();
                activeSsid_ = storedSsid_;
                activePassword_ = storedPassword_;
                beginStation(now);
            }
            return;
        }

        if (WiFi.status() == WL_CONNECTED) {
            failureTimerActive_ = false;
            return;
        }
        if (!failureTimerActive_) {
            failureTimerActive_ = true;
            failureStartedAt_ = now;
        }
        if (aquarium::shouldStartPortal(!activeSsid_.isEmpty(), now,
                                        failureStartedAt_, failureTimerActive_)) {
            startPortal(now);
            return;
        }
        if (aquarium::elapsed(now, lastWifiAttempt_, configRetryMs_)) beginStation(now);
    }

    bool portalActive() const { return portalActive_; }

    void resetCredentialsAndRestart() {
        Preferences preferences;
        if (preferences.begin("aquasense", false)) {
            if (preferences.isKey("wifi_ssid")) preferences.remove("wifi_ssid");
            if (preferences.isKey("wifi_pass")) preferences.remove("wifi_pass");
            preferences.putBool("force_portal", true);
            preferences.end();
        }
        Serial.println("[PROV] reset requested");
        delay(100);
        ESP.restart();
    }

private:
    enum class CandidateState : unsigned char { Idle, Connecting, Success, Failed };

    static String htmlEscape(const String& value) {
        String escaped;
        escaped.reserve(value.length() + 8);
        for (std::size_t i = 0; i < value.length(); ++i) {
            switch (value[i]) {
                case '&': escaped += F("&amp;"); break;
                case '<': escaped += F("&lt;"); break;
                case '>': escaped += F("&gt;"); break;
                case '"': escaped += F("&quot;"); break;
                case '\'': escaped += F("&#39;"); break;
                default: escaped += value[i]; break;
            }
        }
        return escaped;
    }

    void loadStoredCredentials() {
        Preferences preferences;
        if (!preferences.begin("aquasense", false)) return;
        // isKey() tránh log lỗi "NOT_FOUND" của Preferences khi thiết bị chưa từng được cài Wi-Fi.
        storedSsid_ = preferences.isKey("wifi_ssid") ? preferences.getString("wifi_ssid", "") : String();
        storedPassword_ = preferences.isKey("wifi_pass") ? preferences.getString("wifi_pass", "") : String();
        forcePortal_ = preferences.isKey("force_portal") && preferences.getBool("force_portal", false);
        if (forcePortal_) preferences.remove("force_portal");
        preferences.end();
        hasStoredCredentials_ = !storedSsid_.isEmpty();
    }

    void beginStation(std::uint32_t now) {
        portalActive_ = false;
        WiFi.mode(WIFI_STA);
        WiFi.setAutoReconnect(true);
        WiFi.disconnect(false, false);
        WiFi.begin(activeSsid_.c_str(), activePassword_.c_str());
        lastWifiAttempt_ = now;
        if (!failureTimerActive_) {
            failureTimerActive_ = true;
            failureStartedAt_ = now;
        }
        Serial.printf("[WiFi] connecting ssid=%s\n", activeSsid_.c_str());
    }

    void configureRoutes() {
        if (routesConfigured_) return;
        routesConfigured_ = true;
        server_.on("/", HTTP_GET, [this]() { serveRoot(); });
        server_.on("/save", HTTP_POST, [this]() { acceptCredentials(); });
        server_.on("/status", HTTP_GET, [this]() { serveStatus(); });
        for (const char* path : {"/generate_204", "/gen_204", "/hotspot-detect.html",
                                 "/connecttest.txt", "/ncsi.txt", "/fwlink"}) {
            server_.on(path, HTTP_ANY, [this]() { redirectToPortal(); });
        }
        server_.onNotFound([this]() { redirectToPortal(); });
    }

    void startPortal(std::uint32_t now) {
        portalActive_ = true;
        portalStartedAt_ = now;
        failureTimerActive_ = false;
        candidateState_ = CandidateState::Idle;
        std::uint8_t mac[6]{};
        esp_read_mac(mac, ESP_MAC_WIFI_STA);
        char name[24];
        snprintf(name, sizeof(name), "AquaSense-%02X%02X", mac[4], mac[5]);
        portalSsid_ = name;

        WiFi.mode(WIFI_AP_STA);
        WiFi.softAPConfig(IPAddress(192, 168, 4, 1), IPAddress(192, 168, 4, 1),
                          IPAddress(255, 255, 255, 0));
        const bool started = portalPassword_.isEmpty()
            ? WiFi.softAP(portalSsid_.c_str())
            : WiFi.softAP(portalSsid_.c_str(), portalPassword_.c_str());
        configureRoutes();
        server_.begin();
        dns_.start(53, "*", IPAddress(192, 168, 4, 1));
        WiFi.scanDelete();
        WiFi.scanNetworks(true, true);
        Serial.printf("[PROV] portal started ssid=%s%s\n", portalSsid_.c_str(),
                      started ? "" : " (AP start failed)");
    }

    void stopPortal() {
        dns_.stop();
        server_.stop();
        WiFi.scanDelete();
        WiFi.softAPdisconnect(true);
        portalActive_ = false;
        candidateState_ = CandidateState::Idle;
    }

    void redirectToPortal() {
        server_.sendHeader("Location", "http://192.168.4.1/", true);
        server_.send(302, "text/plain", "");
    }

    void serveRoot() {
        const int scanCount = WiFi.scanComplete();
        bool refreshScan = scanCount == WIFI_SCAN_RUNNING;
        String options;
        if (scanCount == WIFI_SCAN_RUNNING) {
            options = F("<option value=''>Đang quét mạng...</option>");
        } else if (scanCount <= 0) {
            options = F("<option value=''>Không tìm thấy mạng; hãy thử tải lại</option>");
            if (candidateState_ != CandidateState::Connecting) {
                WiFi.scanDelete();
                WiFi.scanNetworks(true, true);
            }
            refreshScan = true;
        } else {
            for (int i = 0; i < scanCount; ++i) {
                const String ssid = WiFi.SSID(i);
                if (ssid.isEmpty()) continue;
                options += F("<option value=\"");
                options += htmlEscape(ssid);
                options += F("\">");
                options += htmlEscape(ssid);
                options += F(" (");
                options += String(WiFi.RSSI(i));
                options += F(" dBm");
                if (WiFi.encryptionType(i) != WIFI_AUTH_OPEN) options += F(", có mật khẩu");
                options += F(")</option>");
            }
        }

        String page = F(
            "<!doctype html><html lang='vi'><head><meta charset='utf-8'>"
            "<meta name='viewport' content='width=device-width,initial-scale=1'>"
            "<title>Cài đặt AquaSense</title><style>"
            "body{margin:0;background:#eef6f5;color:#173331;font:16px system-ui,sans-serif}"
            ".card{max-width:430px;margin:24px auto;padding:22px;background:white;border-radius:18px;"
            "box-shadow:0 10px 35px #164a4230}h1{font-size:25px;margin:0 0 8px;color:#08776c}"
            "p{line-height:1.45}.id{padding:10px;background:#e8f6f3;border-radius:10px;font-weight:700}"
            "label{display:block;margin:16px 0 6px;font-weight:650}select,input,button{box-sizing:border-box;"
            "width:100%;padding:13px;border:1px solid #9bbab5;border-radius:10px;font-size:16px}"
            "button{margin-top:20px;border:0;background:#08776c;color:white;font-weight:750}"
            ".hint{font-size:13px;color:#56706d}.error{color:#a12626;font-weight:650}</style></head>"
            "<body><main class='card'><h1>Kết nối AquaSense</h1>"
            "<p>Chọn Wi-Fi nhà bạn. Thiết bị chỉ hỗ trợ mạng <b>2,4 GHz</b>.</p><div class='id'>Mã thiết bị: ");
        page += htmlEscape(deviceId_);
        page += F("</div>");
        if (candidateState_ == CandidateState::Failed || server_.hasArg("failed")) {
            page += F("<p class='error'>Không kết nối được. Kiểm tra tên mạng và mật khẩu rồi thử lại.</p>");
        }
        page += F("<form method='post' action='/save'><label for='ssid'>Mạng Wi-Fi</label>"
                  "<select id='ssid' name='ssid' required>");
        page += options;
        page += F("</select><label for='password'>Mật khẩu Wi-Fi</label>"
                  "<input id='password' name='password' type='password' maxlength='63' autocomplete='new-password'>"
                  "<p class='hint'>Mật khẩu chỉ được lưu trong bộ nhớ thiết bị, không gửi lên cloud.</p>"
                  "<button type='submit'>Lưu và kết nối</button></form>"
                  "<p class='hint'>Không thấy mạng? Đưa thiết bị gần router rồi tải lại trang.</p>"
                  "</main>");
        if (refreshScan) {
            page += F("<script>setTimeout(()=>location.reload(),2500)</script>");
        }
        page += F("</body></html>");
        server_.sendHeader("Cache-Control", "no-store");
        server_.send(200, "text/html; charset=utf-8", page);
    }

    void acceptCredentials() {
        const String ssid = server_.arg("ssid");
        const String password = server_.arg("password");
        if (ssid.isEmpty() || ssid.length() > 32 || password.length() > 63) {
            server_.send(400, "text/plain; charset=utf-8", "Tên mạng hoặc mật khẩu không hợp lệ.");
            return;
        }
        candidateSsid_ = ssid;
        candidatePassword_ = password;
        candidateState_ = CandidateState::Connecting;
        candidateStartedAt_ = millis();
        lastDisconnectReason_ = 0;
        // A pending async scan makes esp_wifi_connect() a no-op, which used to look like a wrong password.
        if (WiFi.scanComplete() == WIFI_SCAN_RUNNING) esp_wifi_scan_stop();
        WiFi.scanDelete();
        WiFi.disconnect(false, false);
        delay(100);
        WiFi.begin(candidateSsid_.c_str(), candidatePassword_.c_str());
        Serial.printf("[PROV] trying ssid=%s\n", candidateSsid_.c_str());
        server_.send(200, "text/html; charset=utf-8", F(
            "<!doctype html><html lang='vi'><head><meta charset='utf-8'>"
            "<meta name='viewport' content='width=device-width,initial-scale=1'><title>Đang kết nối</title>"
            "<style>body{font:17px system-ui;text-align:center;padding:45px;color:#173331}"
            ".spin{font-size:42px;color:#08776c}</style></head><body><div class='spin'>●</div>"
            "<h2>Đang thử kết nối Wi-Fi…</h2><p>Vui lòng giữ nguyên trang này.</p>"
            "<script>setInterval(async()=>{try{let r=await fetch('/status',{cache:'no-store'});"
            "let s=await r.json();if(s.state==='success'){document.body.innerHTML='<h2>Đã kết nối!</h2>"
            "<p>Thiết bị sẽ khởi động lại.</p>'}else if(s.state==='failed'){location='/?failed=1'}}catch(e){}},1000)</script>"
            "</body></html>"));
    }

    void serveStatus() {
        const char* state = "idle";
        if (candidateState_ == CandidateState::Connecting) state = "connecting";
        else if (candidateState_ == CandidateState::Success) state = "success";
        else if (candidateState_ == CandidateState::Failed) state = "failed";
        String body = F("{\"state\":\"");
        body += state;
        body += F("\"}");
        server_.sendHeader("Cache-Control", "no-store");
        server_.send(200, "application/json", body);
    }

    void pollCandidate(std::uint32_t now) {
        if (candidateState_ != CandidateState::Connecting) return;
        if (WiFi.status() == WL_CONNECTED) {
            Preferences preferences;
            bool saved = false;
            if (preferences.begin("aquasense", false)) {
                const std::size_t ssidBytes = preferences.putString("wifi_ssid", candidateSsid_);
                const std::size_t passwordBytes = preferences.putString("wifi_pass", candidatePassword_);
                saved = ssidBytes == candidateSsid_.length() &&
                        (candidatePassword_.isEmpty() || passwordBytes == candidatePassword_.length());
                preferences.end();
            }
            if (!saved) {
                candidateState_ = CandidateState::Failed;
                candidateFinishedAt_ = now;
                Serial.println("[PROV] could not save Wi-Fi to NVS");
                return;
            }
            storedSsid_ = candidateSsid_;
            storedPassword_ = candidatePassword_;
            hasStoredCredentials_ = true;
            candidateState_ = CandidateState::Success;
            candidateFinishedAt_ = now;
            Serial.printf("[PROV] saved ssid=%s\n", candidateSsid_.c_str());
            return;
        }
        // candidateStartedAt_ is set with millis() inside the HTTP handler, i.e. after `now` was
        // sampled for this loop; comparing against the stale `now` underflowed and failed instantly.
        if (aquarium::elapsed(millis(), candidateStartedAt_, 25000)) {
            WiFi.disconnect(false, false);
            candidateState_ = CandidateState::Failed;
            candidateFinishedAt_ = now;
            Serial.printf("[PROV] connection failed ssid=%s status=%d reason=%u (2/15/202/204 = sai mật khẩu, 201 = không thấy mạng)\n",
                          candidateSsid_.c_str(), static_cast<int>(WiFi.status()), lastDisconnectReason_);
        }
    }

    DNSServer dns_;
    WebServer server_{80};
    volatile std::uint8_t lastDisconnectReason_ = 0;
    String deviceId_;
    String portalPassword_;
    String portalSsid_;
    String storedSsid_;
    String storedPassword_;
    String activeSsid_;
    String activePassword_;
    String candidateSsid_;
    String candidatePassword_;
    std::uint32_t portalStartedAt_ = 0;
    std::uint32_t candidateStartedAt_ = 0;
    std::uint32_t candidateFinishedAt_ = 0;
    std::uint32_t lastWifiAttempt_ = 0;
    std::uint32_t failureStartedAt_ = 0;
    std::uint32_t configRetryMs_ = 15000;
    CandidateState candidateState_ = CandidateState::Idle;
    bool routesConfigured_ = false;
    bool portalActive_ = false;
    bool hasStoredCredentials_ = false;
    bool failureTimerActive_ = false;
    bool forcePortal_ = false;
};
