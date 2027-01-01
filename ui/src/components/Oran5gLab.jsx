import React, { useState, useEffect, useCallback, useRef } from 'react';
import {
  ResponsiveContainer,
  LineChart,
  Line,
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Cell,
  Legend,
} from 'recharts';
import {
  Radio,
  ShieldAlert,
  Sparkles,
  TrendingUp,
  Activity,
  ChevronRight,
  ChevronLeft,
  Play,
  Pause,
  AlertTriangle,
  CheckCircle2,
  Database,
  Trophy,
  Sliders,
  GitBranch,
  Zap,
  ShieldCheck,
  RotateCcw,
} from 'lucide-react';
import { apiGet, apiPost } from '../api/client';

const CATEGORY_COLORS = {
  Benign: 'bg-[#ECFDF5] text-[#065F46] border-[#A7F3D0]',
  benign: 'bg-[#ECFDF5] text-[#065F46] border-[#A7F3D0]',
  DoS: 'bg-[#FFF1F2] text-[#9F1239] border-[#FECDD3]',
  dos: 'bg-[#FFF1F2] text-[#9F1239] border-[#FECDD3]',
  DDoS: 'bg-[#FFE4E6] text-[#881337] border-[#FDA4AF]',
  ddos: 'bg-[#FFE4E6] text-[#881337] border-[#FDA4AF]',
  Probe: 'bg-[#FFFBEB] text-[#92400E] border-[#FDE68A]',
  probe: 'bg-[#FFFBEB] text-[#92400E] border-[#FDE68A]',
  BruteForce: 'bg-[#FAF5FF] text-[#6D28D9] border-[#DDD6FE]',
  bruteforce: 'bg-[#FAF5FF] text-[#6D28D9] border-[#DDD6FE]',
  'Web Attacks': 'bg-[#F0F9FF] text-[#0369A1] border-[#BAE6FD]',
  web: 'bg-[#F0F9FF] text-[#0369A1] border-[#BAE6FD]',
};

// All 14 numeric behavioral features used by the 5G O-RAN flow ensemble
const EDITABLE_FIELDS = [
  ['duration', 'Duration (s)'],
  ['src_bytes', 'Src Bytes'],
  ['dst_bytes', 'Dst Bytes'],
  ['missed_bytes', 'Missed Bytes'],
  ['src_pkts', 'Src Pkts'],
  ['src_ip_bytes', 'Src IP Bytes'],
  ['dst_pkts', 'Dst Pkts'],
  ['dst_ip_bytes', 'Dst IP Bytes'],
  ['ip_proto', 'IP Proto (#)'],
  ['http_trans_depth', 'HTTP Depth'],
  ['files_total_bytes', 'Files Bytes'],
  ['is_GET_mthd', 'is_GET (0/1)'],
  ['http_status_error', 'HTTP Err (0/1)'],
  ['is_file_transfered', 'File Xfer (0/1)'],
];

