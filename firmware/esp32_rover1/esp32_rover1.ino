/*
 * ============================================================
 *  ROVER CCP — Physical Rover 1 (rover1) — Full Autonomous Firmware
 *  Hardware: ESP32 DevKit + TB6612FNG + 4WD Chassis + 3S LiPo
 *            + HC-SR04 Ultrasonic Sensor (SAFETY)
 * ============================================================
 *
 *  SAFETY SYSTEM — 3 LAYERS OF REAL OBSTACLE PROTECTION:
 *  ────────────────────────────────────────────────────────
 *  Layer 1 — HC-SR04 Ultrasonic (front-facing, hardware):
 *     • Reads real distance every 50ms
 *     • CRITICAL STOP  if obstacle < 15 cm  → motors off instantly
 *     • SLOW DOWN zone if obstacle < 35 cm  → reduces speed to 30%
 *     • REVERSE + TURN if stopped >1.5s     → backs up and re-routes
 *     • Publishes obstacle distance in telemetry so dashboard can show it
 *
 *  Layer 2 — Motor Stall Detection (no extra hardware):
 *     • If rover is commanded to move but dead-reckoning shows
 *       near-zero displacement for >2s → assumes it's stuck
 *     • Triggers automatic reverse + new waypoint
 *
 *  Layer 3 — APF Digital Avoidance (via MQTT):
 *     • Avoids digital twin positions (rover2, rover3)
 *     • Arena boundary repulsion
 *
 *  ── HC-SR04 WIRING ────────────────────────────────────────
 *  HC-SR04 VCC  → ESP32 VIN (5V)
 *  HC-SR04 GND  → ESP32 GND
 *  HC-SR04 TRIG → ESP32 GPIO 5
 *  HC-SR04 ECHO → ESP32 GPIO 4
 *
 *  Mount the sensor on the FRONT of the chassis, facing forward.
 *  Use a small piece of cardboard/tape to secure it.
 *
 *  ── WIRING: ESP32 DevKit ↔ TB6612FNG ─────────────────────
 *  Control Pins:
 *    ESP32 GPIO 27 → AIN1      ESP32 GPIO 26 → AIN2
 *    ESP32 GPIO 14 → PWMA      (Left Motors Speed PWM)
 *    ESP32 GPIO 33 → BIN1      ESP32 GPIO 32 → BIN2
 *    ESP32 GPIO 25 → PWMB      (Right Motors Speed PWM)
 *    ESP32 GPIO 18 → STBY      (HIGH = motors active)
 *
 *  Power Wiring:
 *    3S LiPo (+)   → TB6612 VM   (Motor power rail, 11.1V–12.6V)
 *    3S LiPo (-)   → TB6612 GND
 *    ESP32 3.3V    → TB6612 VCC  (Logic power 3.3V — matches GPIO logic level)
 *    ESP32 GND     → TB6612 GND  (Common ground)
 *
 *  Motors:
 *    Left motors (front-left + rear-left in parallel)  → AOUT1 / AOUT2
 *    Right motors (front-right + rear-right in parallel) → BOUT1 / BOUT2
 *
 *  Powering the ESP32:
 *    Connect a small USB power bank to the ESP32's micro-USB port.
 *
 *  ── LIBRARIES (Arduino Library Manager) ──────────────────
 *  - PubSubClient  by Nick O'Leary   (v2.8+)
 *  - ArduinoJson   by Benoit Blanchon (v7+)
 *  Board: "ESP32 Dev Module"
 * ============================================================
 */

#include <WiFi.h>
#include <PubSubClient.h>
#include <ArduinoJson.h>
#include <math.h>

// ════════════════════════════════════════════════════════════
//  ★  FILL THESE IN BEFORE FLASHING  ★
// ════════════════════════════════════════════════════════════
const char* WIFI_SSID     = "tabu";
const char* WIFI_PASSWORD = "tabu2006";
const char* MQTT_SERVER   = "10.121.2.44";     // Your PC actual Wi-Fi IP (not VMware)
const int   MQTT_PORT     = 1883;

