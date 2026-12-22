#include <Arduino.h>
#include <WiFi.h>
#include <atomic>
#include <ctime>
#include <esp_crt_bundle.h>
#include <esp_sntp.h>
#include <mqtt_client.h>
#include <aquarium_core.h>
#include <sample_log.h>
#include "mqtt_transport.h"
#include "mqtt_ca_cloudflare.h"
#include "mqtt_ca.h"

#if defined(AQUARIUM_WSS_BUILD_TEST)
#include "config.wss-build.h"
#elif defined(AQUARIUM_TLS_BUILD_TEST)
#include "config.tls-build.h"
#elif __has_include("config.local.h")
#include "config.local.h"
#else
#include "config.example.h"
#endif
#if !defined(AQUARIUM_CONFIG_HAS_PORTAL_PASSWORD)
namespace config {
constexpr char PORTAL_PASSWORD[] = ""; // Compatibility with older local configs.
}
#endif
#if !defined(AQUARIUM_CONFIG_HAS_OFFLINE_LOG)
namespace config {
constexpr unsigned long OFFLINE_SAMPLE_INTERVAL_MS = 60000; // Compatibility with older local configs.
}
#endif
#include "flash_partition.h"
#include "sensors.h"
#include "wifi_provisioning.h"

#if defined(AQUARIUM_CONFIG_HAS_MQTT_TRANSPORT)
constexpr config::MqttTransport MQTT_TRANSPORT = config::MQTT_TRANSPORT;
#else
// Compatibility for existing config.local.h files from task 07.
constexpr config::MqttTransport MQTT_TRANSPORT =
    config::MQTT_USE_TLS ? config::MqttTransport::Tls : config::MqttTransport::Tcp;
#endif

static_assert(config::SAMPLE_INTERVAL_MS >= 1000 && config::SAMPLE_INTERVAL_MS <= 3600000,
              "Sample interval must be 1 second to 1 hour");
static_assert(config::OFFLINE_SAMPLE_INTERVAL_MS >= config::SAMPLE_INTERVAL_MS &&
                  config::OFFLINE_SAMPLE_INTERVAL_MS <= 3600000,
              "Offline sample interval must be between SAMPLE_INTERVAL_MS and 1 hour");
static_assert(config::WIFI_RETRY_MS >= 1000 && config::WIFI_RETRY_MS <= 60000,
              "Wi-Fi retry must be 1 to 60 seconds");
static_assert(config::MQTT_PORT > 0, "MQTT port must not be zero");
static_assert(MQTT_TRANSPORT == config::MqttTransport::Tcp ||
                  (config::MQTT_PORT != 1883 && config::MQTT_PORT != 1884),
              "MQTT TLS must use a dedicated TLS port such as 8883");
static_assert(MQTT_TRANSPORT == config::MqttTransport::Tcp || config::MQTT_HOST[0] != '\0',
              "MQTT TLS/WSS requires a non-empty DNS hostname");
static_assert(MQTT_TRANSPORT != config::MqttTransport::Wss || config::MQTT_PORT == 443,
              "Cloudflare Tunnel WSS must use port 443");
static_assert(config::MQTT_KEEPALIVE_SECONDS > 0 && config::MQTT_KEEPALIVE_SECONDS < 100,
              "MQTT keepalive must stay below Cloudflare's idle WebSocket timeout");
static_assert(config::FAKE_SCENARIO <= 6, "Fake scenario must be 0..6");
static_assert(sizeof(config::PORTAL_PASSWORD) == 1 ||
                  (sizeof(config::PORTAL_PASSWORD) >= 9 && sizeof(config::PORTAL_PASSWORD) <= 64),
              "Portal password must be empty or 8..63 characters");

