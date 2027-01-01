import React, { useEffect, useState, useCallback, useMemo, useRef } from 'react';
import {
  ResponsiveContainer,
  AreaChart,
  Area,
  LineChart,
  Line,
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Legend,
  ReferenceLine,
  Cell,
} from 'recharts';
import {
  RefreshCw,
  Play,
  Pause,
  RotateCcw,
  Terminal,
  Copy,
  Check,
  Search,
  ShieldCheck,
  Radio,
  Cpu,
  Server,
  Smartphone,
  Info,
  Activity,
} from 'lucide-react';
import { apiGet } from '../api/client';

const LOG_COLORS = {
  OK: 'text-[#6EE7B7]',
  SIGNAL: 'text-[#FDE68A]',
  ERROR: 'text-[#FDA4AF]',
  INFO: 'text-[#CBD5E1]',
};

const SOURCE_BADGE = {
  AMF: 'bg-[#0F766E]/30 text-[#5EEAD4] border-[#14B8A6]/40',
  SMF: 'bg-[#0369A1]/30 text-[#7DD3FC] border-[#38BDF8]/40',
  UPF: 'bg-[#6D28D9]/30 text-[#C4B5FD] border-[#A78BFA]/40',
  UE: 'bg-[#B45309]/30 text-[#FDE68A] border-[#FBBF24]/40',
};

