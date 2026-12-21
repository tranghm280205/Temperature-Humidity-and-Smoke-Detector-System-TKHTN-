import csv
import json
import os
import socket
import threading
import time
from collections import deque
from datetime import datetime
from nicegui import app, ui

UDP_HOST = "0.0.0.0"
UDP_PORT = 5005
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
udp_started = False


def ensure_csv_header():
    need_header = (not os.path.exists(CSV_PATH)) or (os.path.getsize(CSV_PATH) == 0)
    if need_header:
        with open(CSV_PATH, "w", newline="", encoding="utf-8") as f:
            csv.writer(f).writerow(
                ["timestamp", "seq", "temp_c", "hum_rh", "mq2", "dht_ok", "dht_err", "alarm", "src_ip"]
            )


def append_csv(entry):
    try:
        ensure_csv_header()
        with open(CSV_PATH, "a", newline="", encoding="utf-8") as f:
            csv.writer(f).writerow([
                entry["ts"], entry["seq"], entry["t"], entry["h"],
                entry["mq2"], entry["dht_ok"], entry["dht_err"], entry["alarm"], entry["src_ip"],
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
            payload = json.loads(raw_text)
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


@app.on_startup
def on_startup():
    global udp_started
    if not udp_started:
        ensure_csv_header()
        threading.Thread(target=udp_listener, daemon=True).start()
        udp_started = True


HEAD_ASSETS = """
<script src="https://cdn.jsdelivr.net/npm/chart.js"></script>
<script src="https://cdn.jsdelivr.net/npm/chartjs-plugin-zoom@2.2.0/dist/chartjs-plugin-zoom.min.js"></script>
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap" rel="stylesheet">
<style>
  :root { --bg:#faf7fa; --card:#fff; --border:#e8e4e8; --text:#201d20; --muted:#89848b;
          --ok:#22c55e; --warn:#f59e0b; --danger:#ef4444; --gas:#19b6a5; --temp:#e58b60; --hum:#6689d5; }
  body { font-family:"Inter",sans-serif !important; background:var(--bg) !important; color:var(--text) !important; }
  .nicegui-content { max-width:1200px; margin:0 auto; padding:28px !important; }
  .sensor-card, .panel { background:var(--card); border:1px solid var(--border); border-radius:14px; padding:20px; }
  .alarm-banner { display:flex; justify-content:space-between; padding:14px 18px; border-radius:12px;
                  background:#eaf8ef; color:#16834b; border:1px solid #c8ecd4; font-weight:600; }
  .alarm-banner.fire { background:#fff0f0; color:var(--danger); border-color:#f5caca; }
  .dot { width:9px; height:9px; border-radius:50%; background:var(--muted); display:inline-block; }
  .dot.live { background:var(--ok); box-shadow:0 0 8px var(--ok); }
  .dot.stale { background:var(--warn); }
  .tag { padding:4px 9px; border-radius:6px; font-size:10px; font-weight:600; }
  .tag.ok { color:#16834b; background:#eaf8ef; }
  .tag.err { color:#a76a0b; background:#fff5dc; }
  .tag.fire { color:#d72e3d; background:#fff0f0; }
</style>
"""


@ui.page("/")
def index():
    ui.add_head_html(HEAD_ASSETS)

    # Giữ nguyên cấu trúc khung HTML + Chart.js để bảo toàn giao diện và zoom/pan
    ui.html("""
    <div id="ng-root">
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:24px;">
        <div>
          <h1 style="font-size:25px;font-weight:700;margin:0;">Sensor Monitoring</h1>
          <p style="color:#89848b;font-size:13px;margin-top:4px;"> Temperature, Humidity and Smoke / Gas Real-time Monitoring </p>
        </div>
        <div style="display:flex;align-items:center;gap:8px;padding:9px 14px;background:#fff;border:1px solid #e8e4e8;border-radius:30px;font-size:12px;">
          <span id="connDot" class="dot"></span><span id="connText">Waiting...</span>
        </div>
      </div>
      <div style="display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:18px;margin-bottom:18px;">
        <div class="sensor-card"><div style="color:#89848b;font-size:13px;font-weight:600;">Smoke / Gas</div><div id="mq2Val" style="font-size:30px;font-weight:700;margin-top:14px;">--</div><div style="height:65px;margin-top:12px;"><canvas id="mq2Chart"></canvas></div></div>
        <div class="sensor-card"><div style="color:#89848b;font-size:13px;font-weight:600;">Temperature</div><div id="tempVal" style="font-size:30px;font-weight:700;margin-top:14px;">--</div><div style="height:65px;margin-top:12px;"><canvas id="tempChart"></canvas></div></div>
        <div class="sensor-card"><div style="color:#89848b;font-size:13px;font-weight:600;">Humidity</div><div id="humVal" style="font-size:30px;font-weight:700;margin-top:14px;">--</div><div style="height:65px;margin-top:12px;"><canvas id="humChart"></canvas></div></div>
      </div>
      <div id="alarmBanner" class="alarm-banner" style="margin-bottom:18px;"><span id="alarmText">Waiting for sensor data...</span><span id="seqText">Seq: --</span></div>
      <div class="panel" style="margin-bottom:18px;">
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:14px;">
          <div><h2 style="font-size:16px;font-weight:700;">Sensor Trends</h2><p style="color:#89848b;font-size:12px;">Normalized values (%)</p></div>
          <div style="display:flex;gap:8px;">
            <button onclick="window.ngCharts.trend.zoom(1.2)" style="padding:6px 12px;border:1px solid #e8e4e8;border-radius:7px;background:#fff;">+</button>
            <button onclick="window.ngCharts.trend.zoom(0.8)" style="padding:6px 12px;border:1px solid #e8e4e8;border-radius:7px;background:#fff;">−</button>
            <button onclick="window.ngCharts.trend.resetZoom()" style="padding:6px 12px;border:1px solid #e8e4e8;border-radius:7px;background:#fff;">Reset</button>
          </div>
        </div>
        <div style="height:320px;"><canvas id="trendChart"></canvas></div>
      </div>
      <div class="panel">
        <div style="font-weight:700;margin-bottom:12px;">Packet History</div>
        <table style="width:100%;border-collapse:collapse;font-size:12px;">
          <thead><tr><th style="text-align:left;padding:10px;border-bottom:1px solid #e8e4e8;">Time</th><th style="text-align:left;padding:10px;border-bottom:1px solid #e8e4e8;">Seq</th><th style="text-align:left;padding:10px;border-bottom:1px solid #e8e4e8;">MQ-2</th><th style="text-align:left;padding:10px;border-bottom:1px solid #e8e4e8;">Temp</th><th style="text-align:left;padding:10px;border-bottom:1px solid #e8e4e8;">Hum</th><th style="text-align:left;padding:10px;border-bottom:1px solid #e8e4e8;">DHT22</th><th style="text-align:left;padding:10px;border-bottom:1px solid #e8e4e8;">Alarm</th></tr></thead>
          <tbody id="logBody"></tbody>
        </table>
      </div>
    </div>
    """, sanitize=False)

    ui.run_javascript("""
    const mkMini = (id, color) => new Chart(document.getElementById(id), {
      type: 'line',
      data: { labels: [], datasets: [{ data: [], borderColor: color, backgroundColor: color + '20', borderWidth: 2, fill: true, tension: 0.4, pointRadius: 0 }] },
      options: { responsive: true, maintainAspectRatio: false, animation: false, plugins: { legend: { display: false } }, scales: { x: { display: false }, y: { display: false } } }
    });
    const trend = new Chart(document.getElementById('trendChart'), {
      type: 'line',
      data: { labels: [], datasets: [
        { label: 'MQ-2', data: [], borderColor: '#19b6a5', borderWidth: 2.5, tension: 0.35, pointRadius: 0 },
        { label: 'Temperature', data: [], borderColor: '#e58b60', borderWidth: 2.5, tension: 0.35, pointRadius: 0 },
        { label: 'Humidity', data: [], borderColor: '#6689d5', borderWidth: 2.5, tension: 0.35, pointRadius: 0 },
      ]},
      options: { responsive: true, maintainAspectRatio: false, animation: false, scales: { y: { min: 0, max: 100 } },
        plugins: { zoom: { pan: { enabled: true, mode: 'x' }, zoom: { wheel: { enabled: true }, drag: { enabled: true }, mode: 'x' } } } }
    });
    window.ngCharts = { mq2: mkMini('mq2Chart', '#19b6a5'), temp: mkMini('tempChart', '#e58b60'), hum: mkMini('humChart', '#6689d5'), trend };
    window.ngApplyTelemetry = (payload) => {
      if (!payload.latest) return;
      const p = payload.latest, hist = payload.history || [], labels = hist.map(x => x.time);
      document.getElementById('connDot').className = 'dot ' + (payload.age_sec <= 6 ? 'live' : 'stale');
      document.getElementById('connText').textContent = payload.age_sec <= 6 ? 'Connected' : 'Signal lost';
      document.getElementById('mq2Val').textContent = p.mq2;
      document.getElementById('tempVal').textContent = p.dht_ok ? p.t.toFixed(1) + ' °C' : '-- °C';
      document.getElementById('humVal').textContent = p.dht_ok ? p.h.toFixed(1) + ' %' : '-- %';
      document.getElementById('alarmBanner').className = 'alarm-banner' + (p.alarm ? ' fire' : '');
      document.getElementById('alarmText').textContent = p.alarm ? 'WARNING: GAS / HIGH TEMPERATURE DETECTED!' : 'System operating normally';
      document.getElementById('seqText').textContent = 'Seq: ' + p.seq;
      const c = window.ngCharts;
      c.mq2.data.labels = labels; c.mq2.data.datasets[0].data = hist.map(x => x.mq2); c.mq2.update('none');
      c.temp.data.labels = labels; c.temp.data.datasets[0].data = hist.map(x => x.dht_ok ? x.t : null); c.temp.update('none');
      c.hum.data.labels = labels; c.hum.data.datasets[0].data = hist.map(x => x.dht_ok ? x.h : null); c.hum.update('none');
      c.trend.data.labels = labels;
      c.trend.data.datasets[0].data = hist.map(x => (x.mq2 / 4095) * 100);
      c.trend.data.datasets[1].data = hist.map(x => x.dht_ok ? (x.t / 50) * 100 : null);
      c.trend.data.datasets[2].data = hist.map(x => x.dht_ok ? x.h : null);
      c.trend.update('none');
      document.getElementById('logBody').innerHTML = hist.slice().reverse().slice(0, 12).map(x => `
        <tr><td style="padding:10px;border-bottom:1px solid #e8e4e8;">${x.time}</td><td style="padding:10px;border-bottom:1px solid #e8e4e8;">${x.seq}</td>
        <td style="padding:10px;border-bottom:1px solid #e8e4e8;"><b>${x.mq2}</b></td>
        <td style="padding:10px;border-bottom:1px solid #e8e4e8;">${x.dht_ok ? x.t.toFixed(1) + ' °C' : '--'}</td>
        <td style="padding:10px;border-bottom:1px solid #e8e4e8;">${x.dht_ok ? x.h.toFixed(1) + ' %' : '--'}</td>
        <td style="padding:10px;border-bottom:1px solid #e8e4e8;"><span class="tag ${x.dht_ok ? 'ok' : 'err'}">${x.dht_err_text}</span></td>
        <td style="padding:10px;border-bottom:1px solid #e8e4e8;"><span class="tag ${x.alarm ? 'fire' : 'ok'}">${x.alarm ? 'FIRE!' : 'OK'}</span></td></tr>`).join('');
    };
    """)

    def tick():
        with state_lock:
            age = (time.monotonic() - last_rx_monotonic) if last_rx_monotonic > 0 else 9999.0
            snap = {"latest": latest_packet, "history": list(history), "age_sec": age}
        ui.run_javascript(f"window.ngApplyTelemetry({json.dumps(snap)});")

    ui.timer(1.0, tick)


if __name__ in {"__main__", "__mp_main__"}:
    ui.run(host="127.0.0.1", port=HTTP_PORT, title="Sensor Monitoring Dashboard", reload=False)