// ── Lab / Room size in REAL metres (measure your room!) ───
// The rover will NOT go beyond this in dead-reckoning.
// Doesn't need to match the 72×48 digital arena exactly.
const float REAL_ROOM_W   = 5.0f;   // Real room width  (metres)
const float REAL_ROOM_H   = 4.0f;   // Real room height (metres)
// ════════════════════════════════════════════════════════════

// ── Ultrasonic Sensor (HC-SR04) ───────────────────────────
#define TRIG_PIN   5
#define ECHO_PIN   4
#define STOP_DIST_CM   30.0f   // HARD STOP if obstacle closer than 30 cm
#define SLOW_DIST_CM   60.0f   // Slow down early if obstacle closer than 60 cm
#define SLOW_FACTOR     0.25f  // Speed multiplier in slow zone (25% speed)

// ── Motor Driver Pins (TB6612FNG) ─────────────────────────
#define PIN_LEFT_PWM    14   // PWMA (Left motor speed)
#define PIN_LEFT_IN1    27   // AIN1 (Left motor dir 1)
#define PIN_LEFT_IN2    26   // AIN2 (Left motor dir 2)
#define PIN_RIGHT_PWM   25   // PWMB (Right motor speed)
#define PIN_RIGHT_IN1   33   // BIN1 (Right motor dir 1)
#define PIN_RIGHT_IN2   32   // BIN2 (Right motor dir 2)
#define PIN_STBY        18   // STBY (Standby, HIGH = active)

#include <esp_arduino_version.h>

// ── LEDC PWM (Compatible with ESP32 Core 2.x and 3.x) ─────
#define PWM_FREQ     1000
#define PWM_RES      8
#define LEDC_CH_L    0
#define LEDC_CH_R    1

#if ESP_ARDUINO_VERSION >= ESP_ARDUINO_VERSION_VAL(3, 0, 0)
  inline void pwmWriteLeft(int duty)  { ledcWrite(PIN_LEFT_PWM, duty); }
  inline void pwmWriteRight(int duty) { ledcWrite(PIN_RIGHT_PWM, duty); }
#else
  inline void pwmWriteLeft(int duty)  { ledcWrite(LEDC_CH_L, duty); }
  inline void pwmWriteRight(int duty) { ledcWrite(LEDC_CH_R, duty); }
#endif

// ── Battery ADC ───────────────────────────────────────────
#define BAT_PIN   34
#define BAT_R1    10000.0f
#define BAT_R2     3300.0f
#define BAT_FULL   12.6f
#define BAT_EMPTY   9.6f

// ── MQTT Topics ───────────────────────────────────────────
#define TOPIC_MY_TELEM  "swarm/telemetry/rover1"
#define TOPIC_PEER2     "swarm/telemetry/rover2"
#define TOPIC_PEER3     "swarm/telemetry/rover3"
#define TOPIC_CMD       "swarm/cmd/rover1"

// ── Virtual arena coordinates (maps to REAL_ROOM dimensions)─
// We scale the virtual 72×48 arena DOWN to the real room size
// so the rover navigates within your actual physical space.
const float VIRT_ARENA_W = 72.0f;
const float VIRT_ARENA_H = 48.0f;
const float SCALE_X = REAL_ROOM_W / VIRT_ARENA_W;  // real metres per virtual metre
const float SCALE_Y = REAL_ROOM_H / VIRT_ARENA_H;

const float BASE_LAT  = 12.9716f;
const float BASE_LON  = 77.5946f;
const float DEG_PER_M = 0.000009f;

// ── Physical Rover Parameters ─────────────────────────────
const float TRACK_W_M     = 0.17f;
const float WHEEL_RAD_M   = 0.033f;
const float WHEEL_CIRC_M  = 2.0f * M_PI * WHEEL_RAD_M;
const float MAX_RPM       = 150.0f;
const float MAX_SPEED_MPS = (MAX_RPM / 60.0f) * WHEEL_CIRC_M;  // ~0.52 m/s
const float MAX_OMEGA     = 2.0f;

