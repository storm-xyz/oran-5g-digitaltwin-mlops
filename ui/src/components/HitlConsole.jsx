import React, { useState, useEffect, useCallback, useRef } from 'react';
import {
  Bot,
  Check,
  RotateCcw,
  Sparkles,
  CheckCircle2,
  Terminal,
  Zap,
  RefreshCw,
  AlertTriangle
} from 'lucide-react';
import { apiGet, apiPost } from '../api/client';

const SAMPLE_PREVIEW_SUGGESTIONS = [
  {
    id: 'sample-01',
    target: 'POUT02_e11_b (Sample Preview)',
    action: 'Dynamic Spectrum Reallocation & Beam Tilt Adjustment',
    severity: 'High Priority',
    confidence: '98.2%',
    reason: 'Sample offline preview: PRB Utilization high with elevated CQI variance.',
    impact: { throughput: '+24.5 Mbps', latency: '-12.8 ms', dropRate: '-0.04%' },
    beforeConfig: {
      cell_id: 'POUT02_e11_b',
      prb_bandwidth_mhz: 40,
      mimo_layers: 2,
      electrical_downtilt_deg: 3.0,
      scheduler_algorithm: 'proportional_fair',
    },
    proposedConfig: {
      cell_id: 'POUT02_e11_b',
      prb_bandwidth_mhz: 60,
      mimo_layers: 4,
      electrical_downtilt_deg: 5.5,
      scheduler_algorithm: 'ai_traffic_aware',
    },
  },
];

const extractCellId = (target, fallback) => {
  if (!target) return fallback;
  const match = String(target).match(/^([A-Za-z0-9_-]+)/);
  return match ? match[1] : fallback;
};

const inferFailureModeId = (item, anomalyEvent) => {
  const text = `${item?.action || ''} ${item?.reason || ''} ${item?.target || ''}`.toLowerCase();
  if (/interference|sinr|cqi|icic|subband/.test(text)) return 'interference';
  if (/coverage|rsrp|shadow|tilt|power_boost|tx power/.test(text)) return 'coverage_hole';
  if (/latency|urllc|fronthaul|jitter|buffer/.test(text)) return 'latency_storm';
  if (/drop|dcr|rrc|handover|a3|ttt/.test(text)) return 'call_drop_wave';
  return anomalyEvent?.rca_info?.failure_mode_id || 'congestion';
};

