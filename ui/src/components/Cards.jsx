import React from 'react';
import {
  Radio,
  Activity,
  Wifi,
  Volume2,
  Download,
  Clock,
  Users,
  PhoneOff,
  AlertTriangle,
  X,
  Cpu,
  HardDrive,
  Zap,
  Link2,
  RotateCcw,
  Server,
  ArrowRight
} from 'lucide-react';

/* ─────────────────────────────────────────────
   KPICard — creamy metric card
───────────────────────────────────────────── */
const STATUS_THEME = {
  ok: {
    border: 'border-[#E7E2D8]',
    glow: 'hover:border-[#0F766E]/40',
    text: 'text-[#065F46]',
    badge: 'bg-[#ECFDF5] text-[#065F46] border-[#A7F3D0]',
    bar: 'bg-[#059669]',
    label: 'Optimal'
  },
  warning: {
    border: 'border-[#FDE68A]',
    glow: 'hover:border-[#D97706]/40',
    text: 'text-[#92400E]',
    badge: 'bg-[#FFFBEB] text-[#92400E] border-[#FDE68A]',
    bar: 'bg-[#D97706]',
    label: 'Elevated'
  },
  critical: {
    border: 'border-[#FECDD3]',
    glow: 'hover:border-[#E11D48]/40',
    text: 'text-[#9F1239]',
    badge: 'bg-[#FFF1F2] text-[#9F1239] border-[#FECDD3]',
    bar: 'bg-[#E11D48]',
    label: 'Critical'
  },
  unknown: {
    border: 'border-[#E7E2D8]',
    glow: 'hover:border-[#D8D1C3]',
    text: 'text-[#57534E]',
    badge: 'bg-[#F5F1EB] text-[#57534E] border-[#DDD5C7]',
    bar: 'bg-[#D6D3D1]',
    label: 'Standby'
  }
};

const KPI_ICONS = {
  'PRB Utilization (DL)': Radio,
  'Channel Quality (CQI)': Wifi,
  'Signal Power (RSRP)': Activity,
  'Signal Quality (SINR)': Volume2,
  'DL Throughput': Download,
  'Air Latency': Clock,
  'Active UEs': Users,
  'Anomaly Rate': AlertTriangle,
  // Legacy aliases
  'Spectrum Usage': Radio,
  'Signal Quality': Wifi,
  'Signal Strength': Activity,
  'Interference Ratio': Volume2,
  'Download Speed': Download,
  'Latency': Clock,
  'Connected Users': Users,
  'Call Drop Rate': PhoneOff,
};