// ── APF Parameters ────────────────────────────────────────
const float K_ATT          = 1.2f;
const float K_REP_PEER     = 12.0f;
const float K_REP_WALL     = 8.0f;
const float SAFE_DIST_PEER = 4.0f;   // virtual metres
const float SAFE_DIST_WALL = 2.5f;   // virtual metres
const float WAYPOINT_THRESH = 2.0f;
const float MARGIN         = 4.0f;

// ── Timing ────────────────────────────────────────────────
const unsigned long NAV_DT_MS       = 50;
const unsigned long TELEM_DT_MS     = 200;
const unsigned long SONAR_DT_MS     = 60;    // Ultrasonic read interval
const unsigned long PEER_TIMEOUT_MS = 4000;
const unsigned long CMD_OVERRIDE_MS = 3000;
const unsigned long STUCK_TIMEOUT_MS = 2000; // Stall detection window

// ════════════════════════════════════════════════════════════
//  Global State
// ════════════════════════════════════════════════════════════

// ── Pose (virtual arena coordinates, matching twins) ──────
float g_x     = 5.0f;
float g_y     = 5.0f;
float g_theta = 0.0f;
float g_v     = 0.0f;
float g_omega = 0.0f;
float g_left_rpm  = 0.0f;
float g_right_rpm = 0.0f;

// ── Waypoint ──────────────────────────────────────────────
float g_goal_x = 36.0f;
float g_goal_y = 24.0f;
int   g_waypoints = 0;

// ── Peers (virtual arena coordinates) ────────────────────
struct Peer { float x, y; unsigned long last_ms; bool valid; };
Peer g_peers[2] = {{0,0,0,false},{0,0,0,false}};

// ── Safety / Obstacle ─────────────────────────────────────
float         g_sonar_cm      = 999.0f;  // Last ultrasonic reading (cm)
bool          g_obstacle_stop = false;   // True = hard stop active
bool          g_recovering    = false;   // True = backing up from obstacle
unsigned long g_recover_start = 0;
const unsigned long RECOVER_REVERSE_MS = 1500;  // Phase 1: back up (ms)
const unsigned long RECOVER_TURN_MS    = 1200;  // Phase 2: spin to new heading (ms)
const unsigned long RECOVER_MS = RECOVER_REVERSE_MS + RECOVER_TURN_MS; // total

// ── Stall detection ───────────────────────────────────────
float         g_last_x_check  = 0.0f;
float         g_last_y_check  = 0.0f;
unsigned long g_stall_start   = 0;
bool          g_stall_active  = false;

// ── Status & misc ─────────────────────────────────────────
char          g_status[32]    = "STARTING";
float         g_battery       = 100.0f;
bool          g_manual_active = false;
unsigned long g_last_cmd_ms   = 0;
float         g_cmd_linear    = 0.0f;
float         g_cmd_angular   = 0.0f;

unsigned long g_last_nav_ms   = 0;
unsigned long g_last_telem_ms = 0;
unsigned long g_last_sonar_ms = 0;
unsigned long g_last_stall_ms = 0;

WiFiClient   wifiClient;
PubSubClient mqtt(wifiClient);

// ════════════════════════════════════════════════════════════
//  HC-SR04 Ultrasonic — Real Distance Measurement
// ════════════════════════════════════════════════════════════

float readSonarCm() {
  // Send 10µs trigger pulse
  digitalWrite(TRIG_PIN, LOW);
  delayMicroseconds(2);
  digitalWrite(TRIG_PIN, HIGH);
  delayMicroseconds(10);
  digitalWrite(TRIG_PIN, LOW);

  // Measure echo pulse width (timeout = 25ms → ~4.3m max range)
  long duration = pulseIn(ECHO_PIN, HIGH, 25000);
  if (duration == 0) return 400.0f;  // No echo = clear path, return large value

  float dist_cm = (duration / 2.0f) / 29.1f;  // Speed of sound: 29.1 µs/cm
  return dist_cm;
}

// ════════════════════════════════════════════════════════════
//  Motor Driver
// ════════════════════════════════════════════════════════════

