import React, { useState, useEffect, useRef } from 'react';
import {
  Zap,
  X,
  Radio,
  Users,
  SignalZero,
  ZapOff,
  PhoneOff,
  AlertTriangle,
  CheckCircle2,
  Sliders,
  Play,
  Loader2
} from 'lucide-react';
import { Modal } from './Modal';
import { apiGet, apiPost } from '../api/client';

const iconMap = {
  Radio,
  Users,
  SignalZero,
  ZapOff,
  PhoneOff,
};

const FALLBACK_PRESETS = [
  {
    id: 'interference',
    title: 'Severe Radio Interference',
    title_ar: 'تشويش راديوي حاد',
    icon: 'Radio',
    severity: 'CRITICAL',
    description: 'Drops SINR to 2.1 dB and CQI to 2.0. Causes packet loss and channel fading.',
  },
  {
    id: 'congestion',
    title: 'Massive Traffic Congestion',
    title_ar: 'ازدحام خانق في الشبكة',
    icon: 'Users',
    severity: 'HIGH',
    description: 'PRB DL hits 96.5%, Connected UEs jump to 650. Exhausts radio resource blocks.',
  },
  {
    id: 'coverage_hole',
    title: 'Coverage Hole / Shadowing',
    title_ar: 'فجوة تغطية وإشارة ضعيفة',
    icon: 'SignalZero',
    severity: 'MEDIUM',
    description: 'RSRP drops to -118 dBm. Users enter severe cell-edge attenuation.',
  },
  {
    id: 'latency_storm',
    title: 'Fronthaul Latency Storm',
    title_ar: 'تأخير حاد في شبكة النقل',
    icon: 'ZapOff',
    severity: 'HIGH',
    description: 'Fronthaul sync drift: Latency explodes to 125 ms with 6.2% packet drops.',
  },
  {
    id: 'call_drop_wave',
    title: 'Radio Link Drop Spike',
    title_ar: 'انقطاع حاد في المكالمات',
    icon: 'PhoneOff',
    severity: 'CRITICAL',
    description: 'Drop Call Rate spikes to 4.8%, RRC success rate collapses to 91.2%.',
  },
];