namespace {
std::atomic<bool> clockSynchronized{false};
std::atomic<bool> mqttConnected{false};
std::atomic<bool> mqttEnded{false};
esp_mqtt_client_handle_t mqtt = nullptr;
aquarium::RetryBackoff mqttRetry;
aquarium::HoldButton provisioningButton;
aquarium::Scenario scenario = static_cast<aquarium::Scenario>(config::FAKE_SCENARIO);
WifiProvisioning wifiProvisioning;
std::uint32_t sequence = 0;
std::uint32_t lastSample = 0;
std::uint32_t lastClockLog = 0;
std::uint32_t mqttStartedAt = 0;
bool configured = false;
bool ntpStarted = false;
bool onlineSent = false;
// 96 sectors x 128 samples: at least 8 days at one sample a minute.
constexpr std::uint32_t OFFLINE_LOG_BYTES = 96 * aquarium::LOG_SECTOR_BYTES;
constexpr std::uint32_t BACKLOG_ACK_TIMEOUT_MS = 15000;
constexpr int OFFLINE_RSSI = -127; // No signal was available when the sample was taken.
PartitionFlash partitionFlash;
aquarium::SampleLog<PartitionFlash> sampleLog(partitionFlash);
std::atomic<int> backlogMessageId{-1};
std::atomic<bool> backlogAcked{false};
std::uint32_t backlogRecordId = 0;
std::uint32_t backlogSentAt = 0;
bool liveSent = false; // The newest value always goes before the backlog.
char telemetryTopic[128];
char statusTopic[128];
char clientId[96];
char willPayload[aquarium::PAYLOAD_CAPACITY];
std::uint32_t statusLedChangedAt = 0;
std::uint32_t statusLedConnectedAt = 0;
bool statusLedLevel = false;
bool statusLedWasConnected = false;

void writeStatusLed(bool on) {
    if (sensor_config::ENABLE_PIR_LED || statusLedLevel == on) return;
    statusLedLevel = on;
    digitalWrite(sensor_config::LED_PIN,
                 on == sensor_config::LED_ACTIVE_HIGH ? HIGH : LOW);
}

void updateStatusLed(std::uint32_t now) {
    if (sensor_config::ENABLE_PIR_LED) return;
    const bool connected = !wifiProvisioning.portalActive() &&
                           WiFi.status() == WL_CONNECTED && mqttConnected.load();
    if (connected) {
        if (!statusLedWasConnected) {
            statusLedWasConnected = true;
            statusLedConnectedAt = now;
            writeStatusLed(true);
        } else if (aquarium::elapsed(now, statusLedConnectedAt, 2000)) {
            writeStatusLed(false);
        }
        return;
    }
    statusLedWasConnected = false;
    const std::uint32_t interval = wifiProvisioning.portalActive() ? 150 : 600;
    if (aquarium::elapsed(now, statusLedChangedAt, interval)) {
        statusLedChangedAt = now;
        writeStatusLed(!statusLedLevel);
    }
}

bool formatUtc(time_t value, char (&buffer)[21]) {
    tm utc{};
    return gmtime_r(&value, &utc) && strftime(buffer, sizeof(buffer), "%Y-%m-%dT%H:%M:%SZ", &utc) == 20;
}

bool timestampUtc(char (&buffer)[21]) {
    if (!clockSynchronized.load()) return false;
    const time_t now = time(nullptr);
    if (now < 1704067200) return false; // Reject unset/obviously invalid clock.
    return formatUtc(now, buffer);
}

void mqttEvent(void*, esp_event_base_t, int32_t eventId, void* eventData) {
    const auto event = static_cast<esp_mqtt_event_handle_t>(eventData);
    switch (eventId) {
        case MQTT_EVENT_CONNECTED:
            mqttConnected.store(true);
            Serial.println("[MQTT] connected");
            if (MQTT_TRANSPORT != config::MqttTransport::Tcp) {
                Serial.printf("[TLS/WSS] free heap after MQTT connect: %u bytes\n", ESP.getFreeHeap());
            }
            break;
        case MQTT_EVENT_DISCONNECTED:
            mqttConnected.store(false);
            mqttEnded.store(true);
            Serial.println("[MQTT] disconnected; reconnect scheduled");
            break;
        case MQTT_EVENT_PUBLISHED:
            if (event->msg_id == backlogMessageId.load()) backlogAcked.store(true);
            Serial.printf("[MQTT] PUBACK id=%d\n", event->msg_id);
            break;
        case MQTT_EVENT_ERROR:
            Serial.println("[MQTT] connection error; check broker address/port/network");
            break;
        default: break;
    }
}

void disposeMqtt() {
    if (mqtt) {
        // Run from Arduino loop, never from the MQTT callback.
        esp_mqtt_client_stop(mqtt);
        esp_mqtt_client_destroy(mqtt);
        mqtt = nullptr;
    }
    mqttConnected.store(false);
    mqttEnded.store(false);
    onlineSent = false;
    liveSent = false;
    backlogMessageId.store(-1); // An unacknowledged sample stays in flash and is sent again.
    backlogAcked.store(false);
}

void startMqtt() {
    char timestamp[21];
    if (!timestampUtc(timestamp) ||
        !aquarium::serializeStatus(willPayload, sizeof(willPayload), config::DEVICE_ID, timestamp, false)) return;
    esp_mqtt_client_config_t options{};
    options.host = config::MQTT_HOST;
    options.port = config::MQTT_PORT;
    switch (MQTT_TRANSPORT) {
        case config::MqttTransport::Tls:
            options.transport = MQTT_TRANSPORT_OVER_SSL;
            options.cert_pem = MQTT_CA_PEM;
            break;
        case config::MqttTransport::Wss:
            options.transport = MQTT_TRANSPORT_OVER_WSS;
            options.path = "/";
            // Arduino-ESP32 2.0.x ships no ESP-IDF CA bundle, so trust the roots that
            // Cloudflare Universal SSL may use (see mqtt_ca_cloudflare.h).
            options.cert_pem = MQTT_CLOUDFLARE_CA_PEM;
            break;
        case config::MqttTransport::Tcp:
        default:
            options.transport = MQTT_TRANSPORT_OVER_TCP;
            break;
    }
    options.client_id = clientId;
    options.username = config::MQTT_USERNAME[0] ? config::MQTT_USERNAME : nullptr;
    options.password = config::MQTT_PASSWORD[0] ? config::MQTT_PASSWORD : nullptr;
    options.lwt_topic = statusTopic;
    options.lwt_msg = willPayload;
    options.lwt_qos = 1;
    options.lwt_retain = 1;
    options.keepalive = config::MQTT_KEEPALIVE_SECONDS;
    options.disable_auto_reconnect = true; // Recreate with a fresh LWT timestamp on every attempt.
    options.network_timeout_ms = 5000;
    options.buffer_size = 1024;
    mqtt = esp_mqtt_client_init(&options);
    if (!mqtt || esp_mqtt_client_register_event(mqtt, MQTT_EVENT_ANY, mqttEvent, nullptr) != ESP_OK ||
        esp_mqtt_client_start(mqtt) != ESP_OK) {
        Serial.println("[MQTT] could not start client");
        disposeMqtt();
        mqttRetry.failed(millis());
        return;
    }
    mqttStartedAt = millis();
}

void serialCommands() {
    // Bound work per loop so serial input cannot starve network/sampling.
    for (int i = 0; i < 16 && Serial.available(); ++i) {
        const char input = static_cast<char>(Serial.read());
        if (input == 'v') printSensorDiagnostics();
        if (input == 'w') wifiProvisioning.resetCredentialsAndRestart();
#if AQUARIUM_FAKE_SENSORS
        if (input >= '0' && input <= '6') {
            scenario = static_cast<aquarium::Scenario>(input - '0');
            Serial.printf("[FAKE] scenario=%s\n", aquarium::scenarioName(scenario));
        }
#endif
        if (input == '?') {
            Serial.println("[SENSORS] v = diagnostics; w = erase Wi-Fi and open setup portal");
            Serial.println("[FAKE keys] 0 normal; 1 temp-low; 2 temp-high; 3 ph-low; 4 ph-high; 5 cloudy; 6 probe-error");
        }
    }
}

void publishSample() {
    if (sequence == aquarium::MAX_SEQUENCE) {
        Serial.println("[DATA] sequence limit reached; reboot required");
        return;
    }
    char timestamp[21];
    char payload[aquarium::PAYLOAD_CAPACITY];
    if (!timestampUtc(timestamp)) return;
    const auto nextSequence = sequence + 1;
    int rssi = WiFi.RSSI();
    rssi = rssi < -127 ? -127 : (rssi > 0 ? 0 : rssi);
    if (!aquarium::serializeTelemetry(payload, sizeof(payload), config::DEVICE_ID, timestamp,
                                      nextSequence, readSensors(scenario, nextSequence), rssi)) {
        Serial.println("[DATA] invalid payload; not sent");
        return;
    }
    const int id = esp_mqtt_client_enqueue(mqtt, telemetryTopic, payload, 0, 1, 0, true);
    if (id < 0) {
        Serial.println("[MQTT] enqueue failed; sample skipped");
        return;
    }
    sequence = nextSequence;
    liveSent = true;
    Serial.printf("[DATA queued id=%d] %s\n", id, payload);
}

// Keeps measuring without a network. The clock runs on after one NTP sync, until power is lost.
void storeOfflineSample(std::uint32_t now) {
    if (!aquarium::elapsed(now, lastSample, config::OFFLINE_SAMPLE_INTERVAL_MS)) return;
    lastSample = now;
    char timestamp[21];
    if (!timestampUtc(timestamp) || sequence == aquarium::MAX_SEQUENCE) return;
    const auto nextSequence = sequence + 1;
    if (!sampleLog.append(static_cast<std::uint32_t>(time(nullptr)), nextSequence,
                          readSensors(scenario, nextSequence))) {
        Serial.println("[OFFLINE] could not store sample");
        return;
    }
    sequence = nextSequence;
    Serial.printf("[OFFLINE] stored %s; waiting=%lu\n", timestamp,
                  static_cast<unsigned long>(sampleLog.pending()));
}

// One stored sample at a time; it leaves flash only after the broker's PUBACK.
void sendBacklog(std::uint32_t now) {
    if (backlogMessageId.load() >= 0) {
        if (backlogAcked.exchange(false)) {
            sampleLog.pop(backlogRecordId);
            backlogMessageId.store(-1);
            if (sampleLog.pending() == 0) Serial.println("[OFFLINE] all stored samples sent");
        } else if (aquarium::elapsed(now, backlogSentAt, BACKLOG_ACK_TIMEOUT_MS)) {
            backlogMessageId.store(-1); // Send again; the backend ignores duplicates.
        } else {
            return;
        }
    }
    aquarium::LogRecord record;
    if (!sampleLog.peek(record)) return;
    char timestamp[21];
    char payload[aquarium::PAYLOAD_CAPACITY];
    if (!formatUtc(record.epoch, timestamp) ||
        !aquarium::serializeTelemetry(payload, sizeof(payload), config::DEVICE_ID, timestamp,
                                      record.sequence, aquarium::sampleOf(record), OFFLINE_RSSI)) {
        sampleLog.pop(record.id); // Can never be sent; do not block the samples behind it.
        return;
    }
    const int id = esp_mqtt_client_enqueue(mqtt, telemetryTopic, payload, 0, 1, 0, true);
    if (id < 0) return;
    backlogRecordId = record.id;
    backlogSentAt = now;
    backlogMessageId.store(id);
}
}