export const KPICard = ({
  title,
  value,
  unit = '',
  description,
  status = 'ok',
  icon,
  minVal = 0,
  maxVal = 100,
  flipped = false,
  targetLabel,
  decimals = 1
}) => {
  const hasValue =
    value !== null &&
    value !== undefined &&
    value !== '' &&
    !(typeof value === 'number' && Number.isNaN(value));

  const theme = hasValue ? (STATUS_THEME[status] || STATUS_THEME.ok) : STATUS_THEME.unknown;
  const numVal = typeof value === 'number' ? value : parseFloat(String(value));
  const span = maxVal - minVal || 1;
  const rawPct = Number.isFinite(numVal) ? ((numVal - minVal) / span) * 100 : 0;
  const pct = !hasValue
    ? 0
    : flipped
    ? Math.max(0, Math.min(100, 100 - rawPct))
    : Math.max(0, Math.min(100, rawPct));

  const IconComponent = KPI_ICONS[title] || Radio;

  return (
    <div className={`rounded-2xl border ${theme.border} bg-[#FFFFFF] p-5 flex flex-col justify-between shadow-cream-sm transition-all duration-200 hover:shadow-cream-md ${theme.glow}`}>
      <div>
        <div className="flex items-start justify-between gap-2">
          <div className="flex-1 min-w-0">
            <p className="text-[11px] font-bold text-[#57534E] uppercase tracking-wider truncate">{title}</p>
            <div className="mt-1 flex items-baseline gap-1">
              <span className={`text-2xl sm:text-3xl font-extrabold font-mono tracking-tight ${hasValue ? 'text-[#1C1917]' : 'text-[#78716C]'}`}>
                {!hasValue ? '—' : typeof value === 'number' ? value.toFixed(decimals) : value}
              </span>
              {hasValue && unit && (
                <span className="text-xs font-semibold text-[#57534E] font-mono">{unit}</span>
              )}
            </div>
          </div>

          <div className="w-9 h-9 rounded-xl bg-[#FAF8F5] border border-[#E7E2D8] flex items-center justify-center text-[#57534E] shadow-inner flex-shrink-0">
            {icon && typeof icon === 'string' ? (
              <span className="text-base">{icon}</span>
            ) : (
              <IconComponent className="w-4 h-4 text-[#57534E]" />
            )}
          </div>
        </div>

        {/* Progress Bar */}
        <div className="w-full bg-[#EAE5DA] h-1.5 rounded-full mt-3 overflow-hidden">
          <div
            className={`h-full rounded-full transition-all duration-500 ${theme.bar}`}
            style={{ width: `${pct}%` }}
          />
        </div>

        {description && (
          <p className="text-xs text-[#57534E] leading-relaxed mt-2.5 line-clamp-2 font-normal">{description}</p>
        )}
      </div>

      <div className="mt-3.5 pt-2.5 border-t border-[#EAE5DA] flex items-center justify-between">
        <span className={`px-2 py-0.5 rounded-full text-[11px] font-bold font-mono border uppercase ${theme.badge}`}>
          {theme.label}
        </span>
        <span className="text-[11px] font-mono text-[#57534E] font-medium">
          {targetLabel || `Range: ${minVal}..${maxVal}${unit ? ` ${unit}` : ''}`}
        </span>
      </div>
    </div>
  );
};

/* ─────────────────────────────────────────────
   AlertBanner — high-visibility anomaly banner
───────────────────────────────────────────── */
const ALERT_MESSAGES = {
  CELL_OUTAGE:      'Critical Cell Outage detected — gNodeB radio link failure requiring rapid carrier reallocation.',
  CALL_DROP:        'Abnormal Call Drop Rate spike — user session disconnections exceeding SLA thresholds.',
  RRC_FAILURE:      'RRC Connection Setup failures — signaling channel congestion or interference.',
  HANDOVER_FAILURE: 'Inter-cell Handover Failures detected — ping-pong mobility loss across sector boundaries.',
};

