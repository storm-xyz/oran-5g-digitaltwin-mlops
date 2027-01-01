import React, { useEffect, useState, useCallback, useMemo, lazy, Suspense } from 'react';
import {
  Activity,
  CheckCircle2,
  AlertTriangle,
  X,
  Sparkles,
  Server,
  Terminal,
  Bot,
  ArrowRight,
  UploadCloud,
  ShieldCheck
} from 'lucide-react';

import { Navigation } from './Navigation';
import { HeroSection } from './HeroSection';
import { TelecomKpiGrid } from './TelecomKpiGrid';
import { Modal } from './Modal';
import {
  KPICard,
  AlertBanner,
  ModelStatusCard,
  StatSummary,
  CloudMetricsCard,
  RetrainingHistoryCard,
  DriftScoreCard
} from './Cards';
import {
  MetricsChart,
  AnomalyFeed,
  ServiceHealth,
  SHAPBarChart,
  ForecastTimeline,
  ModelVersionTimeline
} from './Charts';

import { useWebSocket } from '../hooks/useWebSocket';
import { useApi } from '../hooks/useApi';
import { WS_URL } from '../config';
import { apiPost, getOperatorApiKey, setOperatorApiKey } from '../api/client';

// Code-split secondary panels & modals so the initial bundle loads fast
const TelecomCopilot = lazy(() => import('./TelecomCopilot'));
const HitlConsole = lazy(() => import('./HitlConsole'));
const CellTopologyMap = lazy(() => import('./CellTopologyMap'));
const ClosedLoopPanel = lazy(() => import('./ClosedLoopPanel'));
const ModelBenchmarkArena = lazy(() => import('./ModelBenchmarkArena'));
const Oran5gLab = lazy(() => import('./Oran5gLab'));
const SrsRanLivePanel = lazy(() => import('./SrsRanLivePanel'));
const DataUploadPanel = lazy(() => import('./DataUpload'));
const ChaosInjectorModal = lazy(() => import('./ChaosInjectorModal'));
const ReportExportModal = lazy(() => import('./ReportExportModal'));

/* ── KPI status thresholds ── */
const prb_status  = v => v > 90 ? 'critical' : v > 75 ? 'warning' : 'ok';
const lat_status  = v => v > 80 ? 'critical' : v > 40 ? 'warning' : 'ok';
const cqi_status  = v => v < 3  ? 'critical' : v < 6  ? 'warning' : 'ok';
const sinr_status = v => v < 5  ? 'critical' : v < 10 ? 'warning' : 'ok';
const rsrp_status = v => v < -110 ? 'critical' : v < -100 ? 'warning' : 'ok';

const VALID_TABS = new Set([
  'overview',
  'oran5g',
  'srsran',
  'copilot',
  'network',
  'topology',
  'closedloop',
  'benchmark',
  'mlops',
  'predictions',
  'data',
  'cloud',
]);

// An injected fault arrives twice: as the POST response and over the WebSocket.
const prependEvent = (events, event) => [
  event,
  ...events.filter((e) => e.cell_id !== event.cell_id || e.timestamp !== event.timestamp),
].slice(0, 30);

