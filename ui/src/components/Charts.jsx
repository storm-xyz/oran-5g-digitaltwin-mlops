import React, { useId } from 'react';
import {
  AreaChart, Area, LineChart, Line, BarChart, Bar,
  XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer, Cell
} from 'recharts';
import {
  AlertTriangle,
  CheckCircle2,
  Layers,
  Server,
  RotateCcw,
  Sparkles,
  TrendingUp
} from 'lucide-react';

/* ── Custom Recharts Tooltip — Creamy Theme ── */
const CustomChartTooltip = ({ active, payload, label, unit, color }) => {
  if (!active || !payload?.length) return null;
  const raw = payload[0].value;
  const formatted = typeof raw === 'number' && Number.isFinite(raw) ? raw.toFixed(2) : raw;
  return (
    <div className="rounded-xl border border-[#E7E2D8] bg-[#FFFFFF] p-3 shadow-cream-lg font-mono text-xs">
      <p className="text-[#57534E] text-[11px] pb-1 border-b border-[#EAE5DA] font-semibold">{label}</p>
      <div className="flex items-center gap-2 mt-1.5">
        <span className="w-2.5 h-2.5 rounded-full" style={{ backgroundColor: color || '#0F766E' }} />
        <span className="font-extrabold text-[#1C1917]">{formatted}</span>
        {unit && <span className="text-[#57534E] font-medium">{unit}</span>}
      </div>
    </div>
  );
};