void setup() {
    Serial.begin(115200);
    Serial.println();
    Serial.printf("[BOOT] aquarium v2; mode=%s; device=%s\n",
                  AQUARIUM_FAKE_SENSORS ? "FAKE" : "REAL_SENSORS", config::DEVICE_ID);
    initializeSensors();
    pinMode(0, INPUT_PULLUP);
    if (!sensor_config::ENABLE_PIR_LED) {
        pinMode(sensor_config::LED_PIN, OUTPUT);
        digitalWrite(sensor_config::LED_PIN, sensor_config::LED_ACTIVE_HIGH ? LOW : HIGH);
    } else {
        Serial.println("[LED] GPIO26 status indicator disabled because PIR/LED is enabled");
    }
    configured = config::MQTT_HOST[0] && aquarium::validDeviceId(config::DEVICE_ID);
    if (!configured) {
        Serial.println("[CONFIG] fill include/config.local.h: MQTT_HOST and valid DEVICE_ID");
    } else {
        snprintf(telemetryTopic, sizeof(telemetryTopic), "aquarium-monitoring/devices/%s/telemetry", config::DEVICE_ID);
        snprintf(statusTopic, sizeof(statusTopic), "aquarium-monitoring/devices/%s/status", config::DEVICE_ID);
        snprintf(clientId, sizeof(clientId), "aquarium-esp32-%s", config::DEVICE_ID);
    }
    if (configured) {
        if (sampleLog.begin(partitionFlash.begin(OFFLINE_LOG_BYTES), config::DEVICE_ID)) {
            Serial.printf("[OFFLINE] log ready: capacity=%lu, waiting=%lu\n",
                          static_cast<unsigned long>(sampleLog.capacity()),
                          static_cast<unsigned long>(sampleLog.pending()));
        } else {
            Serial.println("[OFFLINE] no usable flash partition; samples are lost while offline");
        }
    }
    wifiProvisioning.begin(config::WIFI_SSID, config::WIFI_PASSWORD,
                           config::DEVICE_ID, config::PORTAL_PASSWORD,
                           config::WIFI_RETRY_MS);
    Serial.println("[WiFi] serial '?' shows commands");
}

