"""RETIRED — kept for reference only; not part of any deployment path.

Grafana is configured by *provisioning*, which is the supported path:

    monitoring/grafana/provisioning/datasources/influxdb.yml
    monitoring/grafana/provisioning/dashboards/dashboards.yml
    monitoring/grafana/dashboards_json/5g_telemetry_board.json

docker-compose.yaml mounts those directly into the grafana container. Edit them
by hand — they are the source of truth.

This script used to write straight into those paths and silently clobbered them:
its dashboard has only 10 panels versus the 15 in the committed board, and its
datasource block lacks the `uid: influxdb` that every dashboard panel references
(issue M8). It now writes to the `generated/` subdirectory instead, so running it
can no longer destroy the real configuration. Compare the output against the
committed files if you want to lift something out of it.
"""

import os
import json

# Derive every path from this file's own location — the previous hardcoded
# Windows path ("d:\\ai telcom\\...") does not exist on the Linux host.
script_dir = os.path.dirname(os.path.abspath(__file__))

# Deliberately NOT the live provisioning directories. See the module docstring.
base_dir = os.path.join(script_dir, "generated")
os.makedirs(os.path.join(base_dir, "provisioning", "datasources"), exist_ok=True)
os.makedirs(os.path.join(base_dir, "provisioning", "dashboards"), exist_ok=True)
os.makedirs(os.path.join(base_dir, "dashboards_json"), exist_ok=True)

influxdb_yml = """apiVersion: 1
datasources:
  - name: InfluxDB
    uid: influxdb
    type: influxdb
    access: proxy
    url: http://influxdb:8086
    isDefault: true
    jsonData:
      version: Flux
      organization: oran_lab
      defaultBucket: five_g_metrics
      tlsSkipVerify: true
    secureJsonData:
      token: $INFLUXDB_TOKEN
    editable: true
"""

dashboards_yml = """apiVersion: 1
providers:
  - name: 'O-RAN 5G Dashboards'
    orgId: 1
    folder: '5G Digital Twin'
    type: file
    disableDeletion: false
    editable: true
    options:
      path: /var/lib/grafana/dashboards
      foldersFromFilesStructure: false
"""

with open(os.path.join(base_dir, "provisioning", "datasources", "influxdb.yml"), "w") as f:
    f.write(influxdb_yml)

with open(os.path.join(base_dir, "provisioning", "dashboards", "dashboards.yml"), "w") as f:
    f.write(dashboards_yml)

dashboard = {
    "title": "O-RAN 5G Digital Twin — Live Telemetry",
    "uid": "oran-5g-telemetry",
    "refresh": "10s",
    "time": {
        "from": "now-30m",
        "to": "now"
    },
    "schemaVersion": 38,
    "templating": {
        "list": [
            {
                "name": "cell_id",
                "type": "query",
                "datasource": {"type": "influxdb", "uid": "influxdb"},
                "query": 'import "influxdata/influxdb/schema"\nschema.tagValues(bucket: "five_g_metrics", tag: "cell_id")',
                "refresh": 1,
                "multi": True,
                "includeAll": True,
                "allValue": ".*",
                "regex": "",
                "hide": 0,
                "sort": 1
            }
        ]
    },
    "panels": []
}

def create_target(flux_query):
    return {
        "datasource": {"type": "influxdb", "uid": "influxdb"},
        "query": flux_query
    }

panel_id = 1

# ROW 1 - Overview Stats
dashboard["panels"].append({
    "id": panel_id,
    "gridPos": {"x": 0, "y": 0, "w": 6, "h": 4},
    "type": "stat",
    "title": "Active Cells Count",
    "datasource": {"type": "influxdb", "uid": "influxdb"},
    "targets": [create_target('''
from(bucket: "five_g_metrics")
  |> range(start: v.timeRangeStart, stop: v.timeRangeStop)
  |> filter(fn: (r) => r._measurement == "cell_metrics")
  |> filter(fn: (r) => r.cell_id =~ /^${cell_id:regex}$/)
  |> keep(columns: ["cell_id"])
  |> distinct(column: "cell_id")
  |> count()
    ''')],
    "fieldConfig": {"defaults": {"color": {"mode": "fixed", "fixedColor": "green"}}}
})
panel_id += 1