/* ─────────────────────────────────────────────
   MetricsChart — Creamy Area / Line Chart
───────────────────────────────────────────── */
export const MetricsChart = ({
  title,
  description,
  data = [],
  dataKey,
  color = '#0F766E',
  type = 'line',
  unit = '',
  error = null
}) => {
  const uid = useId().replace(/:/g, '');
  const gradId = `grad-${uid}-${dataKey}`;
  const isEmpty = !data || data.length === 0;

  return (
    <div className="rounded-2xl border border-[#E7E2D8] bg-[#FFFFFF] p-5 shadow-cream-sm hover:shadow-cream-md hover:border-[#D8D1C3] transition-all">
      <div className="flex items-center justify-between mb-4">
        <div>
          <h3 className="font-extrabold text-[#1C1917] text-sm tracking-tight">{title}</h3>
          {description && <p className="text-xs text-[#57534E] mt-0.5 font-medium">{description}</p>}
        </div>
        <div className="flex items-center gap-1.5 text-[11px] font-mono font-bold text-[#57534E]">
          <span className="w-2 h-2 rounded-full" style={{ backgroundColor: color }} />
          <span>{unit || 'Value'}</span>
        </div>
      </div>

      {isEmpty ? (
        <div className="flex flex-col items-center justify-center h-48 gap-2 text-center px-3 text-xs font-mono">
          {error ? (
            <>
              <AlertTriangle className="w-5 h-5 text-[#E11D48]" />
              <span className="text-[#9F1239] font-bold">Telemetry stream error</span>
              <span className="text-[11px] text-[#57534E]">{String(error)}</span>
            </>
          ) : (
            <>
              <div className="w-6 h-6 rounded-full border-2 border-[#0F766E] border-t-transparent animate-spin" />
              <span className="text-[#57534E]">Awaiting live telemetry stream...</span>
            </>
          )}
        </div>
      ) : (
        <ResponsiveContainer width="100%" height={190}>
          {type === 'area' ? (
            <AreaChart data={data} margin={{ top: 5, right: 5, left: -20, bottom: 0 }}>
              <defs>
                <linearGradient id={gradId} x1="0" y1="0" x2="0" y2="1">
                  <stop offset="5%" stopColor={color} stopOpacity={0.25} />
                  <stop offset="95%" stopColor={color} stopOpacity={0.0} />
                </linearGradient>
              </defs>
              <CartesianGrid strokeDasharray="3 3" stroke="#EAE5DA" />
              <XAxis dataKey="t" stroke="#A8A29E" tick={{ fontSize: 10, fill: '#57534E' }} />
              <YAxis stroke="#A8A29E" tick={{ fontSize: 10, fill: '#57534E' }} />
              <Tooltip content={<CustomChartTooltip unit={unit} color={color} />} />
              <Area
                type="monotone"
                dataKey={dataKey}
                stroke={color}
                strokeWidth={2.5}
                fill={`url(#${gradId})`}
                dot={false}
                isAnimationActive={false}
              />
            </AreaChart>
          ) : (
            <LineChart data={data} margin={{ top: 5, right: 5, left: -20, bottom: 0 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#EAE5DA" />
              <XAxis dataKey="t" stroke="#A8A29E" tick={{ fontSize: 10, fill: '#57534E' }} />
              <YAxis stroke="#A8A29E" tick={{ fontSize: 10, fill: '#57534E' }} />
              <Tooltip content={<CustomChartTooltip unit={unit} color={color} />} />
              <Line
                type="monotone"
                dataKey={dataKey}
                stroke={color}
                strokeWidth={2.5}
                dot={false}
                isAnimationActive={false}
              />
            </LineChart>
          )}
        </ResponsiveContainer>
      )}
    </div>
  );
};

/* ─────────────────────────────────────────────
   AnomalyFeed — Real-time Anomaly Event Stream
───────────────────────────────────────────── */
const ANOMALY_META = {
  CELL_OUTAGE:      { label: 'Cell Outage', desc: 'gNodeB base station radio transmitter failure', color: '#E11D48' },
  CALL_DROP:        { label: 'Call Drop Surge', desc: 'Active voice & data bearer teardowns elevated', color: '#D97706' },
  RRC_FAILURE:      { label: 'RRC Setup Rejection', desc: 'UE initial access signaling packet drops', color: '#B45309' },
  HANDOVER_FAILURE: { label: 'Handover Desync', desc: 'Target cell synchronization timeout', color: '#7C3AED' },
};

export const AnomalyFeed = ({ anomalies = [] }) => (
  <div className="rounded-2xl border border-[#E7E2D8] bg-[#FFFFFF] p-5 flex flex-col justify-between shadow-cream-sm min-h-[340px]">
    <div className="flex items-center justify-between pb-3 border-b border-[#EAE5DA]">
      <div className="flex items-center gap-2">
        <AlertTriangle className="w-4 h-4 text-[#E11D48]" />
        <h3 className="font-extrabold text-[#1C1917] text-sm">Real-time Anomaly Log</h3>
      </div>
      <span className="px-2 py-0.5 rounded-full text-[11px] font-mono font-bold bg-[#FFF1F2] text-[#9F1239] border border-[#FECDD3]">
        {anomalies.length} Event{anomalies.length === 1 ? '' : 's'}
      </span>
    </div>

    <div className="flex-1 overflow-y-auto space-y-2.5 my-3 pr-1 max-h-80">
      {anomalies.length === 0 ? (
        <div className="flex flex-col items-center justify-center h-48 gap-2 text-center">
          <div className="w-10 h-10 rounded-xl bg-[#ECFDF5] border border-[#A7F3D0] flex items-center justify-center text-[#059669]">
            <CheckCircle2 className="w-5 h-5" />
          </div>
          <p className="text-[#1C1917] font-bold text-xs">All Cells Nominal</p>
          <p className="text-[#57534E] text-[11px]">No anomalous radio deviations recorded in active buffer</p>
        </div>
      ) : (
        anomalies.map((a, idx) => {
          const fallbackMeta = ANOMALY_META[a.anomaly_type] || {
            label: a.rca_info?.name_en || (a.scenario_injected ? `Chaos: ${a.scenario_injected}` : 'Anomaly Event'),
            desc: a.rca_info?.description_en || 'Telemetry vector deviation detected by ML engine',
            color: '#E11D48'
          };
          const prob = Math.round((a.anomaly_probability || 0) * 100);

          return (
            <div key={`${a.cell_id}-${a.timestamp}-${idx}`} className="p-3.5 rounded-xl bg-[#FFF1F2] border border-[#FECDD3] space-y-1.5 animate-slide-down">
              <div className="flex items-center justify-between gap-2">
                <span className="font-bold text-xs truncate" style={{ color: fallbackMeta.color }}>{fallbackMeta.label}</span>
                <span className="text-[11px] font-mono font-bold text-[#9F1239] shrink-0">{prob}% ML Prob</span>
              </div>
              <p className="text-[11px] text-[#881337] leading-snug font-medium line-clamp-2">{fallbackMeta.desc}</p>

              {a.root_cause?.contributions?.length > 0 && (
                <div className="pt-1 flex flex-wrap gap-1">
                  {a.root_cause.contributions.slice(0, 2).map((c, i) => (
                    <span key={i} className="text-[11px] font-mono px-1.5 py-0.5 rounded bg-[#FFFFFF] border border-[#FECDD3] text-[#9F1239] font-bold">
                      {c.label || c.feature}: {c.percentage}%
                    </span>
                  ))}
                </div>
              )}

              <div className="flex items-center justify-between text-[11px] font-mono text-[#57534E] pt-1 border-t border-[#FFE4E6]">
                <span>gNodeB: {a.cell_id || 'Unknown'}</span>
                <span>{a.timestamp ? new Date(a.timestamp).toLocaleTimeString('en-US') : '—'}</span>
              </div>
            </div>
          );
        })
      )}
    </div>
  </div>
);

/* ─────────────────────────────────────────────
   ServiceHealth — Backend Infrastructure Status
───────────────────────────────────────────── */
const SERVICE_META = {
  fastapi:  { name: 'FastAPI AI Engine', desc: 'Real-time inference & SHAP' },
  mlflow:   { name: 'MLflow Model Registry', desc: 'Experiment & artifact storage' },
  kafka:    { name: 'Apache Kafka Stream', desc: '5G Telemetry message queue' },
  influxdb: { name: 'InfluxDB Time-Series', desc: 'RIC metric history store' },
};

export const ServiceHealth = ({ health }) => {
  const servicesObj = health?.services && typeof health.services === 'object' ? health.services : null;
  const entries = servicesObj
    ? Object.entries(servicesObj).filter(([, status]) => typeof status !== 'object')
    : [];
  const onlineCount = entries.filter(([, status]) =>
    ['healthy', 'ok', 'online'].includes(String(status).toLowerCase())
  ).length;

  return (
    <div className="rounded-2xl border border-[#E7E2D8] bg-[#FFFFFF] p-5 shadow-cream-sm space-y-4">
      <div className="flex items-center justify-between pb-3 border-b border-[#EAE5DA]">
        <div className="flex items-center gap-2">
          <Server className="w-4 h-4 text-[#0F766E]" />
          <h3 className="font-extrabold text-[#1C1917] text-sm">Platform Services Topology</h3>
        </div>
        <span className={`text-xs font-mono font-bold ${
          !servicesObj ? 'text-[#57534E]' : onlineCount === entries.length ? 'text-[#059669]' : 'text-[#D97706]'
        }`}>
          {!servicesObj ? 'Checking status...' : `${onlineCount} of ${entries.length} Online`}
        </span>
      </div>

      {!servicesObj ? (
        <div className="py-6 text-center text-xs font-mono text-[#57534E]">
          Awaiting health telemetry from /api/health...
        </div>
      ) : (
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
          {entries.map(([key, status]) => {
            const isOk = ['healthy', 'ok', 'online'].includes(String(status).toLowerCase());
            const meta = SERVICE_META[key] || { name: key, desc: 'Microservice container' };

            return (
              <div
                key={key}
                className={`p-3.5 rounded-xl border flex flex-col justify-between space-y-2 ${
                  isOk ? 'bg-[#FAF8F5] border-[#E7E2D8]' : 'bg-[#FFF1F2] border-[#FECDD3]'
                }`}
              >
                <div className="flex items-center justify-between">
                  <span className="text-xs font-mono font-bold text-[#1C1917]">{key.toUpperCase()}</span>
                  <span className={`w-2 h-2 rounded-full ${isOk ? 'bg-[#059669]' : 'bg-[#E11D48]'}`} />
                </div>
                <div>
                  <p className="text-xs font-bold text-[#1C1917] truncate">{meta.name}</p>
                  <p className="text-[11px] text-[#57534E] mt-0.5 line-clamp-1 font-medium">{meta.desc}</p>
                </div>
                <div className="pt-1.5 border-t border-[#EAE5DA] flex items-center justify-between text-[11px] font-mono">
                  <span className={isOk ? 'text-[#059669] font-bold' : 'text-[#E11D48] font-bold'}>
                    {isOk ? 'ONLINE' : String(status).toUpperCase()}
                  </span>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
};

/* ─────────────────────────────────────────────
   SHAPBarChart — Explainable AI Feature Attribution
───────────────────────────────────────────── */
export const SHAPBarChart = ({ contributions = [], cellId = null, loading = false, error = null }) => {
  const data = (contributions && contributions.length > 0)
    ? contributions.map(c => ({
        name: c.label || c.feature,
        value: Number(c.percentage ?? 0),
        direction: c.direction
      }))
    : [];

  return (
    <div className="rounded-2xl border border-[#E7E2D8] bg-[#FFFFFF] p-5 shadow-cream-sm space-y-4">
      <div className="flex items-center justify-between pb-3 border-b border-[#EAE5DA]">
        <div className="flex items-center gap-2">
          <Sparkles className="w-4 h-4 text-[#0F766E]" />
          <div>
            <h3 className="font-extrabold text-[#1C1917] text-sm">
              SHAP Explainable AI Attribution {cellId ? `· ${cellId}` : ''}
            </h3>
            <p className="text-xs text-[#57534E] font-medium">Feature contributions determining network risk profile</p>
          </div>
        </div>
        <span className="text-xs font-mono text-[#57534E] font-semibold">TreeSHAP Kernel</span>
      </div>

      {loading ? (
        <div className="h-[210px] flex items-center justify-center gap-2 text-xs font-mono text-[#57534E]">
          <div className="w-4 h-4 rounded-full border-2 border-[#0F766E] border-t-transparent animate-spin" />
          <span>Computing TreeSHAP attribution...</span>
        </div>
      ) : data.length === 0 ? (
        <div className="h-[210px] flex flex-col items-center justify-center text-center px-4 space-y-1.5">
          <p className="text-xs font-bold text-[#1C1917]">No SHAP attribution available yet</p>
          <p className="text-[11px] text-[#57534E] max-w-sm">
            {error
              ? `Explain endpoint status: ${error}`
              : 'Select an active cell with a loaded ML model or trigger an anomaly to inspect real-time SHAP drivers.'}
          </p>
        </div>
      ) : (
        <ResponsiveContainer width="100%" height={210}>
          <BarChart data={data} layout="vertical" margin={{ top: 5, right: 20, left: 10, bottom: 5 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="#EAE5DA" horizontal={false} />
            <XAxis type="number" stroke="#A8A29E" tick={{ fontSize: 10, fill: '#57534E' }} unit="%" />
            <YAxis type="category" dataKey="name" stroke="#A8A29E" tick={{ fontSize: 10, fill: '#57534E' }} width={145} />
            <Tooltip
              formatter={(val) => [`${Number(val).toFixed(1)}%`, 'Impact Weight']}
              contentStyle={{ backgroundColor: '#FFFFFF', borderColor: '#E7E2D8', borderRadius: '10px', fontSize: '11px', color: '#1C1917' }}
            />
            <Bar dataKey="value" radius={[0, 4, 4, 0]} barSize={14}>
              {data.map((entry, idx) => (
                <Cell
                  key={idx}
                  fill={entry.direction === 'increases_risk' ? '#E11D48' : '#059669'}
                  fillOpacity={0.9}
                />
              ))}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      )}
    </div>
  );
};

/* ─────────────────────────────────────────────
   ForecastTimeline — Next-reading estimate per cell
───────────────────────────────────────────── */
const RISK_THEME = {
  normal:   { border: 'border-[#A7F3D0]', bg: 'bg-[#ECFDF5]', text: 'text-[#065F46]', label: 'Nominal' },
  low:      { border: 'border-[#BAE6FD]', bg: 'bg-[#F0F9FF]', text: 'text-[#0369A1]', label: 'Mild Load' },
  medium:   { border: 'border-[#FDE68A]', bg: 'bg-[#FFFBEB]', text: 'text-[#92400E]', label: 'Approaching Limit' },
  high:     { border: 'border-[#FED7AA]', bg: 'bg-[#FFF7ED]', text: 'text-[#C2410C]', label: 'Elevated Risk' },
  critical: { border: 'border-[#FECDD3]', bg: 'bg-[#FFF1F2]', text: 'text-[#9F1239]', label: 'Congestion Imminent' },
};

export const ForecastTimeline = ({ forecast }) => {
  const horizons = Array.isArray(forecast?.horizons) ? forecast.horizons : [];

  return (
    <div className="rounded-2xl border border-[#E7E2D8] bg-[#FFFFFF] p-5 shadow-cream-sm space-y-4">
      <div className="flex items-center justify-between pb-3 border-b border-[#EAE5DA]">
        <div className="flex items-center gap-2">
          <TrendingUp className="w-4 h-4 text-[#0F766E]" />
          <div>
            <h3 className="font-extrabold text-[#1C1917] text-sm">Hourly Next-Reading Forecast</h3>
            <p className="text-xs text-[#57534E] font-medium">Mean of the last 6 readings; minute-level accuracy is not validated</p>
          </div>
        </div>
        <span className="text-xs font-mono text-[#57534E] font-semibold">
          {forecast?.data_points_used ? `${forecast.data_points_used} samples` : 'Waiting for data'}
        </span>
      </div>

      {horizons.length === 0 ? (
        <div className="py-8 text-center space-y-1">
          <p className="text-xs font-bold text-[#1C1917]">
            {forecast?.message || 'Collecting per-cell KPI history...'}
          </p>
          <p className="text-[11px] text-[#57534E] font-mono">
            Requires 6 readings of one cell from /predict.
          </p>
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-3">
          {horizons.map((h) => {
            const theme = RISK_THEME[h.risk_level] || RISK_THEME.normal;
            const prob = h.anomaly_prediction?.anomaly_probability != null
              ? `${Math.round(h.anomaly_prediction.anomaly_probability * 100)}%`
              : '—';
            return (
              <div key={h.horizon_steps} className={`p-4 rounded-xl border ${theme.border} ${theme.bg} space-y-2 flex flex-col justify-between`}>
                <div className="flex items-center justify-between">
                  <span className="text-xs font-mono font-bold text-[#57534E]">NEXT READING · {forecast.cell_id}</span>
                  <span className={`text-xs font-bold font-mono ${theme.text}`}>{theme.label}</span>
                </div>

                <div className="py-2">
                  <div className="text-2xl font-extrabold font-mono text-[#1C1917]">{prob}</div>
                  <div className="text-[11px] text-[#57534E] font-mono font-medium">Projected Risk Index</div>
                </div>

                {h.risk_reasons?.[0] && (
                  <p className="text-xs text-[#57534E] leading-tight border-t border-[#E7E2D8] pt-2 font-medium">
                    {h.risk_reasons[0]}
                  </p>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
};

/* ─────────────────────────────────────────────
   ModelVersionTimeline — Registered MLflow Versions
───────────────────────────────────────────── */
export const ModelVersionTimeline = ({
  versions = [],
  currentVersion = '',
  onRollback,
  rollbackLoadingVersion = null
}) => {
  const list = Array.isArray(versions) ? versions : [];

  return (
    <div className="rounded-2xl border border-[#E7E2D8] bg-[#FFFFFF] p-5 shadow-cream-sm space-y-4">
      <div className="flex items-center justify-between pb-3 border-b border-[#EAE5DA]">
        <div className="flex items-center gap-2">
          <Layers className="w-4 h-4 text-[#0F766E]" />
          <h3 className="font-extrabold text-[#1C1917] text-sm">Model Registry Version Tree</h3>
        </div>
        <span className="text-xs font-mono text-[#57534E] font-semibold">
          {list.length} Registered Version{list.length === 1 ? '' : 's'}
        </span>
      </div>

      {list.length === 0 ? (
        <div className="py-8 text-center text-xs font-mono text-[#57534E] space-y-1">
          <p className="font-bold text-[#1C1917]">No registered MLflow versions returned</p>
          <p className="text-[11px]">Upload a CSV dataset or wait for MLOps initial training to register a version.</p>
        </div>
      ) : (
        <div className="space-y-2.5 max-h-72 overflow-y-auto pr-1">
          {list.map((v, idx) => {
            const isCurrent = Boolean(v.is_current) || (currentVersion && String(v.version) === String(currentVersion));
            const rawAcc = v.metrics?.accuracy ?? v.metrics?.best_accuracy;
            const rawF1 = v.metrics?.f1_score ?? v.metrics?.best_f1_score;
            const acc = rawAcc != null ? `${(Number(rawAcc) * 100).toFixed(1)}%` : '—';
            const f1 = rawF1 != null ? `${(Number(rawF1) * 100).toFixed(1)}%` : '—';
            const isRollingBack = rollbackLoadingVersion === String(v.version);

            return (
              <div
                key={`${v.version}-${v.run_id || idx}`}
                className={`p-3.5 rounded-xl border flex flex-wrap items-center justify-between gap-3 ${
                  isCurrent
                    ? 'bg-[#ECFDF5] border-[#A7F3D0]'
                    : 'bg-[#FAF8F5] border-[#E7E2D8]'
                }`}
              >
                <div className="flex items-center gap-3 min-w-0">
                  <div className={`w-2.5 h-2.5 rounded-full shrink-0 ${isCurrent ? 'bg-[#059669] animate-pulse' : 'bg-[#A8A29E]'}`} />
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-mono text-sm font-bold text-[#1C1917]">v{v.version}</span>
                      <span className="px-2 py-0.5 rounded text-[11px] font-mono bg-[#EAE5DA] text-[#1C1917] font-semibold">
                        {v.model_type || 'XGBoost'}
                      </span>
                      {isCurrent && (
                        <span className="px-2 py-0.5 rounded text-[11px] font-bold font-mono bg-[#A7F3D0] text-[#065F46]">
                          ACTIVE CHAMPION
                        </span>
                      )}
                    </div>
                    <div className="flex flex-wrap items-center gap-3 text-[11px] font-mono text-[#57534E] mt-1 font-medium">
                      <span>Acc: <strong className="text-[#059669]">{acc}</strong></span>
                      <span>F1: <strong className="text-[#0F766E]">{f1}</strong></span>
                      {v.retrain_reason && <span className="text-[#57534E] truncate max-w-[200px]">{v.retrain_reason}</span>}
                    </div>
                  </div>
                </div>

                {!isCurrent && onRollback && (
                  <button
                    type="button"
                    disabled={Boolean(rollbackLoadingVersion)}
                    onClick={() => onRollback(v.version)}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-bold bg-[#FFFFFF] hover:bg-[#F5F1EB] text-[#1C1917] border border-[#DDD5C7] transition-colors cursor-pointer shadow-sm disabled:opacity-50"
                  >
                    <RotateCcw className={`w-3.5 h-3.5 text-[#D97706] ${isRollingBack ? 'animate-spin' : ''}`} />
                    <span>{isRollingBack ? 'Rolling back...' : 'Rollback'}</span>
                  </button>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
};

export default MetricsChart;