void loop() {
    const std::uint32_t now = millis();
    pollSensors(now);
    serialCommands();
    if (provisioningButton.update(now, digitalRead(0) == LOW)) {
        wifiProvisioning.resetCredentialsAndRestart();
    }
    wifiProvisioning.loop(now);
    updateStatusLed(now);
    if (configured && !mqttConnected.load()) storeOfflineSample(now);
    if (wifiProvisioning.portalActive()) {
        if (mqtt) disposeMqtt();
        delay(10);
        return;
    }
    if (!configured) { delay(20); return; }
    if (WiFi.status() != WL_CONNECTED) {
        if (mqtt) {
            disposeMqtt();
            mqttRetry.failed(millis());
        }
        delay(10);
        return;
    }
    if (!ntpStarted) {
        sntp_set_time_sync_notification_cb([](timeval*) { clockSynchronized.store(true); });
        configTime(0, 0, config::NTP_PRIMARY, config::NTP_SECONDARY);
        ntpStarted = true;
        Serial.println("[TIME] waiting for NTP; no telemetry until UTC is synchronized");
    }
    char timestamp[21];
    if (!timestampUtc(timestamp)) {
        if (aquarium::elapsed(now, lastClockLog, 10000)) {
            lastClockLog = now;
            Serial.println("[TIME] still waiting; check NTP/internet access");
        }
        delay(10);
        return;
    }
    if (mqtt && (mqttEnded.load() || (!mqttConnected.load() && aquarium::elapsed(now, mqttStartedAt, 20000)))) {
        disposeMqtt();
        mqttRetry.failed(millis());
        delay(10);
        return;
    }
    if (!mqtt && mqttRetry.ready(now)) startMqtt();
    if (!mqttConnected.load()) { delay(10); return; }

    mqttRetry.reset();
    // Bound RAM if the broker stops acknowledging.
    if (esp_mqtt_client_get_outbox_size(mqtt) >= 4096) {
        if (aquarium::elapsed(now, lastSample, config::SAMPLE_INTERVAL_MS)) {
            lastSample = now;
            Serial.println("[MQTT] outbox full; sample skipped until PUBACK/reconnect");
        }
        delay(10);
        return;
    }
    if (!onlineSent) {
        char payload[aquarium::PAYLOAD_CAPACITY];
        if (aquarium::serializeStatus(payload, sizeof(payload), config::DEVICE_ID, timestamp, true) &&
            esp_mqtt_client_enqueue(mqtt, statusTopic, payload, 0, 1, 1, true) >= 0) {
            onlineSent = true;
            lastSample = now - config::SAMPLE_INTERVAL_MS;
            Serial.println("[MQTT] online status queued (QoS 1, retained)");
        }
    }
    if (onlineSent && aquarium::elapsed(now, lastSample, config::SAMPLE_INTERVAL_MS)) {
        lastSample = now;
        publishSample();
    }
    if (liveSent) sendBacklog(now);
    delay(10);
}