export const AlertBanner = ({ anomaly, onDismiss, onViewRootCause }) => {
  if (!anomaly) return null;
  const rcaName = anomaly.rca_info?.name_en;
  const msg =
    anomaly.rca_info?.description_en ||
    ALERT_MESSAGES[anomaly.anomaly_type] ||
    (rcaName
      ? `${rcaName} detected on cell ${anomaly.cell_id || 'target'}.`
      : 'Unusual telemetry deviation detected by AutoML anomaly engine.');
  const prob = Math.round((anomaly.anomaly_probability || 0) * 100);

  return (
    <div
      role="alert"
      className="rounded-2xl border border-[#FECDD3] bg-[#FFF1F2] p-4 flex items-start gap-4 shadow-cream-sm animate-slide-down print:hidden"
    >
      <div className="w-10 h-10 rounded-xl bg-[#FFE4E6] border border-[#FDA4AF] flex items-center justify-center text-[#E11D48] flex-shrink-0">
        <AlertTriangle className="w-5 h-5 animate-pulse" />
      </div>

      <div className="flex-1 min-w-0">
        <div className="flex flex-wrap items-center gap-2 mb-1">
          <span className="font-bold text-[#9F1239] text-sm">
            {rcaName || 'Active Network Anomaly'}
          </span>
          <span className="px-2 py-0.5 rounded-full bg-[#FFE4E6] border border-[#FDA4AF] text-[#9F1239] text-[11px] font-mono font-bold">
            {prob}% Confidence
          </span>
          <span className="text-xs font-mono text-[#57534E]">
            gNodeB Cell: <strong className="text-[#1C1917]">{anomaly.cell_id || 'Unknown'}</strong>
          </span>
        </div>

        <p className="text-xs text-[#881337] leading-relaxed font-medium">{msg}</p>

        {/* Root Cause Feature Contributions */}
        {anomaly.root_cause?.contributions?.length > 0 && (
          <div className="mt-2 flex flex-wrap gap-1.5">
            <span className="text-[11px] font-mono text-[#57534E] mr-1 flex items-center">SHAP Drivers:</span>
            {anomaly.root_cause.contributions.slice(0, 4).map((c, i) => (
              <span key={i} className="text-[11px] font-mono px-2 py-0.5 rounded bg-[#FFFFFF] border border-[#FECDD3] text-[#9F1239] font-semibold">
                {c.label || c.feature}: {c.percentage}%
              </span>
            ))}
          </div>
        )}

        {onViewRootCause && (
          <div className="mt-2.5">
            <button
              type="button"
              onClick={onViewRootCause}
              className="inline-flex items-center gap-1.5 px-3 py-1 rounded-lg bg-[#FFFFFF] hover:bg-[#FFE4E6] text-[#9F1239] border border-[#FDA4AF] text-xs font-bold transition cursor-pointer"
            >
              <span>Inspect RCA &amp; Remediate</span>
              <ArrowRight className="w-3.5 h-3.5" />
            </button>
          </div>
        )}
      </div>

      {onDismiss && (
        <button
          type="button"
          onClick={onDismiss}
          aria-label="Dismiss anomaly alert"
          className="text-[#9F1239] hover:text-[#4C0519] p-1 rounded-lg hover:bg-white/60 transition-colors cursor-pointer"
          title="Dismiss Alert"
        >
          <X className="w-4 h-4" />
        </button>
      )}
    </div>
  );
};