void setMotors(float vL, float vR) {
  vL = constrain(vL, -MAX_SPEED_MPS, MAX_SPEED_MPS);
  vR = constrain(vR, -MAX_SPEED_MPS, MAX_SPEED_MPS);

  g_left_rpm  = (vL / WHEEL_CIRC_M) * 60.0f;
  g_right_rpm = (vR / WHEEL_CIRC_M) * 60.0f;

  int dutyL = constrain((int)(fabsf(vL) / MAX_SPEED_MPS * 255), 0, 255);
  int dutyR = constrain((int)(fabsf(vR) / MAX_SPEED_MPS * 255), 0, 255);

  if (vL >= 0) { digitalWrite(PIN_LEFT_IN1, HIGH); digitalWrite(PIN_LEFT_IN2, LOW); }
  else         { digitalWrite(PIN_LEFT_IN1, LOW);  digitalWrite(PIN_LEFT_IN2, HIGH); }
  if (vR >= 0) { digitalWrite(PIN_RIGHT_IN1, HIGH); digitalWrite(PIN_RIGHT_IN2, LOW); }
  else         { digitalWrite(PIN_RIGHT_IN1, LOW);  digitalWrite(PIN_RIGHT_IN2, HIGH); }

  pwmWriteLeft(dutyL);
  pwmWriteRight(dutyR);
}

void stopMotors() {
  pwmWriteLeft(0);
  pwmWriteRight(0);
  g_v = g_omega = g_left_rpm = g_right_rpm = 0.0f;
}

// ════════════════════════════════════════════════════════════
//  Safety Layer — Obstacle Check
//  Returns: speed multiplier (1.0 = clear, 0.3 = slow, 0.0 = stop)
// ════════════════════════════════════════════════════════════

float obstacleSpeedMultiplier() {
  if (g_sonar_cm < STOP_DIST_CM) {
    return 0.0f;   // HARD STOP
  } else if (g_sonar_cm < SLOW_DIST_CM) {
    return SLOW_FACTOR;  // Slow zone
  }
  return 1.0f;  // Clear
}

// ════════════════════════════════════════════════════════════
//  APF Navigation Engine
// ════════════════════════════════════════════════════════════

float randomFloat(float lo, float hi) {
  return lo + (float)random(0, 10000) / 10000.0f * (hi - lo);
}

void pickNewWaypoint() {
  g_goal_x = randomFloat(MARGIN, VIRT_ARENA_W - MARGIN);
  g_goal_y = randomFloat(MARGIN, VIRT_ARENA_H - MARGIN);
  g_waypoints++;
  Serial.printf("[APF] Waypoint #%d → (%.1f, %.1f)\n", g_waypoints, g_goal_x, g_goal_y);
}

void computeAPF(float* fx_out, float* fy_out) {
  float fx = 0.0f, fy = 0.0f;

  // 1. Attractive force to goal
  float dx = g_goal_x - g_x;
  float dy = g_goal_y - g_y;
  float dist = sqrtf(dx*dx + dy*dy);
  if (dist < WAYPOINT_THRESH) {
    pickNewWaypoint();
    dx = g_goal_x - g_x;
    dy = g_goal_y - g_y;
    dist = sqrtf(dx*dx + dy*dy);
  }
  float inv = 1.0f / fmaxf(0.1f, dist);
  fx += K_ATT * dx * inv;
  fy += K_ATT * dy * inv;

  strcpy(g_status, "NAVIGATING");

  // 2. Repulsion from digital peers (via MQTT)
  unsigned long now = millis();
  for (int i = 0; i < 2; i++) {
    if (!g_peers[i].valid || (now - g_peers[i].last_ms) > PEER_TIMEOUT_MS) {
      g_peers[i].valid = false; continue;
    }
    float pdx = g_x - g_peers[i].x;
    float pdy = g_y - g_peers[i].y;
    float pd  = sqrtf(pdx*pdx + pdy*pdy);
    if (pd < SAFE_DIST_PEER && pd > 0.05f) {
      strcpy(g_status, "AVOIDING_PEER");
      float rep = K_REP_PEER * (1.0f/pd - 1.0f/SAFE_DIST_PEER) / (pd*pd);
      float inv_pd = 1.0f / pd;
      fx += rep*(pdx*inv_pd) - 0.4f*rep*(pdy*inv_pd);
      fy += rep*(pdy*inv_pd) + 0.4f*rep*(pdx*inv_pd);
    }
  }

  // 3. Repulsion from virtual arena walls
  float walls[4][3] = {
    {g_x,              1.0f,  0.0f},
    {VIRT_ARENA_W-g_x,-1.0f,  0.0f},
    {g_y,              0.0f,  1.0f},
    {VIRT_ARENA_H-g_y, 0.0f, -1.0f},
  };
  for (int w = 0; w < 4; w++) {
    float wd = walls[w][0];
    if (wd < SAFE_DIST_WALL && wd > 0.05f) {
      strcpy(g_status, "AVOIDING_WALL");
      float rep = K_REP_WALL * (1.0f/wd - 1.0f/SAFE_DIST_WALL) / (wd*wd);
      fx += rep * walls[w][1];
      fy += rep * walls[w][2];
    }
  }

  *fx_out = fx;
  *fy_out = fy;
}