export const Oran5gLab = ({ onOpenNrStack }) => {
  const [summary, setSummary] = useState(null);
  const [summaryLoading, setSummaryLoading] = useState(true);
  const [summaryError, setSummaryError] = useState(null);
  const [mlopsStatus, setMlopsStatus] = useState(null);

  const [presets, setPresets] = useState([]);
  const [protoValues, setProtoValues] = useState([]);
  const [connStates, setConnStates] = useState([]);
  const [selectedPresetId, setSelectedPresetId] = useState('');
  const [customForm, setCustomForm] = useState(null);
  const [showCustom, setShowCustom] = useState(false);

  const [prediction, setPrediction] = useState(null);
  const [predicting, setPredicting] = useState(false);
  const [predictError, setPredictError] = useState(null);

  const [forecastSplit, setForecastSplit] = useState('chrono');
  const [minHorizon, setMinHorizon] = useState(5);
  const [minForecast, setMinForecast] = useState(null);
  const [minForecastErr, setMinForecastErr] = useState(null);
  const [ranStack, setRanStack] = useState(null);
  const [ranRefreshing, setRanRefreshing] = useState(false);
  const [ranErr, setRanErr] = useState(null);

  const [rfCategory, setRfCategory] = useState('all');
  const [rfOffset, setRfOffset] = useState(0);
  const [rfData, setRfData] = useState({ total: 0, categories: [], rows: [] });
  const [rfError, setRfError] = useState(null);
  const [playing, setPlaying] = useState(false);

  const [streamData, setStreamData] = useState({ total_persisted: 0, events: [], verdict_counts: {} });
  const [xappHistory, setXappHistory] = useState({ total: 0, actions: [], disclaimer: '' });
  const [xappBusy, setXappBusy] = useState(false);
  const [xappMsg, setXappMsg] = useState(null);

  const autoTriedRef = useRef(false);
  const rfAbortRef = useRef(null);

  const loadRfStream = useCallback(async (cat, off) => {
    if (rfAbortRef.current) rfAbortRef.current.abort();
    const ctrl = new AbortController();
    rfAbortRef.current = ctrl;
    try {
      const data = await apiGet('/api/5g/rf-stream', {
        params: { category: cat, offset: off, limit: 60 },
        timeout: 15000,
        signal: ctrl.signal,
      });
      if (!ctrl.signal.aborted) {
        setRfData(data);
        setRfError(null);
      }
    } catch (err) {
      if (err.name !== 'AbortError' && !ctrl.signal.aborted) {
        setRfError(err.message || 'Could not load 5G RF/MAC rows');
      }
    }
  }, []);

  useEffect(() => () => {
    if (rfAbortRef.current) rfAbortRef.current.abort();
  }, []);

  useEffect(() => {
    let active = true;
    setSummaryLoading(true);
    apiGet('/api/5g/summary', { timeout: 15000 })
      .then((d) => { if (active) { setSummary(d); setSummaryError(null); } })
      .catch((e) => { if (active) setSummaryError(e.message || 'Failed to load 5G summary'); })
      .finally(() => { if (active) setSummaryLoading(false); });

    apiGet('/api/5g/mlops/status', { timeout: 15000 })
      .then((d) => { if (active) setMlopsStatus(d); })
      .catch(() => {});

    apiGet('/api/5g/presets', { timeout: 15000 })
      .then((d) => {
        if (!active) return;
        setPresets(Array.isArray(d?.presets) ? d.presets : []);
        setProtoValues(Array.isArray(d?.proto_values) ? d.proto_values : []);
        setConnStates(Array.isArray(d?.conn_states) ? d.conn_states : []);
      })
      .catch(() => {});

    return () => { active = false; };
  }, []);

  const refreshLive5gFeeds = useCallback(() => {
    apiGet('/api/5g/stream/recent', { params: { limit: 12 }, timeout: 10000 })
      .then((d) => { if (d) setStreamData(d); })
      .catch(() => {});
    apiGet('/api/5g/xapp/history', { params: { limit: 10 }, timeout: 10000 })
      .then((d) => { if (d) setXappHistory(d); })
      .catch(() => {});
  }, []);

  const refreshRanStack = useCallback(() => {
    setRanRefreshing(true);
    apiGet('/api/5g/ran-stack', { timeout: 10000 })
      .then((d) => { setRanStack(d); setRanErr(null); })
      .catch((e) => setRanErr(e.message || 'Could not refresh 5G NR lab results'))
      .finally(() => setRanRefreshing(false));
  }, []);

  useEffect(() => {
    refreshLive5gFeeds();
    const id = setInterval(refreshLive5gFeeds, 6000);
    return () => clearInterval(id);
  }, [refreshLive5gFeeds]);

  useEffect(() => {
    refreshRanStack();
  }, [refreshRanStack]);

  useEffect(() => {
    let active = true;
    apiGet('/api/5g/forecast', { params: { minutes: minHorizon }, timeout: 10000 })
      .then((d) => { if (active) { setMinForecast(d); setMinForecastErr(null); } })
      .catch((e) => { if (active) setMinForecastErr(e.message || 'Could not load 5G minute forecast'); });
    return () => { active = false; };
  }, [minHorizon]);

  const executeSecurityXapp = useCallback(async (attackCategory, command = 'APPLY', flowRef = '', prob = null, disagree = false) => {
    setXappBusy(true);
    setXappMsg(null);
    try {
      const rec = await apiPost(
        '/api/5g/xapp/execute',
        {
          attack_category: attackCategory,
          command,
          flow_ref: flowRef,
          attack_probability: prob,
          model_disagreement: disagree,
        },
        { timeout: 15000, includeApiKey: true }
      );
      setXappMsg({ ok: true, text: `${rec.xapp}: ${rec.title_en} (${rec.status} — simulated, no real RAN)` });
      refreshLive5gFeeds();
    } catch (err) {
      setXappMsg({ ok: false, text: err.message || 'Security xApp action failed (engineer/admin role required)' });
    } finally {
      setXappBusy(false);
    }
  }, [refreshLive5gFeeds]);

  useEffect(() => {
    loadRfStream(rfCategory, rfOffset);
  }, [rfCategory, rfOffset, loadRfStream]);

  useEffect(() => {
    if (!playing) return undefined;
    const t = setInterval(() => {
      setRfOffset((prev) => {
        const next = prev + 20;
        return next + 60 >= (rfData.total || 0) ? 0 : next;
      });
    }, 2500);
    return () => clearInterval(t);
  }, [playing, rfData.total]);

  const runPredictPayload = useCallback(async (payload, presetId = '') => {
    if (presetId) setSelectedPresetId(presetId);
    setPredicting(true);
    setPredictError(null);
    try {
      const res = await apiPost('/api/5g/predict', payload, { timeout: 15000 });
      setPrediction(res);
    } catch (err) {
      setPredictError(err.message || 'Prediction failed');
    } finally {
      setPredicting(false);
    }
  }, []);

  const handlePresetClick = useCallback((preset) => {
    if (!preset) return;
    setCustomForm({ ...preset.features });
    runPredictPayload(preset.features, preset.id);
  }, [runPredictPayload]);

  // Run initial preset ONCE (avoids infinite retry loop on API failure)
  useEffect(() => {
    if (presets.length > 0 && !autoTriedRef.current) {
      autoTriedRef.current = true;
      const defaultPreset = presets.find((p) => p.true_category === 'ddos') || presets[0];
      handlePresetClick(defaultPreset);
    }
  }, [presets, handlePresetClick]);

  const chartRows = (rfData.rows || []).map((r, i) => ({
    idx: rfOffset + i + 1,
    t: r.timestamp
      ? new Date(r.timestamp).toLocaleTimeString('en-US', { hour: '2-digit', minute: '2-digit', second: '2-digit' })
      : `#${rfOffset + i + 1}`,
    sinr: Number(r.sinr ?? 0),
    rsrp: Number(r.rsrp ?? 0),
    dlBler: Number(((r.dlBler ?? 0) * 100).toFixed(1)),
    ulBler: Number(((r.ulBler ?? 0) * 100).toFixed(1)),
    cat: r.attack_category || 'unknown',
  }));

  const windowCatCounts = {};
  (rfData.rows || []).forEach((r) => {
    const k = r.attack_category || 'unknown';
    windowCatCounts[k] = (windowCatCounts[k] || 0) + 1;
  });

  const evalData = summary?.evaluation;
  const horizonDrift = summary?.horizon_and_drift;
  const modelMeta = summary?.model_meta;
  const binMetrics = modelMeta?.binary_metrics;
  const mulMetrics = modelMeta?.multiclass_metrics;
  const binComp = modelMeta?.binary_comparison || {};
  const loaoComp = modelMeta?.loao_comparison || {};
  const mulComp = modelMeta?.multiclass_comparison || {};
  const loaoFlows = evalData?.network_flows?.leave_one_attack_out || {};
  const loaoRf = evalData?.lower_layer?.leave_one_attack_out?.rf_all_14 || {};
  const driftDays = horizonDrift?.drift_53d?.days || [];
  const forecastObj =
    forecastSplit === 'chrono'
      ? horizonDrift?.forecasting || {}
      : horizonDrift?.forecasting_seg_group_split || {};

  const winCounts = {};
  Object.values(forecastObj).forEach((kpis) => {
    Object.values(kpis).forEach((m) => {
      if (m.best_mae) winCounts[m.best_mae] = (winCounts[m.best_mae] || 0) + 1;
    });
  });

  const arenaChartData = Object.entries(binComp).map(([name, m]) => ({
    name: name.replace('SoftVoting_Ensemble', 'Ensemble').replace('LogisticRegression', 'LogReg').replace('MLP_NeuralNet', 'MLP'),
    rocAuc: Number((m.roc_auc * 100).toFixed(2)),
    benignF1: Number((m.benign_f1 * 100).toFixed(2)),
    loaoAuc: loaoComp[name]?.mean_roc_auc != null ? Number((loaoComp[name].mean_roc_auc * 100).toFixed(2)) : null,
  }));

  const loadErrCount = Object.keys(summary?.load_errors || mlopsStatus?.load_errors || {}).length;
  const thrPct = prediction?.binary_threshold != null
    ? `${(prediction.binary_threshold * 100).toFixed(1)}%`
    : modelMeta?.binary_threshold != null
      ? `${(modelMeta.binary_threshold * 100).toFixed(1)}%`
      : '50.0%';

  return (
    <div className="space-y-6 animate-fade-in">
      {/* Header Banner */}
      <div className="rounded-2xl border border-[#E7E2D8] bg-[#FFFFFF] p-6 shadow-cream-sm space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="space-y-1">
            <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-[#E6F4F1] border border-[#BCE3DB] text-[#0F766E] text-xs font-mono font-bold">
              <Radio className="w-3.5 h-3.5" />
              <span>REAL 5G O-RAN LAB · OpenAirInterface + USRP SDRs</span>
            </div>
            <h2 className="text-xl sm:text-2xl font-extrabold text-[#1C1917] tracking-tight">
              Measured 5G RF/MAC Telemetry &amp; Multi-Algorithm Attack Arena
            </h2>
          </div>
          <div className="flex flex-wrap items-center gap-2 text-xs font-mono">
            <span className="px-2.5 py-1 rounded-lg bg-[#ECFDF5] border border-[#A7F3D0] text-[#065F46] font-bold">
              ZERO Synthesized RF KPIs
            </span>
            <span className="px-2.5 py-1 rounded-lg bg-[#FAF8F5] border border-[#DDD5C7] text-[#57534E] font-bold">
              60/20/20 Val-Tuned Split
            </span>
          </div>
        </div>
        <p className="text-xs text-[#57534E] leading-relaxed max-w-4xl">
          Backed by <strong>NetsLab-5GORAN-IDD</strong>: real measured 5G RF/MAC rows (<code className="font-mono text-[#0F766E]">Lower_Layer_Data.db</code>) and Zeek flows (<code className="font-mono text-[#0F766E]">Network_Dataset.csv</code>).
          Labels are real ground-truth <strong>cyber/traffic attacks</strong> (DoS, DDoS, Probe, BruteForce, Web), not commercial tower hardware trouble tickets.
        </p>

        {/* Compact MLOps Lifecycle Strip */}
        {mlopsStatus && (
          <div className="flex flex-wrap items-center gap-2 pt-1 text-[11px] font-mono">
            <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-[#FAF8F5] border border-[#DDD5C7] text-[#1C1917]">
              <GitBranch className="w-3 h-3 text-[#0F766E]" />
              <span>
                MLflow: <strong>{mlopsStatus.mlflow?.model_name || 'oran_5g_flow_ids'}</strong>{' '}
                {mlopsStatus.mlflow?.champion_version ? `v${mlopsStatus.mlflow.champion_version} (@champion)` : '(offline)'}
              </span>
            </span>
            <span className="px-2.5 py-1 rounded-lg bg-[#FAF8F5] border border-[#DDD5C7] text-[#57534E]">
              Active: {(mlopsStatus.active_members || []).length}/4 ({(mlopsStatus.active_members || []).join(', ') || 'none'})
            </span>
            <span className="px-2.5 py-1 rounded-lg bg-[#FAF8F5] border border-[#DDD5C7] text-[#57534E]">
              Thr (val): <strong>{thrPct}</strong>
            </span>
            <span className={`px-2.5 py-1 rounded-lg border ${mlopsStatus.has_reference_stats ? 'bg-[#ECFDF5] border-[#A7F3D0] text-[#065F46]' : 'bg-[#FFFBEB] border-[#FDE68A] text-[#92400E]'}`}>
              Drift Ref: {mlopsStatus.has_reference_stats ? `${mlopsStatus.reference_rows?.toLocaleString() || 'ready'} flows` : 'missing'}
            </span>
            {loadErrCount > 0 && (
              <span className="px-2.5 py-1 rounded-lg bg-[#FFF1F2] border border-[#FECDD3] text-[#9F1239] font-bold">
                {loadErrCount} member load error(s)!
              </span>
            )}
          </div>
        )}

        {summaryError && (
          <div className="p-3 rounded-xl bg-[#FFF1F2] border border-[#FECDD3] text-xs text-[#9F1239] flex items-center gap-2">
            <AlertTriangle className="w-4 h-4 shrink-0" />
            <span>{summaryError}</span>
          </div>
        )}
      </div>

      {/* Top KPI Cards — NO hardcoded fallback numbers */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="rounded-2xl border border-[#E7E2D8] bg-white p-5 shadow-cream-sm">
          <p className="text-[11px] font-bold uppercase tracking-wider text-[#57534E]">5G RF/MAC Rows</p>
          <p className="text-2xl font-extrabold font-mono text-[#0F766E] mt-1">
            {summaryLoading ? '...' : evalData?.lower_layer?.rows != null ? evalData.lower_layer.rows.toLocaleString() : '—'}
          </p>
          <p className="text-xs text-[#57534E] mt-1">14 real RF/MAC KPIs · 1s step</p>
        </div>
        <div className="rounded-2xl border border-[#E7E2D8] bg-white p-5 shadow-cream-sm">
          <p className="text-[11px] font-bold uppercase tracking-wider text-[#57534E]">5G Flow Records</p>
          <p className="text-2xl font-extrabold font-mono text-[#0284C7] mt-1">
            {summaryLoading ? '...' : modelMeta?.total_rows_in_file != null ? modelMeta.total_rows_in_file.toLocaleString() : '—'}
          </p>
          <p className="text-xs text-[#57534E] mt-1">All proto/conn_state (no IPs/ports)</p>
        </div>
        <div className="rounded-2xl border border-[#E7E2D8] bg-white p-5 shadow-cream-sm">
          <p className="text-[11px] font-bold uppercase tracking-wider text-[#57534E]">Ensemble ROC-AUC (Test)</p>
          <p className="text-2xl font-extrabold font-mono text-[#059669] mt-1">
            {binMetrics?.roc_auc != null ? binMetrics.roc_auc.toFixed(4) : '—'}
          </p>
          <p className="text-xs text-[#57534E] mt-1">
            Benign F1: {binMetrics?.benign_f1 != null ? binMetrics.benign_f1.toFixed(4) : '—'} · Attack F1: {binMetrics?.f1 != null ? binMetrics.f1.toFixed(4) : '—'}
          </p>
        </div>
        <div className="rounded-2xl border border-[#E7E2D8] bg-white p-5 shadow-cream-sm">
          <p className="text-[11px] font-bold uppercase tracking-wider text-[#57534E]">6-Class Macro F1 (Test)</p>
          <p className="text-2xl font-extrabold font-mono text-[#7C3AED] mt-1">
            {mulMetrics?.macro_f1 != null ? mulMetrics.macro_f1.toFixed(4) : '—'}
          </p>
          <p className="text-xs text-[#57534E] mt-1">
            Val winner: {modelMeta?.best_multiclass || '—'} · Weighted {mulMetrics?.weighted_f1?.toFixed(3) || '—'}
          </p>
        </div>
      </div>

      {/* Multi-Algorithm Benchmark Arena */}
      {Object.keys(binComp).length > 0 && (
        <section className="rounded-2xl border border-[#E7E2D8] bg-white p-6 shadow-cream-sm space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#EAE5DA] pb-3">
            <div className="flex items-center gap-2">
              <Trophy className="w-4 h-4 text-[#D97706]" />
              <div>
                <h3 className="text-sm font-extrabold text-[#1C1917]">Multi-Algorithm Benchmark Arena (6 Families + Ensemble)</h3>
                <p className="text-xs text-[#57534E]">Test split · full uncapped LOAO across all 6 families + ensemble</p>
              </div>
            </div>
            <span className="text-[11px] font-mono font-bold px-2.5 py-1 rounded-full bg-[#ECFDF5] text-[#065F46] border border-[#A7F3D0]">
              LOAO Leader: {modelMeta?.best_binary_loao || '—'}
            </span>
          </div>

          <ResponsiveContainer width="100%" height={230}>
            <BarChart data={arenaChartData} margin={{ top: 5, right: 15, left: -10, bottom: 0 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#EAE5DA" />
              <XAxis dataKey="name" tick={{ fontSize: 11, fill: '#1C1917' }} />
              <YAxis domain={[50, 100]} tick={{ fontSize: 10, fill: '#57534E' }} unit="%" />
              <Tooltip contentStyle={{ borderRadius: 10, fontSize: 11 }} />
              <Legend wrapperStyle={{ fontSize: 11 }} />
              <Bar dataKey="rocAuc" name="Stratified ROC-AUC %" fill="#0F766E" radius={[4, 4, 0, 0]} />
              <Bar dataKey="benignF1" name="Minority Benign F1 %" fill="#0284C7" radius={[4, 4, 0, 0]} />
              <Bar dataKey="loaoAuc" name="Unseen LOAO ROC-AUC %" fill="#D97706" radius={[4, 4, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>

          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs font-mono">
              <thead>
                <tr className="border-b border-[#EAE5DA] text-[#57534E]">
                  <th className="py-2">Algorithm</th>
                  <th className="py-2">Thr</th>
                  <th className="py-2">ROC-AUC</th>
                  <th className="py-2">PR-AUC</th>
                  <th className="py-2">Macro F1</th>
                  <th className="py-2">Benign F1</th>
                  <th className="py-2">LOAO AUC</th>
                  <th className="py-2">6-Class Macro F1</th>
                  <th className="py-2">Train (s)</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#F5F1EB]">
                {Object.entries(binComp).map(([name, m]) => (
                  <tr key={name} className={name === 'SoftVoting_Ensemble' ? 'bg-[#F0FDFA]' : ''}>
                    <td className="py-1.5 font-bold text-[#1C1917]">{name}</td>
                    <td className="py-1.5 text-[#57534E]">{m.threshold != null ? m.threshold.toFixed(2) : '0.50'}</td>
                    <td className="py-1.5 font-bold text-[#0F766E]">{m.roc_auc.toFixed(4)}</td>
                    <td className="py-1.5">{m.pr_auc.toFixed(4)}</td>
                    <td className="py-1.5">{(m.macro_f1 ?? m.f1).toFixed(4)}</td>
                    <td className="py-1.5 font-bold text-[#0284C7]">{m.benign_f1.toFixed(4)}</td>
                    <td className="py-1.5 font-bold text-[#D97706]">{loaoComp[name]?.mean_roc_auc?.toFixed(4) ?? '—'}</td>
                    <td className="py-1.5">{mulComp[name]?.macro_f1?.toFixed(4) ?? '—'}</td>
                    <td className="py-1.5 text-[#57534E]">{m.train_sec.toFixed(1)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {/* Interactive 5G Flow Ensemble Classifier + Ensemble Attribution */}
      <section className="rounded-2xl border border-[#E7E2D8] bg-white p-6 shadow-cream-sm space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#EAE5DA] pb-3">
          <div className="flex items-center gap-2">
            <ShieldAlert className="w-4 h-4 text-[#0F766E]" />
            <div>
              <h3 className="text-sm font-extrabold text-[#1C1917]">Live Soft-Voting Ensemble &amp; Attribution (/api/5g/predict)</h3>
              <p className="text-xs text-[#57534E]">Random un-cherry-picked held-out test flows (seed=42) or all 14 custom manual features</p>
            </div>
          </div>
          <button
            type="button"
            onClick={() => setShowCustom((v) => !v)}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-[#DDD5C7] bg-[#FAF8F5] hover:bg-[#F2ECE1] text-xs font-bold cursor-pointer"
          >
            <Sliders className="w-3.5 h-3.5 text-[#0F766E]" />
            <span>{showCustom ? 'Hide Custom Input' : 'Edit All 14 Features'}</span>
          </button>
        </div>

        <div className="flex flex-wrap gap-2">
          {presets.map((p) => (
            <button
              key={p.id}
              type="button"
              onClick={() => handlePresetClick(p)}
              className={`px-3 py-1.5 rounded-xl text-xs font-bold border transition cursor-pointer ${
                selectedPresetId === p.id
                  ? 'bg-[#0F766E] text-white border-[#0F766E] shadow-sm'
                  : 'bg-[#FAF8F5] text-[#1C1917] border-[#DDD5C7] hover:bg-[#F2ECE1]'
              }`}
            >
              {p.label}
            </button>
          ))}
        </div>

        {showCustom && customForm && (
          <div className="p-4 rounded-xl bg-[#FAF8F5] border border-[#E7E2D8] space-y-3">
            <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-5 gap-2.5 text-xs">
              {EDITABLE_FIELDS.map(([key, label]) => (
                <label key={key} className="space-y-1">
                  <span className="text-[11px] font-bold text-[#57534E] block">{label}</span>
                  <input
                    type="number"
                    step="any"
                    min="0"
                    value={customForm[key] ?? 0}
                    onChange={(e) => setCustomForm((prev) => ({ ...prev, [key]: Number(e.target.value) }))}
                    className="w-full px-2 py-1 rounded-lg border border-[#DDD5C7] bg-white font-mono text-xs"
                  />
                </label>
              ))}
              <label className="space-y-1">
                <span className="text-[11px] font-bold text-[#57534E] block">Proto</span>
                <select
                  value={customForm.proto || 'tcp'}
                  onChange={(e) => setCustomForm((prev) => ({ ...prev, proto: e.target.value }))}
                  className="w-full px-2 py-1 rounded-lg border border-[#DDD5C7] bg-white font-mono text-xs"
                >
                  {(protoValues.length ? protoValues : ['tcp', 'udp', 'icmp', 'unknown_transport']).map((v) => (
                    <option key={v} value={v}>{v}</option>
                  ))}
                </select>
              </label>
              <label className="space-y-1">
                <span className="text-[11px] font-bold text-[#57534E] block">Conn State</span>
                <select
                  value={customForm.conn_state || 'SF'}
                  onChange={(e) => setCustomForm((prev) => ({ ...prev, conn_state: e.target.value }))}
                  className="w-full px-2 py-1 rounded-lg border border-[#DDD5C7] bg-white font-mono text-xs"
                >
                  {(connStates.length ? connStates : ['SF', 'REJ', 'S0']).map((v) => (
                    <option key={v} value={v}>{v}</option>
                  ))}
                </select>
              </label>
            </div>
            <button
              type="button"
              onClick={() => runPredictPayload(customForm, 'custom')}
              disabled={predicting}
              className="px-4 py-1.5 rounded-lg bg-[#0F766E] hover:bg-[#115E59] text-white text-xs font-bold cursor-pointer disabled:opacity-50"
            >
              {predicting ? 'Scoring...' : 'Run Ensemble Prediction'}
            </button>
          </div>
        )}

        {predictError && (
          <div className="p-3 rounded-xl bg-[#FFF1F2] border border-[#FECDD3] text-xs text-[#9F1239]">{predictError}</div>
        )}

        {prediction && (
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 pt-1">
            <div className="lg:col-span-5 space-y-3">
              {/* Explicit disagreement handling — NEVER silently show green "Benign Flow" when 6-class flags an attack */}
              <div
                className={`p-4 rounded-xl border ${
                  prediction.model_disagreement
                    ? 'bg-[#FFFBEB] border-[#FDE68A]'
                    : prediction.is_attack
                      ? 'bg-[#FFF1F2] border-[#FECDD3]'
                      : 'bg-[#ECFDF5] border-[#A7F3D0]'
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="inline-flex items-center gap-1.5 text-sm font-extrabold text-[#1C1917]">
                    {prediction.model_disagreement ? (
                      <>
                        <AlertTriangle className="w-4 h-4 text-[#D97706]" />
                        <span>Disagreement — Review</span>
                      </>
                    ) : prediction.is_attack ? (
                      <>
                        <AlertTriangle className="w-4 h-4 text-[#E11D48]" />
                        <span>Attack: {prediction.predicted_category.toUpperCase()}</span>
                      </>
                    ) : (
                      <>
                        <CheckCircle2 className="w-4 h-4 text-[#059669]" />
                        <span>Benign Flow</span>
                      </>
                    )}
                  </span>
                  <span className="text-xs font-mono font-bold px-2 py-0.5 rounded-full bg-white border border-current/20">
                    {(prediction.attack_probability * 100).toFixed(1)}%
                  </span>
                </div>
                {prediction.model_disagreement && (
                  <p className="text-[11px] font-bold text-[#92400E] mt-1.5">
                    Binary Ensemble ({(prediction.attack_probability * 100).toFixed(1)}% vs thr {thrPct}):{' '}
                    <strong>{prediction.is_attack ? 'ATTACK' : 'BENIGN'}</strong> · 6-Class ({prediction.multiclass_model}):{' '}
                    <strong>{prediction.predicted_category.toUpperCase()}</strong>
                  </p>
                )}
                <p className="text-[11px] font-mono text-[#57534E] mt-1">
                  Thr: {thrPct} · 6-Class: {prediction.multiclass_model} · {prediction.feature_scope}
                </p>
              </div>

              {prediction.ensemble_votes && (
                <div className="p-3 rounded-xl bg-[#FAF8F5] border border-[#E7E2D8] space-y-1.5">
                  <p className="text-[11px] font-bold uppercase text-[#57534E]">Individual Model Votes (thr {thrPct})</p>
                  <div className="grid grid-cols-2 gap-1.5 text-[11px] font-mono">
                    {Object.entries(prediction.ensemble_votes).map(([m, p]) => {
                      const thr = prediction.binary_threshold ?? 0.5;
                      return (
                        <div key={m} className="flex items-center justify-between px-2 py-1 rounded bg-white border border-[#E7E2D8]">
                          <span className="text-[#57534E]">{m.replace('_NeuralNet', '')}</span>
                          <span className={`font-bold ${p >= thr ? 'text-[#E11D48]' : 'text-[#059669]'}`}>{(p * 100).toFixed(1)}%</span>
                        </div>
                      );
                    })}
                  </div>
                </div>
              )}

              <div className="space-y-1.5">
                <p className="text-[11px] font-bold uppercase text-[#57534E]">6-Class Probabilities</p>
                {Object.entries(prediction.class_probabilities || {})
                  .sort((a, b) => b[1] - a[1])
                  .map(([cls, prob]) => (
                    <div key={cls} className="space-y-0.5">
                      <div className="flex items-center justify-between text-xs font-mono">
                        <span className={`px-1.5 py-0.5 rounded border text-[10px] font-bold uppercase ${CATEGORY_COLORS[cls] || 'bg-[#F5F1EB]'}`}>{cls}</span>
                        <span className="font-bold text-[#1C1917]">{(prob * 100).toFixed(1)}%</span>
                      </div>
                      <div className="w-full h-1.5 bg-[#EAE5DA] rounded-full overflow-hidden">
                        <div className="h-full bg-[#0F766E] rounded-full" style={{ width: `${Math.min(100, prob * 100)}%` }} />
                      </div>
                    </div>
                  ))}
              </div>

              {prediction.recommended_xapp && (
                <div className="p-3.5 rounded-xl bg-[#FAF8F5] border border-[#DDD5C7] space-y-2">
                  <div className="flex items-center justify-between gap-2">
                    <span className="inline-flex items-center gap-1.5 text-xs font-extrabold text-[#1C1917]">
                      <ShieldCheck className="w-4 h-4 text-[#0F766E]" />
                      <span>{prediction.recommended_xapp.xapp}</span>
                    </span>
                    <span className="text-[10px] font-mono font-bold px-2 py-0.5 rounded bg-[#FFFBEB] text-[#92400E] border border-[#FDE68A]">
                      SIMULATED
                    </span>
                  </div>
                  <p className="text-xs text-[#44403C] font-semibold">{prediction.recommended_xapp.title_en}</p>
                  <p className="text-[10px] text-[#57534E]">
                    No real RAN/NS-3 attached — records simulated policy state in SQLite &amp; Prometheus.
                  </p>
                  <div className="flex flex-wrap gap-2">
                    <button
                      type="button"
                      disabled={xappBusy}
                      onClick={() => executeSecurityXapp(
                        prediction.model_disagreement ? 'review_disagreement' : prediction.predicted_category,
                        'APPLY',
                        selectedPresetId || 'manual',
                        prediction.attack_probability,
                        prediction.model_disagreement
                      )}
                      className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-[#0F766E] hover:bg-[#115E59] text-white text-[11px] font-bold cursor-pointer disabled:opacity-50"
                    >
                      <Zap className="w-3 h-3" />
                      <span>Apply Simulated Policy</span>
                    </button>
                    <button
                      type="button"
                      disabled={xappBusy}
                      onClick={() => executeSecurityXapp(
                        prediction.model_disagreement ? 'review_disagreement' : prediction.predicted_category,
                        'ROLLBACK',
                        selectedPresetId || 'manual',
                        prediction.attack_probability,
                        prediction.model_disagreement
                      )}
                      className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg border border-[#DDD5C7] bg-white hover:bg-[#F2ECE1] text-[#1C1917] text-[11px] font-bold cursor-pointer disabled:opacity-50"
                    >
                      <RotateCcw className="w-3 h-3" />
                      <span>Rollback</span>
                    </button>
                  </div>
                  {xappMsg && (
                    <p className={`text-[10px] font-mono ${xappMsg.ok ? 'text-[#065F46]' : 'text-[#9F1239]'}`}>{xappMsg.text}</p>
                  )}
                </div>
              )}
            </div>

            <div className="lg:col-span-7 rounded-xl border border-[#E7E2D8] bg-[#FAF8F5]/50 p-4">
              <p className="text-xs font-bold text-[#1C1917] flex items-center gap-1.5 mb-2">
                <Sparkles className="w-3.5 h-3.5 text-[#0F766E]" />
                <span>{predicting ? 'Computing attributions...' : prediction.explanation_method || 'Ensemble Feature Attribution'}</span>
              </p>
              <ResponsiveContainer width="100%" height={240}>
                <BarChart data={prediction.shap_drivers || []} layout="vertical" margin={{ top: 5, right: 20, left: 10, bottom: 5 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#EAE5DA" horizontal={false} />
                  <XAxis type="number" tick={{ fontSize: 10, fill: '#57534E' }} unit="%" />
                  <YAxis type="category" dataKey="feature" width={135} tick={{ fontSize: 10, fill: '#57534E' }} />
                  <Tooltip
                    formatter={(v, _n, item) => {
                      const pm = item?.payload?.per_model_pct || {};
                      const detail = Object.entries(pm).map(([k, val]) => `${k.replace('_NeuralNet', '')}:${val > 0 ? '+' : ''}${val}%`).join(', ');
                      return [`${Number(v).toFixed(1)}%${detail ? ` (${detail})` : ''}`, 'Attribution'];
                    }}
                    contentStyle={{ borderRadius: 10, fontSize: 11 }}
                  />
                  <Bar dataKey="percentage" radius={[0, 4, 4, 0]} barSize={14}>
                    {(prediction.shap_drivers || []).map((entry, idx) => (
                      <Cell key={idx} fill={entry.direction === 'increases_risk' ? '#E11D48' : '#059669'} />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>
        )}
      </section>

      {/* Live 5G RF/MAC Stream Viewer — DUAL Y-AXIS + Category Badges */}
      <section className="rounded-2xl border border-[#E7E2D8] bg-white p-6 shadow-cream-sm space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#EAE5DA] pb-3">
          <div className="flex items-center gap-2">
            <Activity className="w-4 h-4 text-[#0F766E]" />
            <div>
              <h3 className="text-sm font-extrabold text-[#1C1917]">Measured 5G RF/MAC 1s Stream (Lower_Layer_Data.db)</h3>
              <div className="flex flex-wrap items-center gap-1.5 mt-0.5 text-xs text-[#57534E]">
                <span>
                  Rows {rfData.total ? rfOffset + 1 : 0}–{Math.min(rfOffset + (rfData.rows?.length || 0), rfData.total || 0)} of {(rfData.total || 0).toLocaleString()}
                </span>
                {Object.entries(windowCatCounts).map(([cat, cnt]) => (
                  <span key={cat} className={`px-1.5 py-0.5 rounded border text-[10px] font-mono font-bold ${CATEGORY_COLORS[cat] || 'bg-[#F5F1EB] border-[#DDD5C7]'}`}>
                    {cat}: {cnt}
                  </span>
                ))}
              </div>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <select
              value={rfCategory}
              onChange={(e) => { setRfCategory(e.target.value); setRfOffset(0); }}
              aria-label="Filter 5G RF category"
              className="px-2.5 py-1.5 rounded-lg border border-[#DDD5C7] bg-[#FAF8F5] text-xs font-mono font-bold text-[#0F766E]"
            >
              <option value="all">All Categories</option>
              {(rfData.categories || []).map((c) => (
                <option key={c} value={c}>{c}</option>
              ))}
            </select>
            <button type="button" onClick={() => setRfOffset((p) => Math.max(0, p - 60))} disabled={rfOffset === 0} className="p-1.5 rounded-lg border border-[#DDD5C7] bg-[#FAF8F5] hover:bg-[#F2ECE1] disabled:opacity-40 cursor-pointer" aria-label="Previous 60 rows">
              <ChevronLeft className="w-4 h-4" />
            </button>
            <button
              type="button"
              onClick={() => setPlaying((v) => !v)}
              className={`inline-flex items-center gap-1 px-3 py-1.5 rounded-lg text-xs font-bold border cursor-pointer ${
                playing ? 'bg-[#FFF1F2] text-[#9F1239] border-[#FECDD3]' : 'bg-[#E6F4F1] text-[#0F766E] border-[#BCE3DB]'
              }`}
            >
              {playing ? <Pause className="w-3.5 h-3.5" /> : <Play className="w-3.5 h-3.5" />}
              <span>{playing ? 'Pause' : 'Auto-Play'}</span>
            </button>
            <button type="button" onClick={() => setRfOffset((p) => (p + 60 < (rfData.total || 0) ? p + 60 : 0))} className="p-1.5 rounded-lg border border-[#DDD5C7] bg-[#FAF8F5] hover:bg-[#F2ECE1] cursor-pointer" aria-label="Next 60 rows">
              <ChevronRight className="w-4 h-4" />
            </button>
          </div>
        </div>

        {rfError ? (
          <div className="p-4 rounded-xl bg-[#FFF1F2] border border-[#FECDD3] text-xs text-[#9F1239] font-mono">{rfError}</div>
        ) : (
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            <div className="rounded-xl border border-[#E7E2D8] bg-[#FAF8F5]/50 p-4">
              <p className="text-xs font-bold text-[#1C1917] mb-2">SINR (dB, left) &amp; RSRP (dBm, right) — Dual Axis</p>
              <ResponsiveContainer width="100%" height={200}>
                <LineChart data={chartRows} margin={{ top: 5, right: 10, left: -12, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#EAE5DA" />
                  <XAxis dataKey="t" tick={{ fontSize: 10, fill: '#57534E' }} />
                  <YAxis yAxisId="sinr" tick={{ fontSize: 10, fill: '#0F766E' }} />
                  <YAxis yAxisId="rsrp" orientation="right" tick={{ fontSize: 10, fill: '#D97706' }} />
                  <Tooltip contentStyle={{ backgroundColor: '#fff', borderColor: '#E7E2D8', borderRadius: 10, fontSize: 11 }} />
                  <Legend wrapperStyle={{ fontSize: 11 }} />
                  <Line yAxisId="sinr" type="monotone" dataKey="sinr" name="SINR (dB)" stroke="#0F766E" dot={false} strokeWidth={2} isAnimationActive={false} />
                  <Line yAxisId="rsrp" type="monotone" dataKey="rsrp" name="RSRP (dBm)" stroke="#D97706" dot={false} strokeWidth={2} isAnimationActive={false} />
                </LineChart>
              </ResponsiveContainer>
            </div>
            <div className="rounded-xl border border-[#E7E2D8] bg-[#FAF8F5]/50 p-4">
              <p className="text-xs font-bold text-[#1C1917] mb-2">DL / UL Block Error Rate (BLER %)</p>
              <ResponsiveContainer width="100%" height={200}>
                <LineChart data={chartRows} margin={{ top: 5, right: 10, left: -15, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#EAE5DA" />
                  <XAxis dataKey="t" tick={{ fontSize: 10, fill: '#57534E' }} />
                  <YAxis tick={{ fontSize: 10, fill: '#57534E' }} unit="%" />
                  <Tooltip contentStyle={{ backgroundColor: '#fff', borderColor: '#E7E2D8', borderRadius: 10, fontSize: 11 }} />
                  <Legend wrapperStyle={{ fontSize: 11 }} />
                  <Line type="monotone" dataKey="dlBler" name="DL BLER %" stroke="#E11D48" dot={false} strokeWidth={2} isAnimationActive={false} />
                  <Line type="monotone" dataKey="ulBler" name="UL BLER %" stroke="#7C3AED" dot={false} strokeWidth={2} isAnimationActive={false} />
                </LineChart>
              </ResponsiveContainer>
            </div>
          </div>
        )}
      </section>

      {/* Short-Horizon Forecasting (Chronological Primary) & 53-Day Drift (incl. Benign-only KS) */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        <section className="rounded-2xl border border-[#E7E2D8] bg-white p-5 shadow-cream-sm space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#EAE5DA] pb-2.5">
            <h3 className="text-sm font-extrabold text-[#1C1917] flex items-center gap-2">
              <TrendingUp className="w-4 h-4 text-[#0F766E]" />
              <span>Short-Horizon Forecast (Exact +10s/+30s/+60s)</span>
            </h3>
            <div className="flex items-center gap-1 text-[10px] font-mono">
              <button
                type="button"
                onClick={() => setForecastSplit('chrono')}
                className={`px-2 py-0.5 rounded border cursor-pointer ${forecastSplit === 'chrono' ? 'bg-[#0F766E] text-white border-[#0F766E]' : 'bg-[#FAF8F5] text-[#57534E] border-[#DDD5C7]'}`}
              >
                Chrono Days
              </button>
              <button
                type="button"
                onClick={() => setForecastSplit('group')}
                className={`px-2 py-0.5 rounded border cursor-pointer ${forecastSplit === 'group' ? 'bg-[#0F766E] text-white border-[#0F766E]' : 'bg-[#FAF8F5] text-[#57534E] border-[#DDD5C7]'}`}
              >
                seg_id Group
              </button>
            </div>
          </div>
          <p className="text-[11px] text-[#57534E]">
            {forecastSplit === 'chrono' ? 'Primary strict chronological day split' : 'Secondary shuffled seg_id group split'} · exact <code className="font-mono">Δt == h</code>. Winners (MAE):{' '}
            {Object.entries(winCounts).map(([k, v]) => `${k}=${v}`).join(', ') || '—'}
          </p>
          <div className="overflow-x-auto max-h-72">
            <table className="w-full text-left text-[11px] font-mono">
              <thead>
                <tr className="border-b border-[#EAE5DA] text-[#57534E]">
                  <th className="py-1.5">H</th>
                  <th className="py-1.5">KPI</th>
                  <th className="py-1.5">m5</th>
                  <th className="py-1.5">RidgeR</th>
                  <th className="py-1.5">XGBR</th>
                  <th className="py-1.5">XGB</th>
                  <th className="py-1.5">Best</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#F5F1EB]">
                {Object.entries(forecastObj).flatMap(([hKey, kpis]) =>
                  Object.entries(kpis).map(([kpi, m]) => (
                    <tr key={`${hKey}-${kpi}`}>
                      <td className="py-1 font-bold text-[#0F766E]">{hKey}</td>
                      <td className="py-1 text-[#1C1917]">{kpi}</td>
                      <td className={`py-1 ${m.best_mae === 'mean5' ? 'font-bold text-[#059669]' : 'text-[#57534E]'}`}>{m.mean5?.mae?.toFixed(3) ?? '—'}</td>
                      <td className={`py-1 ${m.best_mae === 'ridge_residual' ? 'font-bold text-[#059669]' : 'text-[#57534E]'}`}>{m.ridge_residual?.mae?.toFixed(3) ?? '—'}</td>
                      <td className={`py-1 ${m.best_mae === 'xgb_residual' ? 'font-bold text-[#059669]' : 'text-[#57534E]'}`}>{m.xgb_residual?.mae?.toFixed(3) ?? '—'}</td>
                      <td className={`py-1 ${m.best_mae === 'xgboost' ? 'font-bold text-[#059669]' : 'text-[#57534E]'}`}>{m.xgboost?.mae?.toFixed(3) ?? '—'}</td>
                      <td className="py-1 font-bold text-[#0F766E]">{m.best_mae || '—'}</td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </section>

        <section className="rounded-2xl border border-[#E7E2D8] bg-white p-5 shadow-cream-sm space-y-3">
          <div className="flex items-center justify-between border-b border-[#EAE5DA] pb-2.5">
            <h3 className="text-sm font-extrabold text-[#1C1917] flex items-center gap-2">
              <Database className="w-4 h-4 text-[#0284C7]" />
              <span>Real 53-Day RF Drift (All vs Benign-Only KS)</span>
            </h3>
            <span className="text-[11px] font-mono text-[#57534E]">KS≥0.15, p&lt;0.01</span>
          </div>
          <p className="text-[11px] text-[#57534E]">
            Isolates true RF channel drift from attacks using <strong>Benign-only</strong> days vs {horizonDrift?.drift_53d?.reference_day || '2025-05-09'} baseline.
          </p>
          <div className="overflow-x-auto max-h-72">
            <table className="w-full text-left text-[11px] font-mono">
              <thead>
                <tr className="border-b border-[#EAE5DA] text-[#57534E]">
                  <th className="py-1.5">Day</th>
                  <th className="py-1.5">All</th>
                  <th className="py-1.5">Benign</th>
                  <th className="py-1.5">SINR KS(B)</th>
                  <th className="py-1.5">RSRP KS(B)</th>
                  <th className="py-1.5">SINR</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#F5F1EB]">
                {driftDays.map((d) => {
                  const bKs = d.ks_vs_ref_benign_only || {};
                  return (
                    <tr key={d.day}>
                      <td className="py-1 font-bold text-[#1C1917]">{d.day}</td>
                      <td className={`py-1 font-bold ${d.drifted_features_all >= 6 ? 'text-[#E11D48]' : d.drifted_features_all > 0 ? 'text-[#D97706]' : 'text-[#059669]'}`}>
                        {d.drifted_features_all}/{d.total_features}
                      </td>
                      <td className="py-1 text-[#57534E]">
                        {d.drifted_features_benign_only != null ? `${d.drifted_features_benign_only}/${d.total_features}` : '—'}
                      </td>
                      <td className="py-1">{bKs.sinr != null ? bKs.sinr.toFixed(3) : '—'}</td>
                      <td className="py-1">{bKs.rsrp != null ? bKs.rsrp.toFixed(3) : '—'}</td>
                      <td className="py-1">{d.medians_all.sinr.toFixed(1)}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </section>
      </div>

      {/* Live 5G Kafka Stream Feed & Simulated Security xApp History */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        <section className="rounded-2xl border border-[#E7E2D8] bg-white p-5 shadow-cream-sm space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#EAE5DA] pb-2.5">
            <h3 className="text-sm font-extrabold text-[#1C1917] flex items-center gap-2">
              <Radio className="w-4 h-4 text-[#0F766E]" />
              <span>Live 5G Kafka Flow Stream</span>
            </h3>
            <span className="text-[11px] font-mono text-[#57534E]">
              {streamData.total_persisted.toLocaleString()} persisted · match {streamData.window_multiclass_match || '—'}
            </span>
          </div>
          {streamData.events.length === 0 ? (
            <p className="text-xs text-[#57534E] py-4">No Kafka-streamed 5G flows ingested yet (run oran5g_replay.py).</p>
          ) : (
            <div className="overflow-x-auto max-h-64">
              <table className="w-full text-left text-[11px] font-mono">
                <thead>
                  <tr className="border-b border-[#EAE5DA] text-[#57534E]">
                    <th className="py-1">True</th>
                    <th className="py-1">Pred</th>
                    <th className="py-1">Prob</th>
                    <th className="py-1">Verdict</th>
                    <th className="py-1">xApp</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#F5F1EB]">
                  {streamData.events.map((e, i) => (
                    <tr key={e.flow_ref || i}>
                      <td className="py-1 text-[#57534E]">{e.ground_truth_category || '—'}</td>
                      <td className="py-1 font-bold text-[#1C1917]">{e.predicted_category}</td>
                      <td className="py-1">{(Number(e.attack_probability || 0) * 100).toFixed(1)}%</td>
                      <td className={`py-1 font-bold ${e.verdict === 'attack' ? 'text-[#E11D48]' : e.verdict === 'review_disagreement' ? 'text-[#D97706]' : 'text-[#059669]'}`}>
                        {e.verdict === 'review_disagreement' ? 'review' : e.verdict}
                      </td>
                      <td className="py-1 text-[#0F766E]">{e.recommended_xapp ? e.recommended_xapp.replace('-xApp', '') : '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>

        <section className="rounded-2xl border border-[#E7E2D8] bg-white p-5 shadow-cream-sm space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#EAE5DA] pb-2.5">
            <h3 className="text-sm font-extrabold text-[#1C1917] flex items-center gap-2">
              <ShieldCheck className="w-4 h-4 text-[#0284C7]" />
              <span>Simulated Security xApp Log</span>
            </h3>
            <span className="text-[10px] font-mono font-bold px-2 py-0.5 rounded bg-[#FFFBEB] text-[#92400E] border border-[#FDE68A]">
              {xappHistory.total} actions · NO REAL RAN
            </span>
          </div>
          {xappHistory.actions.length === 0 ? (
            <p className="text-xs text-[#57534E] py-4">No simulated 5G Security xApp actions executed yet.</p>
          ) : (
            <div className="overflow-x-auto max-h-64">
              <table className="w-full text-left text-[11px] font-mono">
                <thead>
                  <tr className="border-b border-[#EAE5DA] text-[#57534E]">
                    <th className="py-1">Attack</th>
                    <th className="py-1">xApp</th>
                    <th className="py-1">State</th>
                    <th className="py-1">By</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#F5F1EB]">
                  {xappHistory.actions.map((a, i) => (
                    <tr key={a.action_id || i}>
                      <td className="py-1 font-bold text-[#1C1917]">{a.attack_category}</td>
                      <td className="py-1 text-[#0F766E]">{a.xapp}</td>
                      <td className={`py-1 font-bold ${a.status === 'simulated_active' ? 'text-[#059669]' : 'text-[#57534E]'}`}>
                        {a.status === 'simulated_active' ? 'active (sim)' : 'ended (sim)'}
                      </td>
                      <td className="py-1 text-[#57534E]">{a.actor}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      </div>

      {/* 53-Day Drift-Triggered Adaptation Walk-Forward */}
      {summary?.drift_adaptation?.targets && (
        <section className="rounded-2xl border border-[#E7E2D8] bg-white p-6 shadow-cream-sm space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#EAE5DA] pb-2.5">
            <h3 className="text-sm font-extrabold text-[#1C1917]">
              53-Day Causal Drift-Triggered Adaptation (Exact +{summary.drift_adaptation.horizon_sec}s RF Forecast)
            </h3>
            <span className="text-[11px] font-mono text-[#57534E]">{summary.drift_adaptation.drift_trigger_rule}</span>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs font-mono">
              <thead>
                <tr className="border-b border-[#EAE5DA] text-[#57534E]">
                  <th className="py-2">KPI</th>
                  <th className="py-2">mean5</th>
                  <th className="py-2">Static (raw)</th>
                  <th className="py-2">Periodic (raw)</th>
                  <th className="py-2">Drift-Trig (raw)</th>
                  <th className="py-2">Static (res)</th>
                  <th className="py-2">Drift-Trig (res)</th>
                  <th className="py-2">Retrains (S/P/D)</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#F5F1EB]">
                {Object.entries(summary.drift_adaptation.targets).map(([kpi, d]) => (
                  <tr key={kpi}>
                    <td className="py-1.5 font-bold text-[#1C1917]">{kpi}</td>
                    <td className="py-1.5 font-bold text-[#059669]">{d.mean_mae.mean5.toFixed(4)}</td>
                    <td className="py-1.5 text-[#E11D48]">{d.mean_mae.static_raw.toFixed(4)}</td>
                    <td className="py-1.5">{d.mean_mae.periodic_raw.toFixed(4)}</td>
                    <td className="py-1.5 font-bold text-[#0F766E]">{d.mean_mae.drift_triggered_raw.toFixed(4)}</td>
                    <td className="py-1.5">{d.mean_mae.static_res.toFixed(4)}</td>
                    <td className="py-1.5">{d.mean_mae.drift_triggered_res.toFixed(4)}</td>
                    <td className="py-1.5 text-[#57534E]">
                      {d.retrain_counts.static} / {d.retrain_counts.periodic} / {d.retrain_counts.drift_triggered}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {/* Live +5 / +10 / +15 min Real 5G Radio Forecast */}
      <section className="rounded-2xl border border-[#E7E2D8] bg-white p-6 shadow-cream-sm space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#EAE5DA] pb-2.5">
          <div>
            <h3 className="text-sm font-extrabold text-[#1C1917]">
              Real 5G Radio Forecast (+5 / +10 / +15 min — Live API)
            </h3>
            <p className="text-[11px] text-[#57534E]">
              Rolling averages beat last value in <strong>9/15</strong> cases (all SINR/RSRP/dlMcs). Trained models (ridge/XGBoost) won 0/15; unproven BLER falls back to last value.
            </p>
          </div>
          <div className="flex items-center gap-1 text-[11px] font-mono">
            {[5, 10, 15].map((m) => (
              <button
                key={m}
                type="button"
                onClick={() => setMinHorizon(m)}
                className={`px-3 py-1 rounded-lg border font-bold cursor-pointer ${
                  minHorizon === m ? 'bg-[#0F766E] text-white border-[#0F766E]' : 'bg-[#FAF8F5] text-[#57534E] border-[#DDD5C7]'
                }`}
              >
                +{m} min
              </button>
            ))}
          </div>
        </div>
        {minForecastErr ? (
          <p className="text-xs text-[#9F1239] font-mono">{minForecastErr}</p>
        ) : !minForecast ? (
          <p className="text-xs text-[#57534E]">Loading live +{minHorizon} min forecast...</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs font-mono border-collapse">
              <thead>
                <tr className="border-b border-[#EAE5DA] text-[#57534E]">
                  <th className="py-1.5 px-2.5 whitespace-nowrap">KPI</th>
                  <th className="py-1.5 px-2.5 whitespace-nowrap">Last Real</th>
                  <th className="py-1.5 px-2.5 whitespace-nowrap">+{minHorizon}m Forecast</th>
                  <th className="py-1.5 px-2.5 whitespace-nowrap">Serving Method</th>
                  <th className="py-1.5 px-2.5 whitespace-nowrap">Test MAE (vs last)</th>
                  <th className="py-1.5 px-2.5 whitespace-nowrap">95% CI</th>
                  <th className="py-1.5 px-2.5 whitespace-nowrap">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#F5F1EB]">
                {(minForecast.forecasts || []).map((f) => (
                  <tr key={f.kpi}>
                    <td className="py-1.5 px-2.5 font-bold text-[#1C1917] whitespace-nowrap">{f.kpi}</td>
                    <td className="py-1.5 px-2.5 whitespace-nowrap">{Number(f.last_value).toFixed(3)}</td>
                    <td className="py-1.5 px-2.5 font-bold text-[#0F766E] whitespace-nowrap">{Number(f.forecast_value).toFixed(3)}</td>
                    <td className="py-1.5 px-2.5 text-[#57534E] whitespace-nowrap">{f.serving_method}</td>
                    <td className="py-1.5 px-2.5 whitespace-nowrap">
                      {f.chosen_test_mae != null ? `${Number(f.chosen_test_mae).toFixed(3)} (vs ${Number(f.last_value_test_mae).toFixed(3)})` : '—'}
                    </td>
                    <td className="py-1.5 px-2.5 text-[#57534E] whitespace-nowrap">
                      {Array.isArray(f.ci95) ? `[${Number(f.ci95[0]).toFixed(3)}, ${Number(f.ci95[1]).toFixed(3)}]` : '—'}
                    </td>
                    <td className="py-1.5 px-2.5 whitespace-nowrap">
                      <span className={`px-2 py-0.5 rounded border text-[10px] font-bold ${
                        f.proven_gain ? 'bg-[#ECFDF5] text-[#065F46] border-[#A7F3D0]' : 'bg-[#FFFBEB] text-[#92400E] border-[#FDE68A]'
                      }`}>
                        {f.proven_gain ? 'beats last' : 'not proven'}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {/* Error-Trigger Retraining Benchmark (5G_ERROR_TRIGGER.md) */}
      {summary?.error_trigger?.kpis && (
        <section className="rounded-2xl border border-[#E7E2D8] bg-white p-6 shadow-cream-sm space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#EAE5DA] pb-2.5">
            <h3 className="text-sm font-extrabold text-[#1C1917]">
              5G Error-Triggered Retraining (+{summary.error_trigger.horizon_s}s, {summary.error_trigger.blocks?.test} Test Blocks)
            </h3>
            <span className="text-[11px] font-mono text-[#57534E]">Beats static (3/3), NOT proven vs periodic/drift/mean5</span>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs font-mono">
              <thead>
                <tr className="border-b border-[#EAE5DA] text-[#57534E]">
                  <th className="py-1.5">Policy</th>
                  <th className="py-1.5">SINR MAE (fits)</th>
                  <th className="py-1.5">RSRP MAE (fits)</th>
                  <th className="py-1.5">dlBler MAE (fits)</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#F5F1EB]">
                {Object.keys(summary.error_trigger.kpis.sinr?.policies || {}).map((name) => {
                  const s = summary.error_trigger.kpis.sinr?.policies?.[name];
                  const r = summary.error_trigger.kpis.rsrp?.policies?.[name];
                  const b = summary.error_trigger.kpis.dlBler?.policies?.[name];
                  return (
                    <tr key={name}>
                      <td className="py-1 font-bold text-[#1C1917]">{name}</td>
                      <td className="py-1">{s ? `${Number(s.test_mae).toFixed(4)} (${s.test_trainings})` : '—'}</td>
                      <td className="py-1">{r ? `${Number(r.test_mae).toFixed(4)} (${r.test_trainings})` : '—'}</td>
                      <td className="py-1">{b ? `${Number(b.test_mae).toFixed(4)} (${b.test_trainings})` : '—'}</td>
                    </tr>
                  );
                })}
                <tr className="bg-[#F0FDFA]">
                  <td className="py-1 font-bold text-[#059669]">mean_5s (no model)</td>
                  <td className="py-1 font-bold text-[#059669]">{Number(summary.error_trigger.kpis.sinr?.mean_5s_test_mae ?? 0).toFixed(4)} (0)</td>
                  <td className="py-1 font-bold text-[#059669]">{Number(summary.error_trigger.kpis.rsrp?.mean_5s_test_mae ?? 0).toFixed(4)} (0)</td>
                  <td className="py-1 font-bold text-[#059669]">{Number(summary.error_trigger.kpis.dlBler?.mean_5s_test_mae ?? 0).toFixed(4)} (0)</td>
                </tr>
              </tbody>
            </table>
          </div>
        </section>
      )}

      {/* Real 5G NR SA Software Stack: srsRAN Project + Open5GS + srsUE (ZeroMQ) & 5G-LENA v3.1 */}
      {(() => {
        const srs = ranStack?.srsran_open5gs_zmq || summary?.srsran_open5gs_zmq;
        const lena = ranStack?.fiveg_lena_validation || summary?.fiveg_lena_validation;
        if (!srs && !lena && !ranErr) return null;
        const baseMbps = Number(srs?.baseline?.iperf_mbps);
        const tbfMbps = Number(srs?.after_tc_tbf_1_5mbit?.iperf_mbps);
        const hasThr = Number.isFinite(baseMbps) && baseMbps > 0 && Number.isFinite(tbfMbps);
        const cutPct = hasThr ? (((tbfMbps - baseMbps) / baseMbps) * 100).toFixed(1) : null;
        const tbfWidth = hasThr ? Math.max(2, Math.min(100, (tbfMbps / baseMbps) * 100)) : 0;
        const lenaEntries = lena?.scenarios ? Object.entries(lena.scenarios) : [];
        return (
          <section className="rounded-2xl border border-[#99F6E4] bg-white p-6 shadow-cream-sm space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#EAE5DA] pb-2.5">
              <div>
                <h3 className="text-sm font-extrabold text-[#0F4C46]">
                  5G NR Standalone Software Stack — srsRAN Project + Open5GS + srsUE (ZeroMQ) &amp; 5G-LENA v3.1
                </h3>
                <p className="text-[11px] text-[#57534E]">
                  {srs?.honest_disclosure || 'Software 5G NR protocols over ZeroMQ virtual RF (no physical SDR/tower).'}
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                {onOpenNrStack && (
                  <button
                    type="button"
                    onClick={onOpenNrStack}
                    className="text-[10px] font-mono font-bold px-2.5 py-1 rounded-full bg-[#0F766E] text-white hover:bg-[#115E59] cursor-pointer"
                  >
                    Open Full 5G NR Stack &rarr;
                  </button>
                )}
                <button
                  type="button"
                  onClick={refreshRanStack}
                  disabled={ranRefreshing}
                  className="text-[10px] font-mono font-bold px-2.5 py-1 rounded-full bg-[#F0FDFA] text-[#0F766E] border border-[#99F6E4] hover:bg-[#CCFBF1] disabled:opacity-60 cursor-pointer"
                >
                  {ranRefreshing ? 'Refreshing...' : '↻ Refresh Lab Results'}
                </button>
                <span className="text-[10px] font-mono font-bold px-2.5 py-1 rounded-full bg-[#0F4C46] text-white">
                  VIRTUAL RF · 5G SA
                </span>
              </div>
            </div>

            {ranErr && (
              <p className="text-xs font-mono text-[#9F1239] bg-[#FFF1F2] border border-[#FECDD3] rounded-lg px-3 py-2">
                {ranErr}
              </p>
            )}

            {srs && (
              <div className="space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2 text-[11px] font-mono">
                    <span className={`px-2 py-0.5 rounded-full font-bold border ${srs.ngap_connected ? 'bg-[#ECFDF5] text-[#065F46] border-[#A7F3D0]' : 'bg-[#FFF1F2] text-[#9F1239] border-[#FECDD3]'}`}>
                      NGAP: {srs.ngap_connected ? 'CONNECTED' : 'DOWN'}
                    </span>
                    <span className={`px-2 py-0.5 rounded-full font-bold border ${srs.rrc_connected ? 'bg-[#ECFDF5] text-[#065F46] border-[#A7F3D0]' : 'bg-[#FFF1F2] text-[#9F1239] border-[#FECDD3]'}`}>
                      RRC: {srs.rrc_connected ? 'CONNECTED' : 'DOWN'}
                    </span>
                    <span className="px-2 py-0.5 rounded-full font-bold bg-[#F0FDFA] text-[#0F766E] border border-[#99F6E4]">
                      PDU IP: {srs.pdu_session_ip || '—'}
                    </span>
                    <span className="text-[#57534E]">{srs.rf_profile}</span>
                  </div>
                  {srs.generated_at && (
                    <span className="text-[10px] font-mono text-[#78716C]">
                      Last run: {String(srs.generated_at).replace('T', ' ').slice(0, 19)} UTC
                    </span>
                  )}
                </div>

                <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 text-xs font-mono">
                  <div className="overflow-x-auto">
                    <table className="w-full text-left">
                      <thead>
                        <tr className="border-b border-[#EAE5DA] text-[#57534E]">
                          <th className="py-1.5 pr-2">GTP-U Tunnel Phase</th>
                          <th className="py-1.5 pr-2">Ping Loss</th>
                          <th className="py-1.5 pr-2">Avg RTT</th>
                          <th className="py-1.5">DL iperf3 -R</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-[#F5F1EB]">
                        <tr>
                          <td className="py-1.5 pr-2 font-bold text-[#1C1917]">Baseline (unthrottled)</td>
                          <td className="py-1.5 pr-2">{srs.baseline?.ping?.loss_pct ?? '—'}%</td>
                          <td className="py-1.5 pr-2">{srs.baseline?.ping?.rtt_avg_ms ?? '—'} ms</td>
                          <td className="py-1.5 font-bold text-[#0F4C46]">{srs.baseline?.iperf_mbps ?? '—'} Mbps</td>
                        </tr>
                        <tr className="bg-[#F0FDFA]">
                          <td className="py-1.5 pr-2 font-bold text-[#0F4C46]">After tc tbf 1.5mbit (ogstun)</td>
                          <td className="py-1.5 pr-2">{srs.after_tc_tbf_1_5mbit?.ping?.loss_pct ?? '—'}%</td>
                          <td className="py-1.5 pr-2">{srs.after_tc_tbf_1_5mbit?.ping?.rtt_avg_ms ?? '—'} ms</td>
                          <td className="py-1.5 font-bold text-[#0F766E]">
                            {srs.after_tc_tbf_1_5mbit?.iperf_mbps ?? '—'} Mbps {cutPct !== null ? `(${cutPct}%)` : ''}
                          </td>
                        </tr>
                      </tbody>
                    </table>
                  </div>

                  {hasThr && (
                    <div className="rounded-xl border border-[#EAE5DA] bg-[#FAF8F5] p-3 space-y-2 flex flex-col justify-center">
                      <div className="space-y-1">
                        <div className="flex justify-between text-[11px]">
                          <span className="font-sans font-bold text-[#1C1917]">Baseline DL (unthrottled)</span>
                          <span className="font-bold text-[#0F4C46]">{baseMbps.toFixed(2)} Mbps</span>
                        </div>
                        <div className="w-full h-3 rounded-full bg-[#E7E2D8] overflow-hidden">
                          <div className="h-full bg-[#0F4C46] rounded-full" style={{ width: '100%' }} />
                        </div>
                      </div>
                      <div className="space-y-1">
                        <div className="flex justify-between text-[11px]">
                          <span className="font-sans font-bold text-[#0F766E]">Mitigated DL (tc tbf 1.5mbit)</span>
                          <span className="font-bold text-[#0F766E]">{tbfMbps.toFixed(3)} Mbps ({cutPct}%)</span>
                        </div>
                        <div className="w-full h-3 rounded-full bg-[#E7E2D8] overflow-hidden">
                          <div className="h-full bg-[#14B8A6] rounded-full" style={{ width: `${tbfWidth}%` }} />
                        </div>
                      </div>
                    </div>
                  )}
                </div>

                <div className="rounded-lg bg-[#FAF8F5] border border-[#E7E2D8] px-3 py-2 flex flex-wrap items-center justify-between gap-2 text-[10px]">
                  <span className="text-[#57534E]">
                    Re-run on host CLI (<code>docker.sock</code> is intentionally not mounted in <code>oran-fastapi</code>):
                  </span>
                  <code className="font-mono font-bold text-[#0F4C46] select-all">
                    {ranStack?.rerun_commands?.srsran_open5gs_zmq || 'python evaluation/srsran_open5gs_zmq/run_srsran_stack.py'}
                  </code>
                </div>
              </div>
            )}

            {lenaEntries.length > 0 && (
              <div className="pt-3 border-t border-[#EAE5DA] space-y-2 text-xs font-mono">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <p className="font-sans font-bold text-[#1C1917]">
                    5G-LENA v3.1 (ns-3.42 · {lena.radio_config || 'Band n78, 3.5 GHz, 20 MHz, μ=1'} · {lena.seeds?.length || 10} seeds)
                  </p>
                  {lena.generated_at && (
                    <span className="text-[10px] text-[#78716C]">
                      Last run: {String(lena.generated_at).replace('T', ' ').slice(0, 19)} UTC
                    </span>
                  )}
                </div>
                <div className="overflow-x-auto">
                  <table className="w-full text-left">
                    <thead>
                      <tr className="border-b border-[#EAE5DA] text-[#57534E]">
                        <th className="py-1 pr-2">Scenario</th>
                        <th className="py-1 pr-2">Dist / Tx</th>
                        <th className="py-1 pr-2">Thr (Mbps)</th>
                        <th className="py-1 pr-2">Loss (%)</th>
                        <th className="py-1 pr-2">Delay mean ± SD [95% CI]</th>
                        <th className="py-1">Attacker</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[#F5F1EB]">
                      {lenaEntries.map(([name, sc]) => {
                        const hl = name === 'nr_ddos_mitigated_tbf' || name === 'nr_cell_edge_boosted';
                        const warn = name === 'nr_extreme_edge_boosted';
                        return (
                          <tr key={name} className={hl ? 'bg-[#F0FDFA]' : warn ? 'bg-[#FFFBEB]' : ''}>
                            <td className="py-1 pr-2 font-bold text-[#1C1917]">{name}</td>
                            <td className="py-1 pr-2">{sc.ue_dist_m}m / {sc.tx_power_dbm}dBm</td>
                            <td className="py-1 pr-2">{sc.throughput_mbps?.mean?.toFixed(3)}</td>
                            <td className="py-1 pr-2">{sc.loss_pct?.mean?.toFixed(2)}%</td>
                            <td className="py-1 pr-2">
                              {sc.delay_ms?.mean?.toFixed(2)} ± {sc.delay_ms?.sd?.toFixed(2)} ms{' '}
                              <span className="text-[#57534E]">
                                [{sc.delay_ms?.ci95?.[0]?.toFixed(1)}, {sc.delay_ms?.ci95?.[1]?.toFixed(1)}]
                              </span>
                            </td>
                            <td className="py-1">{sc.attacker_mbps?.mean?.toFixed(3)}</td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              </div>
            )}
          </section>
        );
      })()}

      {/* Independent ns-3.41 Validation (NOT ran_simulator.py) */}
      {summary?.ns3_validation?.ddos_mitigation?.summary && (
        <section className="rounded-2xl border border-[#E7E2D8] bg-white p-6 shadow-cream-sm space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#EAE5DA] pb-2.5">
            <div>
              <h3 className="text-sm font-extrabold text-[#1C1917]">
                Independent ns-3.41 Network Validation (Separate from ran_simulator.py)
              </h3>
              <p className="text-[11px] text-[#57534E]">
                Official {summary.ns3_validation.simulator} physics/MAC/queueing ({summary.ns3_validation.seeds?.length || 5} seeds). Still simulation (not commercial gNB hardware).
              </p>
            </div>
            <span className="text-[10px] font-mono font-bold px-2.5 py-1 rounded-full bg-[#ECFDF5] text-[#065F46] border border-[#A7F3D0]">
              INDEPENDENT PHYSICS
            </span>
          </div>
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 text-xs font-mono">
            <div className="overflow-x-auto">
              <p className="font-sans font-bold text-[#1C1917] mb-1.5">DDoS Mitigation (TbfQueueDisc 1.5 Mbps cap)</p>
              <table className="w-full text-left">
                <thead>
                  <tr className="border-b border-[#EAE5DA] text-[#57534E]">
                    <th className="py-1">Mode</th>
                    <th className="py-1">Benign Delay</th>
                    <th className="py-1">Attacker Mbps</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#F5F1EB]">
                  {Object.entries(summary.ns3_validation.ddos_mitigation.summary).map(([m, s]) => (
                    <tr key={m} className={m === 'ddos_mitigated_tbf' ? 'bg-[#F0FDFA]' : ''}>
                      <td className="py-1 font-bold text-[#1C1917]">{m}</td>
                      <td className="py-1">{s.benign_mean_delay_ms.mean.toFixed(2)} ms</td>
                      <td className="py-1">{s.attacker_throughput_mbps.mean.toFixed(3)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="overflow-x-auto">
              <p className="font-sans font-bold text-[#1C1917] mb-1.5">LTE/EPC Coverage +6 dB Power Boost</p>
              <table className="w-full text-left">
                <thead>
                  <tr className="border-b border-[#EAE5DA] text-[#57534E]">
                    <th className="py-1">Mode (dist / Tx)</th>
                    <th className="py-1">DL Mbps</th>
                    <th className="py-1">Loss / Delay</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#F5F1EB]">
                  {Object.entries(summary.ns3_validation.ran_power_boost.summary).map(([m, s]) => (
                    <tr key={m} className={m === 'mitigated_power_boost' ? 'bg-[#F0FDFA]' : ''}>
                      <td className="py-1 font-bold text-[#1C1917]">{m} ({s.distance_m}m / {s.enb_tx_power_dbm}dBm)</td>
                      <td className="py-1">{s.dl_throughput_mbps.mean.toFixed(3)}</td>
                      <td className="py-1">{s.dl_packet_loss_pct.mean.toFixed(1)}% / {s.dl_mean_delay_ms.mean.toFixed(1)} ms</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
          {summary.ns3_validation.stochastic_ddos_mitigation?.summary && (
            <div className="pt-3 border-t border-[#EAE5DA] space-y-3 text-xs font-mono">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="font-sans font-bold text-[#1C1917]">
                  Stochastic 10-Seed Mode (Bursty On/Off, 2 UEs, ±35 m jitter, σ=3.5 dB shadow fading)
                </p>
                {summary.ns3_validation.closed_loop_ml_coupling && (
                  <span className="px-2 py-0.5 rounded bg-[#F0FDFA] text-[#0F766E] border border-[#99F6E4] text-[10px] font-bold">
                    Closed-loop v3: {summary.ns3_validation.closed_loop_ml_coupling.expected_benign_mean_delay_ms.toFixed(2)} ms
                    {' '}(no def: {summary.ns3_validation.closed_loop_ml_coupling.no_defense_ddos_delay_ms.toFixed(2)} ms)
                  </span>
                )}
              </div>
              <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
                <div className="overflow-x-auto">
                  <table className="w-full text-left">
                    <thead>
                      <tr className="border-b border-[#EAE5DA] text-[#57534E]">
                        <th className="py-1 pr-2">DDoS Mode (10 seeds)</th>
                        <th className="py-1 pr-2">Delay mean ± SD</th>
                        <th className="py-1">95% CI</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[#F5F1EB]">
                      {Object.entries(summary.ns3_validation.stochastic_ddos_mitigation.summary).map(([m, s]) => (
                        <tr key={m} className={m === 'false_positive_benign_tbf' ? 'bg-[#FFFBEB]' : m === 'ddos_mitigated_tbf' ? 'bg-[#F0FDFA]' : ''}>
                          <td className="py-1 pr-2 font-bold text-[#1C1917]">{m}</td>
                          <td className="py-1 pr-2">{s.benign_mean_delay_ms.mean.toFixed(2)} ± {s.benign_mean_delay_ms.sd.toFixed(2)} ms</td>
                          <td className="py-1 text-[#57534E]">[{s.benign_mean_delay_ms.ci95[0].toFixed(2)}, {s.benign_mean_delay_ms.ci95[1].toFixed(2)}]</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <div className="overflow-x-auto">
                  <table className="w-full text-left">
                    <thead>
                      <tr className="border-b border-[#EAE5DA] text-[#57534E]">
                        <th className="py-1 pr-2">LTE/EPC (2 UEs + fading)</th>
                        <th className="py-1 pr-2">Loss mean ± SD</th>
                        <th className="py-1">Delay ms</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[#F5F1EB]">
                      {Object.entries(summary.ns3_validation.stochastic_ran_power_boost?.summary || {}).map(([m, s]) => (
                        <tr key={m} className={m === 'mitigated_power_boost' ? 'bg-[#F0FDFA]' : ''}>
                          <td className="py-1 pr-2 font-bold text-[#1C1917]">{m}</td>
                          <td className="py-1 pr-2">{s.dl_packet_loss_pct.mean.toFixed(1)}% ± {s.dl_packet_loss_pct.sd.toFixed(1)}%</td>
                          <td className="py-1">{s.dl_mean_delay_ms.mean.toFixed(1)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
              {summary.ns3_validation.closed_loop_ml_coupling?.confusion_matrix && (
                <p className="font-sans text-[11px] text-[#57534E]">
                  Live <span className="font-mono">oran-fastapi v3</span> closed-loop on 100 DDoS + 100 Benign held-out flows:{' '}
                  <span className="font-mono">
                    TP={summary.ns3_validation.closed_loop_ml_coupling.confusion_matrix.tp},{' '}
                    FN={summary.ns3_validation.closed_loop_ml_coupling.confusion_matrix.fn},{' '}
                    FP={summary.ns3_validation.closed_loop_ml_coupling.confusion_matrix.fp},{' '}
                    TN={summary.ns3_validation.closed_loop_ml_coupling.confusion_matrix.tn}
                  </span>{' '}
                  · Oracle delay: {summary.ns3_validation.closed_loop_ml_coupling.oracle_perfect_delay_ms.toFixed(2)} ms ·
                  False-positive TBF throttling penalizes benign delay sharply (shown in amber row).
                </p>
              )}
            </div>
          )}
        </section>
      )}

      {/* Academic Rigor Suite (5G_ACADEMIC_RIGOR.md) */}
      {summary?.academic_rigor?.paired_significance_vs_ensemble && (
        <section className="rounded-2xl border border-[#E7E2D8] bg-white p-6 shadow-cream-sm space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#EAE5DA] pb-2.5">
            <div>
              <h3 className="text-sm font-extrabold text-[#1C1917]">
                Academic Rigor Suite (4-Way Split · 3 Seeds · 1.72M Curve · XAI &amp; Evasion)
              </h3>
              <p className="text-[11px] text-[#57534E]">
                Global {summary.academic_rigor.full_1_72m_learning_curve?.total_rows?.toLocaleString()} rows ·{' '}
                {summary.academic_rigor.full_1_72m_learning_curve?.distinct_patterns?.toLocaleString()} distinct patterns ·{' '}
                {summary.academic_rigor.full_1_72m_learning_curve?.collision_rows?.toLocaleString()} label-collision rows (
                {((summary.academic_rigor.full_1_72m_learning_curve?.collision_share || 0) * 100).toFixed(1)}%).
              </p>
            </div>
            <span className="text-[10px] font-mono font-bold px-2.5 py-1 rounded-full bg-[#FAF8F5] text-[#57534E] border border-[#DDD5C7]">
              DE-LONG / MCNEMAR
            </span>
          </div>
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 text-xs font-mono">
            <div className="overflow-x-auto">
              <p className="font-sans font-bold text-[#1C1917] mb-1.5">Ensemble vs Single Models (Paired Tests)</p>
              <table className="w-full text-left">
                <thead>
                  <tr className="border-b border-[#EAE5DA] text-[#57534E]">
                    <th className="py-1 pr-2">Comparison</th>
                    <th className="py-1 pr-2">ΔAUC (p)</th>
                    <th className="py-1 pr-2">McNemar p</th>
                    <th className="py-1">ΔMacro F1 CI</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#F5F1EB]">
                  {Object.entries(summary.academic_rigor.paired_significance_vs_ensemble).map(([m, d]) => (
                    <tr key={m}>
                      <td className="py-1 pr-2 font-bold text-[#1C1917]">vs {m}</td>
                      <td className="py-1 pr-2">{d.delong_roc_auc.diff >= 0 ? '+' : ''}{d.delong_roc_auc.diff.toFixed(5)}</td>
                      <td className="py-1 pr-2">{Number(d.mcnemar_binary.p_value).toExponential(1)}</td>
                      <td className="py-1 text-[#57534E]">
                        [{d.bootstrap_delta_macro_f1.ci95[0].toFixed(4)}, {d.bootstrap_delta_macro_f1.ci95[1].toFixed(4)}]
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="overflow-x-auto">
              <p className="font-sans font-bold text-[#1C1917] mb-1.5">XAI Faithfulness (n={summary.academic_rigor.xai_faithfulness?.n_samples})</p>
              <table className="w-full text-left">
                <thead>
                  <tr className="border-b border-[#EAE5DA] text-[#57534E]">
                    <th className="py-1 pr-2">Method</th>
                    <th className="py-1 pr-2">Deletion ↓</th>
                    <th className="py-1">Insertion ↑</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#F5F1EB]">
                  {Object.entries(summary.academic_rigor.xai_faithfulness?.methods || {}).map(([m, d]) => (
                    <tr key={m} className={m === 'Ensemble_L1Norm_Mean' ? 'bg-[#F0FDFA]' : m === 'Random_Baseline' ? 'bg-[#FFFBEB]' : ''}>
                      <td className="py-1 pr-2 font-bold text-[#1C1917]">{m}</td>
                      <td className="py-1 pr-2">{d.deletion_auc.toFixed(4)}</td>
                      <td className="py-1">{d.insertion_auc.toFixed(4)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
          {Array.isArray(summary.academic_rigor.full_1_72m_learning_curve?.curve) && (
            <div className="overflow-x-auto text-xs font-mono pt-2 border-t border-[#EAE5DA]">
              <p className="font-sans font-bold text-[#1C1917] mb-1.5">Full 1.72M Scaling Curve (Fixed Pattern-Disjoint Test Set)</p>
              <div className="flex flex-wrap gap-2">
                {summary.academic_rigor.full_1_72m_learning_curve.curve.map((c) => (
                  <span key={c.train_rows} className="px-2.5 py-1 rounded-lg bg-[#FAF8F5] border border-[#E7E2D8] text-[11px]">
                    <strong>{(c.train_rows / 1000).toFixed(0)}k</strong>: LGB {c.LightGBM.macro_f1.toFixed(4)} ({c.LightGBM.train_sec}s) · XGB {c.XGBoost.macro_f1.toFixed(4)}
                  </span>
                ))}
              </div>
            </div>
          )}
        </section>
      )}

      {/* Leakage Comparison */}
      <section className="rounded-2xl border border-[#E7E2D8] bg-white p-6 shadow-cream-sm space-y-3">
        <h3 className="text-sm font-extrabold text-[#1C1917]">
          Leave-One-Attack-Category-Out: Flow Model vs RF Only (0.5 = chance)
        </h3>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs font-mono">
            <thead>
              <tr className="border-b border-[#EAE5DA] text-[#57534E]">
                <th className="py-2">Held-out Attack</th>
                <th className="py-2">Flows LOAO ROC-AUC</th>
                <th className="py-2">Flows LOAO F1</th>
                <th className="py-2">RF-14 LOAO ROC-AUC</th>
                <th className="py-2">RF-14 LOAO F1</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#F5F1EB]">
              {[
                ['bruteforce', 'BruteForce'],
                ['ddos', 'DDoS'],
                ['dos', 'DoS'],
                ['probe', 'Probe'],
                ['web', 'Web Attacks'],
              ].map(([fk, rk]) => (
                <tr key={fk}>
                  <td className="py-2 font-bold text-[#1C1917]">{rk}</td>
                  <td className="py-2 font-bold text-[#059669]">{loaoFlows[fk]?.roc_auc?.toFixed(3) ?? '—'}</td>
                  <td className="py-2">{loaoFlows[fk]?.f1?.toFixed(3) ?? '—'}</td>
                  <td className="py-2 font-bold text-[#D97706]">{loaoRf[rk]?.roc_auc?.toFixed(3) ?? '—'}</td>
                  <td className="py-2">{loaoRf[rk]?.f1?.toFixed(3) ?? '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
};

export default Oran5gLab;
