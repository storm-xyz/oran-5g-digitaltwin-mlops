import React, { useState, useEffect } from 'react';
import {
  FileText,
  Printer,
  X,
  CheckCircle2,
  AlertTriangle,
  Loader2
} from 'lucide-react';
import { Modal } from './Modal';
import { apiGet } from '../api/client';

export const ReportExportModal = ({ isOpen, onClose }) => {
  const [report, setReport] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);

  useEffect(() => {
    if (!isOpen) return;
    setLoading(true);
    setError(null);
    apiGet('/api/reports/incident', { timeout: 12000 })
      .then((data) => {
        if (data) setReport(data);
      })
      .catch((err) => {
        setError(err.message || 'Failed to generate audit report');
      })
      .finally(() => setLoading(false));
  }, [isOpen]);

  const handlePrint = () => {
    window.print();
  };

  const remediations = report?.recent_remediations || [];
  const totalAnomalies = report?.total_anomalies_detected ?? 0;

  return (
    <Modal
      isOpen={isOpen}
      onClose={onClose}
      labelledBy="report-modal-title"
      maxWidth="max-w-4xl"
      backdropClassName="bg-[#1C1917]/55"
      panelClassName="bg-white border border-[#E7E2D8] rounded-2xl shadow-2xl flex flex-col max-h-[90vh] print:max-h-none print:border-none print:shadow-none"
    >
      {/* Modal Controls (Hidden in Print) */}
      <div className="px-6 py-4 bg-[#1C1917] text-white flex items-center justify-between print:hidden">
        <div className="flex items-center gap-2.5">
          <FileText className="w-5 h-5 text-[#34D399]" />
          <h3 id="report-modal-title" className="font-extrabold text-sm tracking-tight">
            O-RAN 5G Network Incident &amp; Intelligence Audit Report
          </h3>
        </div>

        <div className="flex items-center gap-3">
          <button
            type="button"
            onClick={handlePrint}
            disabled={loading || !report}
            className="px-4 py-2 rounded-xl text-xs font-bold bg-[#0F766E] hover:bg-[#115E59] text-white shadow-md flex items-center gap-2 transition cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed"
          >
            <Printer className="w-4 h-4" />
            <span>Print / Export PDF</span>
          </button>

          <button
            type="button"
            onClick={onClose}
            aria-label="Close report modal"
            className="p-1.5 rounded-lg text-stone-300 hover:text-white hover:bg-stone-800 transition cursor-pointer"
          >
            <X className="w-5 h-5" />
          </button>
        </div>
      </div>

      {/* Printable Report Document Body */}
      <div className="p-8 overflow-y-auto space-y-6 text-[#1C1917] print:p-0 print:overflow-visible">
        {loading ? (
          <div className="py-16 flex flex-col items-center justify-center gap-3 text-xs font-mono text-[#57534E]">
            <Loader2 className="w-6 h-6 animate-spin text-[#0F766E]" />
            <span>Compiling live incident &amp; remediation audit report...</span>
          </div>
        ) : error ? (
          <div className="p-4 rounded-xl bg-[#FFF1F2] border border-[#FECDD3] text-[#9F1239] text-xs font-semibold flex items-center gap-2">
            <AlertTriangle className="w-5 h-5 shrink-0 text-[#E11D48]" />
            <span>Could not compile report from /api/reports/incident: {error}</span>
          </div>
        ) : report ? (
          <>
            {/* Official Document Header */}
            <div className="border-b-2 border-[#1C1917] pb-6 flex flex-wrap items-start justify-between gap-4">
              <div>
                <div className="flex items-center gap-2">
                  <h1 className="text-2xl font-black tracking-tight text-[#1C1917]">O-RAN AURA</h1>
                  <span className="px-2 py-0.5 rounded text-xs font-mono font-bold bg-[#1C1917] text-white">5G MLOps</span>
                </div>
                <p className="text-xs text-[#57534E] font-medium mt-1">
                  Autonomous RAN Digital Twin &amp; Closed-Loop AI Intelligence Platform
                </p>
                <p className="text-[11px] text-[#57534E] font-mono mt-0.5">
                  Report Reference ID: {report.report_id}
                </p>
              </div>

              <div className="text-right">
                <span className="text-[11px] text-[#57534E] font-mono block">Generated Timestamp</span>
                <span className="text-xs font-bold font-mono text-[#1C1917]">
                  {report.generated_at ? new Date(report.generated_at).toUTCString() : new Date().toUTCString()}
                </span>
                <span className="inline-block mt-2 px-3 py-1 rounded-full text-xs font-bold font-mono bg-[#ECFDF5] text-[#065F46] border border-[#A7F3D0]">
                  STATUS: LIVE AUDIT
                </span>
              </div>
            </div>

            {/* Section 1: Executive KPI & Health Index */}
            <div className="grid grid-cols-1 sm:grid-cols-4 gap-4">
              <div className="p-4 rounded-xl bg-[#FAF8F5] border border-[#E7E2D8]">
                <span className="text-[11px] text-[#57534E] uppercase font-bold tracking-wider block">Network Health Index</span>
                <span className="text-2xl font-black text-[#0F766E] font-mono">
                  {report.network_health_score != null ? `${Number(report.network_health_score).toFixed(1)}%` : '—'}
                </span>
                <span className="text-[11px] text-[#059669] font-semibold block mt-1">Telemetry Health Score</span>
              </div>

              <div className="p-4 rounded-xl bg-[#FAF8F5] border border-[#E7E2D8]">
                <span className="text-[11px] text-[#57534E] uppercase font-bold tracking-wider block">Anomalies Caught</span>
                <span className="text-2xl font-black text-[#E11D48] font-mono">{totalAnomalies}</span>
                <span className="text-[11px] text-[#57534E] block mt-1">Buffered Events</span>
              </div>

              <div className="p-4 rounded-xl bg-[#FAF8F5] border border-[#E7E2D8]">
                <span className="text-[11px] text-[#57534E] uppercase font-bold tracking-wider block">AI Model</span>
                <span className="text-sm font-black text-[#1C1917] font-mono mt-1 block">
                  {report.model_summary?.model_type || 'Unknown'}
                </span>
                <span className="text-[11px] text-[#0F766E] font-mono font-bold block mt-1">
                  v{report.model_summary?.model_version || '—'}
                </span>
              </div>

              <div className="p-4 rounded-xl bg-[#FAF8F5] border border-[#E7E2D8]">
                <span className="text-[11px] text-[#57534E] uppercase font-bold tracking-wider block">RIC Actions Applied</span>
                <span className="text-2xl font-black text-[#059669] font-mono">{remediations.length}</span>
                <span className="text-[11px] text-[#57534E] font-semibold block mt-1">Executed via E2</span>
              </div>
            </div>

            {/* Section 2: Recent Anomaly Incidents Log */}
            <div className="space-y-3">
              <h3 className="text-xs font-extrabold uppercase tracking-wider text-[#1C1917] border-b border-[#EAE5DA] pb-2">
                1. Detected Network Anomaly Timeline &amp; Incident Log
              </h3>

              {!report.active_incidents?.length ? (
                <p className="text-xs text-[#57534E] italic">
                  No active critical incidents recorded during this monitoring window.
                </p>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead>
                      <tr className="border-b border-[#EAE5DA] text-[11px] font-mono text-[#57534E] uppercase">
                        <th className="pb-2">Target Cell</th>
                        <th className="pb-2">Anomaly Probability</th>
                        <th className="pb-2">Detection Engine</th>
                        <th className="pb-2">Classification</th>
                        <th className="pb-2">Timestamp</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[#EAE5DA]">
                      {report.active_incidents.slice(0, 8).map((item, idx) => (
                        <tr key={idx}>
                          <td className="py-2 font-mono font-bold">{item.cell_id}</td>
                          <td className="py-2 font-mono text-[#E11D48] font-bold">
                            {(Number(item.anomaly_probability || 0) * 100).toFixed(1)}%
                          </td>
                          <td className="py-2 font-mono text-[#57534E]">{item.model_type || 'ML Engine'}</td>
                          <td className="py-2">
                            <span className="px-2 py-0.5 rounded text-[11px] font-mono font-bold bg-[#FFE4E6] text-[#9F1239]">
                              {item.rca_info?.failure_mode_id || item.anomaly_type || 'ANOMALY'}
                            </span>
                          </td>
                          <td className="py-2 font-mono text-[#57534E]">
                            {item.timestamp ? new Date(item.timestamp).toLocaleTimeString() : '—'}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>

            {/* Section 3: Closed-Loop Remediation Audit */}
            <div className="space-y-3">
              <h3 className="text-xs font-extrabold uppercase tracking-wider text-[#1C1917] border-b border-[#EAE5DA] pb-2">
                2. O-RAN Near-RT RIC Closed-Loop Automation Log
              </h3>

              {remediations.length === 0 ? (
                <p className="text-xs text-[#57534E] italic">
                  No automated RIC remediation actions have been triggered in the current server session.
                </p>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead>
                      <tr className="border-b border-[#EAE5DA] text-[11px] font-mono text-[#57534E] uppercase">
                        <th className="pb-2">Action ID</th>
                        <th className="pb-2">Cell</th>
                        <th className="pb-2">xApp Module</th>
                        <th className="pb-2">Policy Action</th>
                        <th className="pb-2">Timestamp</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[#EAE5DA]">
                      {remediations.slice(0, 8).map((rem, idx) => (
                        <tr key={rem.remediation_id || idx}>
                          <td className="py-2 font-mono font-bold text-[#0F766E]">{rem.remediation_id}</td>
                          <td className="py-2 font-mono font-bold">{rem.cell_id}</td>
                          <td className="py-2 font-mono text-[#57534E]">{rem.xapp_executed}</td>
                          <td className="py-2 text-[#1C1917] font-medium flex items-center gap-1">
                            <CheckCircle2 className="w-3.5 h-3.5 text-[#059669] shrink-0" />
                            <span>{rem.action_type}</span>
                          </td>
                          <td className="py-2 font-mono text-[#57534E]">
                            {rem.timestamp ? new Date(rem.timestamp).toLocaleTimeString() : '—'}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>

            {/* Signatures Footer */}
            <div className="pt-8 border-t-2 border-[#1C1917] grid grid-cols-2 gap-8 text-xs">
              <div>
                <span className="text-[11px] text-[#57534E] uppercase font-bold tracking-wider block">
                  O-RAN AI Lead / Engineering Team
                </span>
                <div className="h-12 border-b border-dashed border-[#DDD5C7] mt-2" />
                <span className="text-xs font-bold text-[#1C1917] mt-1 block">Graduation Project Team 2026</span>
              </div>
              <div>
                <span className="text-[11px] text-[#57534E] uppercase font-bold tracking-wider block">
                  Academic Supervisor &amp; Defense Committee
                </span>
                <div className="h-12 border-b border-dashed border-[#DDD5C7] mt-2" />
                <span className="text-xs font-bold text-[#1C1917] mt-1 block">Faculty of Engineering</span>
              </div>
            </div>
          </>
        ) : null}
      </div>
    </Modal>
  );
};

export default ReportExportModal;