const SrsRanLivePanel = () => {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState(null);
  const [autoPoll, setAutoPoll] = useState(true);
  const [lastFetched, setLastFetched] = useState('');

  // Replay playback state (clearly labeled as playback of real captured ZMQ run)
  const [isPlaying, setIsPlaying] = useState(false);
  const [playIdx, setPlayIdx] = useState(null); // null = show full trace
  const playTimerRef = useRef(null);

  // Protocol log filters
  const [logFilter, setLogFilter] = useState('ALL');
  const [logSearch, setLogSearch] = useState('');
  const [copiedCmd, setCopiedCmd] = useState(false);
  const [copiedLogs, setCopiedLogs] = useState(false);

  const loadDetails = useCallback((silent = false) => {
    if (!silent) setRefreshing(true);
    apiGet('/api/5g/ran-stack/details', { timeout: 12000 })
      .then((d) => {
        setData(d);
        setError(null);
        setLastFetched(new Date().toLocaleTimeString());
      })
      .catch((e) => setError(e.message || 'Failed to load 5G NR stack telemetry'))
      .finally(() => {
        setLoading(false);
        setRefreshing(false);
      });
  }, []);

  useEffect(() => {
    loadDetails(false);
  }, [loadDetails]);

  useEffect(() => {
    if (!autoPoll) return undefined;
    const id = setInterval(() => loadDetails(true), 5000);
    return () => clearInterval(id);
  }, [autoPoll, loadDetails]);

  const timeline = useMemo(() => data?.iperf_series?.timeline || [], [data]);
  const policerStartSec = data?.iperf_series?.policer_start_sec ?? 5;

  // Replay stepping through REAL captured 1-second intervals
  useEffect(() => {
    if (!isPlaying) {
      if (playTimerRef.current) clearInterval(playTimerRef.current);
      return undefined;
    }
    playTimerRef.current = setInterval(() => {
      setPlayIdx((prev) => {
        const cur = prev === null ? 0 : prev;
        if (cur >= timeline.length) {
          setIsPlaying(false);
          return timeline.length;
        }
        return cur + 1;
      });
    }, 650);
    return () => {
      if (playTimerRef.current) clearInterval(playTimerRef.current);
    };
  }, [isPlaying, timeline.length]);

  const handleTogglePlay = () => {
    if (timeline.length === 0) return;
    if (isPlaying) {
      setIsPlaying(false);
      return;
    }
    if (playIdx === null || playIdx >= timeline.length) {
      setPlayIdx(1);
    }
    setIsPlaying(true);
  };

  const handleResetPlay = () => {
    setIsPlaying(false);
    setPlayIdx(null);
  };

  const visibleTimeline = useMemo(() => {
    if (playIdx === null) return timeline;
    return timeline.slice(0, Math.max(1, playIdx));
  }, [timeline, playIdx]);

  // Map playback progress to active handshake step (1..5)
  const activeStep = useMemo(() => {
    if (playIdx === null) return 5;
    if (playIdx <= 1) return 2;
    if (playIdx <= 2) return 3;
    if (playIdx <= 4) return 4;
    return 5;
  }, [playIdx]);

  const srs = data?.srsran_open5gs_zmq;
  const baseMbps = Number(srs?.baseline?.iperf_mbps);
  const tbfMbps = Number(srs?.after_tc_tbf_1_5mbit?.iperf_mbps);
  const hasThr = Number.isFinite(baseMbps) && baseMbps > 0 && Number.isFinite(tbfMbps);
  const cutPct = hasThr ? (((tbfMbps - baseMbps) / baseMbps) * 100).toFixed(1) : null;

  const filteredLogs = useMemo(() => {
    const rows = data?.protocol_logs || [];
    const q = logSearch.trim().toLowerCase();
    return rows.filter((r) => {
      if (logFilter !== 'ALL' && r.source !== logFilter) return false;
      if (q && !r.line.toLowerCase().includes(q) && !r.source.toLowerCase().includes(q)) return false;
      return true;
    });
  }, [data, logFilter, logSearch]);

  const lenaBars = useMemo(() => {
    const sc = data?.fiveg_lena_validation?.scenarios;
    if (!sc) return [];
    const labels = {
      nr_healthy_200m: 'Healthy 200m',
      nr_cell_edge_degraded: 'Edge 650m (24dBm)',
      nr_cell_edge_boosted: 'Edge 650m (30dBm)',
      nr_extreme_edge_boosted: 'Extreme 1600m',
      nr_ddos_unmitigated: 'DDoS No TBF',
      nr_ddos_mitigated_tbf: 'DDoS + TBF',
    };
    return Object.entries(sc).map(([k, v]) => ({
      name: labels[k] || k,
      key: k,
      delay_ms: Number((v.delay_ms?.mean ?? 0).toFixed(2)),
      loss_pct: Number((v.loss_pct?.mean ?? 0).toFixed(2)),
      thr_mbps: Number((v.throughput_mbps?.mean ?? 0).toFixed(3)),
      attacker_mbps: Number((v.attacker_mbps?.mean ?? 0).toFixed(3)),
    }));
  }, [data]);

  const midSimSeries = useMemo(() => {
    const mb = data?.ns3_mid_sim_closedloop?.mitigated_bins || [];
    const ub = data?.ns3_mid_sim_closedloop?.unmitigated_bins || [];
    const uMap = new Map(ub.map((b) => [b.t_start, b.delay_mean_ms]));
    return mb
      .filter((b) => b.t_start >= 0.5)
      .map((b) => ({
        t: `${b.t_end.toFixed(1)}s`,
        mitigated_ms: Number(b.delay_mean_ms.toFixed(2)),
        unmitigated_ms: Number((uMap.get(b.t_start) ?? b.delay_mean_ms).toFixed(2)),
      }));
  }, [data]);

  const sameDayPucchPusch = useMemo(() => {
    const sd = data?.channel_analysis?.lower_layer_control_vs_traffic?.same_day_controlled_2025_07_01;
    if (!sd) return [];
    return Object.entries(sd).map(([cls, s]) => ({
      name: cls,
      pucch_snr: s.pucch_snr_mean,
      pusch_snr: s.pusch_snr_mean,
      delta: s.pucch_minus_pusch_mean,
      dl_bler_pct: Number(((s.dl_bler_mean ?? 0) * 100).toFixed(1)),
      ul_bler_pct: Number(((s.ul_bler_mean ?? 0) * 100).toFixed(1)),
    }));
  }, [data]);

  const connStateRows = useMemo(() => {
    const bc = data?.channel_analysis?.zeek_conn_state_full_1_72m?.by_class;
    if (!bc) return [];
    return Object.entries(bc).map(([cls, s]) => ({ cls, ...s }));
  }, [data]);

  const contentionBars = useMemo(() => {
    const sc = data?.fiveg_lena_contention?.scenarios;
    if (!sc) return [];
    const labels = {
      nr_ch_baseline_2ue: '2 UEs Baseline',
      nr_ch_sig_storm_unmitigated: '16-UE Sig Storm',
      nr_ch_sig_storm_mitigated_tbf: '16-UE Storm + TBF',
      nr_ch_user_ddos_unmitigated: 'User DDoS No TBF',
      nr_ch_user_ddos_mitigated_tbf: 'User DDoS + TBF',
    };
    return Object.entries(sc).map(([k, v]) => ({
      key: k,
      name: labels[k] || k,
      desc: v.description,
      delay_ms: Number((v.delay_ms?.mean ?? 0).toFixed(2)),
      loss_pct: Number((v.loss_pct?.mean ?? 0).toFixed(2)),
      thr_mbps: Number((v.throughput_mbps?.mean ?? 0).toFixed(3)),
      attacker_mbps: Number((v.attacker_mbps?.mean ?? 0).toFixed(3)),
    }));
  }, [data]);

  const CHANNEL_MAPPING = [
    { ch: 'Broadcast (PBCH / MIB / SIB1)', fault: 'Missed SIB1 blocks camping & RACH decoding', status: 'Logs', cls: 'bg-[#FFFBEB] text-[#92400E] border-[#FDE68A]', kpi: 'srsRAN PBCH/SIB1 · LTE Cell_Availability', gap: 'MIB/SIB decode-fail % needs OSS PM counters.' },
    { ch: 'Paging (PCCH)', fault: 'Paging overload drops incoming (MT) calls', status: 'Logs', cls: 'bg-[#FFFBEB] text-[#92400E] border-[#FDE68A]', kpi: 'srsRAN Paging events', gap: 'Paging discard/miss rate needs AMF/gNB OSS.' },
    { ch: 'Random Access (PRACH / RACH / RAR)', fault: 'Preamble collision → RAR Timer expired', status: 'Logs + Sim', cls: 'bg-[#FFFBEB] text-[#92400E] border-[#FDE68A]', kpi: 'srsRAN PRACH/RACH/RAR · 5G-LENA 16-UE', gap: 'True RACH collision % needs DU PM counters.' },
    { ch: 'Call Originated (MO) vs Terminated (MT)', fault: 'MO fail = UL access; MT fail = paging/core', status: 'Aggregated', cls: 'bg-[#FFF1F2] text-[#9F1239] border-[#FECDD3]', kpi: 'LTE KPI_RRC_SR (combines both)', gap: 'MO vs MT not split in public CSV.' },
    { ch: 'Blocked Call / Rejected Setup', fault: 'Admission/signaling congestion rejects setup', status: 'Proxy', cls: 'bg-[#F0FDFA] text-[#0F766E] border-[#99F6E4]', kpi: '1−RRC_SR · 5G v4 cs_REJ & cs_S0', gap: 'Standalone voice TCH/EPSFB blocking absent.' },
    { ch: 'Dropped Call (DRB / E-RAB Drop)', fault: 'Mid-call drop (RLF, interference, HO fail)', status: 'Covered', cls: 'bg-[#ECFDF5] text-[#065F46] border-[#A7F3D0]', kpi: 'LTE KPI_DCR, HOSR, CSFB_SR, call_drop_wave · RST*', gap: 'No commercial trouble tickets.' },
    { ch: 'Control (PDCCH / PUCCH / SRB0 / SRB1)', fault: 'Small-pkt storm stalls grants / ACK / CQI', status: 'Covered*', cls: 'bg-[#ECFDF5] text-[#065F46] border-[#A7F3D0]', kpi: '5G DB pucchSnr · srsRAN · 5G-LENA 16-UE storm', gap: 'PDCCH CCE util % needs DU telemetry.' },
    { ch: 'Traffic (PDSCH / PUSCH / DRB / GTP-U)', fault: 'Volumetric flood saturates DRB & raises BLER', status: 'Covered', cls: 'bg-[#ECFDF5] text-[#065F46] border-[#A7F3D0]', kpi: 'puschSnr, BLER, v4 gtpv1 · srsRAN tc tbf (-95.1%)', gap: 'ZeroMQ virtual RF / sim (no tower SDR).' },
  ];

  const rerunCmd = data?.rerun_commands?.srsran_open5gs_zmq || 'python evaluation/srsran_open5gs_zmq/run_srsran_stack.py';

  const copyText = (txt, setFlag) => {
    navigator.clipboard?.writeText(txt).then(() => {
      setFlag(true);
      setTimeout(() => setFlag(false), 1800);
    }).catch(() => {});
  };

  if (loading && !data) {
    return (
      <div className="rounded-2xl border border-[#E7E2D8] bg-white p-12 flex items-center justify-center gap-3 shadow-cream-sm">
        <div className="w-5 h-5 rounded-full border-2 border-[#0F766E] border-t-transparent animate-spin" />
        <span className="text-xs font-mono text-[#57534E]">Loading real srsRAN / Open5GS ZMQ capture...</span>
      </div>
    );
  }

  const ngUp = Boolean(srs?.ngap_connected);
  const rrcUp = Boolean(srs?.rrc_connected);
  const pduIp = srs?.pdu_session_ip || '—';
  const isPolicerActive = playIdx === null || playIdx > policerStartSec;

  return (
    <div className="space-y-6 animate-fade-in">
      {/* ── HERO HEADER & LIVE DEFENSE CONTROLS ── */}
      <section className="rounded-2xl bg-gradient-to-br from-[#0F4C46] via-[#0F766E] to-[#115E59] p-6 text-white shadow-md">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="space-y-1.5 max-w-3xl">
            <div className="flex flex-wrap items-center gap-2">
              <span className="px-2.5 py-0.5 rounded-full text-[10px] font-mono font-bold bg-[#5EEAD4]/20 border border-[#5EEAD4]/60 text-[#CCFBF1] uppercase tracking-wider">
                Real 5G NR SA Protocol Stack · ZeroMQ Virtual RF
              </span>
              <span className="px-2.5 py-0.5 rounded-full text-[10px] font-mono font-bold bg-white/15 text-white border border-white/25">
                {playIdx === null ? 'FULL REAL CAPTURE' : `REPLAY t=${playIdx}s / ${timeline.length}s`}
              </span>
            </div>
            <h2 className="text-xl sm:text-2xl font-extrabold tracking-tight">
              srsRAN Project gNB + Open5GS 5GC + srsUE
            </h2>
            <p className="text-xs sm:text-sm text-[#CCFBF1]/90">
              End-to-end 3GPP signaling (<code>NGAP</code>, <code>RRC</code>, <code>5GMM</code>, <code>GTP-U</code>, real <code>PDU Session</code>) with live <code>tc tbf 1.5mbit</code> shaping on <code>ogstun</code>. Automatically watches disk every 5s for fresh host runs.
            </p>
          </div>

          {/* Controls */}
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={handleTogglePlay}
              disabled={timeline.length === 0}
              className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl text-xs font-bold bg-[#5EEAD4] hover:bg-[#99F6E4] text-[#0F4C46] transition cursor-pointer disabled:opacity-50"
              title="Replay the real captured 1-second iperf3 run step-by-step"
            >
              {isPlaying ? <Pause className="w-3.5 h-3.5" /> : <Play className="w-3.5 h-3.5 fill-current" />}
              <span>{isPlaying ? 'Pause Replay' : 'Replay Captured Run'}</span>
            </button>
            {playIdx !== null && (
              <button
                type="button"
                onClick={handleResetPlay}
                className="inline-flex items-center gap-1 px-3 py-2 rounded-xl text-xs font-bold bg-white/15 hover:bg-white/25 text-white border border-white/25 cursor-pointer"
                title="Show full capture"
              >
                <RotateCcw className="w-3.5 h-3.5" />
                Full
              </button>
            )}
            <button
              type="button"
              onClick={() => setAutoPoll((v) => !v)}
              className={`inline-flex items-center gap-1.5 px-3 py-2 rounded-xl text-xs font-mono font-bold border cursor-pointer transition ${
                autoPoll
                  ? 'bg-[#ECFDF5]/20 border-[#6EE7B7] text-[#ECFDF5]'
                  : 'bg-white/10 border-white/25 text-white/80'
              }`}
              title="Toggle 5-second auto-refresh watcher"
            >
              <span className={`w-2 h-2 rounded-full ${autoPoll ? 'bg-[#6EE7B7] animate-pulse' : 'bg-white/50'}`} />
              Watch 5s: {autoPoll ? 'ON' : 'OFF'}
            </button>
            <button
              type="button"
              onClick={() => loadDetails(false)}
              disabled={refreshing}
              className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl text-xs font-bold bg-white/15 hover:bg-white/25 text-white border border-white/25 cursor-pointer disabled:opacity-60"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${refreshing ? 'animate-spin' : ''}`} />
              Refresh
            </button>
          </div>
        </div>

        {/* Honest Disclosure + Metadata strip */}
        <div className="mt-4 pt-3 border-t border-white/20 flex flex-wrap items-center justify-between gap-2 text-[11px] font-mono text-[#CCFBF1]">
          <span className="inline-flex items-center gap-1.5">
            <Info className="w-3.5 h-3.5 shrink-0" />
            <span>{data?.honest_disclosure || 'ZeroMQ virtual RF — no physical SDR/RF tower.'}</span>
          </span>
          <span>
            Captured: {srs?.generated_at ? String(srs.generated_at).replace('T', ' ').slice(0, 19) + ' UTC' : '—'}
            {lastFetched ? ` · UI checked ${lastFetched}` : ''}
          </span>
        </div>
      </section>

      {error && (
        <div className="rounded-xl border border-[#FECDD3] bg-[#FFF1F2] px-4 py-3 text-xs font-mono text-[#9F1239]">
          {error}
        </div>
      )}

      {/* ── 4 REAL KPI CARDS ── */}
      <section className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="rounded-2xl border border-[#E7E2D8] bg-white p-4 shadow-cream-sm">
          <div className="flex items-center justify-between text-xs text-[#57534E] font-medium">
            <span>PDU Session IP</span>
            <Smartphone className="w-4 h-4 text-[#0F766E]" />
          </div>
          <p className="mt-2 text-2xl font-extrabold font-mono text-[#0F4C46]">{pduIp}</p>
          <p className="mt-1 text-[11px] text-[#57534E] font-mono">
            tun_srsue · NGAP {ngUp ? 'UP' : 'DOWN'} · RRC {rrcUp ? 'UP' : 'DOWN'}
          </p>
        </div>

        <div className="rounded-2xl border border-[#E7E2D8] bg-white p-4 shadow-cream-sm">
          <div className="flex items-center justify-between text-xs text-[#57534E] font-medium">
            <span>Baseline DL (iperf3 -R)</span>
            <Radio className="w-4 h-4 text-[#0F4C46]" />
          </div>
          <p className="mt-2 text-2xl font-extrabold font-mono text-[#1C1917]">
            {hasThr ? `${baseMbps.toFixed(2)} Mbps` : '—'}
          </p>
          <p className="mt-1 text-[11px] text-[#57534E] font-mono">
            Unthrottled GTP-U tunnel (5s TCP)
          </p>
        </div>

        <div className="rounded-2xl border border-[#99F6E4] bg-[#F0FDFA] p-4 shadow-cream-sm">
          <div className="flex items-center justify-between text-xs text-[#0F4C46] font-bold">
            <span>After tc tbf 1.5mbit</span>
            <ShieldCheck className="w-4 h-4 text-[#0F766E]" />
          </div>
          <p className="mt-2 text-2xl font-extrabold font-mono text-[#0F766E]">
            {hasThr ? `${tbfMbps.toFixed(3)} Mbps` : '—'}
          </p>
          <p className="mt-1 text-[11px] font-bold text-[#065F46] font-mono">
            {cutPct !== null ? `${cutPct}% throughput cut on ogstun` : '—'}
          </p>
        </div>

        <div className="rounded-2xl border border-[#E7E2D8] bg-white p-4 shadow-cream-sm">
          <div className="flex items-center justify-between text-xs text-[#57534E] font-medium">
            <span>Ping Loss &amp; Avg RTT</span>
            <Activity className="w-4 h-4 text-[#0F766E]" />
          </div>
          <p className="mt-2 text-2xl font-extrabold font-mono text-[#1C1917]">
            {srs?.after_tc_tbf_1_5mbit?.ping?.loss_pct ?? '—'}% loss
          </p>
          <p className="mt-1 text-[11px] text-[#57534E] font-mono">
            Base {srs?.baseline?.ping?.rtt_avg_ms ?? '—'} ms → TBF {srs?.after_tc_tbf_1_5mbit?.ping?.rtt_avg_ms ?? '—'} ms
          </p>
        </div>
      </section>

      {/* ── INTERACTIVE 5G NR SA TOPOLOGY SVG ── */}
      <section className="rounded-2xl border border-[#E7E2D8] bg-white p-5 shadow-cream-sm space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#EAE5DA] pb-2.5">
          <div>
            <h3 className="text-sm font-extrabold text-[#1C1917]">
              End-to-End 5G SA Protocol Topology &amp; Handshake Timeline
            </h3>
            <p className="text-[11px] text-[#57534E]">
              {srs?.rf_profile || '5G NR SA · ZeroMQ virtual RF'} · Click any step below to jump its protocol log filter.
            </p>
          </div>
          <div className="flex flex-wrap gap-1.5 text-[10px] font-mono font-bold">
            <span className={`px-2 py-0.5 rounded-full border ${ngUp ? 'bg-[#ECFDF5] text-[#065F46] border-[#A7F3D0]' : 'bg-[#FFF1F2] text-[#9F1239] border-[#FECDD3]'}`}>
              NGAP: {ngUp ? 'CONNECTED' : 'DOWN'}
            </span>
            <span className={`px-2 py-0.5 rounded-full border ${rrcUp ? 'bg-[#ECFDF5] text-[#065F46] border-[#A7F3D0]' : 'bg-[#FFF1F2] text-[#9F1239] border-[#FECDD3]'}`}>
              RRC: {rrcUp ? 'CONNECTED' : 'DOWN'}
            </span>
            <span className={`px-2 py-0.5 rounded-full border ${isPolicerActive ? 'bg-[#FFFBEB] text-[#92400E] border-[#FDE68A]' : 'bg-[#FAF8F5] text-[#57534E] border-[#DDD5C7]'}`}>
              TBF POLICER: {isPolicerActive ? '1.5 Mbps ACTIVE' : 'STANDBY'}
            </span>
          </div>
        </div>

        <div className="overflow-x-auto">
          <svg viewBox="0 0 980 155" className="w-full min-w-[740px] h-auto" style={{ fontFamily: 'Segoe UI, sans-serif' }}>
            <defs>
              <marker id="nrArr" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
                <path d="M 0 1 L 10 5 L 0 9 z" fill="#0F766E" />
              </marker>
            </defs>

            {/* Connecting Links */}
            <line x1="168" y1="74" x2="232" y2="74" stroke={rrcUp ? '#0F766E' : '#CBD5E1'} strokeWidth="3" strokeDasharray="7 5">
              {rrcUp && <animate attributeName="stroke-dashoffset" from="24" to="0" dur="1.2s" repeatCount="indefinite" />}
            </line>
            <text x="200" y="61" textAnchor="middle" fontSize="9.5" fontWeight="700" fill="#0F766E">ZMQ RF</text>
            <text x="200" y="92" textAnchor="middle" fontSize="8" fill="#57534E">2000/2001</text>

            <line x1="400" y1="74" x2="466" y2="74" stroke={ngUp ? '#0F766E' : '#CBD5E1'} strokeWidth="3" markerEnd="url(#nrArr)" />
            <text x="433" y="61" textAnchor="middle" fontSize="9.5" fontWeight="700" fill="#0F766E">N2 / NGAP</text>
            <text x="433" y="92" textAnchor="middle" fontSize="8" fill="#57534E">:38412 SCTP</text>

            <line x1="654" y1="74" x2="720" y2="74" stroke={pduIp !== '—' ? '#0F766E' : '#CBD5E1'} strokeWidth="3" markerEnd="url(#nrArr)" />
            <text x="687" y="61" textAnchor="middle" fontSize="9.5" fontWeight="700" fill="#0F766E">GTP-U</text>
            <text x="687" y="92" textAnchor="middle" fontSize="8" fill="#57534E">ogstun</text>

            {/* Node 1: srsUE */}
            <rect x="12" y="28" width="156" height="92" rx="12" fill={activeStep >= 3 ? '#F0FDFA' : '#FAF8F5'} stroke={rrcUp ? '#0F766E' : '#DDD5C7'} strokeWidth="2" />
            <text x="90" y="53" textAnchor="middle" fontSize="13" fontWeight="800" fill="#0F4C46">srsUE (rel_23_11)</text>
            <text x="90" y="71" textAnchor="middle" fontSize="9.5" fill="#57534E">netns: ue1 · tun_srsue</text>
            <rect x="30" y="83" width="120" height="24" rx="6" fill="#0F4C46" />
            <text x="90" y="99" textAnchor="middle" fontSize="10" fontWeight="700" fill="#CCFBF1" fontFamily="Consolas, monospace">IP: {pduIp}</text>

            {/* Node 2: srsRAN gNB */}
            <rect x="234" y="28" width="166" height="92" rx="12" fill={activeStep >= 2 ? '#F0FDFA' : '#FAF8F5'} stroke={ngUp ? '#0F766E' : '#DDD5C7'} strokeWidth="2" />
            <text x="317" y="53" textAnchor="middle" fontSize="13" fontWeight="800" fill="#0F4C46">srsRAN gNB</text>
            <text x="317" y="71" textAnchor="middle" fontSize="9.5" fill="#57534E">release_24_10 · n3 FDD 10 MHz</text>
            <rect x="252" y="83" width="130" height="24" rx="6" fill="#E6F4F1" stroke="#99F6E4" />
            <text x="317" y="99" textAnchor="middle" fontSize="9.5" fontWeight="700" fill="#0F766E" fontFamily="Consolas, monospace">PLMN 00101 · TAC 7</text>

            {/* Node 3: Open5GS 5GC */}
            <rect x="468" y="20" width="186" height="108" rx="12" fill="#0F4C46" stroke="#0B3A35" strokeWidth="2" />
            <text x="561" y="46" textAnchor="middle" fontSize="13.5" fontWeight="800" fill="#FFFFFF">Open5GS 5GC v2.8</text>
            <text x="561" y="64" textAnchor="middle" fontSize="9.2" fill="#99F6E4">AMF · SMF · UPF · AUSF · UDM</text>
            <text x="561" y="79" textAnchor="middle" fontSize="9.2" fill="#99F6E4">NRF · SCP · PCF · UDR · BSF · NSSF</text>
            <rect x="488" y="91" width="146" height="24" rx="6" fill="#115E59" stroke="#5EEAD4" />
            <text x="561" y="107" textAnchor="middle" fontSize="9.3" fontWeight="700" fill="#CCFBF1" fontFamily="Consolas, monospace">UPF ogstun: 10.45.0.1</text>

            {/* Node 4: Policer / xApp */}
            <rect x="722" y="28" width="246" height="92" rx="12" fill={isPolicerActive ? '#FFFBEB' : '#FAF8F5'} stroke={isPolicerActive ? '#D97706' : '#DDD5C7'} strokeWidth="2" />
            <text x="845" y="53" textAnchor="middle" fontSize="13" fontWeight="800" fill={isPolicerActive ? '#92400E' : '#1C1917'}>
              {isPolicerActive ? 'tc tbf 1.5mbit ACTIVE' : 'Traffic-Guard Standby'}
            </text>
            <text x="845" y="71" textAnchor="middle" fontSize="9.5" fill="#57534E">Linux Traffic Control on ogstun egress</text>
            <rect x="748" y="83" width="194" height="24" rx="6" fill={isPolicerActive ? '#FEF3C7' : '#EAE5DA'} />
            <text x="845" y="99" textAnchor="middle" fontSize="9.8" fontWeight="700" fill={isPolicerActive ? '#92400E' : '#57534E'} fontFamily="Consolas, monospace">
              DL: {hasThr ? `${baseMbps.toFixed(1)} → ${tbfMbps.toFixed(2)} Mbps (${cutPct}%)` : '—'}
            </text>
          </svg>
        </div>

        {/* 5-Step Handshake Pills */}
        <div className="grid grid-cols-1 md:grid-cols-5 gap-2.5">
          {(data?.handshake_steps || []).map((st) => {
            const reached = st.step <= activeStep && st.ok;
            return (
              <button
                key={st.id}
                type="button"
                onClick={() => setLogFilter(st.filter || 'ALL')}
                className={`text-left rounded-xl border p-3 transition cursor-pointer ${
                  reached
                    ? 'bg-[#F0FDFA] border-[#99F6E4] hover:border-[#0F766E]'
                    : 'bg-[#FAF8F5] border-[#E7E2D8] hover:border-[#CBD5E1]'
                }`}
              >
                <div className="flex items-center justify-between text-[10px] font-mono font-bold">
                  <span className="text-[#0F766E]">STEP {st.step}</span>
                  <span className={reached ? 'text-[#059669]' : 'text-[#78716C]'}>
                    {reached ? '✓ OK' : 'WAIT'}
                  </span>
                </div>
                <p className="mt-1 text-xs font-extrabold text-[#1C1917]">{st.title}</p>
                <p className="mt-0.5 text-[10px] text-[#57534E] leading-snug">{st.detail}</p>
              </button>
            );
          })}
        </div>
      </section>

      {/* ── REAL CAPTURED TIME-SERIES CHARTS (RECHARTS) ── */}
      <section className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="rounded-2xl border border-[#E7E2D8] bg-white p-5 shadow-cream-sm space-y-3">
          <div className="flex items-center justify-between gap-2">
            <div>
              <h3 className="text-sm font-extrabold text-[#1C1917]">
                Real iperf3 DL Throughput (t=1..{timeline.length}s)
              </h3>
              <p className="text-[11px] text-[#57534E]">
                Parsed directly from <code>iperf_baseline.json</code> &amp; <code>iperf_tbf_1_5mbit.json</code>
              </p>
            </div>
            <span className="text-[10px] font-mono font-bold px-2 py-0.5 rounded-full bg-[#F0FDFA] text-[#0F766E] border border-[#99F6E4]">
              {cutPct !== null ? `${cutPct}% CUT` : 'CAPTURED'}
            </span>
          </div>
          {visibleTimeline.length === 0 ? (
            <p className="text-xs font-mono text-[#78716C] py-12 text-center">No iperf3 interval JSONs found.</p>
          ) : (
            <div className="h-[260px]">
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={visibleTimeline} margin={{ top: 10, right: 16, left: -6, bottom: 0 }}>
                  <defs>
                    <linearGradient id="srsThrGrad" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="5%" stopColor="#0F766E" stopOpacity={0.35} />
                      <stop offset="95%" stopColor="#0F766E" stopOpacity={0.03} />
                    </linearGradient>
                  </defs>
                  <CartesianGrid strokeDasharray="3 3" stroke="#EAE5DA" />
                  <XAxis dataKey="label" tick={{ fontSize: 11, fill: '#57534E' }} />
                  <YAxis tick={{ fontSize: 11, fill: '#57534E' }} unit="M" />
                  <Tooltip
                    contentStyle={{ background: '#FAF8F5', borderColor: '#DDD5C7', borderRadius: 10, fontSize: 12 }}
                    formatter={(val, _name, p) => [`${val} Mbps`, p?.payload?.phase === 'baseline' ? 'Baseline' : 'tc tbf 1.5mbit']}
                  />
                  <ReferenceLine
                    x={`t=${policerStartSec}s`}
                    stroke="#B45309"
                    strokeDasharray="4 4"
                    label={{ value: 'tc tbf 1.5mbit', position: 'top', fill: '#B45309', fontSize: 10, fontWeight: 700 }}
                  />
                  <Area type="monotone" dataKey="mbps" stroke="#0F766E" strokeWidth={2.5} fill="url(#srsThrGrad)" dot={{ r: 3.5, fill: '#0F4C46' }} />
                </AreaChart>
              </ResponsiveContainer>
            </div>
          )}
        </div>

        <div className="rounded-2xl border border-[#E7E2D8] bg-white p-5 shadow-cream-sm space-y-3">
          <div className="flex items-center justify-between gap-2">
            <div>
              <h3 className="text-sm font-extrabold text-[#1C1917]">
                Real Ping RTT per Packet (icmp_seq 1..10)
              </h3>
              <p className="text-[11px] text-[#57534E]">
                Parsed directly from <code>ping_baseline.txt</code> &amp; <code>ping_tbf_1_5mbit.txt</code> (0% loss both)
              </p>
            </div>
            <span className="text-[10px] font-mono font-bold px-2 py-0.5 rounded-full bg-[#ECFDF5] text-[#065F46] border border-[#A7F3D0]">
              0.0% LOSS
            </span>
          </div>
          {(data?.ping_series?.combined || []).length === 0 ? (
            <p className="text-xs font-mono text-[#78716C] py-12 text-center">No ping sample logs found.</p>
          ) : (
            <div className="h-[260px]">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={data.ping_series.combined} margin={{ top: 10, right: 16, left: -6, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#EAE5DA" />
                  <XAxis dataKey="label" tick={{ fontSize: 11, fill: '#57534E' }} />
                  <YAxis tick={{ fontSize: 11, fill: '#57534E' }} domain={[0, 50]} unit="ms" />
                  <Tooltip contentStyle={{ background: '#FAF8F5', borderColor: '#DDD5C7', borderRadius: 10, fontSize: 12 }} />
                  <Legend wrapperStyle={{ fontSize: 11 }} />
                  <Line type="monotone" dataKey="baseline_ms" name="Baseline (ms)" stroke="#0F4C46" strokeWidth={2.3} dot={{ r: 3 }} />
                  <Line type="monotone" dataKey="mitigated_ms" name="tc tbf 1.5mbit (ms)" stroke="#D97706" strokeWidth={2.3} dot={{ r: 3 }} />
                </LineChart>
              </ResponsiveContainer>
            </div>
          )}
        </div>
      </section>

      {/* ── LIVE FILTERABLE PROTOCOL SIGNALING LOG CONSOLE ── */}
      <section className="rounded-2xl border border-[#E7E2D8] bg-white p-5 shadow-cream-sm space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Terminal className="w-4 h-4 text-[#0F766E]" />
            <div>
              <h3 className="text-sm font-extrabold text-[#1C1917]">
                Real Open5GS &amp; srsUE Protocol Signaling Logs
              </h3>
              <p className="text-[11px] text-[#57534E]">
                Extracted verbatim from <code>amfd.log</code>, <code>smfd.log</code>, <code>upfd.log</code>, and <code>ue_stdout.log</code>
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-1.5">
            {['ALL', 'AMF', 'SMF', 'UPF', 'UE'].map((f) => (
              <button
                key={f}
                type="button"
                onClick={() => setLogFilter(f)}
                className={`px-2.5 py-1 rounded-lg text-[10px] font-mono font-bold border cursor-pointer transition ${
                  logFilter === f
                    ? 'bg-[#0F4C46] text-white border-[#0F4C46]'
                    : 'bg-[#FAF8F5] text-[#57534E] border-[#DDD5C7] hover:bg-[#F2ECE1]'
                }`}
              >
                {f}
              </button>
            ))}
            <div className="relative">
              <Search className="w-3 h-3 text-[#78716C] absolute left-2 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                value={logSearch}
                onChange={(e) => setLogSearch(e.target.value)}
                placeholder="Filter logs..."
                className="pl-6 pr-2 py-1 text-[11px] font-mono rounded-lg border border-[#DDD5C7] bg-[#FAF8F5] text-[#1C1917] w-36 focus:outline-none focus:border-[#0F766E]"
              />
            </div>
            <button
              type="button"
              onClick={() => copyText(filteredLogs.map((r) => `[${r.source}] ${r.line}`).join('\n'), setCopiedLogs)}
              className="inline-flex items-center gap-1 px-2 py-1 rounded-lg text-[10px] font-mono font-bold border border-[#DDD5C7] bg-[#FAF8F5] hover:bg-[#F2ECE1] text-[#1C1917] cursor-pointer"
            >
              {copiedLogs ? <Check className="w-3 h-3 text-[#059669]" /> : <Copy className="w-3 h-3" />}
              Copy
            </button>
          </div>
        </div>

        <div className="rounded-xl bg-[#0F172A] border border-[#1E293B] p-3.5 max-h-[290px] overflow-y-auto font-mono text-[11px] leading-relaxed space-y-1">
          {!data?.logs_available ? (
            <p className="text-[#94A3B8]">
              Raw <code>*.log</code> files are git-ignored and not yet present on this host. Run <code>{rerunCmd}</code> to generate live Open5GS/srsUE signaling logs here.
            </p>
          ) : filteredLogs.length === 0 ? (
            <p className="text-[#94A3B8]">No log lines match your filter.</p>
          ) : (
            filteredLogs.map((row, idx) => (
              <div key={idx} className="flex items-start gap-2 border-b border-white/5 pb-1">
                <span className={`shrink-0 px-1.5 py-0.5 rounded border text-[9px] font-bold ${SOURCE_BADGE[row.source] || 'bg-slate-700 text-slate-200'}`}>
                  {row.source}
                </span>
                <span className={`${LOG_COLORS[row.tag] || 'text-[#CBD5E1]'} break-all`}>{row.line}</span>
              </div>
            ))
          )}
        </div>
      </section>

      {/* ── COMPANION 5G NR & NS-3.41 VALIDATION BENCHES ── */}
      <section className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="rounded-2xl border border-[#E7E2D8] bg-white p-5 shadow-cream-sm space-y-3">
          <div className="flex items-center justify-between gap-2">
            <div>
              <h3 className="text-sm font-extrabold text-[#1C1917] flex items-center gap-1.5">
                <Cpu className="w-4 h-4 text-[#0F766E]" />
                <span>5G-LENA v3.1 (ns-3.42 · Band n78 · 10 seeds)</span>
              </h3>
              <p className="text-[11px] text-[#57534E]">
                Mean delay (ms) — hover for loss % &amp; throughput (Mbps)
              </p>
            </div>
            <span className="text-[10px] font-mono font-bold px-2 py-0.5 rounded-full bg-[#FAF8F5] text-[#57534E] border border-[#DDD5C7]">
              3GPP SIM
            </span>
          </div>
          {lenaBars.length === 0 ? (
            <p className="text-xs font-mono text-[#78716C] py-10 text-center">No 5G-LENA output found.</p>
          ) : (
            <div className="h-[250px]">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={lenaBars} margin={{ top: 10, right: 10, left: -8, bottom: 26 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#EAE5DA" />
                  <XAxis dataKey="name" tick={{ fontSize: 9.5, fill: '#57534E' }} interval={0} angle={-18} textAnchor="end" />
                  <YAxis tick={{ fontSize: 10.5, fill: '#57534E' }} unit="ms" />
                  <Tooltip
                    contentStyle={{ background: '#FAF8F5', borderColor: '#DDD5C7', borderRadius: 10, fontSize: 11.5 }}
                    formatter={(v, _n, p) => [`${v} ms (loss ${p?.payload?.loss_pct}%, ${p?.payload?.thr_mbps} Mbps)`, 'Mean Delay']}
                  />
                  <Bar dataKey="delay_ms" radius={[6, 6, 0, 0]}>
                    {lenaBars.map((entry) => (
                      <Cell
                        key={entry.key}
                        fill={
                          entry.key === 'nr_ddos_mitigated_tbf' || entry.key === 'nr_cell_edge_boosted'
                            ? '#0F766E'
                            : entry.key === 'nr_extreme_edge_boosted'
                            ? '#B45309'
                            : entry.key === 'nr_healthy_200m'
                            ? '#0F4C46'
                            : '#9F1239'
                        }
                      />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </div>

        <div className="rounded-2xl border border-[#E7E2D8] bg-white p-5 shadow-cream-sm space-y-3">
          <div className="flex items-center justify-between gap-2">
            <div>
              <h3 className="text-sm font-extrabold text-[#1C1917] flex items-center gap-1.5">
                <Server className="w-4 h-4 text-[#0F766E]" />
                <span>ns-3.41 Live Mid-Sim Recovery (10 seeds)</span>
              </h3>
              <p className="text-[11px] text-[#57534E]">
                Route steered to TBF 1.5 Mbps @ t=5.0s (-89.1% vs unmitigated)
              </p>
            </div>
            <span className="text-[10px] font-mono font-bold px-2 py-0.5 rounded-full bg-[#F0FDFA] text-[#0F766E] border border-[#99F6E4]">
              MID-SIM
            </span>
          </div>
          {midSimSeries.length === 0 ? (
            <p className="text-xs font-mono text-[#78716C] py-10 text-center">No ns-3.41 mid-sim trace found.</p>
          ) : (
            <div className="h-[250px]">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={midSimSeries} margin={{ top: 10, right: 14, left: -8, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#EAE5DA" />
                  <XAxis dataKey="t" tick={{ fontSize: 10, fill: '#57534E' }} />
                  <YAxis tick={{ fontSize: 10.5, fill: '#57534E' }} unit="ms" />
                  <Tooltip contentStyle={{ background: '#FAF8F5', borderColor: '#DDD5C7', borderRadius: 10, fontSize: 11.5 }} />
                  <Legend wrapperStyle={{ fontSize: 11 }} />
                  <ReferenceLine x="5.0s" stroke="#B45309" strokeDasharray="4 4" label={{ value: 'Trigger', position: 'top', fill: '#B45309', fontSize: 10 }} />
                  <Line type="monotone" dataKey="unmitigated_ms" name="Unmitigated (ms)" stroke="#9F1239" strokeWidth={2.2} dot={false} />
                  <Line type="monotone" dataKey="mitigated_ms" name="Steered to TBF (ms)" stroke="#0F766E" strokeWidth={2.6} dot={{ r: 2.5 }} />
                </LineChart>
              </ResponsiveContainer>
            </div>
          )}
        </div>
      </section>

      {/* ── REAL 3GPP 5G NR CHANNEL BREAKDOWN (from srsRAN gnb.log / ue.log) ── */}
      {Array.isArray(data?.channel_counts?.groups) && (
        <section className="rounded-2xl border border-[#E7E2D8] bg-white p-5 shadow-cream-sm space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#EAE5DA] pb-2">
            <div>
              <h3 className="text-sm font-extrabold text-[#1C1917]">
                3GPP 5G NR Channel Breakdown (Real Captured gNB &amp; UE Logs)
              </h3>
              <p className="text-[11px] text-[#57534E]">
                Direct event counts separating <strong>Broadcast/Paging</strong>, <strong>Random Access</strong>, <strong>Control (Signaling)</strong>, and <strong>Traffic (User Data)</strong> channels.
              </p>
            </div>
            <span className="text-[10px] font-mono font-bold px-2.5 py-0.5 rounded-full bg-[#F0FDFA] text-[#0F766E] border border-[#99F6E4]">
              3GPP CHANNELS
            </span>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-3">
            {data.channel_counts.groups.map((grp) => (
              <div key={grp.group} className="rounded-xl border border-[#EAE5DA] bg-[#FAF8F5] p-3.5 space-y-2">
                <p className="text-xs font-extrabold text-[#0F4C46]">{grp.group}</p>
                <div className="space-y-1 font-mono text-[11px]">
                  {grp.channels.map((ch) => (
                    <div key={ch.channel} className="flex items-center justify-between border-b border-[#EAE5DA]/70 pb-1 last:border-b-0">
                      <span className="font-bold text-[#1C1917]">{ch.channel}</span>
                      <span className="text-[#57534E]">
                        gNB <strong className="text-[#0F766E]">{Number(ch.gnb_hits).toLocaleString()}</strong> · UE <strong className="text-[#0F4C46]">{Number(ch.ue_hits).toLocaleString()}</strong>
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            ))}
          </div>
        </section>
      )}

      {/* ── CONTROL (PUCCH) VS TRAFFIC (PUSCH) & L4 BLOCKED/RESET STATES ── */}
      {(sameDayPucchPusch.length > 0 || connStateRows.length > 0) && (
        <section className="grid grid-cols-1 lg:grid-cols-2 gap-6">
          <div className="rounded-2xl border border-[#E7E2D8] bg-white p-5 shadow-cream-sm space-y-3">
            <div>
              <h3 className="text-sm font-extrabold text-[#1C1917]">
                Control (PUCCH) vs Traffic (PUSCH) — Same-Day 2025-07-01
              </h3>
              <p className="text-[11px] text-[#57534E]">
                Eliminates 53-day drift confounding: DoS/DDoS hit Traffic (<code>PUSCH</code>) ~1.0–1.5 dB harder than Control (<code>PUCCH</code>) &amp; raise BLER +44–57%.
              </p>
            </div>
            <div className="h-[235px]">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={sameDayPucchPusch} margin={{ top: 10, right: 12, left: -10, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#EAE5DA" />
                  <XAxis dataKey="name" tick={{ fontSize: 11, fill: '#1C1917', fontWeight: 700 }} />
                  <YAxis tick={{ fontSize: 10.5, fill: '#57534E' }} unit=" dB" domain={[0, 20]} />
                  <Tooltip
                    contentStyle={{ background: '#FAF8F5', borderColor: '#DDD5C7', borderRadius: 10, fontSize: 11.5 }}
                    formatter={(v, n) => [`${v} dB`, n]}
                  />
                  <Legend wrapperStyle={{ fontSize: 11 }} />
                  <Bar dataKey="pucch_snr" name="PUCCH (Control SNR)" fill="#0F4C46" radius={[5, 5, 0, 0]} />
                  <Bar dataKey="pusch_snr" name="PUSCH (Traffic SNR)" fill="#14B8A6" radius={[5, 5, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>

          <div className="rounded-2xl border border-[#E7E2D8] bg-white p-5 shadow-cream-sm space-y-3">
            <div>
              <h3 className="text-sm font-extrabold text-[#1C1917]">
                L4 Blocked / Unanswered / Aborted States (Full 1.72M Flows)
              </h3>
              <p className="text-[11px] text-[#57534E]">
                Real Zeek <code>conn_state</code> distribution used by <code>v4 @champion</code> (<code>REJ</code> = blocked, <code>S0</code> = unanswered, <code>RST*</code> = aborted).
              </p>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-[11px] font-mono">
                <thead>
                  <tr className="border-b border-[#EAE5DA] text-[#57534E]">
                    <th className="py-1.5 pr-2">Class</th>
                    <th className="py-1.5 pr-2">Clean (SF)</th>
                    <th className="py-1.5 pr-2">No Reply (S0)</th>
                    <th className="py-1.5 pr-2">Blocked (REJ)</th>
                    <th className="py-1.5">Reset (RST*)</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#F5F1EB]">
                  {connStateRows.map((r) => (
                    <tr key={r.cls} className={r.blocked_REJ_pct > 40 ? 'bg-[#FFF1F2]' : r.reset_aborted_pct > 40 ? 'bg-[#FFFBEB]' : ''}>
                      <td className="py-1.5 pr-2 font-bold text-[#1C1917]">{r.cls}</td>
                      <td className="py-1.5 pr-2">{r.clean_SF_pct}%</td>
                      <td className="py-1.5 pr-2">{r.unanswered_S0_pct}%</td>
                      <td className="py-1.5 pr-2 font-bold text-[#9F1239]">{r.blocked_REJ_pct}%</td>
                      <td className="py-1.5 font-bold text-[#B45309]">{r.reset_aborted_pct}%</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </section>
      )}

      {/* ── 5G-LENA v3.1 MULTI-UE SIGNALING-PRESSURE STORM VS USER-PLANE DDOS ── */}
      {contentionBars.length > 0 && (
        <section className="rounded-2xl border border-[#E7E2D8] bg-white p-5 shadow-cream-sm space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#EAE5DA] pb-2">
            <div>
              <h3 className="text-sm font-extrabold text-[#1C1917]">
                5G-LENA v3.1 — 16-UE Signaling-Pressure Storm vs User-Plane DDoS (Band n78, 10 seeds)
              </h3>
              <p className="text-[11px] text-[#57534E]">
                {data.fiveg_lena_contention.honest_disclosure}
              </p>
            </div>
            <span className="text-[10px] font-mono font-bold px-2.5 py-0.5 rounded-full bg-[#FAF8F5] text-[#57534E] border border-[#DDD5C7]">
              CONTENTION SIM
            </span>
          </div>
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            <div className="h-[225px]">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={contentionBars} margin={{ top: 8, right: 12, left: -8, bottom: 24 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#EAE5DA" />
                  <XAxis dataKey="name" tick={{ fontSize: 9.5, fill: '#57534E' }} interval={0} angle={-14} textAnchor="end" />
                  <YAxis tick={{ fontSize: 10.5, fill: '#57534E' }} unit="ms" />
                  <Tooltip
                    contentStyle={{ background: '#FAF8F5', borderColor: '#DDD5C7', borderRadius: 10, fontSize: 11.5 }}
                    formatter={(v, _n, p) => [`${v} ms (loss ${p?.payload?.loss_pct}%, ${p?.payload?.thr_mbps} Mbps)`, 'Benign Delay']}
                  />
                  <Bar dataKey="delay_ms" radius={[6, 6, 0, 0]}>
                    {contentionBars.map((e) => (
                      <Cell key={e.key} fill={e.key.includes('mitigated') ? '#0F766E' : e.key.includes('baseline') ? '#0F4C46' : '#9F1239'} />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>
            <div className="overflow-x-auto flex items-center">
              <table className="w-full text-left text-[11px] font-mono">
                <thead>
                  <tr className="border-b border-[#EAE5DA] text-[#57534E]">
                    <th className="py-1.5 pr-2">Scenario</th>
                    <th className="py-1.5 pr-2">Benign Thr</th>
                    <th className="py-1.5 pr-2">Loss</th>
                    <th className="py-1.5">Delay</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#F5F1EB]">
                  {contentionBars.map((r) => (
                    <tr key={r.key} className={r.key.includes('mitigated') ? 'bg-[#F0FDFA]' : ''}>
                      <td className="py-1.5 pr-2 font-bold text-[#1C1917]">{r.name}</td>
                      <td className="py-1.5 pr-2">{r.thr_mbps} Mbps</td>
                      <td className="py-1.5 pr-2">{r.loss_pct}%</td>
                      <td className="py-1.5 font-bold">{r.delay_ms} ms</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </section>
      )}

      {/* ── 3GPP CHANNEL MAPPING & HONEST COVERAGE MATRIX ── */}
      <section className="rounded-2xl border border-[#E7E2D8] bg-white p-5 shadow-cream-sm space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#EAE5DA] pb-2">
          <div>
            <h3 className="text-sm font-extrabold text-[#1C1917]">
              3GPP Channel Mapping, Fault Examples &amp; Honest Coverage Matrix
            </h3>
            <p className="text-[11px] text-[#57534E]">
              Direct answer on Broadcast, Paging, Random Access, MO/MT, Blocked/Dropped Calls, and Control vs Traffic channels (<code>docs/3GPP_CHANNEL_MAPPING.md</code>).
            </p>
          </div>
          <span className="text-[10px] font-mono font-bold px-2.5 py-0.5 rounded-full bg-[#FAF8F5] text-[#57534E] border border-[#DDD5C7]">
            HONEST SCOPE
          </span>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-[11px]">
            <thead>
              <tr className="border-b border-[#EAE5DA] text-[#57534E] font-mono">
                <th className="py-1.5 pr-2">3GPP Channel / Scenario</th>
                <th className="py-1.5 pr-2">Status</th>
                <th className="py-1.5 pr-2">Example Fault</th>
                <th className="py-1.5 pr-2">Exact KPI / Log</th>
                <th className="py-1.5">Honest Gap</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#F5F1EB]">
              {CHANNEL_MAPPING.map((m) => (
                <tr key={m.ch}>
                  <td className="py-2 pr-2 font-bold text-[#1C1917]">{m.ch}</td>
                  <td className="py-2 pr-2"><span className={`px-2 py-0.5 rounded-full text-[10px] font-mono font-bold border whitespace-nowrap ${m.cls}`}>{m.status}</span></td>
                  <td className="py-2 pr-2 text-[#44403C]">{m.fault}</td>
                  <td className="py-2 pr-2 font-mono text-[10px] text-[#0F4C46]">{m.kpi}</td>
                  <td className="py-2 text-[#57534E]">{m.gap}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {/* ── HOST CLI RE-RUN CARD (DEFENSE DEMO) ── */}
      <section className="rounded-2xl border border-[#DDD5C7] bg-[#FAF8F5] p-4 flex flex-wrap items-center justify-between gap-3">
        <div className="space-y-0.5 text-xs">
          <p className="font-extrabold text-[#1C1917]">Run a Fresh Live Capture During the Defense</p>
          <p className="text-[#57534E]">
            Keep <strong>Watch 5s: ON</strong> above and run this command on the host terminal (~35s). This page updates automatically without restarting any container.{' '}
            <span className="font-mono text-[10px]">({data?.security_note})</span>
          </p>
        </div>
        <div className="flex items-center gap-2">
          <code className="px-3 py-1.5 rounded-lg bg-white border border-[#DDD5C7] text-[11px] font-mono font-bold text-[#0F4C46] select-all">
            {rerunCmd}
          </code>
          <button
            type="button"
            onClick={() => copyText(rerunCmd, setCopiedCmd)}
            className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-[#0F4C46] hover:bg-[#115E59] text-white text-xs font-bold cursor-pointer"
          >
            {copiedCmd ? <Check className="w-3.5 h-3.5" /> : <Copy className="w-3.5 h-3.5" />}
            {copiedCmd ? 'Copied' : 'Copy'}
          </button>
        </div>
      </section>
    </div>
  );
};

export default SrsRanLivePanel;
