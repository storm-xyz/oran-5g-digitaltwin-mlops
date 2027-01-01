import React, { useState, useEffect, useRef } from 'react';
import {
  Cpu,
  CheckCircle2,
  AlertTriangle,
  ShieldAlert,
  Sliders,
  Zap,
  Loader2,
  Sparkles,
  Activity
} from 'lucide-react';
import { apiGet, apiPost } from '../api/client';

export const ClosedLoopPanel = ({
  anomalyEvent = null,
  latestRcaInfo = null,
  wsConnected = false,
  systemMetrics = null,
  onRemediationApplied,
  onOpenChaosModal,
  currentCell = 'POUT02_e11_b',
}) => {
  const [remediating, setRemediating] = useState(false);
  const [remediationHistory, setRemediationHistory] = useState([]);
  const [historyError, setHistoryError] = useState(null);
  const [feedback, setFeedback] = useState(null);
  const lastHistoryFetchRef = useRef(0);

  const rca = anomalyEvent?.rca_info || latestRcaInfo || null;
  const action = rca?.mitigation_action || {};

  // Throttle automatic history polling on high-frequency anomaly events
  useEffect(() => {
    if (Date.now() - lastHistoryFetchRef.current < 10000) return;
    lastHistoryFetchRef.current = Date.now();
    let active = true;
    apiGet('/api/ric/remediations', { timeout: 10000 })
      .then((data) => {
        if (active && Array.isArray(data?.remediations)) {
          setRemediationHistory(data.remediations);
          setHistoryError(null);
        }
      })
      .catch((err) => {
        if (active) setHistoryError(err.message || 'Could not load remediation history');
      });
    return () => { active = false; };
  }, [anomalyEvent]);

  const handleExecuteRemediation = async () => {
    if (!rca) return;
    setRemediating(true);
    setFeedback(null);
    try {
      const payload = {
        cell_id: anomalyEvent?.cell_id || currentCell,
        failure_mode_id: rca.failure_mode_id || 'congestion',
        command: action.command || 'TRIGGER_HANDOVER_POLICY_LOAD_BALANCE',
        parameters: action.parameters || {},
      };

      const data = await apiPost('/api/ric/remediate', payload, { timeout: 15000, includeApiKey: true });
      setFeedback({
        type: 'success',
        msg_en: data.message_en,
        msg_ar: data.message_ar,
      });

      setRemediationHistory((prev) => [data, ...prev]);

      if (onRemediationApplied) {
        onRemediationApplied(data);
      }
    } catch (err) {
      setFeedback({
        type: 'error',
        msg_en: err.message || 'Remediation execution failed',
        msg_ar: 'فشل في تنفيذ إجراء المعالجة الذاتية',
      });
    } finally {
      setRemediating(false);
    }
  };

  return (
    <div className="space-y-6 animate-fade-in">
      {/* Top Banner: Cohesive Creamy/Teal RIC Context */}
      <div className="p-6 rounded-2xl bg-[#FFFFFF] border border-[#E7E2D8] shadow-cream-sm relative overflow-hidden">
        <div className="relative z-10 flex flex-col md:flex-row md:items-center justify-between gap-6">
          <div className="space-y-2">
            <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-[#E6F4F1] border border-[#BCE3DB] text-[#0F766E] text-xs font-mono font-bold uppercase tracking-wider">
              <Cpu className="w-3.5 h-3.5" />
              <span>O-RAN Near-RT RIC Closed-Loop Controller (xApp Layer)</span>
            </div>
            <h2 className="text-xl sm:text-2xl font-extrabold tracking-tight text-[#1C1917]">
              Closed-Loop Decision Simulation (no RAN attached)
            </h2>
            <p className="text-xs sm:text-sm text-[#57534E] max-w-2xl leading-relaxed">
              The Near-RT RIC is simulated: it takes the replayed telemetry, evaluates ML anomaly predictions, diagnoses root cause via RCA + SHAP, and simulates the corrective xApp policy.
            </p>
          </div>

          <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-3">
            <div className="p-3.5 rounded-xl bg-[#FAF8F5] border border-[#E7E2D8] text-center min-w-[125px]">
              <span className="text-[11px] text-[#57534E] font-mono block">API Latency</span>
              <span className="text-lg font-bold font-mono text-[#0F766E]">
                {systemMetrics?.api_latency_ms != null ? `${Number(systemMetrics.api_latency_ms).toFixed(1)} ms` : '—'}
              </span>
            </div>
            <div className="p-3.5 rounded-xl bg-[#FAF8F5] border border-[#E7E2D8] text-center min-w-[125px]">
              <span className="text-[11px] text-[#57534E] font-mono block">WebSocket Link</span>
              <span className={`text-lg font-bold font-mono ${wsConnected ? 'text-[#059669]' : 'text-[#E11D48]'}`}>
                {wsConnected ? 'ONLINE' : 'OFFLINE'}
              </span>
            </div>
          </div>
        </div>
      </div>

      {/* Main Grid: Live Diagnosis & Action Executor */}
      {!rca ? (
        <div className="bg-white p-10 rounded-2xl border border-[#E7E2D8] shadow-cream-sm text-center space-y-3">
          <div className="w-12 h-12 mx-auto rounded-2xl bg-[#ECFDF5] border border-[#A7F3D0] flex items-center justify-center text-[#059669]">
            <CheckCircle2 className="w-6 h-6" />
          </div>
          <h3 className="text-base font-extrabold text-[#1C1917]">No Active Radio Fault Detected</h3>
          <p className="text-xs text-[#57534E] max-w-md mx-auto">
            All monitored gNodeB sectors are operating nominally. Inject a fault scenario or wait for a live anomaly event to inspect RCA diagnosis and run an xApp remediation.
          </p>
          {onOpenChaosModal && (
            <button
              type="button"
              onClick={onOpenChaosModal}
              className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl text-xs font-bold bg-[#FFE4E6] hover:bg-[#FECDD3] text-[#BE123C] border border-[#FDA4AF] cursor-pointer transition"
            >
              <Zap className="w-4 h-4" />
              <span>Inject Chaos Scenario to Test Closed-Loop</span>
            </button>
          )}
        </div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
          {/* Left Column: Failure Mode Diagnosis (5 Cols) */}
          <div className="lg:col-span-5 bg-white p-6 rounded-2xl border border-[#E7E2D8] shadow-cream-sm space-y-5">
            <div className="flex items-center justify-between border-b border-[#EAE5DA] pb-3.5">
              <div className="flex items-center gap-2">
                <ShieldAlert className="w-5 h-5 text-[#E11D48]" />
                <h3 className="text-sm font-extrabold text-[#1C1917]">Root Cause Diagnosis (RCA)</h3>
              </div>
              <span className="px-2 py-0.5 rounded text-[11px] font-mono font-bold bg-[#FFE4E6] text-[#9F1239]">
                {rca.severity || 'HIGH'} SEVERITY
              </span>
            </div>

            <div className="p-4 rounded-xl bg-[#FAF8F5] border border-[#E7E2D8] space-y-3">
              <div className="flex items-center justify-between gap-2">
                <span className="text-xs font-bold text-[#1C1917]">{rca.name_en}</span>
                <span className="text-xs font-mono font-bold text-[#0F766E] shrink-0">
                  {Math.round((rca.confidence || 0.85) * 100)}% RCA Match
                </span>
              </div>

              <div className="w-full h-2 bg-[#E7E2D8] rounded-full overflow-hidden">
                <div
                  className="h-full bg-gradient-to-r from-[#0F766E] to-[#E11D48] rounded-full transition-all duration-500"
                  style={{ width: `${Math.round((rca.confidence || 0.85) * 100)}%` }}
                />
              </div>

              {rca.name_ar && (
                <p className="text-xs text-[#0F766E] font-medium" dir="rtl">
                  {rca.name_ar}
                </p>
              )}

              <p className="text-xs text-[#57534E] leading-relaxed">{rca.description_en}</p>
            </div>

            <div className="space-y-2">
              <span className="text-[11px] font-bold uppercase tracking-wider text-[#57534E]">Evaluated Fault Context</span>
              <div className="grid grid-cols-2 gap-2 text-xs">
                <div className="p-2.5 rounded-lg bg-[#FAF8F5] border border-[#E7E2D8]">
                  <span className="text-[11px] text-[#57534E] block">Target Sector</span>
                  <span className="font-mono font-bold text-[#1C1917]">{anomalyEvent?.cell_id || currentCell}</span>
                </div>
                <div className="p-2.5 rounded-lg bg-[#FAF8F5] border border-[#E7E2D8]">
                  <span className="text-[11px] text-[#57534E] block">Fault Domain</span>
                  <span className="font-mono font-bold text-[#0F766E]">{rca.category || 'Radio Access'}</span>
                </div>
              </div>
            </div>
          </div>

          {/* Right Column: Recommended O-RAN Action & Execution Trigger (7 Cols) */}
          <div className="lg:col-span-7 bg-white p-6 rounded-2xl border border-[#E7E2D8] shadow-cream-sm flex flex-col justify-between space-y-6">
            <div className="space-y-4">
              <div className="flex items-center justify-between border-b border-[#EAE5DA] pb-3.5">
                <div className="flex items-center gap-2">
                  <Sliders className="w-5 h-5 text-[#0F766E]" />
                  <h3 className="text-sm font-extrabold text-[#1C1917]">Recommended Near-RT RIC xApp Policy</h3>
                </div>
                <span className="px-2.5 py-0.5 rounded-full text-[11px] font-mono font-bold bg-[#E6F4F1] text-[#0F766E] border border-[#BCE3DB]">
                  {action.xapp || 'Traffic-Steering-xApp'}
                </span>
              </div>

              <div className="p-4 rounded-xl bg-gradient-to-r from-[#F0FDF4] to-[#ECFDF5] border border-[#A7F3D0] space-y-3">
                <div className="flex items-start justify-between gap-4">
                  <div>
                    <h4 className="text-sm font-bold text-[#065F46] flex items-center gap-1.5">
                      <Sparkles className="w-4 h-4 text-[#059669]" />
                      <span>{action.title_en || 'Apply Remediation'}</span>
                    </h4>
                    {action.title_ar && (
                      <p className="text-xs text-[#047857] mt-0.5" dir="rtl">
                        {action.title_ar}
                      </p>
                    )}
                  </div>
                  <span className="text-xs font-mono font-bold px-2 py-1 rounded bg-[#059669] text-white shrink-0">
                    {action.action_type || 'Automated Policy'}
                  </span>
                </div>

                <div className="p-3 rounded-lg bg-white/85 border border-[#A7F3D0]/60 text-xs text-[#065F46] space-y-1">
                  <span className="font-bold block">Estimated Network Impact:</span>
                  <p className="text-[#047857]">Design target (not measured): {action.estimated_impact || 'restore nominal cell KPIs'}</p>
                </div>

                {action.parameters && (
                  <div className="flex flex-wrap gap-2 pt-1">
                    {Object.entries(action.parameters).map(([key, val]) => (
                      <span
                        key={key}
                        className="px-2 py-1 rounded bg-[#DCFCE7] border border-[#86EFAC] text-[11px] font-mono text-[#166534]"
                      >
                        <strong>{key}:</strong> {String(val)}
                      </span>
                    ))}
                  </div>
                )}
              </div>

              {feedback && (
                <div
                  className={`p-4 rounded-xl text-xs font-medium flex items-start gap-3 ${
                    feedback.type === 'success'
                      ? 'bg-[#ECFDF5] border border-[#A7F3D0] text-[#065F46]'
                      : 'bg-[#FFF1F2] border border-[#FECDD3] text-[#9F1239]'
                  }`}
                >
                  {feedback.type === 'success' ? (
                    <CheckCircle2 className="w-5 h-5 text-[#059669] shrink-0 mt-0.5" />
                  ) : (
                    <AlertTriangle className="w-5 h-5 text-[#E11D48] shrink-0 mt-0.5" />
                  )}
                  <div>
                    <p className="font-bold">{feedback.msg_en}</p>
                    {feedback.msg_ar && <p className="mt-0.5" dir="rtl">{feedback.msg_ar}</p>}
                  </div>
                </div>
              )}
            </div>

            <div className="pt-4 border-t border-[#EAE5DA] flex flex-wrap items-center justify-between gap-4">
              <span className="text-xs text-[#57534E]">
                Simulation only: resets this cell's simulated KPIs. No RAN is changed.
              </span>

              <button
                type="button"
                onClick={handleExecuteRemediation}
                disabled={remediating}
                className="px-6 py-3 rounded-xl text-xs font-extrabold bg-[#0F766E] hover:bg-[#115E59] text-white shadow-lg shadow-[#0F766E]/20 flex items-center gap-2.5 transition-all cursor-pointer active:scale-95 disabled:opacity-50"
              >
                {remediating ? (
                  <>
                    <Loader2 className="w-4 h-4 animate-spin" />
                    <span>Executing RIC Policy...</span>
                  </>
                ) : (
                  <>
                    <Zap className="w-4 h-4 fill-white" />
                    <span>Run Simulated Action</span>
                  </>
                )}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Bottom Section: Execution Log Timeline */}
      <div className="bg-white p-6 rounded-2xl border border-[#E7E2D8] shadow-cream-sm space-y-4">
        <div className="flex items-center justify-between border-b border-[#EAE5DA] pb-3.5">
          <div className="flex items-center gap-2">
            <Activity className="w-5 h-5 text-[#0F766E]" />
            <h3 className="text-sm font-extrabold text-[#1C1917]">Closed-Loop Execution History</h3>
          </div>
          <span className="text-xs text-[#57534E] font-mono">
            Total Logged Actions: {remediationHistory.length}
          </span>
        </div>

        {historyError ? (
          <div className="py-4 text-center text-xs text-[#9F1239] font-mono">
            Could not fetch history ({historyError}).
          </div>
        ) : remediationHistory.length === 0 ? (
          <div className="py-8 text-center text-[#57534E] text-xs">
            No closed-loop actions executed yet. Trigger a chaos anomaly and run the simulated action to see real-time logs.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-[#EAE5DA] text-[11px] font-mono uppercase text-[#57534E]">
                  <th className="pb-2 font-bold">Action ID</th>
                  <th className="pb-2 font-bold">Cell ID</th>
                  <th className="pb-2 font-bold">xApp Module</th>
                  <th className="pb-2 font-bold">Action Type</th>
                  <th className="pb-2 font-bold">Outcome</th>
                  <th className="pb-2 font-bold">Timestamp</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#EAE5DA]">
                {remediationHistory.slice(0, 8).map((item, idx) => (
                  <tr key={item.remediation_id || idx} className="hover:bg-[#FAF8F5] transition">
                    <td className="py-2.5 font-mono text-[#0F766E] font-bold">{item.remediation_id || `ric_act_${idx}`}</td>
                    <td className="py-2.5 font-mono font-bold text-[#1C1917]">{item.cell_id}</td>
                    <td className="py-2.5">
                      <span className="px-2 py-0.5 rounded bg-[#E6F4F1] text-[#0F766E] font-mono text-[11px] font-bold">
                        {item.xapp_executed}
                      </span>
                    </td>
                    <td className="py-2.5 text-[#57534E] font-medium">{item.action_type}</td>
                    <td className="py-2.5">
                      <span className="inline-flex flex-wrap items-center gap-1.5">
                        {item.status === 'remediated_successfully' ? (
                          <span className="inline-flex items-center gap-1 text-[#059669] font-bold">
                            <CheckCircle2 className="w-3.5 h-3.5" />
                            <span>Recovered (simulated)</span>
                          </span>
                        ) : (
                          <span className="font-bold text-[#B91C1C]">
                            {item.status === 'not_recovered' ? 'Did not recover' : 'Not measured'}
                          </span>
                        )}
                        {item.outcome?.escalated && (
                          <span className="px-1.5 py-0.5 rounded bg-[#FFFBEB] text-[#92400E] border border-[#FDE68A] text-[10px] font-mono font-bold">
                            Stage-2 ({item.outcome.attempts}x)
                          </span>
                        )}
                      </span>
                      {item.outcome?.escalated && item.outcome?.attempt1_after && (
                        <div className="mt-1.5 p-2 rounded-lg bg-[#FAF8F5] border border-[#E7E2D8] text-[10px] font-mono text-[#57534E] space-y-0.5">
                          <div className="font-bold text-[#92400E]">
                            Attempt 1 ({item.outcome.attempt1_status === 'remediated_successfully' ? 'recovered' : item.outcome.attempt1_status === 'not_recovered' ? 'not recovered' : 'no feedback'}) → Stage-2:
                          </div>
                          <div className="flex flex-wrap gap-x-2.5 gap-y-0.5">
                            {['sinr_avg', 'prb_util_dl', 'latency_ms', 'rsrp_avg', 'kpi_dcr']
                              .filter((k) => item.outcome.attempt1_after[k] != null && item.outcome.after?.[k] != null && item.outcome.attempt1_after[k] !== item.outcome.after[k])
                              .map((k) => (
                                <span key={k}>
                                  <span className="text-[#1C1917] font-semibold">{k}:</span>{' '}
                                  {Number(item.outcome.attempt1_after[k]).toFixed(1)} → {Number(item.outcome.after[k]).toFixed(1)}
                                </span>
                              ))}
                          </div>
                        </div>
                      )}
                    </td>
                    <td className="py-2.5 font-mono text-[#57534E] text-[11px]">
                      {item.timestamp ? new Date(item.timestamp).toLocaleTimeString('en-US') : '—'}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
};

export default ClosedLoopPanel;
