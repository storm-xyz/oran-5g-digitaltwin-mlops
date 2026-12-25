import React from 'react';
import {
  Activity,
  Radio,
  Zap,
  ShieldCheck,
  ArrowUpRight,
  Sparkles,
  Layers,
  TrendingUp,
  RefreshCw,
  Server,
  Bot
} from 'lucide-react';

export const HeroSection = ({
  metrics = null,
  modelInfo = null,
  modelLoading = false,
  cellsMetrics = {},
  wsConnected = false,
  onTriggerRetrain,
  onViewModels,
  onExploreDocs,
  onOpenCopilot
}) => {
  const hasTelemetry =
    metrics &&
    !(metrics.cell_id === 'N/A' && Number(metrics.prb_util_dl || 0) === 0 && Number(metrics.connected_ues || 0) === 0);

  const prbVal = hasTelemetry && metrics.prb_util_dl != null ? Number(metrics.prb_util_dl) : null;
  const latVal = hasTelemetry && metrics.latency_ms != null ? Number(metrics.latency_ms) : null;
  const dlVal = hasTelemetry && metrics.dl_throughput_mbps != null ? Number(metrics.dl_throughput_mbps) : null;
  const uesVal = hasTelemetry && metrics.connected_ues != null ? metrics.connected_ues : null;

  const prb = prbVal !== null ? prbVal.toFixed(1) : '—';
  const latency = latVal !== null ? latVal.toFixed(1) : '—';
  const throughput = dlVal !== null ? dlVal.toFixed(1) : '—';
  const ues = uesVal !== null ? uesVal : '—';

  const accuracy = modelInfo?.accuracy != null
    ? `${(Number(modelInfo.accuracy) * 100).toFixed(1)}%`
    : (modelLoading ? '...' : '—');
  const modelType = modelInfo?.model_type || (modelLoading ? 'Syncing...' : 'Unavailable');
  const modelVersion = modelInfo?.model_version || modelInfo?.version || null;
  const modelLoaded = Boolean(modelInfo?.is_loaded);

  const cellEntries = Object.entries(cellsMetrics || {}).slice(0, 4);

  return (
    <div className="relative overflow-hidden rounded-2xl border border-[#E7E2D8] bg-[#FFFFFF] p-6 lg:p-8 shadow-cream-md transition-all duration-300">

      {/* Background warm ambient glow */}
      <div aria-hidden="true" className="absolute -top-24 -left-24 w-96 h-96 bg-[#F5E6D3]/40 rounded-full blur-3xl pointer-events-none" />
      <div aria-hidden="true" className="absolute -bottom-24 -right-24 w-96 h-96 bg-[#DCFCE7]/30 rounded-full blur-3xl pointer-events-none" />

      <div className="relative z-10 grid grid-cols-1 lg:grid-cols-12 gap-8 items-center">

        {/* Left Column: Headline & Actions */}
        <div className="lg:col-span-7 space-y-5">

          {/* Badge Label */}
          <div className="inline-flex items-center gap-2 px-3.5 py-1.5 rounded-full bg-[#ECFDF5] border border-[#A7F3D0] text-[#065F46] text-xs font-bold tracking-wider uppercase shadow-sm">
            <span className="w-2 h-2 rounded-full bg-[#059669] animate-ping" />
            <Sparkles className="w-3.5 h-3.5" />
            <span>Autonomous Telecom Operations</span>
          </div>

          {/* Heading */}
          <h2 className="text-2xl sm:text-3xl lg:text-4xl font-extrabold text-[#1C1917] tracking-tight leading-tight">
            AI-Powered Traffic Congestion &amp;{' '}
            <span className="text-transparent bg-clip-text bg-gradient-to-r from-[#0F766E] via-[#059669] to-[#D97706]">
              Network Optimization
            </span>
          </h2>

          {/* Technical Subtext */}
          <p className="text-[#57534E] text-sm sm:text-base leading-relaxed max-w-2xl font-normal">
            Replays real network KPIs through a digital twin, flags anomalies, explains the cause and
            simulates the corrective action, with drift monitoring and gated retraining.
          </p>

          {/* CTAs */}
          <div className="flex flex-wrap items-center gap-3 pt-1">
            <button
              type="button"
              onClick={onTriggerRetrain}
              className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl bg-[#1C1917] hover:bg-[#292524] text-[#FAF8F5] font-bold text-sm shadow-md shadow-[#1C1917]/15 transition-all duration-200 cursor-pointer active:scale-95"
            >
              <RefreshCw className="w-4 h-4 text-[#34D399]" />
              <span>Model Sync &amp; Training</span>
            </button>

            <button
              type="button"
              onClick={onViewModels}
              className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl bg-[#FAF8F5] hover:bg-[#F5F1EB] text-[#1C1917] border border-[#DDD5C7] font-semibold text-sm transition-all duration-200 cursor-pointer shadow-sm"
            >
              <Layers className="w-4 h-4 text-[#0F766E]" />
              <span>View Live Models</span>
              <ArrowUpRight className="w-3.5 h-3.5 text-[#57534E]" />
            </button>

            {onOpenCopilot && (
              <button
                type="button"
                onClick={onOpenCopilot}
                className="inline-flex items-center gap-2 px-4 py-2.5 rounded-xl bg-[#E6F4F1] hover:bg-[#D5ECE7] text-[#0F766E] border border-[#BCE3DB] text-sm font-semibold transition-colors cursor-pointer"
              >
                <Bot className="w-4 h-4" />
                <span>AI Copilot &amp; HITL</span>
              </button>
            )}

            <button
              type="button"
              onClick={onExploreDocs}
              className="inline-flex items-center gap-2 px-4 py-2.5 rounded-xl bg-transparent hover:bg-[#F5F1EB] text-[#57534E] hover:text-[#1C1917] text-sm transition-colors cursor-pointer font-medium"
            >
              <span>Architecture Specs</span>
            </button>
          </div>

          {/* Architecture Feature Tags */}
          <div className="flex flex-wrap gap-2 pt-3 text-xs text-[#57534E] border-t border-[#EAE5DA]">
            <span className="px-2.5 py-1 rounded-md bg-[#FAF8F5] border border-[#E7E2D8] flex items-center gap-1.5 font-medium">
              <Radio className="w-3 h-3 text-[#0F766E]" /> Simulated Near-RT RIC
            </span>
            <span className="px-2.5 py-1 rounded-md bg-[#FAF8F5] border border-[#E7E2D8] flex items-center gap-1.5 font-medium">
              <ShieldCheck className="w-3 h-3 text-[#2563EB]" /> Evidently AI Drift Watcher
            </span>
            <span className="px-2.5 py-1 rounded-md bg-[#FAF8F5] border border-[#E7E2D8] flex items-center gap-1.5 font-medium">
              <Zap className="w-3 h-3 text-[#D97706]" /> Real-time Anomaly Shield
            </span>
          </div>

        </div>

        {/* Right Column: Live Telemetry Cockpit */}
        <div className="lg:col-span-5">
          <div className="relative rounded-xl border border-[#E7E2D8] bg-[#FAF8F5] p-5 shadow-cream-sm space-y-4">

            {/* Header bar */}
            <div className="flex items-center justify-between border-b border-[#E7E2D8] pb-3">
              <div className="flex items-center gap-2">
                <div className="flex gap-1.5" aria-hidden="true">
                  <span className="w-2.5 h-2.5 rounded-full bg-[#FB7185]" />
                  <span className="w-2.5 h-2.5 rounded-full bg-[#FBBF24]" />
                  <span className="w-2.5 h-2.5 rounded-full bg-[#34D399]" />
                </div>
                <span className="font-mono text-xs font-bold text-[#57534E] ml-2">
                  {hasTelemetry && metrics.cell_id ? `${metrics.cell_id} // TWIN REPLAY` : 'RIC-NODE-PRIMARY'}
                </span>
              </div>
              <div className={`flex items-center gap-1.5 px-2 py-0.5 rounded border text-[11px] font-mono font-bold ${
                wsConnected && hasTelemetry
                  ? 'bg-[#ECFDF5] border-[#A7F3D0] text-[#065F46]'
                  : 'bg-[#F5F1EB] border-[#DDD5C7] text-[#57534E]'
              }`}>
                <span className={`w-1.5 h-1.5 rounded-full ${wsConnected && hasTelemetry ? 'bg-[#059669] animate-pulse' : 'bg-[#78716C]'}`} />
                {wsConnected && hasTelemetry ? 'LIVE FEED' : wsConnected ? 'STANDBY' : 'OFFLINE'}
              </div>
            </div>

            {/* Live Telemetry Metrics */}
            <div className="grid grid-cols-2 gap-3">
              <div className="p-3.5 rounded-xl bg-[#FFFFFF] border border-[#E7E2D8] shadow-cream-sm">
                <div className="flex items-center justify-between text-xs text-[#57534E] font-medium">
                  <span>DL Throughput</span>
                  <Activity className="w-3.5 h-3.5 text-[#0F766E]" />
                </div>
                <div className="mt-1 flex items-baseline gap-1">
                  <span className="text-2xl font-extrabold font-mono text-[#1C1917]">{throughput}</span>
                  {dlVal !== null && <span className="text-xs text-[#57534E]">Mbps</span>}
                </div>
                <div className="w-full bg-[#EAE5DA] h-1.5 rounded-full mt-2.5 overflow-hidden">
                  <div
                    className="bg-[#0F766E] h-full rounded-full transition-all duration-500"
                    style={{ width: `${dlVal !== null ? Math.min(100, (dlVal / 150) * 100) : 0}%` }}
                  />
                </div>
              </div>

              <div className="p-3.5 rounded-xl bg-[#FFFFFF] border border-[#E7E2D8] shadow-cream-sm">
                <div className="flex items-center justify-between text-xs text-[#57534E] font-medium">
                  <span>Air Latency</span>
                  <Zap className="w-3.5 h-3.5 text-[#D97706]" />
                </div>
                <div className="mt-1 flex items-baseline gap-1">
                  <span className="text-2xl font-extrabold font-mono text-[#1C1917]">{latency}</span>
                  {latVal !== null && <span className="text-xs text-[#57534E]">ms</span>}
                </div>
                <div className="w-full bg-[#EAE5DA] h-1.5 rounded-full mt-2.5 overflow-hidden">
                  <div
                    className="bg-[#D97706] h-full rounded-full transition-all duration-500"
                    style={{ width: `${latVal !== null ? Math.min(100, (latVal / 100) * 100) : 0}%` }}
                  />
                </div>
              </div>
            </div>

            {/* Active Model & Live Cells Card */}
            <div className="p-3.5 rounded-xl bg-[#FFFFFF] border border-[#E7E2D8] shadow-cream-sm">
              <div className="flex items-center justify-between">
                <div>
                  <p className="text-[11px] font-bold uppercase tracking-wider text-[#0F766E]">
                    {modelLoaded ? 'Champion Model Performance' : 'Inference Engine Mode'}
                  </p>
                  <p className="text-xs text-[#57534E] mt-0.5 font-medium">
                    {modelType}{modelVersion ? ` · v${modelVersion}` : ''}
                  </p>
                </div>
                <div className="text-right">
                  <div className="text-xl font-extrabold font-mono text-[#065F46]">{accuracy}</div>
                  <div className="text-[11px] text-[#57534E] font-medium">Accuracy vs rule labels</div>
                </div>
              </div>

              <div className="mt-3 pt-2.5 border-t border-[#EAE5DA] flex items-center justify-between text-xs">
                <div className="flex items-center gap-2">
                  <Server className="w-3.5 h-3.5 text-[#57534E]" />
                  <span className="text-[#57534E] font-medium">Cell PRB (synthesized):</span>
                </div>
                <span className="font-mono font-bold text-[#0F766E]">
                  {prbVal !== null ? `${prb}% Utilized` : 'Awaiting stream'}
                </span>
              </div>

              {cellEntries.length > 0 ? (
                <div className="mt-2 grid grid-cols-2 sm:grid-cols-4 gap-1.5">
                  {cellEntries.map(([cId, cMetrics]) => {
                    const cellPrb = Number(cMetrics?.prb_util_dl || 0);
                    const cellSinr = Number(cMetrics?.sinr_avg ?? 18);
                    const status = cellPrb > 85 || cellSinr < 8 ? 'warning' : cellPrb > 70 ? 'elevated' : 'optimal';
                    return (
                      <div
                        key={cId}
                        className={`text-center py-1 px-1.5 rounded-lg text-[11px] font-mono border font-medium ${
                          status === 'warning'
                            ? 'bg-[#FEF2F2] border-[#FECDD3] text-[#9F1239]'
                            : status === 'elevated'
                            ? 'bg-[#EFF6FF] border-[#BFDBFE] text-[#1E40AF]'
                            : 'bg-[#ECFDF5] border-[#A7F3D0] text-[#065F46]'
                        }`}
                        title={cId}
                      >
                        <div className="truncate">{cId}</div>
                        <div className="font-bold">{cellPrb.toFixed(0)}%</div>
                      </div>
                    );
                  })}
                </div>
              ) : (
                <div className="mt-2 py-2 px-3 rounded-lg bg-[#FAF8F5] border border-[#E7E2D8] text-center text-[11px] font-mono text-[#57534E]">
                  Awaiting per-cell telemetry from /api/metrics/cells
                </div>
              )}
            </div>

            {/* Bottom active telemetry stats */}
            <div className="flex items-center justify-between text-[11px] text-[#57534E] font-mono pt-1">
              <span className="flex items-center gap-1">
                <Radio className="w-3 h-3 text-[#57534E]" />
                Active UEs: <strong className="text-[#1C1917]">{ues}</strong>
              </span>
              <span className={`flex items-center gap-1 font-bold ${wsConnected ? 'text-[#059669]' : 'text-[#57534E]'}`}>
                <TrendingUp className="w-3 h-3" />
                {wsConnected ? 'Closed-Loop: Ready' : 'Closed-Loop: Standby'}
              </span>
            </div>

          </div>
        </div>

      </div>
    </div>
  );
};

export default HeroSection;
