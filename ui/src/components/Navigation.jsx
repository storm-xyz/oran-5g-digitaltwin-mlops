import React from 'react';
import {
  Activity,
  Radio,
  Layers,
  TrendingUp,
  UploadCloud,
  Cloud,
  RefreshCw,
  MapPin,
  Cpu,
  Trophy,
  Zap,
  FileText,
  Bot,
  ShieldCheck,
  Network
} from 'lucide-react';

export const Navigation = ({
  activeTab,
  onTabChange,
  wsConnected = false,
  lastUpdate = '',
  onTriggerRetrain,
  onOpenChaosModal,
  onOpenReportModal,
  anomalyCount = 0,
  hasOperatorKey = false
}) => {
  const tabs = [
    { id: 'oran5g',      label: '5G O-RAN Lab',      icon: Radio,       badge: 'CORE' },
    { id: 'srsran',      label: '5G NR Stack',       icon: Network,     badge: 'ZMQ' },
    { id: 'benchmark',   label: 'Model Arena',       icon: Trophy,      badge: null },
    { id: 'copilot',     label: 'Copilot & HITL',    icon: Bot,         badge: 'AI' },
    { id: 'overview',    label: 'LTE Overview',      icon: Activity,    badge: null },
    { id: 'network',     label: 'Live Telemetry',    icon: Radio,       badge: wsConnected ? 'LIVE' : null },
    { id: 'topology',    label: 'Cell Topology',     icon: MapPin,      badge: null },
    { id: 'closedloop',  label: 'LTE Closed-Loop',   icon: Cpu,         badge: anomalyCount > 0 ? String(anomalyCount) : 'xApp' },
    { id: 'mlops',       label: 'MLOps Pipeline',    icon: Layers,      badge: null },
    { id: 'predictions', label: 'Predictions & XAI', icon: TrendingUp,  badge: null },
    { id: 'data',        label: 'Data Ingestion',    icon: UploadCloud, badge: null },
    { id: 'cloud',       label: 'Infrastructure',    icon: Cloud,       badge: null },
  ];

  return (
    <header className="sticky top-0 z-40 border-b border-[#E7E2D8] bg-[#FAF8F5]/95 backdrop-blur-xl transition-colors shadow-cream-sm print:hidden">
      <div className="max-w-7xl mx-auto px-4 sm:px-6">

        {/* Top Tier: Brand, Status, Action Buttons */}
        <div className="py-3 flex items-center justify-between gap-4 border-b border-[#EAE5DA]">

          {/* Left: Platform Logo & Title */}
          <button
            type="button"
            onClick={() => onTabChange('oran5g')}
            className="flex items-center gap-3 text-left cursor-pointer group"
          >
            <div className="relative flex items-center justify-center w-10 h-10 rounded-xl bg-gradient-to-br from-[#115E59] to-[#0F766E] shadow-md shadow-[#115E59]/15">
              <Activity className="w-5 h-5 text-[#F0FDF4]" />
            </div>

            <div>
              <div className="flex items-center gap-2">
                <h1 className="font-extrabold text-[#1C1917] text-base sm:text-lg tracking-tight flex items-center gap-1.5">
                  <span>O-RAN</span>
                  <span className="text-[#0F766E] font-mono">AURA</span>
                </h1>
                <span className="px-2 py-0.5 rounded text-[11px] font-bold font-mono bg-[#E6F4F1] text-[#0F766E] border border-[#BCE3DB] uppercase">
                  Digital Twin
                </span>
              </div>
              <p className="text-xs text-[#57534E] hidden sm:block font-medium">
                5G O-RAN Security &amp; Drift-Aware MLOps Platform (+ LTE Harness)
              </p>
            </div>
          </button>

          {/* Right: Quick Action Controls */}
          <div className="flex items-center gap-2.5">

            {/* Real-time Link Status */}
            <div
              className={`hidden lg:inline-flex items-center gap-2 px-3 py-1.5 rounded-full border text-xs font-semibold font-mono ${
                wsConnected
                  ? 'bg-[#ECFDF5] border-[#A7F3D0] text-[#065F46]'
                  : 'bg-[#FFF1F2] border-[#FECDD3] text-[#9F1239]'
              }`}
              title={lastUpdate ? `Last telemetry poll: ${lastUpdate}` : 'WebSocket connection status'}
            >
              <span className={`w-2 h-2 rounded-full ${wsConnected ? 'bg-[#059669] animate-pulse' : 'bg-[#E11D48]'}`} />
              <span>{wsConnected ? 'Telemetry: Online' : 'Link: Reconnecting'}</span>
              {lastUpdate && (
                <span className="text-[11px] opacity-80 border-l border-current/20 pl-2">
                  {lastUpdate}
                </span>
              )}
            </div>

            {/* Live Chaos Injector Button */}
            <button
              type="button"
              onClick={onOpenChaosModal}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-extrabold bg-[#FFE4E6] hover:bg-[#FECDD3] text-[#BE123C] border border-[#FDA4AF] shadow-sm transition cursor-pointer active:scale-95"
              title="Inject simulated 5G network anomaly for live demonstration"
            >
              <Zap className="w-3.5 h-3.5 fill-[#BE123C]" />
              <span className="hidden sm:inline">Inject Chaos</span>
              <span className="sm:hidden">Chaos</span>
            </button>

            {/* Export Audit Report Button */}
            <button
              type="button"
              onClick={onOpenReportModal}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-bold bg-[#FAF8F5] hover:bg-[#F2ECE1] text-[#1C1917] border border-[#DDD5C7] shadow-sm transition cursor-pointer active:scale-95"
              title="Generate printable PDF incident report"
            >
              <FileText className="w-3.5 h-3.5 text-[#0F766E]" />
              <span className="hidden md:inline">Export Report</span>
            </button>

            {/* Model Sync / Retraining CTA */}
            <button
              type="button"
              onClick={onTriggerRetrain}
              className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-xl text-xs font-bold bg-[#1C1917] hover:bg-[#292524] text-[#FAF8F5] shadow-sm transition cursor-pointer active:scale-95"
              title="Hot-reload MLflow champion model or open training studio"
            >
              <RefreshCw className="w-3.5 h-3.5 text-[#34D399]" />
              <span className="hidden sm:inline">Model Sync</span>
            </button>

            {/* Operator Key Status Badge */}
            <div
              className={`w-8 h-8 rounded-full border flex items-center justify-center text-[10px] font-mono font-bold shadow-inner ${
                hasOperatorKey
                  ? 'bg-[#ECFDF5] border-[#A7F3D0] text-[#065F46]'
                  : 'bg-[#F5F1EB] border-[#DDD5C7] text-[#0F766E]'
              }`}
              title={hasOperatorKey ? 'Node: O-RAN-RIC-01 (Operator API Key set in session)' : 'Node: O-RAN-RIC-01'}
            >
              {hasOperatorKey ? <ShieldCheck className="w-4 h-4 text-[#059669]" /> : 'RIC'}
            </div>

          </div>

        </div>

        {/* Center Navigation Links (Tabs) */}
        <nav
          role="tablist"
          aria-label="Dashboard sections"
          className="flex gap-1 overflow-x-auto lg:flex-wrap py-1.5 scrollbar-none"
        >
          {tabs.map((tab) => {
            const Icon = tab.icon;
            const isSelected = activeTab === tab.id;
            return (
              <button
                key={tab.id}
                type="button"
                role="tab"
                id={`tab-${tab.id}`}
                aria-selected={isSelected}
                aria-controls={`panel-${tab.id}`}
                onClick={() => onTabChange(tab.id)}
                className={`relative inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium whitespace-nowrap transition-all duration-150 cursor-pointer ${
                  isSelected
                    ? 'text-[#0F766E] bg-[#FFFFFF] font-bold shadow-cream-sm border border-[#E7E2D8]'
                    : 'text-[#57534E] hover:text-[#1C1917] hover:bg-[#F2ECE1]/60'
                }`}
              >
                <Icon className={`w-3.5 h-3.5 ${isSelected ? 'text-[#0F766E]' : 'text-[#57534E]'}`} />
                <span>{tab.label}</span>

                {tab.badge && (
                  <span className={`px-1.5 py-0.5 rounded-full text-[10px] font-mono font-bold leading-none ${
                    isSelected ? 'bg-[#0F766E] text-white' : 'bg-[#EAE5DA] text-[#44403C]'
                  }`}>
                    {tab.badge}
                  </span>
                )}

                {isSelected && (
                  <span className="absolute bottom-0 left-3 right-3 h-0.5 rounded-full bg-[#0F766E]" />
                )}
              </button>
            );
          })}
        </nav>

      </div>
    </header>
  );
};

export default Navigation;