export const ChaosInjectorModal = ({ isOpen, onClose, onChaosInjected, targetCell = 'POUT02_e11_b' }) => {
  const [presets, setPresets] = useState(FALLBACK_PRESETS);
  const [selectedScenario, setSelectedScenario] = useState('interference');
  const [cellId, setCellId] = useState(targetCell);
  const [loading, setLoading] = useState(false);
  const [successMsg, setSuccessMsg] = useState(null);
  const [errorMsg, setErrorMsg] = useState(null);
  const [customMode, setCustomMode] = useState(false);
  const closeTimerRef = useRef(null);

  const [customMetrics, setCustomMetrics] = useState({
    prb_util_dl: 88,
    sinr_avg: 3.5,
    latency_ms: 65,
    rsrp_avg: -105,
    connected_ues: 250,
  });

  useEffect(() => {
    if (!isOpen) return;
    setSuccessMsg(null);
    setErrorMsg(null);
    apiGet('/api/chaos/presets', { timeout: 8000 })
      .then((data) => {
        if (Array.isArray(data?.presets) && data.presets.length > 0) {
          setPresets(data.presets);
        }
      })
      .catch(() => {
        setPresets(FALLBACK_PRESETS);
      });
  }, [isOpen]);

  useEffect(() => {
    return () => {
      if (closeTimerRef.current) clearTimeout(closeTimerRef.current);
    };
  }, []);

  const handleInject = async () => {
    setLoading(true);
    setSuccessMsg(null);
    setErrorMsg(null);
    try {
      const payload = {
        scenario_id: selectedScenario,
        cell_id: cellId,
        custom_overrides: customMode ? customMetrics : null,
      };

      const data = await apiPost('/api/chaos/inject', payload, { timeout: 15000, includeApiKey: true });
      setSuccessMsg(`Scenario [${selectedScenario}] injected into cell ${cellId} and broadcast live.`);
      if (onChaosInjected) {
        onChaosInjected(data);
      }
      closeTimerRef.current = setTimeout(() => {
        setSuccessMsg(null);
        onClose();
      }, 1200);
    } catch (err) {
      setErrorMsg(err.message || 'Failed to inject chaos anomaly');
    } finally {
      setLoading(false);
    }
  };

  return (
    <Modal
      isOpen={isOpen}
      onClose={onClose}
      labelledBy="chaos-modal-title"
      maxWidth="max-w-2xl"
      backdropClassName="bg-[#1C1917]/55"
      panelClassName="bg-[#FAF8F5] border border-[#E2DDD3] rounded-2xl shadow-2xl"
    >
      {/* Header */}
      <div className="px-6 py-4 bg-[#FFFFFF] border-b border-[#E7E2D8] flex items-center justify-between">
        <div className="flex items-center gap-3">
          <div className="p-2 rounded-xl bg-[#FFE4E6] border border-[#FDA4AF] text-[#E11D48]">
            <Zap className="w-5 h-5" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <h3 id="chaos-modal-title" className="font-extrabold text-base tracking-tight text-[#1C1917]">
                O-RAN Live Chaos &amp; Anomaly Injector
              </h3>
              <span className="px-2 py-0.5 rounded text-[11px] font-mono font-bold bg-[#E11D48] text-white uppercase">
                Demo Mode
              </span>
            </div>
            <p className="text-xs text-[#57534E]">
              Inject realistic 5G network fault scenarios on-demand to demonstrate live AI detection &amp; RCA.
            </p>
          </div>
        </div>
        <button
          type="button"
          onClick={onClose}
          aria-label="Close chaos injector modal"
          className="p-1.5 rounded-lg text-[#57534E] hover:text-[#1C1917] hover:bg-[#F5F1EB] transition cursor-pointer"
        >
          <X className="w-5 h-5" />
        </button>
      </div>

      {/* Body */}
      <div className="p-6 max-h-[75vh] overflow-y-auto space-y-5">
        {/* Target Cell Selector */}
        <div className="flex flex-wrap items-center justify-between gap-3 bg-white p-3.5 rounded-xl border border-[#E7E2D8] shadow-sm">
          <div>
            <label htmlFor="chaos-cell-select" className="text-xs font-bold text-[#1C1917] block">
              Target 5G Cell Identifier
            </label>
            <span className="text-[11px] text-[#57534E]">Select base station sector to inject the anomaly stream into</span>
          </div>
          <select
            id="chaos-cell-select"
            value={cellId}
            onChange={(e) => setCellId(e.target.value)}
            className="px-3 py-1.5 rounded-lg border border-[#DDD5C7] text-xs font-mono font-bold bg-[#FDFCFA] text-[#0F766E] focus:outline-none focus:ring-2 focus:ring-[#0F766E]"
          >
            <option value="POUT02_e11_b">POUT02_e11_b (Sector Alpha - Active)</option>
            <option value="POUT02_e11_a">POUT02_e11_a (Sector Beta)</option>
            <option value="POUT02_e11_c">POUT02_e11_c (Sector Gamma)</option>
            <option value="ABECOUTA_e1">ABECOUTA_e1 (Downtown Sector 1)</option>
            <option value="ABECOUTA_e2">ABECOUTA_e2 (Downtown Sector 2)</option>
            <option value="GIZA_c1">GIZA_c1 (West Corridor)</option>
          </select>
        </div>

        {/* Mode Switcher */}
        <div className="flex items-center justify-between">
          <span className="text-xs font-bold uppercase tracking-wider text-[#57534E]">
            Select Fault Scenario Preset
          </span>
          <button
            type="button"
            onClick={() => setCustomMode(!customMode)}
            className="text-xs font-bold text-[#0F766E] hover:underline flex items-center gap-1 cursor-pointer"
          >
            <Sliders className="w-3.5 h-3.5" />
            <span>{customMode ? 'Use Standard Presets' : 'Custom Parameter Sliders'}</span>
          </button>
        </div>

        {!customMode ? (
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            {presets.map((preset) => {
              const IconComponent = iconMap[preset.icon] || Zap;
              const isSelected = selectedScenario === preset.id;
              const isCritical = preset.severity === 'CRITICAL';

              return (
                <button
                  key={preset.id}
                  type="button"
                  onClick={() => setSelectedScenario(preset.id)}
                  aria-pressed={isSelected}
                  className={`text-left p-3.5 rounded-xl border transition-all cursor-pointer flex flex-col justify-between ${
                    isSelected
                      ? 'bg-[#FFF1F2] border-[#E11D48] shadow-md ring-2 ring-[#E11D48]/20'
                      : 'bg-white border-[#E7E2D8] hover:border-[#CBD5E1] hover:bg-[#FDFCFA]'
                  }`}
                >
                  <div className="flex items-start gap-3">
                    <div
                      className={`p-2 rounded-lg shrink-0 ${
                        isSelected
                          ? 'bg-[#E11D48] text-white'
                          : isCritical
                          ? 'bg-[#FFE4E6] text-[#E11D48]'
                          : 'bg-[#FEF3C7] text-[#D97706]'
                      }`}
                    >
                      <IconComponent className="w-4 h-4" />
                    </div>
                    <div className="flex-1 min-w-0">
                      <div className="flex items-center justify-between gap-2">
                        <h4 className="text-xs font-extrabold text-[#1C1917]">{preset.title}</h4>
                        <span
                          className={`text-[10px] font-bold px-1.5 py-0.5 rounded font-mono shrink-0 ${
                            isCritical ? 'bg-[#FFE4E6] text-[#9F1239]' : 'bg-[#FEF3C7] text-[#92400E]'
                          }`}
                        >
                          {preset.severity}
                        </span>
                      </div>
                      {preset.title_ar && (
                        <p className="text-[11px] text-[#0F766E] font-medium mt-0.5" dir="rtl">
                          {preset.title_ar}
                        </p>
                      )}
                      <p className="text-[11px] text-[#57534E] mt-1.5 leading-snug">{preset.description}</p>
                    </div>
                  </div>
                </button>
              );
            })}
          </div>
        ) : (
          <div className="bg-white p-4 rounded-xl border border-[#E7E2D8] space-y-4">
            <div>
              <div className="flex justify-between text-xs font-bold text-[#1C1917] mb-1">
                <label htmlFor="chaos-prb">Downlink PRB Utilization: {customMetrics.prb_util_dl}%</label>
                <span className="font-mono text-[#57534E]">Nominal &lt; 75%</span>
              </div>
              <input
                id="chaos-prb"
                type="range"
                min="10"
                max="100"
                value={customMetrics.prb_util_dl}
                onChange={(e) => setCustomMetrics({ ...customMetrics, prb_util_dl: parseFloat(e.target.value) })}
                className="w-full accent-[#0F766E]"
              />
            </div>

            <div>
              <div className="flex justify-between text-xs font-bold text-[#1C1917] mb-1">
                <label htmlFor="chaos-sinr">Radio SINR: {customMetrics.sinr_avg} dB</label>
                <span className="font-mono text-[#57534E]">Nominal &gt; 12 dB</span>
              </div>
              <input
                id="chaos-sinr"
                type="range"
                min="-5"
                max="30"
                step="0.5"
                value={customMetrics.sinr_avg}
                onChange={(e) => setCustomMetrics({ ...customMetrics, sinr_avg: parseFloat(e.target.value) })}
                className="w-full accent-[#0F766E]"
              />
            </div>

            <div>
              <div className="flex justify-between text-xs font-bold text-[#1C1917] mb-1">
                <label htmlFor="chaos-latency">End-to-End Latency: {customMetrics.latency_ms} ms</label>
                <span className="font-mono text-[#57534E]">Nominal &lt; 20 ms</span>
              </div>
              <input
                id="chaos-latency"
                type="range"
                min="5"
                max="150"
                value={customMetrics.latency_ms}
                onChange={(e) => setCustomMetrics({ ...customMetrics, latency_ms: parseFloat(e.target.value) })}
                className="w-full accent-[#0F766E]"
              />
            </div>

            <div>
              <div className="flex justify-between text-xs font-bold text-[#1C1917] mb-1">
                <label htmlFor="chaos-ues">Active Connected Users: {customMetrics.connected_ues} UEs</label>
              </div>
              <input
                id="chaos-ues"
                type="range"
                min="20"
                max="800"
                value={customMetrics.connected_ues}
                onChange={(e) => setCustomMetrics({ ...customMetrics, connected_ues: parseInt(e.target.value, 10) })}
                className="w-full accent-[#0F766E]"
              />
            </div>
          </div>
        )}

        {successMsg && (
          <div className="p-3 rounded-xl bg-[#ECFDF5] border border-[#A7F3D0] text-[#065F46] text-xs font-semibold flex items-center gap-2">
            <CheckCircle2 className="w-4 h-4 shrink-0 text-[#059669]" />
            <span>{successMsg}</span>
          </div>
        )}

        {errorMsg && (
          <div className="p-3 rounded-xl bg-[#FFF1F2] border border-[#FECDD3] text-[#9F1239] text-xs font-semibold flex items-center gap-2">
            <AlertTriangle className="w-4 h-4 shrink-0 text-[#E11D48]" />
            <span>{errorMsg}</span>
          </div>
        )}
      </div>

      {/* Footer */}
      <div className="px-6 py-4 bg-[#F5F1EB] border-t border-[#E7E2D8] flex flex-wrap items-center justify-between gap-3">
        <span className="text-[11px] text-[#57534E] font-medium">
          Triggering chaos updates live telemetry and runs ML + RCA inference.
        </span>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={onClose}
            disabled={loading}
            className="px-4 py-2 rounded-xl text-xs font-semibold text-[#57534E] hover:bg-[#EAE5DA] transition cursor-pointer"
          >
            Cancel
          </button>
          <button
            type="button"
            onClick={handleInject}
            disabled={loading}
            className="px-5 py-2.5 rounded-xl text-xs font-bold bg-[#E11D48] hover:bg-[#BE123C] text-white shadow-md shadow-[#E11D48]/20 flex items-center gap-2 transition cursor-pointer active:scale-95 disabled:opacity-50"
          >
            {loading ? (
              <>
                <Loader2 className="w-4 h-4 animate-spin" />
                <span>Injecting...</span>
              </>
            ) : (
              <>
                <Play className="w-4 h-4 fill-white" />
                <span>Inject Fault Scenario</span>
              </>
            )}
          </button>
        </div>
      </div>
    </Modal>
  );
};

export default ChaosInjectorModal;
