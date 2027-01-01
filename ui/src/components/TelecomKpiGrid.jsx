import React from 'react';
import {
  Radio,
  Activity,
  Cpu,
  ShieldCheck
} from 'lucide-react';

export const TelecomKpiGrid = ({
  metrics = null,
  modelInfo = null,
  driftData = null,
  retrainingData = null,
  systemMetrics = null,
  anomalyCount = 0,
  lastUpdate = ''
}) => {
  const hasTelemetry =
    metrics &&
    !(metrics.cell_id === 'N/A' && Number(metrics.prb_util_dl || 0) === 0 && Number(metrics.connected_ues || 0) === 0);

  // 1. Active Base Station / Cell Loads
  const prbNum = hasTelemetry && metrics.prb_util_dl != null ? Number(metrics.prb_util_dl) : null;
  const prbUtil = prbNum !== null ? prbNum.toFixed(1) : '—';
  const uesCount = hasTelemetry && metrics.connected_ues != null ? Math.round(Number(metrics.connected_ues)) : '—';
  const cqi = hasTelemetry && metrics.cqi_avg != null ? Number(metrics.cqi_avg).toFixed(1) : '—';
  const throughput = hasTelemetry && metrics.dl_throughput_mbps != null ? Number(metrics.dl_throughput_mbps).toFixed(1) : '—';

  // 2. Current Pipeline Drift Detection Status (Evidently AI)
  const hasDriftCheck = Boolean(driftData && (driftData.total_features > 0 || driftData.last_check));
  const driftShareNum = hasDriftCheck && driftData.drift_share != null ? driftData.drift_share * 100 : null;
  const driftShare = driftShareNum !== null ? driftShareNum.toFixed(1) : '—';
  const isDriftDetected = Boolean(driftData?.drift_detected);
  const driftedFeatures = driftData?.n_drifted_features ?? 0;
  const totalFeatures = driftData?.total_features ?? 0;

  // 3. Automated Retraining Queue & Host Compute Load
  const engineStats = retrainingData?.engine_stats || {};
  const hasEngineStats = Object.keys(engineStats).length > 0;
  const totalRetrains = hasEngineStats ? (engineStats.total_retrains ?? 0) : (retrainingData?.history?.length ?? 0);
  const inCooldown = Boolean(engineStats.in_cooldown);
  const hasCompute = Boolean(systemMetrics && systemMetrics.cpu_percent != null);
  const computeLoadLabel = systemMetrics?.gpu_percent != null ? 'GPU Load' : 'CPU Load';
  const computeUsageNum = systemMetrics?.gpu_percent != null
    ? Number(systemMetrics.gpu_percent)
    : (systemMetrics?.cpu_percent != null ? Number(systemMetrics.cpu_percent) : null);
  const computeUsage = computeUsageNum !== null ? computeUsageNum.toFixed(0) : '—';
  const memoryPercent = systemMetrics?.memory_percent != null ? Number(systemMetrics.memory_percent).toFixed(0) : '—';

  // 4. Adaptive Engine & Anomaly Shield
  const totalDecisions = engineStats.total_decisions ?? 0;
  const modelLoaded = Boolean(modelInfo?.is_loaded);
  const modelAccuracy = modelInfo?.accuracy != null ? `${(Number(modelInfo.accuracy) * 100).toFixed(1)}%` : '—';

  return (
    <section className="space-y-3">
      <div className="flex items-center justify-between">
        <h2 className="text-xs font-bold uppercase tracking-widest text-[#57534E] flex items-center gap-2">
          <span className="w-2 h-2 rounded-full bg-[#0F766E]" />
          Enterprise Telemetry &amp; MLOps Control Matrix
        </h2>
        <span className="text-xs font-mono text-[#57534E]">
          {lastUpdate ? `Updated: ${lastUpdate}` : 'Polling: 5s'}
        </span>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">

        {/* CARD 1: Active Base Station / Cell Loads */}
        <div className="rounded-2xl border border-[#E7E2D8] bg-[#FFFFFF] p-5 flex flex-col justify-between hover:border-[#0F766E]/40 hover:shadow-cream-md transition-all duration-200 shadow-cream-sm group">
          <div>
            <div className="flex items-center justify-between">
              <span className="text-xs font-bold text-[#57534E] uppercase tracking-wider">Base Station Load</span>
              <div className="w-8 h-8 rounded-xl bg-[#ECFDF5] border border-[#A7F3D0] flex items-center justify-center text-[#065F46] group-hover:scale-105 transition-transform">
                <Radio className="w-4 h-4" />
              </div>
            </div>

            <div className="mt-3">
              <div className="flex items-baseline gap-1.5">
                <span className="text-2xl lg:text-3xl font-extrabold font-mono text-[#1C1917]">
                  {prbUtil}{prbNum !== null ? '%' : ''}
                </span>
                <span className="text-xs font-bold text-[#57534E]">PRB DL</span>
              </div>
              <p className="text-xs text-[#57534E] mt-1 font-medium">
                DL Traffic: <strong className="text-[#1C1917]">{throughput}{throughput !== '—' ? ' Mbps' : ''}</strong>
              </p>
            </div>
          </div>

          <div className="mt-4 pt-3 border-t border-[#EAE5DA] space-y-2">
            <div className="flex items-center justify-between text-xs text-[#57534E] font-mono font-medium">
              <span>Active UEs: <strong className="text-[#1C1917]">{uesCount}</strong></span>
              <span>CQI: <strong className="text-[#0F766E]">{cqi}{cqi !== '—' ? '/15' : ''}</strong></span>
            </div>
            <div className="w-full bg-[#EAE5DA] h-1.5 rounded-full overflow-hidden">
              <div
                className={`h-full rounded-full transition-all duration-500 ${
                  prbNum === null ? 'bg-[#D6D3D1]' : prbNum > 85 ? 'bg-[#E11D48]' : prbNum > 70 ? 'bg-[#D97706]' : 'bg-[#059669]'
                }`}
                style={{ width: `${prbNum !== null ? Math.min(100, Math.max(0, prbNum)) : 0}%` }}
              />
            </div>
          </div>
        </div>

        {/* CARD 2: Pipeline Drift Detection Status */}
        <div className="rounded-2xl border border-[#E7E2D8] bg-[#FFFFFF] p-5 flex flex-col justify-between hover:border-[#0284C7]/40 hover:shadow-cream-md transition-all duration-200 shadow-cream-sm group">
          <div>
            <div className="flex items-center justify-between">
              <span className="text-xs font-bold text-[#57534E] uppercase tracking-wider">Drift Detection</span>
              <div className="w-8 h-8 rounded-xl bg-[#F0F9FF] border border-[#BAE6FD] flex items-center justify-center text-[#0369A1] group-hover:scale-105 transition-transform">
                <Activity className="w-4 h-4" />
              </div>
            </div>

            <div className="mt-3">
              <div className="flex items-baseline gap-1.5">
                <span className="text-2xl lg:text-3xl font-extrabold font-mono text-[#1C1917]">
                  {driftShare}{driftShareNum !== null ? '%' : ''}
                </span>
                <span className="text-xs font-bold text-[#57534E]">Drift Share</span>
              </div>
              <p className="text-xs text-[#57534E] mt-1 font-medium">
                {!hasDriftCheck ? (
                  <span className="text-[#57534E]">Awaiting drift evaluation</span>
                ) : isDriftDetected ? (
                  <span className="text-[#E11D48] font-bold">Feature Shift Detected</span>
                ) : (
                  <span className="text-[#059669] font-bold">Distribution In-Bounds</span>
                )}
              </p>
            </div>
          </div>

          <div className="mt-4 pt-3 border-t border-[#EAE5DA] space-y-2">
            <div className="flex items-center justify-between text-xs text-[#57534E] font-mono font-medium">
              <span>Drifted Features</span>
              <span className={driftedFeatures > 0 ? 'text-[#D97706] font-bold' : 'text-[#1C1917]'}>
                {hasDriftCheck ? `${driftedFeatures} / ${totalFeatures}` : '—'}
              </span>
            </div>
            <div className="w-full bg-[#EAE5DA] h-1.5 rounded-full overflow-hidden">
              <div
                className={`h-full rounded-full transition-all duration-500 ${
                  driftShareNum === null ? 'bg-[#D6D3D1]' : isDriftDetected ? 'bg-[#E11D48]' : driftShareNum > 20 ? 'bg-[#D97706]' : 'bg-[#0284C7]'
                }`}
                style={{ width: `${driftShareNum !== null ? Math.min(100, Math.max(0, driftShareNum)) : 0}%` }}
              />
            </div>
          </div>
        </div>

        {/* CARD 3: Automated Retraining Queue & Compute Load */}
        <div className="rounded-2xl border border-[#E7E2D8] bg-[#FFFFFF] p-5 flex flex-col justify-between hover:border-[#7C3AED]/40 hover:shadow-cream-md transition-all duration-200 shadow-cream-sm group">
          <div>
            <div className="flex items-center justify-between">
              <span className="text-xs font-bold text-[#57534E] uppercase tracking-wider">Retraining &amp; Compute</span>
              <div className="w-8 h-8 rounded-xl bg-[#FAF5FF] border border-[#DDD6FE] flex items-center justify-center text-[#6D28D9] group-hover:scale-105 transition-transform">
                <Cpu className="w-4 h-4" />
              </div>
            </div>

            <div className="mt-3">
              <div className="flex items-baseline gap-1.5">
                <span className="text-2xl lg:text-3xl font-extrabold font-mono text-[#1C1917]">
                  {computeUsage}{computeUsageNum !== null ? '%' : ''}
                </span>
                <span className="text-xs font-bold text-[#57534E]">{computeLoadLabel}</span>
              </div>
              <p className="text-xs text-[#57534E] mt-1 font-medium">
                Retrains: <strong className="text-[#1C1917]">{retrainingData ? `${totalRetrains} Runs` : '—'}</strong>
              </p>
            </div>
          </div>

          <div className="mt-4 pt-3 border-t border-[#EAE5DA] space-y-2">
            <div className="flex items-center justify-between text-xs text-[#57534E] font-mono font-medium">
              <span>RAM: <strong className="text-[#1C1917]">{memoryPercent}{memoryPercent !== '—' ? '%' : ''}</strong></span>
              <span className={inCooldown ? 'text-[#D97706] font-bold' : hasEngineStats ? 'text-[#059669] font-bold' : 'text-[#57534E]'}>
                {!retrainingData ? 'Syncing...' : !hasEngineStats ? 'Not synced' : inCooldown ? 'Cooldown' : 'Worker Ready'}
              </span>
            </div>
            <div className="w-full bg-[#EAE5DA] h-1.5 rounded-full overflow-hidden">
              <div
                className={`h-full rounded-full transition-all duration-500 ${hasCompute ? 'bg-[#7C3AED]' : 'bg-[#D6D3D1]'}`}
                style={{ width: `${computeUsageNum !== null ? Math.min(100, Math.max(0, computeUsageNum)) : 0}%` }}
              />
            </div>
          </div>
        </div>

        {/* CARD 4: Adaptive Engine & Anomaly Guard */}
        <div className="rounded-2xl border border-[#E7E2D8] bg-[#FFFFFF] p-5 flex flex-col justify-between hover:border-[#059669]/40 hover:shadow-cream-md transition-all duration-200 shadow-cream-sm group">
          <div>
            <div className="flex items-center justify-between">
              <span className="text-xs font-bold text-[#57534E] uppercase tracking-wider">Anomaly Guard</span>
              <div className={`w-8 h-8 rounded-xl border flex items-center justify-center group-hover:scale-105 transition-transform ${
                anomalyCount > 0 ? 'bg-[#FFF1F2] border-[#FECDD3] text-[#E11D48]' : 'bg-[#ECFDF5] border-[#A7F3D0] text-[#065F46]'
              }`}>
                <ShieldCheck className="w-4 h-4" />
              </div>
            </div>

            <div className="mt-3">
              <div className="flex items-baseline gap-1.5">
                <span className={`text-2xl lg:text-3xl font-extrabold font-mono ${anomalyCount > 0 ? 'text-[#E11D48]' : 'text-[#065F46]'}`}>
                  {anomalyCount}
                </span>
                <span className="text-xs font-bold text-[#57534E]">Anomalies</span>
              </div>
              <p className="text-xs text-[#57534E] mt-1 font-medium">
                Eval Checks: <strong className="text-[#1C1917]">{hasEngineStats ? `${totalDecisions} cycles` : '—'}</strong>
              </p>
            </div>
          </div>

          <div className="mt-4 pt-3 border-t border-[#EAE5DA] space-y-2">
            <div className="flex items-center justify-between text-xs text-[#57534E] font-mono font-medium">
              <span className={`font-bold ${modelLoaded ? 'text-[#065F46]' : 'text-[#92400E]'}`}>
                {modelInfo ? (modelLoaded ? 'ML Champion' : 'Rule Fallback') : 'Checking...'}
              </span>
              <span className="text-[#57534E]">Acc: {modelAccuracy}</span>
            </div>
            <div className="w-full bg-[#EAE5DA] h-1.5 rounded-full overflow-hidden">
              <div
                className={`h-full rounded-full transition-all duration-500 ${modelLoaded ? 'bg-[#059669]' : 'bg-[#D97706]'}`}
                style={{ width: `${modelInfo?.accuracy != null ? Math.min(100, Number(modelInfo.accuracy) * 100) : 0}%` }}
              />
            </div>
          </div>
        </div>

      </div>
    </section>
  );
};

export default TelecomKpiGrid;