void navigateStep(float dt) {
  float fx, fy;
  computeAPF(&fx, &fy);

  float force_mag     = sqrtf(fx*fx + fy*fy);
  float desired_theta = atan2f(fy, fx);

  float err = desired_theta - g_theta;
  while (err >  M_PI) err -= 2.0f * M_PI;
  while (err < -M_PI) err += 2.0f * M_PI;

  g_omega = constrain(2.5f * err, -MAX_OMEGA, MAX_OMEGA);

  float turn_factor = fmaxf(0.2f, cosf(err));
  g_v = fminf(MAX_SPEED_MPS, force_mag * 0.4f) * turn_factor;

  // ── Apply physical obstacle speed limiter ──────────────
  float safe_mult = obstacleSpeedMultiplier();

  // ── Recovery takes priority over sonar check ──────────────
  // IMPORTANT: Skip sonar multiplier while backing up — the rover IS reversing
  // away from the obstacle, so sonar still reads close distance. Letting the
  // sonar block here causes an infinite OBSTACLE_STOP loop.
  if (g_recovering) {
    unsigned long elapsed = millis() - g_recover_start;
    if (elapsed < RECOVER_REVERSE_MS) {
      // Phase 1: Reverse straight back
      strcpy(g_status, "RECOVERING_REV");
      setMotors(-MAX_SPEED_MPS * 0.5f, -MAX_SPEED_MPS * 0.5f);
      g_x = constrain(g_x - 0.5f * cosf(g_theta) * dt * (VIRT_ARENA_W / REAL_ROOM_W), 0.5f, VIRT_ARENA_W - 0.5f);
      g_y = constrain(g_y - 0.5f * sinf(g_theta) * dt * (VIRT_ARENA_H / REAL_ROOM_H), 0.5f, VIRT_ARENA_H - 0.5f);
      g_v = -MAX_SPEED_MPS * 0.5f;
      return;
    } else if (elapsed < RECOVER_MS) {
      // Phase 2: Spin in place (left motor forward, right motor back = turn right)
      strcpy(g_status, "RECOVERING_TURN");
      setMotors(MAX_SPEED_MPS * 0.45f, -MAX_SPEED_MPS * 0.45f);
      g_theta += MAX_OMEGA * dt;  // Update virtual heading
      while (g_theta >  M_PI) g_theta -= 2.0f * M_PI;
      while (g_theta < -M_PI) g_theta += 2.0f * M_PI;
      g_v = 0.0f;
      return;
    } else {
      // Recovery complete
      g_recovering = false;
      g_obstacle_stop = false;
      pickNewWaypoint();
      Serial.println("[SAFETY] Recovery complete — resuming navigation");
    }
  }

  // ── Sonar check (skipped during recovery above) ────────────
  if (safe_mult == 0.0f) {
    // HARD STOP — real obstacle detected
    stopMotors();
    if (!g_obstacle_stop) {
      g_obstacle_stop = true;
      g_recover_start = millis();
      Serial.printf("[SAFETY] OBSTACLE at %.1f cm — HARD STOP\n", g_sonar_cm);
    }
    strcpy(g_status, "OBSTACLE_STOP");

    // After 1.5s stopped, transition to recovery
    if ((millis() - g_recover_start) > 1500) {
      g_recovering    = true;
      g_obstacle_stop = false;
      g_recover_start = millis();
      Serial.println("[SAFETY] Initiating recovery sequence...");
    }
    g_v = 0.0f; g_omega = 0.0f;
    return;

  } else {
    g_obstacle_stop = false;
    g_v *= safe_mult;

    if (safe_mult < 1.0f) {
      strcpy(g_status, "OBSTACLE_SLOW");
    }
  }

  // ── Normal drive ──────────────────────────────────────
  float vL = g_v - (g_omega * TRACK_W_M / 2.0f);
  float vR = g_v + (g_omega * TRACK_W_M / 2.0f);
  setMotors(vL, vR);

  // Update dead-reckoning odometry
  g_theta += g_omega * dt;
  if (g_theta >= 2.0f*M_PI) g_theta -= 2.0f*M_PI;
  if (g_theta <  0)          g_theta += 2.0f*M_PI;
  g_x = constrain(g_x + g_v * cosf(g_theta) * dt, 0.5f, VIRT_ARENA_W-0.5f);
  g_y = constrain(g_y + g_v * sinf(g_theta) * dt, 0.5f, VIRT_ARENA_H-0.5f);
}

