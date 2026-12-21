import csv
import json
import os
import socket
import threading
import time
import webbrowser
from collections import deque
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

UDP_HOST = "0.0.0.0"
UDP_PORT = 5005
HTTP_HOST = "127.0.0.1"
HTTP_PORT = 8088
MAX_HISTORY = 60

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CSV_PATH = os.path.join(BASE_DIR, "fire_alarm_log.csv")

DHT_ERR_NAMES = {
    0: "OK",
    1: "E1: BusLow",
    2: "E2: NoRspL",
    3: "E3: NoRspH",
    4: "E4: NoStrt",
    5: "E5: BitLoT",
    6: "E6: BitHiT",
    7: "E7: Cksum",
}

state_lock = threading.Lock()
history = deque(maxlen=MAX_HISTORY)
latest_packet = None
last_rx_monotonic = 0.0


def ensure_csv_header():
    need_header = (not os.path.exists(CSV_PATH)) or (os.path.getsize(CSV_PATH) == 0)
    if need_header:
        with open(CSV_PATH, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(
                ["timestamp", "seq", "temp_c", "hum_rh", "mq2", "dht_ok", "dht_err", "alarm", "src_ip"]
            )


def append_csv(entry):
    try:
        ensure_csv_header()
        with open(CSV_PATH, "a", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow([
                entry["ts"],
                entry.get("seq", ""),
                entry.get("t", ""),
                entry.get("h", ""),
                entry.get("mq2", ""),
                entry.get("dht_ok", ""),
                entry.get("dht_err", ""),
                entry.get("alarm", ""),
                entry.get("src_ip", ""),
            ])
    except Exception as exc:
        print(f"[CSV ERR] {exc}", flush=True)


def udp_listener():
    global latest_packet, last_rx_monotonic
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind((UDP_HOST, UDP_PORT))
    print(f"[UDP] Listening on {UDP_HOST}:{UDP_PORT} ...", flush=True)

    while True:
        try:
            data, addr = sock.recvfrom(2048)
            raw_text = data.decode("utf-8", errors="replace").strip()
            now_str = datetime.now().strftime("%H:%M:%S")
            print(f"[{now_str}] From {addr[0]}:{addr[1]} -> {raw_text}", flush=True)

            try:
                payload = json.loads(raw_text)
            except json.JSONDecodeError:
                continue

            if not isinstance(payload, dict) or "mq2" not in payload:
                continue

            dht_err = int(payload.get("dht_err", 0))
            entry = {
                "ts": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "time": now_str,
                "seq": int(payload.get("seq", 0)),
                "t": float(payload.get("t", 0.0)),
                "h": float(payload.get("h", 0.0)),
                "mq2": int(payload.get("mq2", 0)),
                "dht_ok": int(payload.get("dht_ok", 0)),
                "dht_err": dht_err,
                "dht_err_text": DHT_ERR_NAMES.get(dht_err, f"E{dht_err}"),
                "alarm": int(payload.get("alarm", 0)),
                "src_ip": addr[0],
            }

            with state_lock:
                latest_packet = entry
                history.append(entry)
                last_rx_monotonic = time.monotonic()

            append_csv(entry)
        except Exception as exc:
            print(f"[UDP ERR] {exc}", flush=True)
            time.sleep(0.5)


HTML_PAGE = """<!DOCTYPE html>
<html lang="vi">
<head>
    <meta charset="UTF-8">
    <meta name="viewport"
          content="width=device-width, initial-scale=1.0">

    <title>Sensor Monitoring Dashboard</title>

    <!-- Chart.js -->
    <script src="https://cdn.jsdelivr.net/npm/chart.js"></script>
    <script src="https://cdn.jsdelivr.net/npm/chartjs-plugin-zoom@2.2.0/dist/chartjs-plugin-zoom.min.js"></script>

    <!-- Font -->
    <link rel="preconnect" href="https://fonts.googleapis.com">
    <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
    <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap"
          rel="stylesheet">

    <style>
        :root {
    --bg: #faf7fa;
    --card: #ffffff;
    --border: #e8e4e8;

    --text: #201d20;
    --muted: #89848b;

    --ok: #22c55e;
    --warn: #f59e0b;
    --danger: #ef4444;

    --gas: #19b6a5;
    --temp: #e58b60;
    --hum: #6689d5;
}

* {
    box-sizing: border-box;
    margin: 0;
    padding: 0;
}

body {
    font-family: "Inter", sans-serif;
    background: var(--bg);
    color: var(--text);
    padding: 28px;
}

.dashboard {
    max-width: 1200px;
    margin: auto;
}

/* HEADER */

.header {
    display: flex;
    justify-content: space-between;
    align-items: center;
    margin-bottom: 28px;
    gap: 15px;
}

.header h1 {
    font-size: 25px;
    font-weight: 700;
}

.header p {
    color: var(--muted);
    font-size: 13px;
    margin-top: 5px;
}

/* CONNECTION */

.connection {
    display: flex;
    align-items: center;
    gap: 9px;
    padding: 9px 14px;
    background: var(--card);
    border: 1px solid var(--border);
    border-radius: 30px;
    font-size: 12px;
}

.dot {
    width: 9px;
    height: 9px;
    border-radius: 50%;
    background: var(--muted);
}

.dot.live {
    background: var(--ok);
    box-shadow: 0 0 8px var(--ok);
}

.dot.stale {
    background: var(--warn);
}

/* SENSOR CARDS */

.sensor-grid {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 18px;
    margin-bottom: 18px;
}

.sensor-card {
    background: var(--card);
    border: 1px solid var(--border);
    border-radius: 14px;
    padding: 20px;
    min-width: 0;
    box-shadow: 0 2px 8px rgba(0,0,0,0.025);
}

.sensor-heading {
    display: flex;
    justify-content: space-between;
    align-items: center;
    font-size: 13px;
    font-weight: 600;
    color: var(--muted);
}

.sensor-icon {
    font-size: 20px;
}

.gas {
    color: var(--gas);
}

.temp {
    color: var(--temp);
}

.hum {
    color: var(--hum);
}

.sensor-value {
    font-size: 30px;
    font-weight: 700;
    margin-top: 18px;
    font-variant-numeric: tabular-nums;
}

.sensor-unit {
    font-size: 11px;
    color: var(--muted);
    margin-top: 4px;
}

.mini-chart {
    height: 65px;
    margin-top: 15px;
    position: relative;
}

/* ALARM */

.alarm-banner {
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 12px;

    padding: 14px 18px;
    border-radius: 12px;
    margin-bottom: 18px;

    background: #eaf8ef;
    color: #16834b;
    border: 1px solid #c8ecd4;

    font-size: 13px;
    font-weight: 600;
}

.alarm-banner.fire {
    background: #fff0f0;
    color: var(--danger);
    border-color: #f5caca;
}

#seqText {
    font-size: 11px;
    color: var(--muted);
}

/* GENERAL PANELS */

.panel {
    background: var(--card);
    border: 1px solid var(--border);
    border-radius: 14px;
    padding: 22px;
    margin-bottom: 18px;
}

.panel-header {
    display: flex;
    justify-content: space-between;
    align-items: center;
    margin-bottom: 20px;
    gap: 12px;
}

.panel-header h2 {
    font-size: 16px;
    font-weight: 700;
}

.panel-header p {
    color: var(--muted);
    font-size: 12px;
    margin-top: 5px;
}

.live-label {
    color: var(--gas);
    font-size: 11px;
    font-weight: 700;
}

/* MAIN CHART */

.main-chart {
    height: 320px;
    position: relative;
}

.chart-note {
    font-size: 11px;
    color: var(--muted);
    margin-top: 10px;
}

/* HISTORY TABLE */

.history-count {
    color: var(--muted);
    font-size: 11px;
}

.table-container {
    width: 100%;
    overflow-x: auto;
}

table {
    width: 100%;
    border-collapse: collapse;
    font-size: 12px;
    white-space: nowrap;
}

th {
    text-align: left;
    color: var(--muted);
    font-weight: 600;
    background: #faf9fa;
}

th, td {
    padding: 13px 12px;
    border-bottom: 1px solid var(--border);
}

td {
    color: var(--text);
}

.tag {
    padding: 4px 9px;
    border-radius: 6px;
    font-size: 10px;
    font-weight: 600;
}

.tag.ok {
    color: #16834b;
    background: #eaf8ef;
}

.tag.err {
    color: #a76a0b;
    background: #fff5dc;
}

.tag.fire {
    color: #d72e3d;
    background: #fff0f0;
}

footer {
    text-align: center;
    color: var(--muted);
    font-size: 11px;
    padding: 15px;
}

/* RESPONSIVE */

@media (max-width: 800px) {
    .sensor-grid {
        grid-template-columns: repeat(2, minmax(0, 1fr));
    }
}

@media (max-width: 550px) {
    body {
        padding: 14px;
    }

    .sensor-grid {
        grid-template-columns: 1fr;
    }

    .header h1 {
        font-size: 20px;
    }

    .panel {
        padding: 15px;
    }

    .main-chart {
        height: 260px;
    }
}
/* TREND CHART ZOOM BUTTONS */

.trend-actions {
    display: flex;
    align-items: center;
    gap: 8px;
}

.chart-btn {
    padding: 7px 12px;
    background: var(--card);
    border: 1px solid var(--border);
    border-radius: 7px;

    color: var(--text);
    font-family: inherit;
    font-size: 12px;
    font-weight: 600;

    cursor: pointer;
    transition: 0.2s;
}

.chart-btn:hover {
    background: var(--gas);
    color: white;
    border-color: var(--gas);
}

    </style>
</head>

<body>
    <div class="dashboard">

        <!-- HEADER -->
        <header class="header">
            <div>
                <h1>Sensor Monitoring</h1>
                <p>STM32 + ESP32 Real-time Monitoring</p>
            </div>

            <div class="connection">
                <span id="connDot" class="dot"></span>
                <span id="connText">Waiting...</span>
            </div>
        </header>

        <!-- THREE SENSOR CARDS -->
        <section class="sensor-grid">

            <div class="sensor-card">
                <div class="sensor-heading">
                    <span>Smoke / Gas</span>
                    <span class="sensor-icon gas">◈</span>
                </div>

                <div class="sensor-value" id="mq2Val">--</div>
                <div class="sensor-unit">MQ-2 · ADC</div>

                <div class="mini-chart">
                    <canvas id="mq2Chart"></canvas>
                </div>
            </div>

            <div class="sensor-card">
                <div class="sensor-heading">
                    <span>Temperature</span>
                    <span class="sensor-icon temp">♨</span>
                </div>

                <div class="sensor-value" id="tempVal">--</div>
                <div class="sensor-unit">DHT22 · °C</div>

                <div class="mini-chart">
                    <canvas id="tempChart"></canvas>
                </div>
            </div>

            <div class="sensor-card">
                <div class="sensor-heading">
                    <span>Humidity</span>
                    <span class="sensor-icon hum">◉</span>
                </div>

                <div class="sensor-value" id="humVal">--</div>
                <div class="sensor-unit">DHT22 · %RH</div>

                <div class="mini-chart">
                    <canvas id="humChart"></canvas>
                </div>
            </div>

        </section>

        <!-- ALARM STATUS -->
        <section id="alarmBanner" class="alarm-banner">
            <span id="alarmText">
                Waiting for sensor data...
            </span>

            <span id="seqText">Seq: --</span>
        </section>

        <!-- COMBINED TREND CHART -->

<!-- COMBINED TREND CHART -->
<section class="panel trend-panel">

    <div class="panel-header">

        <div>
            <h2>Sensor Trends</h2>
            <p>Real-time comparison of all sensors</p>
        </div>

        <div class="trend-actions">

            <span class="live-label">● LIVE</span>

            <button id="zoomInBtn" class="chart-btn">+</button>

            <button id="zoomOutBtn" class="chart-btn">−</button>

            <button id="resetZoomBtn" class="chart-btn">Reset</button>

        </div>

    </div>

    <!-- TREND CHART CANVAS -->
    <div class="main-chart">
        <canvas id="trendChart"></canvas>
    </div>

    <p class="chart-note">
        Normalized sensor values (%) · Use mouse wheel or drag to zoom.
    </p>

</section>

        <!-- PACKET HISTORY -->
        <section class="panel history-panel">

            <div class="panel-header">
                <div>
                    <h2>Packet History</h2>
                    <p>Latest sensor packets</p>
                </div>

                <span class="history-count" id="historyCount">
                    0 packets
                </span>
            </div>

            <div class="table-container">
                <table>
                    <thead>
                        <tr>
                            <th>Time</th>
                            <th>Seq</th>
                            <th>MQ-2</th>
                            <th>Temperature</th>
                            <th>Humidity</th>
                            <th>DHT22</th>
                            <th>Alarm</th>
                        </tr>
                    </thead>

                    <tbody id="logBody"></tbody>
                </table>
            </div>

        </section>

        <footer>
            STM32 + ESP32 Sensor Monitoring System
        </footer>

    </div>

    <script>
// =====================================
// 1. CHART CONFIGURATION
// =====================================

Chart.defaults.font.family = "Inter";
Chart.defaults.color = "#89848b";

// Tạo cấu hình cho các biểu đồ mini
function createMiniChart(canvasId, color) {

    return new Chart(
        document.getElementById(canvasId),
        {
            type: "line",

            data: {
                labels: [],

                datasets: [{
                    data: [],

                    borderColor: color,
                    backgroundColor: color + "20",

                    borderWidth: 2,
                    fill: true,

                    tension: 0.4,
                    pointRadius: 0,
                    pointHoverRadius: 4
                }]
            },

            options: {
                responsive: true,
                maintainAspectRatio: false,

                animation: false,

                plugins: {
                    legend: {
                        display: false
                    },

                    tooltip: {
                        enabled: true
                    }
                },

                scales: {
                    x: {
                        display: false
                    },

                    y: {
                        display: false
                    }
                },

                interaction: {
                    intersect: false,
                    mode: "index"
                }
            }
        }
    );
}


// Khởi tạo 3 mini charts

const mq2Chart = createMiniChart(
    "mq2Chart",
    "#19b6a5"
);

const tempChart = createMiniChart(
    "tempChart",
    "#e58b60"
);

const humChart = createMiniChart(
    "humChart",
    "#6689d5"
);
// =====================================
// 2. COMBINED TREND CHART
// =====================================

const trendChart = new Chart(
    document.getElementById("trendChart"),
    {
        type: "line",

        data: {
            labels: [],

            datasets: [

                {
                    label: "MQ-2",

                    data: [],

                    borderColor: "#19b6a5",
                    backgroundColor: "#19b6a5",

                    borderWidth: 2.5,
                    tension: 0.35,

                    pointRadius: 0
                },

                {
                    label: "Temperature",

                    data: [],

                    borderColor: "#e58b60",
                    backgroundColor: "#e58b60",

                    borderWidth: 2.5,
                    tension: 0.35,

                    pointRadius: 0
                },

                {
                    label: "Humidity",

                    data: [],

                    borderColor: "#6689d5",
                    backgroundColor: "#6689d5",

                    borderWidth: 2.5,
                    tension: 0.35,

                    pointRadius: 0
                }

            ]
        },

        options: {

            responsive: true,
            maintainAspectRatio: false,

            animation: false,

            interaction: {
                mode: "index",
                intersect: false
            },


plugins: {
    legend: {
        position: "bottom",
        labels: {
            usePointStyle: true,
            boxWidth: 7,
            padding: 20
        }
    },

    tooltip: {
        enabled: true
    },

    zoom: {
        pan: {
            enabled: true,
            mode: "x"
        },

        zoom: {
            wheel: {
                enabled: true
            },

            pinch: {
                enabled: true
            },

            drag: {
                enabled: true,
                backgroundColor: "rgba(25,182,165,0.15)",
                borderColor: "#19b6a5",
                borderWidth: 1
            },

            mode: "x"
        }
    }
},


            scales: {

                x: {
                    grid: {
                        display: false
                    }
                },

                y: {
                    min: 0,
                    max: 100,

                    title: {
                        display: true,
                        text: "Normalized value (%)"
                    },

                    ticks: {
                        callback: function(value) {
                            return value + "%";
                        }
                    }
                }
            }
        }
    }
);
// =====================================
// 3. UPDATE CHARTS
// =====================================

function updateCharts(history) {

    const labels = history.map(item => item.time);

    // Dữ liệu gốc
    const mq2Data = history.map(
        item => item.mq2
    );

    const tempData = history.map(
        item => item.dht_ok ? item.t : null
    );

    const humData = history.map(
        item => item.dht_ok ? item.h : null
    );


    // -----------------------------
    // MINI CHARTS
    // -----------------------------

    mq2Chart.data.labels = labels;
    mq2Chart.data.datasets[0].data = mq2Data;

    tempChart.data.labels = labels;
    tempChart.data.datasets[0].data = tempData;

    humChart.data.labels = labels;
    humChart.data.datasets[0].data = humData;


    mq2Chart.update("none");
    tempChart.update("none");
    humChart.update("none");


    // -----------------------------
    // NORMALIZED TREND
    // -----------------------------

    const mq2Normalized = history.map(
        item => (item.mq2 / 4095) * 100
    );

    const tempNormalized = history.map(
        item => item.dht_ok
            ? (item.t / 50) * 100
            : null
    );

    const humNormalized = history.map(
        item => item.dht_ok
            ? item.h
            : null
    );


    trendChart.data.labels = labels;

    trendChart.data.datasets[0].data =
        mq2Normalized;

    trendChart.data.datasets[1].data =
        tempNormalized;

    trendChart.data.datasets[2].data =
        humNormalized;

    trendChart.update("none");
}
// =====================================
// 4. UPDATE SENSOR VALUES
// =====================================

function updateSensorCards(p) {

    document.getElementById("mq2Val")
        .textContent = p.mq2;

    if (p.dht_ok) {

        document.getElementById("tempVal")
            .textContent = p.t.toFixed(1) + " °C";

        document.getElementById("humVal")
            .textContent = p.h.toFixed(1) + " %";

    } else {

        document.getElementById("tempVal")
            .textContent = "-- °C";

        document.getElementById("humVal")
            .textContent = "-- %";
    }
}
// =====================================
// 5. UPDATE PACKET HISTORY
// =====================================

function updateHistory(history) {

    const rows = history
        .slice()
        .reverse()
        .slice(0, 12)
        .map(item => {

            return `
                <tr>
                    <td>${item.time}</td>

                    <td>${item.seq}</td>

                    <td>
                        <strong>${item.mq2}</strong>
                    </td>

                    <td>
                        ${item.dht_ok
                            ? item.t.toFixed(1) + " °C"
                            : "--"}
                    </td>

                    <td>
                        ${item.dht_ok
                            ? item.h.toFixed(1) + " %"
                            : "--"}
                    </td>

                    <td>
                        <span class="tag ${item.dht_ok ? "ok" : "err"}">
                            ${item.dht_err_text}
                        </span>
                    </td>

                    <td>
                        <span class="tag ${item.alarm ? "fire" : "ok"}">
                            ${item.alarm ? "FIRE!" : "OK"}
                        </span>
                    </td>
                </tr>
            `;
        })
        .join("");

    document.getElementById("logBody").innerHTML = rows;

    document.getElementById("historyCount")
        .textContent = history.length + " packets";
}
// =====================================
// 6. MAIN REFRESH FUNCTION
// =====================================

async function refresh() {

    try {

        const res = await fetch(
            "/api/data",
            { cache: "no-store" }
        );

        if (!res.ok) {
            throw new Error("HTTP error: " + res.status);
        }

        const data = await res.json();

        const dot = document.getElementById("connDot");

        const connText =
            document.getElementById("connText");


        // Kiểm tra dữ liệu
        if (!data.latest) {

            dot.className = "dot";

            connText.textContent =
                "Waiting for UDP data...";

            return;
        }


        // Kiểm tra kết nối ESP32
        if (data.age_sec <= 6) {

            dot.className = "dot live";

            connText.textContent =
                "Connected";

        } else {

            dot.className = "dot stale";

            connText.textContent =
                "Signal lost";
        }


        const p = data.latest;

        const history = data.history || [];


        // Cập nhật Alarm Banner
        const banner =
            document.getElementById("alarmBanner");

        banner.className = p.alarm
            ? "alarm-banner fire"
            : "alarm-banner";

        document.getElementById("alarmText")
            .textContent = p.alarm
                ? "WARNING: GAS / HIGH TEMPERATURE DETECTED!"
                : "System operating normally";


        document.getElementById("seqText")
            .textContent = "Seq: " + p.seq;


        // Cập nhật Sensor Cards
        updateSensorCards(p);


        // Cập nhật 4 biểu đồ
        updateCharts(history);


        // Cập nhật bảng lịch sử
        updateHistory(history);


    } catch (err) {

        console.error("Refresh error:", err);

        document.getElementById("connDot")
            .className = "dot stale";

        document.getElementById("connText")
            .textContent = "Connection error";
    }
}


// =====================================
// 7. AUTO REFRESH
// =====================================

refresh();

setInterval(refresh, 1000);

// =====================================
// 8. TREND CHART ZOOM CONTROLS
// =====================================

document.getElementById("zoomInBtn")
    .addEventListener("click", () => {

        trendChart.zoom(1.2);

    });


document.getElementById("zoomOutBtn")
    .addEventListener("click", () => {

        trendChart.zoom(0.8);

    });


document.getElementById("resetZoomBtn")
    .addEventListener("click", () => {

        trendChart.resetZoom();

    });

    </script>

</body>
</html>
"""


class DashboardHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        return

    def do_GET(self):
        if self.path == "/api/data":
            with state_lock:
                age = (time.monotonic() - last_rx_monotonic) if last_rx_monotonic > 0 else 9999.0
                body = json.dumps({
                    "latest": latest_packet,
                    "history": list(history),
                    "age_sec": age,
                }).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/" or self.path.startswith("/index.html"):
            body = HTML_PAGE.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            self.send_response(404)
            self.end_headers()


def main():
    ensure_csv_header()
    t = threading.Thread(target=udp_listener, daemon=True)
    t.start()

    server = ThreadingHTTPServer((HTTP_HOST, HTTP_PORT), DashboardHandler)
    url = f"http://{HTTP_HOST}:{HTTP_PORT}/"
    print(f"[WEB] Dashboard running at {url}", flush=True)
    print("[INFO] Press Ctrl+C to stop.", flush=True)
    try:
        webbrowser.open(url)
    except Exception:
        pass

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[WEB] Stopped.", flush=True)
        server.server_close()


if __name__ == "__main__":
    main()