/* ─────────────────────────────────────────────
   ModelStatusCard — Champion AI Model Info
───────────────────────────────────────────── */
export const ModelStatusCard = ({ modelInfo, loading }) => {
  if (loading) return (
    <div className="rounded-2xl border border-[#E7E2D8] bg-[#FFFFFF] p-6 flex items-center gap-3 shadow-cream-sm">
      <div className="w-5 h-5 rounded-full border-2 border-[#0F766E] border-t-transparent animate-spin" />
      <p className="text-[#57534E] text-xs font-mono font-medium">Syncing AI model registry...</p>
    </div>
  );

  const isMLModel = Boolean(modelInfo?.is_loaded);
  const version = modelInfo?.model_version || modelInfo?.version || '—';
  const modelType = modelInfo?.model_type || 'Unavailable';
  const acc = modelInfo?.accuracy != null ? `${(Number(modelInfo.accuracy) * 100).toFixed(1)}%` : '—';
  const f1 = modelInfo?.f1_score != null ? `${(Number(modelInfo.f1_score) * 100).toFixed(1)}%` : '—';
  const runId = modelInfo?.run_id || '—';
  const retrain = modelInfo?.last_retrain ? new Date(modelInfo.last_retrain).toLocaleString('en-US') : '—';
  const driftScore = modelInfo?.drift_score != null ? `${(Number(modelInfo.drift_score) * 100).toFixed(1)}%` : '—';
  const driftDetected = Boolean(modelInfo?.drift_detected);

  return (
    <div className="rounded-2xl border border-[#E7E2D8] bg-[#FFFFFF] p-5 flex flex-col justify-between shadow-cream-sm space-y-4">
      <div className="flex items-center justify-between pb-3 border-b border-[#EAE5DA]">
        <div className="flex items-center gap-2.5">
          <div className="w-8 h-8 rounded-xl bg-[#ECFDF5] border border-[#A7F3D0] flex items-center justify-center text-[#065F46]">
            <Cpu className="w-4 h-4" />
          </div>
          <div>
            <h3 className="font-extrabold text-[#1C1917] text-sm">Champion Anomaly Model</h3>
            <p className="text-[11px] text-[#57534E] font-mono font-medium">{modelInfo?.stage || 'MLflow Registry'}</p>
          </div>
        </div>

        <span className={`px-2.5 py-0.5 rounded-full text-[11px] font-bold font-mono border ${
          !modelInfo
            ? 'bg-[#F5F1EB] text-[#57534E] border-[#DDD5C7]'
            : isMLModel
            ? 'bg-[#ECFDF5] text-[#065F46] border-[#A7F3D0]'
            : 'bg-[#FFFBEB] text-[#92400E] border-[#FDE68A]'
        }`}>
          {!modelInfo ? 'Offline' : isMLModel ? 'Champion Active' : 'Rule-Based Fallback'}
        </span>
      </div>

      <div className="space-y-2 text-xs">
        {[
          { label: 'Model Architecture', value: modelType },
          { label: 'Model Version', value: version !== '—' ? `v${version}` : '—', mono: true },
          { label: 'Accuracy Metric', value: acc, mono: true, textClass: 'text-[#059669] font-bold' },
          { label: 'F1-Score (Balanced)', value: f1, mono: true, textClass: 'text-[#0F766E] font-bold' },
          { label: 'Feature Drift Share', value: driftScore, mono: true, textClass: driftDetected ? 'text-[#E11D48] font-bold' : 'text-[#1C1917]' },
          { label: 'Last Reload / Retrain', value: retrain },
        ].map((item, idx) => (
          <div key={idx} className="flex items-center justify-between py-1.5 border-b border-[#FAF8F5]">
            <span className="text-[#57534E] font-medium">{item.label}</span>
            <span className={`font-mono ${item.textClass || 'text-[#1C1917] font-semibold'}`}>{item.value}</span>
          </div>
        ))}

        <div className="flex items-center justify-between pt-1 text-[11px]">
          <span className="text-[#57534E] font-mono">MLflow Run ID:</span>
          <span className="text-[#57534E] font-mono truncate max-w-[160px]" title={runId}>{runId}</span>
        </div>
      </div>
    </div>
  );
};

/* ─────────────────────────────────────────────
   StatSummary — 3-column Session Stat Strip
───────────────────────────────────────────── */
export const StatSummary = ({ totalRecords = 0, anomalyCount = 0, anomalyRate = '0.0', wsConnected = false }) => {
  const items = [
    {
      label: 'Predictions in Window',
      value: totalRecords.toLocaleString(),
      sub: 'Last /predict calls, up to 500',
      icon: Activity,
      color: 'text-[#0F766E]',
      iconBg: 'bg-[#E6F4F1] border-[#BCE3DB]'
    },
    {
      label: 'Buffered Anomalies',
      value: anomalyCount,
      sub: totalRecords > 0 && Number(anomalyRate) > 0
        ? `${anomalyRate}% of window (UI cap 30)`
        : anomalyCount > 0
        ? `${anomalyCount} in live buffer (max 30)`
        : 'All cells nominal',
      icon: AlertTriangle,
      color: anomalyCount > 0 ? 'text-[#E11D48]' : 'text-[#059669]',
      iconBg: anomalyCount > 0 ? 'bg-[#FFF1F2] border-[#FECDD3]' : 'bg-[#ECFDF5] border-[#A7F3D0]'
    },
    {
      label: 'WebSocket Telemetry Stream',
      value: wsConnected ? 'SYNCHRONIZED' : 'OFFLINE',
      sub: 'Anomaly events from the API',
      icon: Zap,
      color: wsConnected ? 'text-[#0284C7]' : 'text-[#E11D48]',
      iconBg: wsConnected ? 'bg-[#F0F9FF] border-[#BAE6FD]' : 'bg-[#FFF1F2] border-[#FECDD3]'
    },
  ];

  return (
    <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
      {items.map((it, idx) => {
        const Icon = it.icon;
        return (
          <div key={idx} className="rounded-2xl border border-[#E7E2D8] bg-[#FFFFFF] p-4 flex items-center gap-4 shadow-cream-sm">
            <div className={`w-10 h-10 rounded-xl ${it.iconBg} border flex items-center justify-center flex-shrink-0 shadow-sm`}>
              <Icon className={`w-5 h-5 ${it.color}`} />
            </div>
            <div className="min-w-0">
              <p className="text-[11px] font-bold text-[#57534E] uppercase tracking-wider truncate">{it.label}</p>
              <p className={`text-xl font-extrabold font-mono mt-0.5 ${it.color}`}>{it.value}</p>
              <p className="text-[11px] text-[#57534E] mt-0.5 font-medium">{it.sub}</p>
            </div>
          </div>
        );
      })}
    </div>
  );
};