dashboard["panels"].append({
    "id": panel_id,
    "gridPos": {"x": 6, "y": 0, "w": 6, "h": 4},
    "type": "stat",
    "title": "Cell Availability %",
    "datasource": {"type": "influxdb", "uid": "influxdb"},
    "targets": [create_target('''
from(bucket: "five_g_metrics")
  |> range(start: v.timeRangeStart, stop: v.timeRangeStop)
  |> filter(fn: (r) => r._measurement == "cell_metrics")
  |> filter(fn: (r) => r.cell_id =~ /^${cell_id:regex}$/)
  |> filter(fn: (r) => r._field == "cell_availability")
  |> mean()
    ''')],
    "fieldConfig": {"defaults": {"color": {"mode": "fixed", "fixedColor": "blue"}, "unit": "percent"}}
})
panel_id += 1

dashboard["panels"].append({
    "id": panel_id,
    "gridPos": {"x": 12, "y": 0, "w": 6, "h": 4},
    "type": "stat",
    "title": "Average DL Throughput",
    "datasource": {"type": "influxdb", "uid": "influxdb"},
    "targets": [create_target('''
from(bucket: "five_g_metrics")
  |> range(start: v.timeRangeStart, stop: v.timeRangeStop)
  |> filter(fn: (r) => r._measurement == "cell_metrics")
  |> filter(fn: (r) => r.cell_id =~ /^${cell_id:regex}$/)
  |> filter(fn: (r) => r._field == "dl_throughput_mbps")
  |> mean()
    ''')],
    "fieldConfig": {"defaults": {"color": {"mode": "fixed", "fixedColor": "cyan"}, "unit": "Mbits"}}
})
panel_id += 1

dashboard["panels"].append({
    "id": panel_id,
    "gridPos": {"x": 18, "y": 0, "w": 6, "h": 4},
    "type": "stat",
    "title": "Anomalies Detected (Last 5m)",
    "datasource": {"type": "influxdb", "uid": "influxdb"},
    "targets": [create_target('''
from(bucket: "five_g_metrics")
  |> range(start: -5m, stop: now())
  |> filter(fn: (r) => r._measurement == "cell_metrics")
  |> filter(fn: (r) => r.cell_id =~ /^${cell_id:regex}$/)
  |> filter(fn: (r) => r._field == "is_anomaly")
  |> filter(fn: (r) => r._value == 1 or r._value == true)
  |> count()
    ''')],
    "fieldConfig": {"defaults": {"color": {"mode": "fixed", "fixedColor": "red"}}}
})
panel_id += 1

# ROW 2 - Telecom Reliability KPIs
dashboard["panels"].append({
    "id": panel_id,
    "gridPos": {"x": 0, "y": 4, "w": 12, "h": 8},
    "type": "timeseries",
    "title": "RRC & E-RAB Setup Success Rate (%)",
    "datasource": {"type": "influxdb", "uid": "influxdb"},
    "targets": [create_target('''
from(bucket: "five_g_metrics")
  |> range(start: v.timeRangeStart, stop: v.timeRangeStop)
  |> filter(fn: (r) => r._measurement == "cell_metrics")
  |> filter(fn: (r) => r.cell_id =~ /^${cell_id:regex}$/)
  |> filter(fn: (r) => r._field == "kpi_rrc_sr" or r._field == "kpi_erab_sr")
  |> aggregateWindow(every: 10s, fn: mean, createEmpty: false)
  |> yield(name: "mean")
    ''')],
    "fieldConfig": {"defaults": {"unit": "percent"}}
})
panel_id += 1

dashboard["panels"].append({
    "id": panel_id,
    "gridPos": {"x": 12, "y": 4, "w": 12, "h": 8},
    "type": "timeseries",
    "title": "Call Drop Rate (%) & Handover Success Rate (%)",
    "datasource": {"type": "influxdb", "uid": "influxdb"},
    "targets": [create_target('''
from(bucket: "five_g_metrics")
  |> range(start: v.timeRangeStart, stop: v.timeRangeStop)
  |> filter(fn: (r) => r._measurement == "cell_metrics")
  |> filter(fn: (r) => r.cell_id =~ /^${cell_id:regex}$/)
  |> filter(fn: (r) => r._field == "kpi_dcr" or r._field == "handover_success_rate")
  |> aggregateWindow(every: 10s, fn: mean, createEmpty: false)
  |> yield(name: "mean")
    ''')],
    "fieldConfig": {"defaults": {"unit": "percent"}}
})
panel_id += 1