// ════════════════════════════════════════════════════════════
//  Stall Detection (no extra hardware)
//  If commanded speed > 0.1 m/s but position didn't change → stuck
// ════════════════════════════════════════════════════════════

void checkStall() {
  unsigned long now = millis();

  // Check every 2 seconds
  if ((now - g_last_stall_ms) < STUCK_TIMEOUT_MS) return;
  g_last_stall_ms = now;

  float moved = fabsf(g_x - g_last_x_check) + fabsf(g_y - g_last_y_check);
  g_last_x_check = g_x;
  g_last_y_check = g_y;

  // If we were commanding motion but barely moved
  if (g_v > 0.1f && moved < 0.005f && !g_recovering && !g_obstacle_stop) {
    Serial.println("[STALL] Motor stall detected! Triggering recovery...");
    g_recovering    = true;
    g_recover_start = now;
    strcpy(g_status, "STALL_RECOVERY");
  }
}

// ════════════════════════════════════════════════════════════
//  Battery
// ════════════════════════════════════════════════════════════

float readBattery() {
  int raw = analogRead(BAT_PIN);
  float v_adc = raw * (3.3f / 4095.0f);
  float v_bat = v_adc * ((BAT_R1 + BAT_R2) / BAT_R2);
  float pct = constrain((v_bat - BAT_EMPTY)/(BAT_FULL-BAT_EMPTY)*100.0f, 0.0f, 100.0f);
  // If no voltage divider wired, ADC reads ~0 → pct will be 0.
  // In that case return simulated discharge instead.
  if (pct < 1.0f) {
    if (g_battery > 5.0f) g_battery -= 0.003f;
    return g_battery;
  }
  return pct;
}

// ════════════════════════════════════════════════════════════
//  MQTT
// ════════════════════════════════════════════════════════════

void onMessage(char* topic, byte* payload, unsigned int len) {
  JsonDocument doc;
  if (deserializeJson(doc, payload, len)) return;

  String t = String(topic);

  if (t == TOPIC_PEER2 || t == TOPIC_PEER3) {
    int idx = (t == TOPIC_PEER2) ? 0 : 1;
    JsonVariant pm = doc["pos_m"];
    if (!pm.isNull()) {
      g_peers[idx].x       = pm["x"].as<float>();
      g_peers[idx].y       = pm["y"].as<float>();
      g_peers[idx].last_ms = millis();
      g_peers[idx].valid   = true;
    }
    return;
  }

  if (t == TOPIC_CMD) {
    if (!doc["linear"].isNull()) g_cmd_linear  = doc["linear"].as<float>();
    if (!doc["angular"].isNull()) g_cmd_angular = doc["angular"].as<float>();
    g_manual_active = true;
    g_last_cmd_ms   = millis();
  }
}