/* ─────────────────────────────────────────────
   CloudMetricsCard — System Compute & RAM
───────────────────────────────────────────── */
export const CloudMetricsCard = ({ systemMetrics }) => {
  const hasMetrics = Boolean(systemMetrics && systemMetrics.cpu_percent != null);
  const cpuNum = hasMetrics ? Number(systemMetrics.cpu_percent) : null;
  const memNum = hasMetrics && systemMetrics.memory_percent != null ? Number(systemMetrics.memory_percent) : null;
  const memUsed = hasMetrics && systemMetrics.memory_used_mb != null ? Number(systemMetrics.memory_used_mb).toFixed(0) : null;
  const memTotal = hasMetrics && systemMetrics.memory_total_mb != null ? Number(systemMetrics.memory_total_mb).toFixed(0) : null;
  const latNum = hasMetrics && systemMetrics.api_latency_ms != null ? Number(systemMetrics.api_latency_ms) : null;
  const connsNum = hasMetrics && systemMetrics.active_connections != null ? Number(systemMetrics.active_connections) : null;

  const metrics = [
    {
      label: 'Inference CPU Load',
      value: cpuNum !== null ? `${cpuNum.toFixed(0)}%` : '—',
      pct: cpuNum ?? 0,
      icon: Cpu,
      color: cpuNum !== null && cpuNum > 80 ? 'bg-[#E11D48]' : 'bg-[#059669]',
    },
    {
      label: 'Host Memory Usage',
      value: memNum !== null ? `${memNum.toFixed(0)}%` : '—',
      sub: memUsed && memTotal ? `${memUsed} / ${memTotal} MB` : null,
      pct: memNum ?? 0,
      icon: HardDrive,
      color: memNum !== null && memNum > 80 ? 'bg-[#D97706]' : 'bg-[#0284C7]',
    },
    {
      label: 'FastAPI Micro-Latency',
      value: latNum !== null ? `${latNum.toFixed(1)} ms` : '—',
      pct: latNum !== null ? Math.min(100, latNum * 5) : 0,
      icon: Zap,
      color: 'bg-[#0F766E]',
    },
    {
      label: 'Active Telemetry Sockets',
      value: connsNum !== null ? `${connsNum}` : '—',
      pct: connsNum !== null ? Math.min(100, connsNum * 15) : 0,
      icon: Link2,
      color: 'bg-[#7C3AED]',
    },
  ];

  return (
    <div className="rounded-2xl border border-[#E7E2D8] bg-[#FFFFFF] p-5 shadow-cream-sm space-y-4">
      <div className="flex items-center justify-between pb-3 border-b border-[#EAE5DA]">
        <div className="flex items-center gap-2">
          <Server className="w-4 h-4 text-[#0F766E]" />
          <h3 className="font-extrabold text-[#1C1917] text-sm">Host Resource Telemetry</h3>
        </div>
        <span className="text-xs font-mono text-[#57534E] font-semibold">FastAPI Host</span>
      </div>

      <div className="grid grid-cols-2 gap-3.5">
        {metrics.map((m, i) => {
          const Icon = m.icon;
          return (
            <div key={i} className="p-3.5 rounded-xl bg-[#FAF8F5] border border-[#E7E2D8] space-y-2">
              <div className="flex items-center justify-between">
                <Icon className="w-4 h-4 text-[#57534E]" />
                <span className="text-lg font-bold font-mono text-[#1C1917]">{m.value}</span>
              </div>
              <p className="text-xs text-[#57534E] font-medium">{m.label}</p>
              {m.sub && <p className="text-[11px] font-mono text-[#57534E]">{m.sub}</p>}
              <div className="w-full bg-[#EAE5DA] h-1.5 rounded-full overflow-hidden">
                <div className={`h-full rounded-full transition-all duration-500 ${m.color}`} style={{ width: `${Math.min(100, Math.max(0, m.pct))}%` }} />
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
};

/* ─────────────────────────────────────────────
   RetrainingHistoryCard — Adaptive Retraining Log
───────────────────────────────────────────── */
export const RetrainingHistoryCard = ({ history = [], engineStats = {} }) => {
  const totalRuns = engineStats?.total_retrains ?? history.length;

  return (
    <div className="rounded-2xl border border-[#E7E2D8] bg-[#FFFFFF] p-5 shadow-cream-sm space-y-4">
      <div className="flex items-center justify-between pb-3 border-b border-[#EAE5DA]">
        <div className="flex items-center gap-2">
          <RotateCcw className="w-4 h-4 text-[#0F766E]" />
          <h3 className="font-extrabold text-[#1C1917] text-sm">MLOps Retraining Pipeline History</h3>
        </div>
        <span className="text-xs font-mono text-[#57534E] font-semibold">
          {totalRuns} Iteration{totalRuns === 1 ? '' : 's'}
        </span>
      </div>

      {(!history || history.length === 0) ? (
        <div className="py-8 text-center text-[#57534E] text-xs font-mono space-y-1">
          <p className="font-bold text-[#1C1917]">No retraining events synced yet</p>
          <p className="text-[11px]">Synced automatically when the MLOps decision engine completes a cycle.</p>
        </div>
      ) : (
        <div className="space-y-2.5 max-h-72 overflow-y-auto pr-1">
          {history.slice(0, 10).map((ev, idx) => (
            <div key={`${ev.run_id || idx}-${ev.timestamp || idx}`} className="p-3 rounded-xl bg-[#FAF8F5] border border-[#E7E2D8] text-xs space-y-1">
              <div className="flex items-center justify-between gap-2">
                <span className="font-bold text-[#1C1917] capitalize">{ev.trigger || 'Auto Drift Retrain'}</span>
                <span className={`px-2 py-0.5 rounded text-[11px] font-mono font-bold ${
                  ev.success !== false ? 'bg-[#ECFDF5] text-[#065F46] border border-[#A7F3D0]' : 'bg-[#FFF1F2] text-[#9F1239] border border-[#FECDD3]'
                }`}>
                  {ev.success !== false ? 'SUCCESS' : 'FAILED'}
                </span>
              </div>
              <p className="text-[#57534E] text-[11px] font-medium">{ev.reason || 'Adaptive retraining cycle'}</p>
              <div className="flex items-center justify-between text-[11px] font-mono text-[#57534E] pt-1">
                <span>
                  Acc:{' '}
                  <strong className="text-[#059669]">
                    {ev.accuracy != null ? `${(Number(ev.accuracy) * 100).toFixed(1)}%` : '—'}
                  </strong>
                  {ev.model_type ? ` · ${ev.model_type}` : ''}
                </span>
                <span>{ev.timestamp ? new Date(ev.timestamp).toLocaleTimeString('en-US') : '—'}</span>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
};

/* ─────────────────────────────────────────────
   DriftScoreCard — Evidently AI Visual Card
───────────────────────────────────────────── */
export const DriftScoreCard = ({ driftStatus }) => {
  const hasCheck = Boolean(driftStatus && (driftStatus.total_features > 0 || driftStatus.last_check));
  const score = hasCheck && driftStatus.drift_share != null ? Number(driftStatus.drift_share) : null;
  const detected = Boolean(driftStatus?.drift_detected);
  const nDrifted = driftStatus?.n_drifted_features ?? 0;
  const total = driftStatus?.total_features ?? 0;
  const details = driftStatus?.details && typeof driftStatus.details === 'object' ? driftStatus.details : {};
  const detailEntries = Object.entries(details);
  const pct = score !== null ? Math.min(100, score * 100) : null;

  return (
    <div className="rounded-2xl border border-[#E7E2D8] bg-[#FFFFFF] p-5 shadow-cream-sm space-y-4">
      <div className="flex items-center justify-between pb-3 border-b border-[#EAE5DA]">
        <div className="flex items-center gap-2">
          <Activity className="w-4 h-4 text-[#0284C7]" />
          <h3 className="font-extrabold text-[#1C1917] text-sm">Evidently AI Drift Watcher</h3>
        </div>
        <span className={`px-2.5 py-0.5 rounded-full text-[11px] font-mono font-bold border whitespace-nowrap shrink-0 ${
          !hasCheck
            ? 'bg-[#F5F1EB] text-[#57534E] border-[#DDD5C7]'
            : detected
            ? 'bg-[#FFF1F2] text-[#9F1239] border-[#FECDD3]'
            : 'bg-[#ECFDF5] text-[#065F46] border-[#A7F3D0]'
        }`}>
          {!hasCheck ? 'Pending' : detected ? 'Drift Alert' : 'Distribution In-Bounds'}
        </span>
      </div>

      {!hasCheck ? (
        <div className="py-6 text-center space-y-1.5">
          <p className="text-xs font-bold text-[#1C1917]">
            {driftStatus?.message || 'No drift check has been performed yet'}
          </p>
          <p className="text-[11px] text-[#57534E] font-medium">
            The MLOps pipeline posts Wasserstein / KS-test scores after collecting reference and current windows.
          </p>
        </div>
      ) : (
        <>
          <div className="flex items-center gap-4">
            <div className="text-3xl font-extrabold font-mono text-[#0284C7]">
              {pct !== null ? `${pct.toFixed(1)}%` : '—'}
            </div>
            <div className="text-xs text-[#57534E]">
              <p className="font-bold text-[#1C1917]">{nDrifted} of {total} features shifted</p>
              <p className="text-[11px] text-[#57534E] font-medium">Continuous Wasserstein &amp; KS-test drift validation</p>
            </div>
          </div>

          <div className="space-y-2 pt-2 border-t border-[#EAE5DA]">
            <p className="text-[11px] font-mono text-[#57534E] font-bold uppercase">
              Monitored Telecom Features ({detailEntries.length}):
            </p>
            {detailEntries.length === 0 ? (
              <p className="text-xs text-[#57534E] font-mono">No per-feature breakdown reported.</p>
            ) : (
              detailEntries.map(([feat, val]) => {
                const numericScore = typeof val === 'object' ? Number(val?.drift_score ?? val?.p_value ?? 0) : Number(val);
                const isShifted = typeof val === 'object' ? Boolean(val?.drift_detected) : numericScore > 0.05;
                return (
                  <div key={feat} className="flex items-center justify-between text-xs font-mono">
                    <span className="text-[#57534E] font-medium truncate max-w-[180px]">{feat}</span>
                    <span className={isShifted ? 'text-[#D97706] font-bold' : 'text-[#059669] font-bold'}>
                      {Number.isFinite(numericScore) ? `score: ${numericScore.toFixed(4)}` : String(val)}
                    </span>
                  </div>
                );
              })
            )}
          </div>
        </>
      )}
    </div>
  );
};

export default KPICard;