# ROW 3 - Radio & Performance
dashboard["panels"].append({
    "id": panel_id,
    "gridPos": {"x": 0, "y": 12, "w": 12, "h": 8},
    "type": "timeseries",
    "title": "DL/UL Throughput (Mbps)",
    "datasource": {"type": "influxdb", "uid": "influxdb"},
    "targets": [create_target('''
from(bucket: "five_g_metrics")
  |> range(start: v.timeRangeStart, stop: v.timeRangeStop)
  |> filter(fn: (r) => r._measurement == "cell_metrics")
  |> filter(fn: (r) => r.cell_id =~ /^${cell_id:regex}$/)
  |> filter(fn: (r) => r._field == "dl_throughput_mbps" or r._field == "ul_throughput_mbps")
  |> aggregateWindow(every: 10s, fn: mean, createEmpty: false)
  |> yield(name: "mean")
    ''')],
    "fieldConfig": {"defaults": {"unit": "Mbits"}}
})
panel_id += 1

dashboard["panels"].append({
    "id": panel_id,
    "gridPos": {"x": 12, "y": 12, "w": 12, "h": 8},
    "type": "timeseries",
    "title": "PRB Utilization DL/UL (%)",
    "datasource": {"type": "influxdb", "uid": "influxdb"},
    "targets": [create_target('''
from(bucket: "five_g_metrics")
  |> range(start: v.timeRangeStart, stop: v.timeRangeStop)
  |> filter(fn: (r) => r._measurement == "cell_metrics")
  |> filter(fn: (r) => r.cell_id =~ /^${cell_id:regex}$/)
  |> filter(fn: (r) => r._field == "prb_util_dl" or r._field == "prb_util_ul")
  |> aggregateWindow(every: 10s, fn: mean, createEmpty: false)
  |> yield(name: "mean")
    ''')],
    "fieldConfig": {"defaults": {"unit": "percent"}}
})
panel_id += 1

# ROW 4 - ML & Anomaly Insights
dashboard["panels"].append({
    "id": panel_id,
    "gridPos": {"x": 0, "y": 20, "w": 12, "h": 8},
    "type": "timeseries",
    "title": "Anomaly Timeline",
    "datasource": {"type": "influxdb", "uid": "influxdb"},
    "targets": [create_target('''
from(bucket: "five_g_metrics")
  |> range(start: v.timeRangeStart, stop: v.timeRangeStop)
  |> filter(fn: (r) => r._measurement == "cell_metrics")
  |> filter(fn: (r) => r.cell_id =~ /^${cell_id:regex}$/)
  |> filter(fn: (r) => r._field == "is_anomaly")
  |> aggregateWindow(every: 10s, fn: last, createEmpty: false)
  |> yield(name: "anomaly")
    ''')],
    "fieldConfig": {"defaults": {"custom": {"drawStyle": "bars", "fillOpacity": 100}}}
})
panel_id += 1

dashboard["panels"].append({
    "id": panel_id,
    "gridPos": {"x": 12, "y": 20, "w": 12, "h": 8},
    "type": "piechart",
    "title": "Anomaly Distribution by Type",
    "datasource": {"type": "influxdb", "uid": "influxdb"},
    "targets": [create_target('''
from(bucket: "five_g_metrics")
  |> range(start: v.timeRangeStart, stop: v.timeRangeStop)
  |> filter(fn: (r) => r._measurement == "cell_metrics")
  |> filter(fn: (r) => r.cell_id =~ /^${cell_id:regex}$/)
  |> filter(fn: (r) => r._field == "is_anomaly")
  |> filter(fn: (r) => r._value == 1 or r._value == true)
  |> group(columns: ["anomaly_type"])
  |> count()
    ''')]
})

with open(os.path.join(base_dir, "dashboards_json", "5g_telemetry_board.json"), "w") as f:
    json.dump(dashboard, f, indent=2)

print("Dashboard updated successfully.")