export const HitlConsole = ({
  anomalyEvent = null,
  currentCell = 'POUT02_e11_b',
  onActionApplied,
  onOpenChaos,
}) => {
  const [suggestions, setSuggestions] = useState([]);
  const [source, setSource] = useState('loading'); // 'gemini' | 'rules' | 'offline' | 'sample'
  const [loading, setLoading] = useState(false);
  const [fetchError, setFetchError] = useState(null);
  const [selectedId, setSelectedId] = useState(null);
  const [statusMap, setStatusMap] = useState({});
  const [executing, setExecuting] = useState(false);
  const [notification, setNotification] = useState(null);
  const notifTimerRef = useRef(null);
  const lastFetchRef = useRef(0);

  useEffect(() => () => {
    if (notifTimerRef.current) clearTimeout(notifTimerRef.current);
  }, []);

  const fetchSuggestions = useCallback(() => {
    lastFetchRef.current = Date.now();
    setLoading(true);
    setFetchError(null);
    apiGet('/api/copilot/suggestions', { params: { count: 3 }, timeout: 45000 })
      .then((data) => {
        const items = Array.isArray(data?.suggestions) ? data.suggestions : [];
        setSuggestions(items);
        setSource(data?.source || 'rules');
        setSelectedId(items[0]?.id || null);
        setStatusMap({});
      })
      .catch((err) => {
        setFetchError(err.message || 'Backend unreachable');
        setSource('offline');
        setSuggestions([]);
        setSelectedId(null);
      })
      .finally(() => setLoading(false));
  }, []);

  // Each call can cost LLM quota and anomalies arrive every few seconds, so an
  // event refreshes the list at most once a minute. The button is not limited.
  useEffect(() => {
    if (Date.now() - lastFetchRef.current >= 60000) fetchSuggestions();
  }, [anomalyEvent, fetchSuggestions]);

  const current = suggestions.find((s) => s.id === selectedId) || suggestions[0] || null;
  const currentStatus = current ? statusMap[current.id] : null;
  const isSampleMode = source === 'sample';

  const pushNotification = (type, text) => {
    if (notifTimerRef.current) clearTimeout(notifTimerRef.current);
    setNotification({ type, text });
    notifTimerRef.current = setTimeout(() => {
      setNotification(null);
      notifTimerRef.current = null;
    }, 5000);
  };

  const handleApprove = async () => {
    if (!current || executing) return;
    if (isSampleMode) {
      pushNotification('warning', 'Offline preview mode — connect backend to execute live RIC actions.');
      return;
    }

    setExecuting(true);
    try {
      const targetCellId = extractCellId(current.target, currentCell);
      const failureModeId = inferFailureModeId(current, anomalyEvent);
      const res = await apiPost('/api/ric/remediate', {
        cell_id: targetCellId,
        failure_mode_id: failureModeId,
        command: String(current.proposedConfig?.command || current.action || 'APPLY_HITL_POLICY')
          .toUpperCase()
          .replace(/[^A-Z0-9_]+/g, '_')
          .slice(0, 64),
        parameters: current.proposedConfig || {},
      }, { includeApiKey: true });
      setStatusMap((prev) => ({ ...prev, [current.id]: 'approved' }));
      pushNotification('success', res.message_en || `Suggestion ${current.id} deployed to Near-RT RIC.`);
      if (onActionApplied) onActionApplied(res);
    } catch (err) {
      pushNotification('error', `Deployment failed: ${err.message}`);
    } finally {
      setExecuting(false);
    }
  };

  const handleRollback = async () => {
    if (!current || executing) return;
    if (isSampleMode) return;

    setExecuting(true);
    try {
      const targetCellId = extractCellId(current.target, currentCell);
      const failureModeId = inferFailureModeId(current, anomalyEvent);
      const res = await apiPost('/api/ric/remediate', {
        cell_id: targetCellId,
        failure_mode_id: failureModeId,
        command: 'ROLLBACK_BASELINE_POLICY',
        parameters: current.beforeConfig || {},
      }, { includeApiKey: true });
      setStatusMap((prev) => ({ ...prev, [current.id]: 'rolled_back' }));
      pushNotification('info', `Baseline rollback dispatched for ${targetCellId}.`);
      if (onActionApplied) onActionApplied(res);
    } catch (err) {
      pushNotification('error', `Rollback failed: ${err.message}`);
    } finally {
      setExecuting(false);
    }
  };

  const handleReject = () => {
    if (!current) return;
    setStatusMap((prev) => ({ ...prev, [current.id]: 'rejected' }));
    pushNotification('warning', `Suggestion ${current.id} dismissed from the current session queue.`);
  };

  return (
    <div className="rounded-2xl border border-[#E7E2D8] bg-[#FFFFFF] overflow-hidden shadow-cream-md space-y-0">
      {/* Console Top Bar */}
      <div className="p-4 sm:p-5 border-b border-[#E7E2D8] flex flex-wrap items-center justify-between gap-3 bg-[#FAF8F5]">
        <div className="flex items-center gap-3">
          <div className="w-9 h-9 rounded-xl bg-[#ECFDF5] border border-[#A7F3D0] flex items-center justify-center text-[#065F46] shadow-sm">
            <Bot className="w-5 h-5" />
          </div>
          <div>
            <h3 className="font-extrabold text-[#1C1917] text-base flex flex-wrap items-center gap-2">
              <span>Human-in-the-Loop (HITL) Optimization Console</span>
              <span className="px-2 py-0.5 rounded text-[11px] font-mono bg-[#E6F4F1] text-[#0F766E] border border-[#BCE3DB] font-bold">
                Simulated RIC
              </span>
            </h3>
            <p className="text-xs text-[#57534E] font-medium">
              Review AI-proposed xApp configuration diffs and approve their simulated execution
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2">
          {notification && (
            <div
              className={`px-3.5 py-1.5 rounded-xl text-xs font-semibold flex items-center gap-1.5 animate-fade-in shadow-sm ${
                notification.type === 'success'
                  ? 'bg-[#ECFDF5] text-[#065F46] border border-[#A7F3D0]'
                  : notification.type === 'error'
                  ? 'bg-[#FFF1F2] text-[#9F1239] border border-[#FECDD3]'
                  : notification.type === 'info'
                  ? 'bg-[#EFF6FF] text-[#1E40AF] border border-[#BFDBFE]'
                  : 'bg-[#FFFBEB] text-[#92400E] border border-[#FDE68A]'
              }`}
            >
              {notification.type === 'error' ? (
                <AlertTriangle className="w-3.5 h-3.5 shrink-0" />
              ) : (
                <CheckCircle2 className="w-3.5 h-3.5 shrink-0" />
              )}
              <span>{notification.text}</span>
            </div>
          )}

          <button
            type="button"
            onClick={fetchSuggestions}
            disabled={loading}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-[#DDD5C7] bg-[#FFFFFF] hover:bg-[#F5F1EB] text-xs font-bold text-[#0F766E] transition cursor-pointer disabled:opacity-50"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
            <span>
              {source === 'gemini'
                ? 'Gemini · Live KPIs'
                : source === 'rules'
                ? 'Rule engine (RCA)'
                : source === 'sample'
                ? 'Sample Preview'
                : 'Refresh'}
            </span>
          </button>
        </div>
      </div>

      {/* Empty / Offline State vs Split Pane */}
      {suggestions.length === 0 ? (
        <div className="p-10 text-center space-y-3 bg-[#FFFFFF]">
          {loading ? (
            <div className="flex flex-col items-center gap-2 text-xs font-mono text-[#57534E]">
              <div className="w-6 h-6 rounded-full border-2 border-[#0F766E] border-t-transparent animate-spin" />
              <span>Evaluating live KPIs for Near-RT RIC optimization proposals...</span>
            </div>
          ) : fetchError ? (
            <>
              <div className="w-10 h-10 mx-auto rounded-xl bg-[#FFF1F2] border border-[#FECDD3] flex items-center justify-center text-[#E11D48]">
                <AlertTriangle className="w-5 h-5" />
              </div>
              <p className="text-sm font-bold text-[#1C1917]">Suggestions Service Unreachable</p>
              <p className="text-xs text-[#57534E] max-w-md mx-auto">
                Could not load live suggestions ({fetchError}). Retry once the FastAPI backend is online.
              </p>
              <div className="flex justify-center gap-2 pt-1">
                <button
                  type="button"
                  onClick={fetchSuggestions}
                  className="px-4 py-2 rounded-xl text-xs font-bold bg-[#1C1917] text-white cursor-pointer"
                >
                  Retry Live Fetch
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setSuggestions(SAMPLE_PREVIEW_SUGGESTIONS);
                    setSelectedId(SAMPLE_PREVIEW_SUGGESTIONS[0].id);
                    setSource('sample');
                    setFetchError(null);
                  }}
                  className="px-4 py-2 rounded-xl text-xs font-bold bg-[#FAF8F5] text-[#57534E] border border-[#DDD5C7] cursor-pointer"
                >
                  Preview Offline Sample
                </button>
              </div>
            </>
          ) : (
            <>
              <div className="w-10 h-10 mx-auto rounded-xl bg-[#ECFDF5] border border-[#A7F3D0] flex items-center justify-center text-[#059669]">
                <CheckCircle2 className="w-5 h-5" />
              </div>
              <p className="text-sm font-bold text-[#1C1917]">All Cells Nominal — No Pending Optimizations</p>
              <p className="text-xs text-[#57534E] max-w-md mx-auto">
                The latest reading is within the monitoring thresholds. Inject a chaos anomaly or wait for KPI drift to generate Near-RT RIC recommendations.
              </p>
              <div className="flex justify-center gap-2 pt-1">
                {onOpenChaos && (
                  <button
                    type="button"
                    onClick={onOpenChaos}
                    className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl text-xs font-bold bg-[#FFE4E6] text-[#BE123C] border border-[#FDA4AF] cursor-pointer"
                  >
                    <Zap className="w-3.5 h-3.5" />
                    <span>Inject Fault Scenario</span>
                  </button>
                )}
                <button
                  type="button"
                  onClick={fetchSuggestions}
                  className="px-4 py-2 rounded-xl text-xs font-bold bg-[#FAF8F5] text-[#57534E] border border-[#DDD5C7] cursor-pointer"
                >
                  Re-evaluate KPIs
                </button>
              </div>
            </>
          )}
        </div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-12 min-h-[440px]">
          {/* Left Pane: AI Suggestions List */}
          <div className="lg:col-span-5 border-b lg:border-b-0 lg:border-r border-[#E7E2D8] p-4 space-y-3 bg-[#FAF8F5]/60">
            <div className="flex items-center justify-between text-xs text-[#57534E] font-bold uppercase tracking-wider px-1">
              <span>AI Recommendations ({suggestions.length})</span>
              {isSampleMode && (
                <span className="px-2 py-0.5 rounded bg-[#FFFBEB] text-[#92400E] border border-[#FDE68A] text-[10px]">
                  SAMPLE PREVIEW
                </span>
              )}
            </div>

            <div className="space-y-2.5">
              {suggestions.map((item) => {
                const isSelected = item.id === current?.id;
                const status = statusMap[item.id];
                return (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => setSelectedId(item.id)}
                    className={`w-full text-left p-4 rounded-xl border transition-all duration-150 cursor-pointer ${
                      isSelected
                        ? 'bg-[#FFFFFF] border-[#0F766E] shadow-cream-md ring-1 ring-[#0F766E]/20'
                        : 'bg-[#FFFFFF]/70 border-[#E7E2D8] hover:bg-[#FFFFFF] hover:border-[#D8D1C3]'
                    }`}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div className="flex items-center gap-1.5">
                        <span
                          className={`w-2 h-2 rounded-full ${
                            item.severity === 'High Priority'
                              ? 'bg-[#E11D48]'
                              : item.severity === 'Medium Priority'
                              ? 'bg-[#D97706]'
                              : 'bg-[#2563EB]'
                          }`}
                        />
                        <span className="text-[11px] font-mono font-bold text-[#57534E] uppercase">{item.severity}</span>
                      </div>

                      <div className="flex items-center gap-1.5">
                        <span className="text-[11px] font-mono font-bold text-[#0F766E]">{item.confidence}</span>
                        {status === 'approved' && (
                          <span className="px-1.5 py-0.5 rounded bg-[#ECFDF5] text-[#065F46] text-[10px] font-bold border border-[#A7F3D0]">
                            APPROVED
                          </span>
                        )}
                        {status === 'rolled_back' && (
                          <span className="px-1.5 py-0.5 rounded bg-[#EFF6FF] text-[#1E40AF] text-[10px] font-bold border border-[#BFDBFE]">
                            ROLLED BACK
                          </span>
                        )}
                        {status === 'rejected' && (
                          <span className="px-1.5 py-0.5 rounded bg-[#FEF2F2] text-[#9F1239] text-[10px] font-bold border border-[#FECDD3]">
                            DISMISSED
                          </span>
                        )}
                      </div>
                    </div>

                    <p className="text-sm font-bold text-[#1C1917] mt-2">{item.action}</p>
                    <p className="text-xs text-[#57534E] font-mono mt-0.5 font-medium">{item.target}</p>
                    <p className="text-xs text-[#57534E] mt-1.5 line-clamp-2 leading-relaxed">{item.reason}</p>

                    <div className="mt-2.5 pt-2 border-t border-[#EAE5DA] flex items-center justify-between text-[11px] font-mono font-semibold">
                      <span className="text-[#059669]">Throughput: {item.impact?.throughput || '—'}</span>
                      <span className="text-[#0284C7]">Latency: {item.impact?.latency || '—'}</span>
                    </div>
                  </button>
                );
              })}
            </div>
          </div>

          {/* Right Pane: Live Configuration Diff View & Action Controls */}
          {current && (
            <div className="lg:col-span-7 p-5 flex flex-col justify-between space-y-5 bg-[#FFFFFF]">
              <div className="space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-2 pb-3 border-b border-[#E7E2D8]">
                  <div>
                    <span className="text-xs font-mono font-bold text-[#0F766E]">TARGET: {current.target}</span>
                    <h4 className="text-base font-extrabold text-[#1C1917]">{current.action}</h4>
                  </div>

                  <div className="flex items-center gap-2 px-3 py-1.5 rounded-xl bg-[#FAF8F5] border border-[#E7E2D8] text-xs font-mono">
                    <span className="text-[#57534E]">Expected Gain:</span>
                    <span className="text-[#059669] font-bold">{current.impact?.throughput || '—'}</span>
                    <span className="text-[#DDD5C7]">|</span>
                    <span className="text-[#0284C7] font-bold">{current.impact?.latency || '—'}</span>
                  </div>
                </div>

                <div className="p-3.5 rounded-xl bg-[#FAF8F5] border border-[#E7E2D8] space-y-1 text-xs">
                  <div className="flex items-center gap-2 text-[#1C1917] font-bold">
                    <Sparkles className="w-3.5 h-3.5 text-[#0F766E]" />
                    <span>Agent Rationale &amp; Root Cause Analysis</span>
                  </div>
                  <p className="text-[#57534E] leading-relaxed font-normal">{current.reason}</p>
                </div>

                <div className="space-y-2">
                  <div className="flex items-center justify-between text-xs font-mono text-[#57534E] font-semibold">
                    <span>Configuration Diff (JSON State Tree)</span>
                    <span>Left: Baseline · Right: Proposed</span>
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                    <div className="p-3.5 rounded-xl bg-[#FFF5F5] border border-[#FED7D7] font-mono text-xs overflow-x-auto shadow-sm">
                      <div className="flex items-center justify-between text-[11px] text-[#C53030] font-bold mb-2 pb-1 border-b border-[#FEB2B2]">
                        <span>BASELINE STATE</span>
                        <span>- CURRENT</span>
                      </div>
                      <pre className="text-[#9B2C2C] space-y-0.5 leading-tight font-medium">
                        {JSON.stringify(current.beforeConfig, null, 2)}
                      </pre>
                    </div>

                    <div className="p-3.5 rounded-xl bg-[#F0FDF4] border border-[#BBF7D0] font-mono text-xs overflow-x-auto shadow-sm">
                      <div className="flex items-center justify-between text-[11px] text-[#15803D] font-bold mb-2 pb-1 border-b border-[#86EFAC]">
                        <span>PROPOSED ADJUSTMENT</span>
                        <span>+ AI GENERATED</span>
                      </div>
                      <pre className="text-[#166534] space-y-0.5 leading-tight font-medium">
                        {JSON.stringify(current.proposedConfig, null, 2)}
                      </pre>
                    </div>
                  </div>
                </div>
              </div>

              <div className="pt-4 border-t border-[#E7E2D8] flex flex-wrap items-center justify-between gap-3">
                <div className="flex items-center gap-2 text-xs font-mono text-[#57534E]">
                  <Terminal className="w-4 h-4 text-[#0F766E]" />
                  <span>
                    Execution: <strong className="text-[#1C1917]">POST /api/ric/remediate</strong>
                  </span>
                </div>

                <div className="flex items-center gap-2.5">
                  <button
                    type="button"
                    onClick={handleReject}
                    disabled={executing}
                    className="px-4 py-2 rounded-xl text-xs font-bold bg-[#FAF8F5] hover:bg-[#F5F1EB] text-[#57534E] border border-[#DDD5C7] transition-colors cursor-pointer disabled:opacity-50"
                  >
                    Dismiss
                  </button>

                  <button
                    type="button"
                    onClick={handleRollback}
                    disabled={executing || currentStatus !== 'approved' || isSampleMode}
                    className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl text-xs font-bold bg-[#EFF6FF] hover:bg-[#DBEAFE] text-[#1E40AF] border border-[#BFDBFE] transition-colors cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed"
                  >
                    <RotateCcw className="w-3.5 h-3.5" />
                    <span>Rollback</span>
                  </button>

                  <button
                    type="button"
                    onClick={handleApprove}
                    disabled={executing || currentStatus === 'approved' || isSampleMode}
                    className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl text-xs font-bold bg-[#1C1917] hover:bg-[#292524] text-[#FAF8F5] shadow-md shadow-[#1C1917]/15 transition-all cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed active:scale-95"
                  >
                    {executing ? (
                      <>
                        <div className="w-3.5 h-3.5 rounded-full border-2 border-white border-t-transparent animate-spin" />
                        <span>Deploying...</span>
                      </>
                    ) : currentStatus === 'approved' ? (
                      <>
                        <Check className="w-4 h-4 text-[#34D399]" />
                        <span>Deployed &amp; Active</span>
                      </>
                    ) : (
                      <>
                        <Zap className="w-3.5 h-3.5 text-[#FCD34D]" />
                        <span>Approve &amp; Execute</span>
                      </>
                    )}
                  </button>
                </div>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
};

export default HitlConsole;