const resolveInitialTab = () => {
  const hash = (window.location.hash || '').replace(/^#/, '').trim();
  if (hash === 'validation') return 'predictions';
  return VALID_TABS.has(hash) ? hash : 'oran5g';
};

const PanelFallback = () => (
  <div className="rounded-2xl border border-[#E7E2D8] bg-[#FFFFFF] p-12 flex items-center justify-center gap-3 shadow-cream-sm">
    <div className="w-5 h-5 rounded-full border-2 border-[#0F766E] border-t-transparent animate-spin" />
    <span className="text-xs font-mono text-[#57534E] font-medium">Loading studio module...</span>
  </div>
);

export const Dashboard = () => {
  const [activeTab, setActiveTabState] = useState(resolveInitialTab);
  const [selectedCellId, setSelectedCellId] = useState('');

  // Sync activeTab <-> URL hash
  const setActiveTab = useCallback((tab) => {
    const next = VALID_TABS.has(tab) ? tab : 'oran5g';
    setActiveTabState(next);
    if (window.location.hash !== `#${next}`) {
      window.history.replaceState(null, '', `#${next}`);
    }
    window.scrollTo({ top: 0, behavior: 'instant' });
  }, []);

  useEffect(() => {
    const onHashChange = () => setActiveTabState(resolveInitialTab());
    window.addEventListener('hashchange', onHashChange);
    return () => window.removeEventListener('hashchange', onHashChange);
  }, []);

  // Modals & Operator Key state
  const [showRetrainModal, setShowRetrainModal] = useState(false);
  const [showDocsModal, setShowDocsModal] = useState(false);
  const [showChaosModal, setShowChaosModal] = useState(false);
  const [showReportModal, setShowReportModal] = useState(false);
  const [activeChaosCell, setActiveChaosCell] = useState(null);

  const [operatorKeyInput, setOperatorKeyInput] = useState(() => getOperatorApiKey());
  const [hasOperatorKey, setHasOperatorKey] = useState(() => Boolean(getOperatorApiKey()));

  // Model reload & rollback states
  const [reloadTriggering, setReloadTriggering] = useState(false);
  const [reloadFeedback, setReloadFeedback] = useState(null);
  const [rollbackLoadingVersion, setRollbackLoadingVersion] = useState(null);
  const [mlopsActionFeedback, setMlopsActionFeedback] = useState(null);

  // Shared API Hooks
  const { data: metricsData, error: metricsError, refetch: refetchMetrics } = useApi('/api/metrics/latest', 5000);
  const { data: cellsMetrics, refetch: refetchCells } = useApi(
    ['overview', 'network', 'topology', 'predictions', 'closedloop'].includes(activeTab) ? '/api/metrics/cells' : null,
    5000
  );
  const { data: initialAnomalies, refetch: refetchAnomalies } = useApi('/api/anomalies', 30000);
  const { data: modelInfo, loading: modelLoading, error: modelError, refetch: refetchModelStatus } = useApi('/api/models/status', 10000);
  const { data: systemHealth, error: healthError } = useApi('/api/health', 10000);
  const { data: anomalyEvent, connected: wsConnected } = useWebSocket(WS_URL);

  // Dynamic Tab-Specific API Hooks
  const { data: forecastData, error: forecastError, refetch: refetchForecast } = useApi(
    ['network', 'predictions'].includes(activeTab) ? '/api/forecast' : null,
    15000
  );
  const { data: driftData, error: driftError } = useApi(
    ['overview', 'mlops'].includes(activeTab) ? '/api/drift/status' : null,
    15000
  );
  const { data: systemMetrics, error: systemMetricsError } = useApi(
    ['overview', 'network', 'cloud', 'closedloop'].includes(activeTab) ? '/api/system/metrics' : null,
    5000
  );
  const { data: modelHistory, error: modelHistoryError, refetch: refetchModelHistory } = useApi(
    activeTab === 'mlops' ? '/api/models/history' : null,
    15000
  );
  const { data: retrainingData, error: retrainingError } = useApi(
    ['overview', 'mlops'].includes(activeTab) ? '/api/models/retraining-history' : null,
    15000
  );

  // Live SHAP explanation for active/selected cell in Predictions & XAI
  const activeExplainCell = useMemo(() => {
    if (selectedCellId) return selectedCellId;
    const keys = Object.keys(cellsMetrics || {});
    if (keys.length > 0) return keys[0];
    if (metricsData?.cell_id && metricsData.cell_id !== 'N/A') return metricsData.cell_id;
    return null;
  }, [selectedCellId, cellsMetrics, metricsData]);

  const {
    data: liveExplainData,
    loading: liveExplainLoading,
    error: liveExplainError,
  } = useApi(
    activeTab === 'predictions' && activeExplainCell
      ? `/api/explain/${encodeURIComponent(activeExplainCell)}`
      : null,
    15000
  );

  // Filter failing endpoints for diagnostics banner
  const apiErrors = [
    ['Live metrics', metricsError],
    ['Model status', modelError],
    ['System health', healthError],
    ['Forecast', forecastError],
    ['Drift status', driftError],
    ['System resources', systemMetricsError],
    ['Model history', modelHistoryError],
    ['Retraining history', retrainingError],
  ].filter(([, err]) => err);

  // Local State
  const [anomalyHistory, setAnomalyHistory] = useState([]);
  const [hasVisitedCopilot, setHasVisitedCopilot] = useState(() => resolveInitialTab() === 'copilot');
  const [chartData, setChartData] = useState([]);
  const [totalSamples, setTotalSamples] = useState(0);
  const [banner, setBanner] = useState(null);
  const [lastUpdate, setLastUpdate] = useState('');
  const [latestRootCause, setLatestRootCause] = useState(null);
  const [latestRcaInfo, setLatestRcaInfo] = useState(null);

  useEffect(() => {
    if (activeTab === 'copilot') {
      setHasVisitedCopilot(true);
    }
  }, [activeTab]);

  // Hydrate anomaly history from backend /api/anomalies
  useEffect(() => {
    if (Array.isArray(initialAnomalies) && initialAnomalies.length > 0) {
      setAnomalyHistory((prev) => {
        if (prev.length === 0) return initialAnomalies.slice(0, 30);
        const seen = new Set(prev.map((a) => `${a.cell_id}-${a.timestamp}`));
        const merged = [...prev];
        for (const item of initialAnomalies) {
          const key = `${item.cell_id}-${item.timestamp}`;
          if (!seen.has(key)) merged.push(item);
        }
        return merged.slice(0, 30);
      });
      const firstWithShap = initialAnomalies.find((a) => a.root_cause?.contributions?.length);
      if (firstWithShap && !latestRootCause) {
        setLatestRootCause(firstWithShap.root_cause);
      }
      const firstWithRca = initialAnomalies.find((a) => a.rca_info);
      if (firstWithRca && !latestRcaInfo) {
        setLatestRcaInfo(firstWithRca.rca_info);
      }
    }
  }, [initialAnomalies, latestRootCause, latestRcaInfo]);

  // Handle incoming WebSocket anomalies & remediation notifications
  useEffect(() => {
    if (!anomalyEvent) return;
    if (anomalyEvent.remediation_applied) {
      setActiveChaosCell(null);
      setBanner(null);
      refetchMetrics();
      refetchCells();
      refetchAnomalies();
      return;
    }
    if (anomalyEvent.is_anomaly) {
      setAnomalyHistory((prev) => prependEvent(prev, anomalyEvent));
      setBanner(anomalyEvent);
      if (anomalyEvent.root_cause) {
        setLatestRootCause(anomalyEvent.root_cause);
      }
      if (anomalyEvent.rca_info) {
        setLatestRcaInfo(anomalyEvent.rca_info);
      }
    }
  }, [anomalyEvent, refetchMetrics, refetchCells, refetchAnomalies]);

  // Build telemetry time-series ONLY from real backend samples (no Math.random())
  useEffect(() => {
    if (!metricsData) return;
    const isZeroPlaceholder =
      metricsData.cell_id === 'N/A' &&
      Number(metricsData.prb_util_dl || 0) === 0 &&
      Number(metricsData.connected_ues || 0) === 0;
    if (isZeroPlaceholder) return;

    const t = new Date().toLocaleTimeString('en-US', {
      hour: '2-digit',
      minute: '2-digit',
      second: '2-digit',
    });

    setChartData((prev) => [
      ...prev,
      {
        t,
        prb: Number(Number(metricsData.prb_util_dl ?? 0).toFixed(1)),
        latency: Number(Number(metricsData.latency_ms ?? 0).toFixed(1)),
        dl: Number(Number(metricsData.dl_throughput_mbps ?? 0).toFixed(1)),
        ues: Number(metricsData.connected_ues ?? 0),
        cqi: Number(Number(metricsData.cqi_avg ?? 0).toFixed(1)),
        sinr: Number(Number(metricsData.sinr_avg ?? 0).toFixed(1)),
      },
    ].slice(-60));

    setTotalSamples((n) => n + 1);
    setLastUpdate(t);
  }, [metricsData]);

  const handleSaveOperatorKey = useCallback((val) => {
    setOperatorKeyInput(val);
    setOperatorApiKey(val);
    setHasOperatorKey(Boolean((val || '').trim()));
  }, []);

  // Hot-reload MLflow @champion model via authenticated POST /reload
  const handleReloadChampionModel = useCallback(async () => {
    setReloadTriggering(true);
    setReloadFeedback(null);
    try {
      const res = await apiPost('/reload', undefined, { includeApiKey: true, timeout: 20000 });
      setReloadFeedback({
        type: 'success',
        text: `Champion reloaded: v${res.previous_version || 'none'} → v${res.new_version || 'latest'}`,
      });
      refetchModelStatus();
      refetchModelHistory();
    } catch (err) {
      const hint =
        err.status === 401
          ? 'Enter your server API_KEY (X-API-Key) below to authorize model reload.'
          : err.status === 503
          ? 'Server API_KEY is not configured in .env; /reload is locked on backend.'
          : '';
      setReloadFeedback({
        type: 'error',
        text: `${err.message}${hint ? ` — ${hint}` : ''}`,
      });
    } finally {
      setReloadTriggering(false);
    }
  }, [refetchModelStatus, refetchModelHistory]);

  // Rollback MLflow model version via authenticated POST /api/models/rollback/{version}
  const handleRollbackVersion = useCallback(
    async (version) => {
      setRollbackLoadingVersion(String(version));
      setMlopsActionFeedback(null);
      try {
        const res = await apiPost(
          `/api/models/rollback/${encodeURIComponent(version)}`,
          undefined,
          { includeApiKey: true, timeout: 30000 }
        );
        setMlopsActionFeedback({
          type: 'success',
          text: `Rolled back from v${res.previous_version || '?'} to v${res.rollback_version} (${res.model_type || 'ML model'}).`,
        });
        refetchModelStatus();
        refetchModelHistory();
      } catch (err) {
        const hint =
          err.status === 401
            ? ' Set your Operator API Key in the panel below or Model Sync dialog.'
            : '';
        setMlopsActionFeedback({
          type: 'error',
          text: `Rollback failed: ${err.message}.${hint}`,
        });
      } finally {
        setRollbackLoadingVersion(null);
      }
    },
    [refetchModelStatus, refetchModelHistory]
  );

  // Handle Chaos Injected
  const handleChaosInjected = useCallback(
    (data) => {
      const enriched = data?.prediction_result
        ? {
            ...data.prediction_result,
            rca_info: data.rca_analysis || data.prediction_result.rca_info,
            scenario_injected: data.scenario_id,
          }
        : null;

      if (enriched) {
        setAnomalyHistory((prev) => prependEvent(prev, enriched));
        setBanner(enriched);
        if (enriched.root_cause) {
          setLatestRootCause(enriched.root_cause);
        }
      }
      if (data?.rca_analysis) {
        setLatestRcaInfo(data.rca_analysis);
      }
      setActiveChaosCell(data?.cell_id || null);
      refetchMetrics();
      refetchCells();
      refetchForecast();
    },
    [refetchMetrics, refetchCells, refetchForecast]
  );

  // Selected cell or global telemetry for Live Telemetry tab
  const cellKeys = Object.keys(cellsMetrics || {});
  const activeTelemetry =
    selectedCellId && cellsMetrics?.[selectedCellId]
      ? cellsMetrics[selectedCellId]
      : metricsData;

  const hasLiveTelemetry =
    activeTelemetry &&
    !(
      activeTelemetry.cell_id === 'N/A' &&
      Number(activeTelemetry.prb_util_dl || 0) === 0 &&
      Number(activeTelemetry.connected_ues || 0) === 0
    );

  const m = hasLiveTelemetry ? activeTelemetry : {};
  const anomalyCount = anomalyHistory.length;
  // Measured by the API over its last predictions, not derived from browser polling.
  const anomalyRate = systemMetrics?.anomaly_rate_pct ?? null;
  const predictionsInWindow = systemMetrics?.predictions_in_window ?? 0;

  const kpis = [
    {
      title: 'PRB Utilization (DL)',
      value: m.prb_util_dl != null ? Number(m.prb_util_dl) : null,
      unit: '%',
      status: prb_status(m.prb_util_dl ?? 0),
      minVal: 0,
      maxVal: 100,
      targetLabel: 'Nominal < 75%',
      description: 'Downlink physical resource blocks allocated across active UEs.',
    },
    {
      title: 'Channel Quality (CQI)',
      value: m.cqi_avg != null ? Number(m.cqi_avg) : null,
      unit: '/15',
      status: cqi_status(m.cqi_avg ?? 15),
      minVal: 1,
      maxVal: 15,
      targetLabel: 'Target >= 8',
      description: 'Channel Quality Indicator governing adaptive modulation & coding.',
    },
    {
      title: 'Signal Power (RSRP)',
      value: m.rsrp_avg != null ? Number(m.rsrp_avg) : null,
      unit: 'dBm',
      status: rsrp_status(m.rsrp_avg ?? -85),
      minVal: -140,
      maxVal: -44,
      targetLabel: 'Target > -100 dBm',
      description: 'Reference Signal Received Power measured at UE antenna.',
    },
    {
      title: 'Signal Quality (SINR)',
      value: m.sinr_avg != null ? Number(m.sinr_avg) : null,
      unit: 'dB',
      status: sinr_status(m.sinr_avg ?? 18),
      minVal: -10,
      maxVal: 35,
      targetLabel: 'Target > 10 dB',
      description: 'Signal-to-Interference-plus-Noise Ratio on the radio link.',
    },
    {
      title: 'DL Throughput',
      value: m.dl_throughput_mbps != null ? Number(m.dl_throughput_mbps) : null,
      unit: 'Mbps',
      status: 'ok',
      minVal: 0,
      maxVal: 150,
      targetLabel: 'Scale 0..150 Mbps',
      description: 'User-plane downlink throughput rate.',
    },
    {
      title: 'Air Latency',
      value: m.latency_ms != null ? Number(m.latency_ms) : null,
      unit: 'ms',
      status: lat_status(m.latency_ms ?? 10),
      minVal: 0,
      maxVal: 150,
      flipped: true,
      targetLabel: 'Target < 40 ms',
      description: 'End-to-end air interface round-trip delay.',
    },
    {
      title: 'Active UEs',
      value: m.connected_ues != null ? Math.round(Number(m.connected_ues)) : null,
      unit: 'UEs',
      decimals: 0,
      status: Number(m.connected_ues ?? 0) > 500 ? 'warning' : 'ok',
      minVal: 0,
      maxVal: 700,
      targetLabel: 'Capacity 700 UEs',
      description: 'Connected users on the selected cell (synthesized from throughput).',
    },
    {
      title: 'Anomaly Rate',
      value: anomalyRate,
      unit: '%',
      status: Number(anomalyRate) > 10 ? 'warning' : 'ok',
      minVal: 0,
      maxVal: 100,
      targetLabel: `${anomalyCount} buffered`,
      description: 'Share of the last predictions (up to 500) that were anomalous.',
    },
  ];

  const mlVersions =
    modelHistory?.registered_versions?.length > 0
      ? modelHistory.registered_versions
      : modelHistory?.local_history || [];

  const shapContributions =
    liveExplainData?.explanation?.contributions ||
    latestRootCause?.contributions ||
    [];

  return (
    <div className="min-h-screen bg-[#F5F1EB] text-[#1C1917] flex flex-col font-sans transition-colors duration-200 antialiased selection:bg-[#0F766E]/20 selection:text-[#0F766E]">

      {/* ── Top Navigation Bar ── */}
      <Navigation
        activeTab={activeTab}
        onTabChange={setActiveTab}
        wsConnected={wsConnected}
        lastUpdate={lastUpdate}
        onTriggerRetrain={() => {
          setReloadFeedback(null);
          setShowRetrainModal(true);
        }}
        onOpenChaosModal={() => setShowChaosModal(true)}
        onOpenReportModal={() => setShowReportModal(true)}
        anomalyCount={anomalyCount}
        hasOperatorKey={hasOperatorKey}
      />

      {/* ── Main Application Content ── */}
      <main className="flex-1 max-w-7xl w-full mx-auto px-4 sm:px-6 py-6 space-y-6">

        {/* Real-time Incident Alert Banner */}
        <AlertBanner
          anomaly={banner}
          onDismiss={() => setBanner(null)}
          onViewRootCause={() => setActiveTab('closedloop')}
        />

        {/* Diagnostic Feeds Error Banner */}
        {apiErrors.length > 0 && (
          <div className="rounded-2xl border border-[#FECDD3] bg-[#FFF1F2] p-4 flex items-start gap-3 shadow-cream-sm print:hidden">
            <AlertTriangle className="w-5 h-5 text-[#E11D48] flex-shrink-0 mt-0.5" />
            <div className="text-xs">
              <p className="font-bold text-[#9F1239]">
                {apiErrors.length} API telemetry feed{apiErrors.length > 1 ? 's' : ''} unreachable:
              </p>
              <ul className="mt-1 flex flex-wrap gap-2 text-[#57534E] font-mono">
                {apiErrors.map(([name, err]) => (
                  <li key={name} className="px-2 py-0.5 rounded bg-[#FFFFFF] border border-[#FECDD3] text-[11px]">
                    {name}: <span className="text-[#E11D48] font-bold">{String(err)}</span>
                  </li>
                ))}
              </ul>
            </div>
          </div>
        )}

        {/* ═══════════════════════════════════════════════
            VIEW: OVERVIEW (Executive Control Cockpit)
        ═══════════════════════════════════════════════ */}
        {activeTab === 'overview' && (
          <div role="tabpanel" id="panel-overview" aria-labelledby="tab-overview" className="space-y-6 animate-fade-in">

            {/* 1. Hero Feature Highlight Card */}
            <HeroSection
              metrics={metricsData}
              modelInfo={modelInfo}
              modelLoading={modelLoading}
              cellsMetrics={cellsMetrics}
              wsConnected={wsConnected}
              onTriggerRetrain={() => {
                setReloadFeedback(null);
                setShowRetrainModal(true);
              }}
              onViewModels={() => setActiveTab('mlops')}
              onExploreDocs={() => setShowDocsModal(true)}
              onOpenCopilot={() => setActiveTab('copilot')}
            />

            {/* 2. Telecom KPI & Model Metrics Matrix (4-Card Modular Row) */}
            <TelecomKpiGrid
              metrics={metricsData}
              modelInfo={modelInfo}
              driftData={driftData}
              retrainingData={retrainingData}
              systemMetrics={systemMetrics}
              anomalyCount={anomalyCount}
              lastUpdate={lastUpdate}
            />

            {/* 3. Live Telemetry Trends & Anomaly Stream */}
            <section className="space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 className="text-xs font-bold uppercase tracking-widest text-[#57534E] flex items-center gap-2">
                  <Activity className="w-4 h-4 text-[#0F766E]" />
                  Real-time Traffic &amp; Spectrum Dynamics
                </h2>
                <div className="flex items-center gap-3">
                  <button
                    type="button"
                    onClick={() => setActiveTab('copilot')}
                    className="inline-flex items-center gap-1.5 px-3 py-1 rounded-lg bg-[#FFFFFF] hover:bg-[#FAF8F5] border border-[#E7E2D8] text-xs font-bold text-[#0F766E] transition cursor-pointer"
                  >
                    <Bot className="w-3.5 h-3.5" />
                    <span>Open AI Copilot &amp; HITL</span>
                    <ArrowRight className="w-3 h-3" />
                  </button>
                  <span className="text-xs font-mono text-[#57534E]">
                    {chartData.length} / 60 frames
                  </span>
                </div>
              </div>

              <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
                <div className="lg:col-span-8 grid grid-cols-1 sm:grid-cols-2 gap-4">
                  <MetricsChart
                    title="PRB Spectrum Load"
                    description="Physical radio bandwidth utilization"
                    data={chartData}
                    dataKey="prb"
                    color="#0F766E"
                    type="area"
                    unit="%"
                    error={metricsError}
                  />
                  <MetricsChart
                    title="DL Throughput"
                    description="Downlink data speed"
                    data={chartData}
                    dataKey="dl"
                    color="#059669"
                    type="area"
                    unit="Mbps"
                    error={metricsError}
                  />
                  <MetricsChart
                    title="Air Interface Latency"
                    description="Packet transmission delay"
                    data={chartData}
                    dataKey="latency"
                    color="#D97706"
                    type="line"
                    unit="ms"
                    error={metricsError}
                  />
                  <MetricsChart
                    title="Active Connected UEs"
                    description="Active subscriber sessions on cell"
                    data={chartData}
                    dataKey="ues"
                    color="#7C3AED"
                    type="line"
                    unit="UEs"
                    error={metricsError}
                  />
                </div>

                <div className="lg:col-span-4">
                  <AnomalyFeed anomalies={anomalyHistory} />
                </div>
              </div>
            </section>

          </div>
        )}

        {/* ═══════════════════════════════════════════════
            VIEW: 5G O-RAN LAB (Real OAI + USRP SDR Dataset)
        ═══════════════════════════════════════════════ */}
        {activeTab === 'oran5g' && (
          <div role="tabpanel" id="panel-oran5g" aria-labelledby="tab-oran5g">
            <Suspense fallback={<PanelFallback />}>
              <Oran5gLab onOpenNrStack={() => setActiveTab('srsran')} />
            </Suspense>
          </div>
        )}

        {/* ═══════════════════════════════════════════════
            VIEW: 5G NR STACK (srsRAN + Open5GS + srsUE ZMQ)
        ═══════════════════════════════════════════════ */}
        {activeTab === 'srsran' && (
          <div role="tabpanel" id="panel-srsran" aria-labelledby="tab-srsran">
            <Suspense fallback={<PanelFallback />}>
              <SrsRanLivePanel />
            </Suspense>
          </div>
        )}

        {/* ═══════════════════════════════════════════════
            VIEW: AI COPILOT & HITL CONSOLE
            Keep mounted after first visit so chat & approvals survive tab switches.
        ═══════════════════════════════════════════════ */}
        {hasVisitedCopilot && (
          <div
            role="tabpanel"
            id="panel-copilot"
            aria-labelledby="tab-copilot"
            hidden={activeTab !== 'copilot'}
            className={activeTab === 'copilot' ? 'space-y-6 animate-fade-in' : 'hidden'}
          >
            <Suspense fallback={<PanelFallback />}>
              <TelecomCopilot anomalyEvent={anomalyEvent} />
              <HitlConsole
                anomalyEvent={anomalyEvent}
                currentCell={activeExplainCell || 'POUT02_e11_b'}
                onActionApplied={() => {
                  refetchMetrics();
                  refetchCells();
                  refetchAnomalies();
                }}
                onOpenChaos={() => setShowChaosModal(true)}
              />
            </Suspense>
          </div>
        )}

        {/* ═══════════════════════════════════════════════
            VIEW: 5G TOPOLOGY & GEOGRAPHIC MAP
        ═══════════════════════════════════════════════ */}
        {activeTab === 'topology' && (
          <div role="tabpanel" id="panel-topology" aria-labelledby="tab-topology">
            <Suspense fallback={<PanelFallback />}>
              <CellTopologyMap
                anomalyEvent={anomalyEvent}
                activeChaosCell={activeChaosCell}
                cellsMetrics={cellsMetrics}
                onSelectCell={(cId) => {
                  setSelectedCellId(cId || '');
                  setActiveTab('network');
                }}
              />
            </Suspense>
          </div>
        )}

        {/* ═══════════════════════════════════════════════
            VIEW: CLOSED-LOOP RIC AUTOMATION (xApp Layer)
        ═══════════════════════════════════════════════ */}
        {activeTab === 'closedloop' && (
          <div role="tabpanel" id="panel-closedloop" aria-labelledby="tab-closedloop">
            <Suspense fallback={<PanelFallback />}>
              <ClosedLoopPanel
                anomalyEvent={anomalyEvent}
                latestRcaInfo={latestRcaInfo}
                wsConnected={wsConnected}
                systemMetrics={systemMetrics}
                currentCell={selectedCellId || activeChaosCell || 'POUT02_e11_b'}
                onOpenChaosModal={() => setShowChaosModal(true)}
                onRemediationApplied={() => {
                  setActiveChaosCell(null);
                  setBanner(null);
                  refetchMetrics();
                  refetchCells();
                  refetchAnomalies();
                }}
              />
            </Suspense>
          </div>
        )}

        {/* ═══════════════════════════════════════════════
            VIEW: MULTI-MODEL BENCHMARK ARENA
        ═══════════════════════════════════════════════ */}
        {activeTab === 'benchmark' && (
          <div role="tabpanel" id="panel-benchmark" aria-labelledby="tab-benchmark">
            <Suspense fallback={<PanelFallback />}>
              <ModelBenchmarkArena />
            </Suspense>
          </div>
        )}

        {/* ═══════════════════════════════════════════════
            VIEW: LIVE TELEMETRY
        ═══════════════════════════════════════════════ */}
        {activeTab === 'network' && (
          <div role="tabpanel" id="panel-network" aria-labelledby="tab-network" className="space-y-6 animate-fade-in">
            <StatSummary
              totalRecords={predictionsInWindow}
              anomalyCount={anomalyCount}
              anomalyRate={anomalyRate}
              wsConnected={wsConnected}
            />

            {/* 8-Card Detailed KPI Matrix with Cell Selector */}
            <section className="space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <h2 className="text-xs font-bold uppercase tracking-widest text-[#57534E]">
                  Detailed 5G Cell Radio Telemetry
                  {selectedCellId ? ` · ${selectedCellId}` : (m.cell_id ? ` · ${m.cell_id}` : '')}
                </h2>

                <div className="flex items-center gap-2">
                  <label htmlFor="telemetry-cell-select" className="text-xs font-semibold text-[#57534E]">
                    Active Cell:
                  </label>
                  <select
                    id="telemetry-cell-select"
                    value={selectedCellId}
                    onChange={(e) => setSelectedCellId(e.target.value)}
                    className="px-3 py-1.5 rounded-lg border border-[#DDD5C7] bg-[#FFFFFF] text-xs font-mono font-bold text-[#0F766E] focus:outline-none focus:ring-2 focus:ring-[#0F766E]"
                  >
                    <option value="">Latest Global Stream</option>
                    {cellKeys.map((cId) => (
                      <option key={cId} value={cId}>
                        {cId}
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
                {kpis.map((k) => <KPICard key={k.title} {...k} />)}
              </div>
            </section>

            {/* Live Visual Charts */}
            <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
              <div className="lg:col-span-8 grid grid-cols-1 sm:grid-cols-2 gap-4">
                <MetricsChart
                  title="Spectrum PRB Load"
                  data={chartData}
                  dataKey="prb"
                  color="#0F766E"
                  type="area"
                  unit="%"
                  error={metricsError}
                />
                <MetricsChart
                  title="Downlink Throughput"
                  data={chartData}
                  dataKey="dl"
                  color="#059669"
                  type="area"
                  unit="Mbps"
                  error={metricsError}
                />
                <MetricsChart
                  title="Radio Channel SINR"
                  data={chartData}
                  dataKey="sinr"
                  color="#2563EB"
                  type="line"
                  unit="dB"
                  error={metricsError}
                />
                <MetricsChart
                  title="Channel Quality (CQI)"
                  data={chartData}
                  dataKey="cqi"
                  color="#7C3AED"
                  type="line"
                  unit="Index"
                  error={metricsError}
                />
              </div>

              <div className="lg:col-span-4">
                <AnomalyFeed anomalies={anomalyHistory} />
              </div>
            </div>
          </div>
        )}

        {/* ═══════════════════════════════════════════════
            VIEW: MLOPS PIPELINE
        ═══════════════════════════════════════════════ */}
        {activeTab === 'mlops' && (
          <div role="tabpanel" id="panel-mlops" aria-labelledby="tab-mlops" className="space-y-6 animate-fade-in">

            {/* Operator Key Bar for Rollback / Reload */}
            <div className="rounded-2xl border border-[#E7E2D8] bg-[#FFFFFF] p-4 shadow-cream-sm flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-2.5 text-xs">
                <ShieldCheck className={`w-4 h-4 ${hasOperatorKey ? 'text-[#059669]' : 'text-[#D97706]'}`} />
                <span className="font-bold text-[#1C1917]">Operator Authorization (for Rollback &amp; Hot Reload):</span>
                <span className="text-[#57534E]">Stored in browser session only, sent as <code className="font-mono text-[#0F766E]">X-API-Key</code>.</span>
              </div>

              <div className="flex items-center gap-2">
                <input
                  type="password"
                  value={operatorKeyInput}
                  onChange={(e) => handleSaveOperatorKey(e.target.value)}
                  placeholder="Enter API_KEY..."
                  aria-label="Operator API key"
                  className="px-3 py-1.5 rounded-lg border border-[#DDD5C7] bg-[#FAF8F5] text-xs font-mono text-[#1C1917] w-48 focus:outline-none focus:ring-2 focus:ring-[#0F766E]"
                />
                <button
                  type="button"
                  onClick={handleReloadChampionModel}
                  disabled={reloadTriggering}
                  className="px-3.5 py-1.5 rounded-lg text-xs font-bold bg-[#1C1917] hover:bg-[#292524] text-[#FAF8F5] transition cursor-pointer disabled:opacity-50"
                >
                  {reloadTriggering ? 'Reloading...' : 'Hot-Reload @champion'}
                </button>
              </div>
            </div>

            {(mlopsActionFeedback || reloadFeedback) && (
              <div
                className={`p-3.5 rounded-xl border text-xs font-semibold flex items-center gap-2 ${
                  (mlopsActionFeedback || reloadFeedback).type === 'success'
                    ? 'bg-[#ECFDF5] border-[#A7F3D0] text-[#065F46]'
                    : 'bg-[#FFF1F2] border-[#FECDD3] text-[#9F1239]'
                }`}
              >
                {(mlopsActionFeedback || reloadFeedback).type === 'success' ? (
                  <CheckCircle2 className="w-4 h-4 shrink-0" />
                ) : (
                  <AlertTriangle className="w-4 h-4 shrink-0" />
                )}
                <span>{(mlopsActionFeedback || reloadFeedback).text}</span>
              </div>
            )}

            <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
              <ModelStatusCard modelInfo={modelInfo} loading={modelLoading} />
              <RetrainingHistoryCard
                history={retrainingData?.history || []}
                engineStats={retrainingData?.engine_stats || {}}
              />
              <DriftScoreCard driftStatus={driftData} />
            </div>

            <ModelVersionTimeline
              versions={mlVersions}
              currentVersion={modelHistory?.current_version || modelInfo?.model_version || ''}
              onRollback={handleRollbackVersion}
              rollbackLoadingVersion={rollbackLoadingVersion}
            />
          </div>
        )}

        {/* ═══════════════════════════════════════════════
            VIEW: PREDICTIONS & SHAP XAI
        ═══════════════════════════════════════════════ */}
        {activeTab === 'predictions' && (
          <div role="tabpanel" id="panel-predictions" aria-labelledby="tab-predictions" className="space-y-6 animate-fade-in">
            <ForecastTimeline forecast={forecastData} />

            <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
              <div className="space-y-3">
                {cellKeys.length > 0 && (
                  <div className="flex items-center justify-between bg-[#FFFFFF] px-4 py-2.5 rounded-xl border border-[#E7E2D8] text-xs">
                    <span className="font-bold text-[#57534E]">Explainability Target Cell (/api/explain):</span>
                    <select
                      value={activeExplainCell || ''}
                      onChange={(e) => setSelectedCellId(e.target.value)}
                      aria-label="Select cell for SHAP explanation"
                      className="px-2.5 py-1 rounded-lg border border-[#DDD5C7] bg-[#FAF8F5] font-mono font-bold text-[#0F766E]"
                    >
                      {cellKeys.map((cId) => (
                        <option key={cId} value={cId}>{cId}</option>
                      ))}
                    </select>
                  </div>
                )}

                <SHAPBarChart
                  contributions={shapContributions}
                  cellId={liveExplainData?.cell_id || activeExplainCell}
                  loading={liveExplainLoading}
                  error={liveExplainError}
                />
              </div>

              <div className="bg-[#FFFFFF] rounded-2xl border border-[#E7E2D8] p-5 shadow-cream-sm flex flex-col justify-between">
                <div>
                  <h3 className="font-extrabold text-[#1C1917] text-sm mb-1">Explainable AI (TreeSHAP) Architecture</h3>
                  <p className="text-xs text-[#57534E] mb-4">Feature impact attribution for 5G anomalous states</p>
                  <div className="space-y-2.5 text-xs text-[#57534E]">
                    <p className="leading-relaxed">
                      TreeSHAP assigns each radio &amp; traffic feature a Shapley contribution representing how much it pushes the anomaly score up or down for the selected cell.
                    </p>
                    <div className="p-3 rounded-xl bg-[#FAF8F5] border border-[#E7E2D8] font-mono text-[11px] space-y-1">
                      <p className="text-[#0F766E] font-bold">Mathematical Formulation:</p>
                      <p className="text-[#57534E]">phi_i = sum ( |S|! (M - |S| - 1)! / M! ) * [f(S U &#123;i&#125;) - f(S)]</p>
                    </div>
                  </div>
                </div>

                <button
                  type="button"
                  onClick={() => setShowDocsModal(true)}
                  className="mt-4 w-full py-2 rounded-xl text-xs font-bold bg-[#FAF8F5] text-[#0F766E] hover:bg-[#F5F1EB] border border-[#DDD5C7] transition-colors cursor-pointer"
                >
                  View Mathematical Rigor &amp; Specs
                </button>
              </div>
            </div>
          </div>
        )}

        {/* ═══════════════════════════════════════════════
            VIEW: DATA INGESTION STUDIO
        ═══════════════════════════════════════════════ */}
        {activeTab === 'data' && (
          <div role="tabpanel" id="panel-data" aria-labelledby="tab-data">
            <Suspense fallback={<PanelFallback />}>
              <DataUploadPanel
                onTrainingComplete={() => {
                  refetchModelStatus();
                  refetchModelHistory();
                }}
              />
            </Suspense>
          </div>
        )}

        {/* ═══════════════════════════════════════════════
            VIEW: CLOUD INFRASTRUCTURE
        ═══════════════════════════════════════════════ */}
        {activeTab === 'cloud' && (
          <div role="tabpanel" id="panel-cloud" aria-labelledby="tab-cloud" className="space-y-6 animate-fade-in">
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
              <CloudMetricsCard systemMetrics={systemMetrics} />

              {/* Host Uptime Card */}
              <div className="rounded-2xl border border-[#E7E2D8] bg-[#FFFFFF] p-5 shadow-cream-sm flex flex-col justify-between space-y-4">
                <div className="flex items-center justify-between pb-3 border-b border-[#EAE5DA]">
                  <h3 className="font-extrabold text-[#1C1917] text-sm flex items-center gap-2">
                    <Server className="w-4 h-4 text-[#0F766E]" />
                    <span>Microservices Runtime Health</span>
                  </h3>
                  <span className={`px-2.5 py-0.5 rounded-full text-[11px] font-mono font-bold border ${
                    systemHealth?.status === 'ok'
                      ? 'bg-[#ECFDF5] text-[#065F46] border-[#A7F3D0]'
                      : 'bg-[#F5F1EB] text-[#57534E] border-[#DDD5C7]'
                  }`}>
                    {systemHealth?.status === 'ok' ? 'API HEALTHY' : 'CHECKING'}
                  </span>
                </div>

                <div className="text-center py-4">
                  <div className="text-4xl font-extrabold font-mono text-[#0F766E]">
                    {systemMetrics?.uptime_seconds != null
                      ? `${Math.floor(systemMetrics.uptime_seconds / 3600)}h ${Math.floor((systemMetrics.uptime_seconds % 3600) / 60)}m`
                      : '—'}
                  </div>
                  <p className="text-xs text-[#57534E] mt-1 font-medium">FastAPI Process Uptime</p>
                </div>

                <div className="grid grid-cols-2 gap-2.5 text-xs font-mono text-center">
                  <div className="p-3 rounded-xl bg-[#FAF8F5] border border-[#E7E2D8]">
                    <p className="text-[#57534E]">API Inference Latency</p>
                    <p className="text-lg font-bold text-[#059669] mt-0.5">
                      {systemMetrics?.api_latency_ms != null
                        ? `${Number(systemMetrics.api_latency_ms).toFixed(1)} ms`
                        : '—'}
                    </p>
                  </div>
                  <div className="p-3 rounded-xl bg-[#FAF8F5] border border-[#E7E2D8]">
                    <p className="text-[#57534E]">Kafka / InfluxDB</p>
                    <p className="text-lg font-bold text-[#0284C7] mt-0.5 capitalize">
                      {systemHealth?.services?.kafka || '—'} / {systemHealth?.services?.influxdb || '—'}
                    </p>
                  </div>
                </div>
              </div>
            </div>

            <ServiceHealth health={systemHealth} />
          </div>
        )}

      </main>

      {/* Footer */}
      <footer className="border-t border-[#E7E2D8] bg-[#FAF8F5] py-4 px-6 text-xs text-[#57534E] font-mono print:hidden">
        <div className="max-w-7xl mx-auto flex flex-col sm:flex-row items-center justify-between gap-2">
          <span>O-RAN 5G Digital Twin · MLOps Console</span>
          <span className="flex items-center gap-2">
            <span className={`w-2 h-2 rounded-full ${modelInfo?.is_loaded ? 'bg-[#059669]' : 'bg-[#D97706]'}`} />
            <span className="font-semibold text-[#57534E]">
              Active Engine: {modelInfo?.model_type || 'Connecting...'} · TreeSHAP · Closed-Loop RIC
            </span>
          </span>
        </div>
      </footer>

      {/* ── MODAL: Live Chaos Injector ── */}
      <Suspense fallback={null}>
        <ChaosInjectorModal
          isOpen={showChaosModal}
          onClose={() => setShowChaosModal(false)}
          onChaosInjected={handleChaosInjected}
        />
      </Suspense>

      {/* ── MODAL: Executive PDF Report ── */}
      <Suspense fallback={null}>
        <ReportExportModal
          isOpen={showReportModal}
          onClose={() => setShowReportModal(false)}
        />
      </Suspense>

      {/* ── MODAL: Model Sync & Retraining Controls ── */}
      <Modal
        isOpen={showRetrainModal}
        onClose={() => setShowRetrainModal(false)}
        labelledBy="retrain-modal-title"
        maxWidth="max-w-md"
        panelClassName="bg-[#FFFFFF] border border-[#E7E2D8] rounded-2xl p-6 shadow-cream-lg space-y-4"
      >
        <div className="flex items-center justify-between pb-3 border-b border-[#EAE5DA]">
          <div id="retrain-modal-title" className="flex items-center gap-2 text-[#1C1917] font-extrabold text-sm">
            <Sparkles className="w-4 h-4 text-[#0F766E]" />
            <span>Model Sync &amp; Training Controls</span>
          </div>
          <button
            type="button"
            onClick={() => setShowRetrainModal(false)}
            aria-label="Close modal"
            className="text-[#57534E] hover:text-[#1C1917] p-1 rounded-lg cursor-pointer"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <p className="text-xs text-[#57534E] leading-relaxed font-medium">
          Autonomous retraining runs in the background <code className="text-[#0F766E] font-mono font-bold bg-[#E6F4F1] px-1 py-0.5 rounded">mlops-pipeline</code> service.
          From here you can hot-reload the latest <code className="text-[#0F766E] font-mono font-bold bg-[#E6F4F1] px-1 py-0.5 rounded">@champion</code> model from MLflow, or train immediately on a custom CSV dataset.
        </p>

        <div className="space-y-1.5">
          <label htmlFor="modal-operator-key" className="text-[11px] font-bold text-[#1C1917] block">
            Operator API Key (<code className="font-mono text-[#0F766E]">X-API-Key</code> for <code className="font-mono">/reload</code>)
          </label>
          <input
            id="modal-operator-key"
            type="password"
            value={operatorKeyInput}
            onChange={(e) => handleSaveOperatorKey(e.target.value)}
            placeholder="Optional unless API_KEY is enforced"
            className="w-full px-3 py-2 rounded-xl border border-[#DDD5C7] bg-[#FAF8F5] text-xs font-mono text-[#1C1917] focus:outline-none focus:ring-2 focus:ring-[#0F766E]"
          />
        </div>

        {reloadFeedback && (
          <div
            className={`p-3 rounded-xl border text-xs flex items-start gap-2 font-semibold ${
              reloadFeedback.type === 'success'
                ? 'bg-[#ECFDF5] border-[#A7F3D0] text-[#065F46]'
                : 'bg-[#FFF1F2] border-[#FECDD3] text-[#9F1239]'
            }`}
          >
            {reloadFeedback.type === 'success' ? (
              <CheckCircle2 className="w-4 h-4 flex-shrink-0 mt-0.5" />
            ) : (
              <AlertTriangle className="w-4 h-4 flex-shrink-0 mt-0.5" />
            )}
            <span>{reloadFeedback.text}</span>
          </div>
        )}

        <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-[#EAE5DA]">
          <button
            type="button"
            onClick={() => {
              setShowRetrainModal(false);
              setActiveTab('data');
            }}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl text-xs font-bold bg-[#E6F4F1] text-[#0F766E] hover:bg-[#D5ECE7] border border-[#BCE3DB] transition-colors cursor-pointer"
          >
            <UploadCloud className="w-3.5 h-3.5" />
            <span>Train on CSV</span>
          </button>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => setShowRetrainModal(false)}
              className="px-4 py-2 rounded-xl text-xs font-bold bg-[#FAF8F5] text-[#57534E] hover:bg-[#F5F1EB] border border-[#DDD5C7] transition-colors cursor-pointer"
            >
              Close
            </button>
            <button
              type="button"
              onClick={handleReloadChampionModel}
              disabled={reloadTriggering}
              className="px-4 py-2 rounded-xl text-xs font-bold bg-[#1C1917] hover:bg-[#292524] text-[#FAF8F5] shadow-md shadow-[#1C1917]/15 disabled:opacity-50 transition-all flex items-center gap-1.5 cursor-pointer"
            >
              {reloadTriggering ? (
                <>
                  <div className="w-3.5 h-3.5 rounded-full border-2 border-white border-t-transparent animate-spin" />
                  <span>Reloading...</span>
                </>
              ) : (
                <span>Reload @champion</span>
              )}
            </button>
          </div>
        </div>
      </Modal>

      {/* ── MODAL: Architecture Specs ── */}
      <Modal
        isOpen={showDocsModal}
        onClose={() => setShowDocsModal(false)}
        labelledBy="docs-modal-title"
        maxWidth="max-w-2xl"
        panelClassName="bg-[#FFFFFF] border border-[#E7E2D8] rounded-2xl p-6 shadow-cream-lg space-y-4"
      >
        <div className="flex items-center justify-between pb-3 border-b border-[#EAE5DA]">
          <div id="docs-modal-title" className="flex items-center gap-2 text-[#1C1917] font-extrabold text-sm">
            <Terminal className="w-4 h-4 text-[#0F766E]" />
            <span>O-RAN 5G Digital Twin Architecture Specifications</span>
          </div>
          <button
            type="button"
            onClick={() => setShowDocsModal(false)}
            aria-label="Close specifications modal"
            className="text-[#57534E] hover:text-[#1C1917] p-1 rounded-lg cursor-pointer"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="space-y-3 text-xs text-[#57534E] max-h-96 overflow-y-auto pr-1">
          <div className="p-4 rounded-xl bg-[#FAF8F5] border border-[#E7E2D8] space-y-1">
            <p className="font-bold text-[#0F766E] font-mono">1. O-RAN Near-RT RIC &amp; Non-RT RIC Integration</p>
            <p className="text-[#57534E] leading-relaxed">
              The RIC is simulated inside the API: cell readings are replayed from a dataset through Kafka, and remediation changes only the simulated cell state. No E2 or A1 interface and no real RAN is connected.
            </p>
          </div>

          <div className="p-4 rounded-xl bg-[#FAF8F5] border border-[#E7E2D8] space-y-1">
            <p className="font-bold text-[#0284C7] font-mono">2. Continuous MLflow &amp; AutoML Pipeline</p>
            <p className="text-[#57534E] leading-relaxed">
              Trains XGBoost, LightGBM, and CatBoost models. Uses MLflow Model Registry with production aliases for hot reloading without restarting the API.
            </p>
          </div>

          <div className="p-4 rounded-xl bg-[#FAF8F5] border border-[#E7E2D8] space-y-1">
            <p className="font-bold text-[#7C3AED] font-mono">3. Evidently AI Drift Engine &amp; TreeSHAP</p>
            <p className="text-[#57534E] leading-relaxed">
              Monitors feature distribution drift using Wasserstein and Kolmogorov-Smirnov tests. TreeSHAP provides explainable root cause analysis for detected anomalies.
            </p>
          </div>
        </div>

        <div className="flex justify-end pt-2 border-t border-[#EAE5DA]">
          <button
            type="button"
            onClick={() => setShowDocsModal(false)}
            className="px-4 py-2 rounded-xl text-xs font-bold bg-[#FAF8F5] text-[#57534E] hover:bg-[#F5F1EB] border border-[#DDD5C7] transition-colors cursor-pointer"
          >
            Close Specifications
          </button>
        </div>
      </Modal>

    </div>
  );
};

export default Dashboard;