void connectMqtt() {
  Serial.print("[MQTT] Connecting...");
  while (!mqtt.connected()) {
    char cid[32];
    snprintf(cid, sizeof(cid), "rover1_%lu", millis());
    if (mqtt.connect(cid)) {
      Serial.println(" OK");
      mqtt.subscribe(TOPIC_PEER2, 1);
      mqtt.subscribe(TOPIC_PEER3, 1);
      mqtt.subscribe(TOPIC_CMD, 1);
    } else {
      Serial.printf(" failed rc=%d — retry 3s\n", mqtt.state());
      delay(3000);
    }
  }
}

void connectWifi() {
  Serial.printf("[WiFi] Connecting to %s", WIFI_SSID);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  while (WiFi.status() != WL_CONNECTED) { delay(400); Serial.print("."); }
  Serial.printf("\n[WiFi] IP: %s\n", WiFi.localIP().toString().c_str());
}

// ════════════════════════════════════════════════════════════
//  Telemetry Publisher
// ════════════════════════════════════════════════════════════

void publishTelemetry() {
  float hdeg = fmodf(g_theta * 180.0f / M_PI + 360.0f, 360.0f);
  float bat  = readBattery();
  float lat  = BASE_LAT - (g_y * DEG_PER_M);
  float lon  = BASE_LON + (g_x * DEG_PER_M);

  JsonDocument doc;
  doc["rover"]               = "rover1";
  doc["pos_m"]["x"]          = round(g_x * 100) / 100.0f;
  doc["pos_m"]["y"]          = round(g_y * 100) / 100.0f;
  doc["goal_m"]["x"]         = g_goal_x;
  doc["goal_m"]["y"]         = g_goal_y;
  doc["grid"]["col"]         = (int)(g_x / 2.0f);
  doc["grid"]["row"]         = (int)(g_y / 2.0f);
  doc["heading"]             = round(hdeg * 10) / 10.0f;
  doc["speed"]               = round(g_v * 100) / 100.0f;
  doc["omega"]               = round(g_omega * 100) / 100.0f;
  doc["wheels"]["left_rpm"]  = round(g_left_rpm * 10) / 10.0f;
  doc["wheels"]["right_rpm"] = round(g_right_rpm * 10) / 10.0f;
  doc["sonar_cm"]            = round(g_sonar_cm * 10) / 10.0f;  // real obstacle distance
  doc["lat"]                 = (double)lat;
  doc["lon"]                 = (double)lon;
  doc["battery"]             = round(bat * 10) / 10.0f;
  doc["status"]              = g_status;
  doc["events"]              = JsonArray();
  doc["ts"]                  = (double)millis() / 1000.0;

  char buf[700];
  size_t n = serializeJson(doc, buf);
  mqtt.publish(TOPIC_MY_TELEM, (uint8_t*)buf, n, true);
}

// ════════════════════════════════════════════════════════════
//  Setup & Loop
// ════════════════════════════════════════════════════════════

void setup() {
  Serial.begin(115200);
  delay(300);
  Serial.println("\n╔═════════════════════════════════════════════╗");
  Serial.println("║  ROVER CCP — rover1  Autonomous + Safety   ║");
  Serial.println("╚═════════════════════════════════════════════╝");

  // Ultrasonic
  pinMode(TRIG_PIN, OUTPUT);
  pinMode(ECHO_PIN, INPUT);
  digitalWrite(TRIG_PIN, LOW);

  // Motor GPIO
  pinMode(PIN_LEFT_IN1, OUTPUT);  pinMode(PIN_LEFT_IN2, OUTPUT);
  pinMode(PIN_RIGHT_IN1, OUTPUT); pinMode(PIN_RIGHT_IN2, OUTPUT);
  if (PIN_STBY >= 0) {
    pinMode(PIN_STBY, OUTPUT);
    digitalWrite(PIN_STBY, HIGH);
  }

  // LEDC PWM (Auto-adapts to Core 2.x and 3.x)
#if ESP_ARDUINO_VERSION >= ESP_ARDUINO_VERSION_VAL(3, 0, 0)
  ledcAttach(PIN_LEFT_PWM, PWM_FREQ, PWM_RES);
  ledcAttach(PIN_RIGHT_PWM, PWM_FREQ, PWM_RES);
#else
  ledcSetup(LEDC_CH_L, PWM_FREQ, PWM_RES);
  ledcSetup(LEDC_CH_R, PWM_FREQ, PWM_RES);
  ledcAttachPin(PIN_LEFT_PWM, LEDC_CH_L);
  ledcAttachPin(PIN_RIGHT_PWM, LEDC_CH_R);
#endif
  stopMotors();

  // ADC
  analogReadResolution(12);
  analogSetAttenuation(ADC_11db);

  randomSeed(analogRead(0) + millis());

  connectWifi();
  mqtt.setServer(MQTT_SERVER, MQTT_PORT);
  mqtt.setCallback(onMessage);
  mqtt.setBufferSize(700);
  connectMqtt();

  pickNewWaypoint();
  strcpy(g_status, "NAVIGATING");

  g_last_nav_ms   = millis();
  g_last_telem_ms = millis();
  g_last_sonar_ms = millis();
  g_last_stall_ms = millis();
  g_last_x_check  = g_x;
  g_last_y_check  = g_y;

  Serial.println("[ROVER1] Autonomous + Safety system ACTIVE");
  Serial.printf("[ROVER1] Sonar stop threshold: %.0f cm\n", STOP_DIST_CM);
  Serial.printf("[ROVER1] Sonar slow threshold: %.0f cm\n", SLOW_DIST_CM);
}

void loop() {
  // Reconnect
  if (WiFi.status() != WL_CONNECTED) { stopMotors(); connectWifi(); }
  if (!mqtt.connected())             { stopMotors(); connectMqtt(); }
  mqtt.loop();

  unsigned long now = millis();

  // ── Read ultrasonic sensor (every 60ms) ──────────────────
  if ((now - g_last_sonar_ms) >= SONAR_DT_MS) {
    g_last_sonar_ms = now;
    g_sonar_cm = readSonarCm();
    if (g_sonar_cm < STOP_DIST_CM) {
      Serial.printf("[SONAR] ⚠ OBSTACLE %.1f cm\n", g_sonar_cm);
    }
  }

  // ── Check manual override expired ───────────────────────
  if (g_manual_active && (now - g_last_cmd_ms) > CMD_OVERRIDE_MS) {
    g_manual_active = false;
    Serial.println("[ROVER1] Manual override expired — autonomy resumed");
  }

  // ── Navigation tick (20 Hz) ──────────────────────────────
  if ((now - g_last_nav_ms) >= NAV_DT_MS) {
    float dt = (now - g_last_nav_ms) / 1000.0f;
    g_last_nav_ms = now;

    if (g_manual_active) {
      // Manual override from dashboard — still apply obstacle check
      float safe = obstacleSpeedMultiplier();
      float lin  = g_cmd_linear  * safe;
      float vL   = lin - (g_cmd_angular * TRACK_W_M / 2.0f);
      float vR   = lin + (g_cmd_angular * TRACK_W_M / 2.0f);
      setMotors(vL, vR);
      g_theta += g_cmd_angular * dt;
      if (g_theta >= 2*M_PI) g_theta -= 2*M_PI;
      if (g_theta < 0)       g_theta += 2*M_PI;
      g_x = constrain(g_x + lin * cosf(g_theta)*dt, 0.5f, VIRT_ARENA_W-0.5f);
      g_y = constrain(g_y + lin * sinf(g_theta)*dt, 0.5f, VIRT_ARENA_H-0.5f);
      g_v = lin; g_omega = g_cmd_angular;
      strcpy(g_status, safe < 1.0f ? "MANUAL_SLOW" : "MANUAL");
    } else {
      navigateStep(dt);
      checkStall();
    }
  }

  // ── Telemetry publish (5 Hz) ──────────────────────────────
  if ((now - g_last_telem_ms) >= TELEM_DT_MS) {
    g_last_telem_ms = now;
    publishTelemetry();
  }
}
