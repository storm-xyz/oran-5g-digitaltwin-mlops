import React, { useState, useEffect, useMemo } from 'react';
import {
  Radio,
  AlertTriangle,
  CheckCircle2,
  Info,
  Signal
} from 'lucide-react';
import { apiGet } from '../api/client';

// Schematic positions (the dataset has no coordinates). Sites beyond these are listed only.
const GNB_ANCHORS = [
  { x: 150, y: 125, accent: '#0F766E' },
  { x: 400, y: 125, accent: '#0284C7' },
  { x: 650, y: 125, accent: '#7C3AED' },
  { x: 150, y: 310, accent: '#D97706' },
  { x: 400, y: 310, accent: '#0F766E' },
  { x: 650, y: 310, accent: '#0284C7' },
];

const buildSectorPath = (azimuthDeg = 0, spreadDeg = 72) => {
  const r = 80;
  const half = spreadDeg / 2;
  // Convert compass azimuth (0=North, clockwise) to SVG angle (0=East, clockwise)
  const startRad = ((azimuthDeg - 90 - half) * Math.PI) / 180;
  const endRad = ((azimuthDeg - 90 + half) * Math.PI) / 180;
  const x1 = (r * Math.cos(startRad)).toFixed(1);
  const y1 = (r * Math.sin(startRad)).toFixed(1);
  const x2 = (r * Math.cos(endRad)).toFixed(1);
  const y2 = (r * Math.sin(endRad)).toFixed(1);
  return `M 0 0 L ${x1} ${y1} A ${r} ${r} 0 0 1 ${x2} ${y2} Z`;
};

export const CellTopologyMap = ({
  anomalyEvent = null,
  onSelectCell,
  activeChaosCell = null,
  cellsMetrics = {},
}) => {
  const [topology, setTopology] = useState(null);
  const [selectedCellId, setSelectedCellId] = useState(null);
  const [topologyError, setTopologyError] = useState(null);

  // Cells come and go with the replay, so refresh the site list.
  useEffect(() => {
    const load = () =>
      apiGet('/api/network/topology', { timeout: 10000 })
        .then((data) => {
          setTopology(data);
          setTopologyError(null);
        })
        .catch((err) => setTopologyError(err.message || 'Topology API unreachable'));
    load();
    const timer = setInterval(load, 10000);
    return () => clearInterval(timer);
  }, []);

  const gnbs = topology?.gnbs || [];

  const allCells = useMemo(
    () =>
      gnbs.flatMap((gnb, gnbIdx) =>
        (gnb.cells || []).map((cell) => ({
          ...cell,
          gnb_id: gnb.gnb_id,
          gnb_name: gnb.name,
          gnbIdx,
        }))
      ),
    [gnbs]
  );

  const selectedCell =
    allCells.find((c) => c.cell_id === selectedCellId) || allCells[0] || null;

  const isCellInAnomaly = (cell) => {
    if (!cell) return false;
    const cId = cell.cell_id;
    if (anomalyEvent?.is_anomaly && anomalyEvent?.cell_id === cId) return true;
    if (activeChaosCell === cId) return true;
    if (cell.status === 'anomaly_critical') return true;
    const live = cellsMetrics?.[cId] || cell.live_metrics;
    if (live) {
      return (
        Number(live.prb_util_dl || 0) > 85 ||
        Number(live.sinr_avg ?? 18) < 8 ||
        Number(live.latency_ms || 0) > 50 ||
        Number(live.kpi_dcr || 0) > 0.05
      );
    }
    return false;
  };

  const selectedLiveMetrics = selectedCell
    ? cellsMetrics?.[selectedCell.cell_id] || selectedCell.live_metrics || null
    : null;

  return (
    <div className="space-y-6 animate-fade-in">
      {/* Top Header Card */}
      <div className="p-6 rounded-2xl bg-white border border-[#E7E2D8] shadow-cream-sm flex flex-col md:flex-row md:items-center justify-between gap-4">
        <div>
          <div className="flex items-center gap-2">
            <Radio className="w-5 h-5 text-[#0F766E]" />
            <h2 className="text-base sm:text-lg font-extrabold text-[#1C1917] tracking-tight">
              Live Cell Topology
            </h2>
          </div>
          <p className="text-xs text-[#57534E] mt-1">
            Base stations and cells that reported in the last 10 minutes. The layout is schematic: the dataset has no coordinates or antenna data.
          </p>
          {topologyError && (
            <p className="text-[11px] font-mono text-[#D97706] mt-1">
              Topology unavailable ({topologyError}).
            </p>
          )}
        </div>

      </div>

      {/* Grid: Interactive Vector Map (8 cols) + Cell Inspector (4 cols) */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        {/* Harmonized Warm Blueprint RF Map */}
        <div className="lg:col-span-8 bg-[#FAF8F5] rounded-2xl border border-[#E7E2D8] p-6 shadow-cream-sm relative overflow-hidden min-h-[480px] flex flex-col justify-between text-[#1C1917]">
          {/* Subtle architectural dot grid */}
          <div
            aria-hidden="true"
            className="absolute inset-0 opacity-60 bg-[radial-gradient(#D6CEC0_1px,transparent_1px)] [background-size:22px_22px] pointer-events-none"
          />

          {/* Top Bar on Map */}
          <div className="relative z-10 flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-4 bg-[#FFFFFF]/95 backdrop-blur-md px-3.5 py-2 rounded-xl border border-[#E7E2D8] shadow-cream-sm text-xs font-mono">
              <span className="flex items-center gap-1.5 text-[#065F46] font-bold">
                <span className="w-2 h-2 rounded-full bg-[#059669]" />
                Nominal
              </span>
              <span className="flex items-center gap-1.5 text-[#9F1239] font-bold">
                <span className="w-2 h-2 rounded-full bg-[#E11D48] animate-pulse" />
                Anomaly Active
              </span>
            </div>

            <div className="bg-[#FFFFFF]/95 backdrop-blur-md px-3 py-1.5 rounded-xl border border-[#E7E2D8] shadow-cream-sm text-[11px] font-mono text-[#57534E] font-semibold">
              {gnbs.length} sites · {allCells.length} reporting cells
            </div>
          </div>

          {/* Dynamic SVG Vector Map */}
          <div className="relative z-10 my-4 flex items-center justify-center">
            <svg viewBox="0 0 800 420" className="w-full h-auto max-h-[370px]" role="img" aria-label="Schematic map of reporting cells">
              <defs>
                <radialGradient id="beam-nominal-light" cx="0%" cy="0%" r="100%">
                  <stop offset="0%" stopColor="#0F766E" stopOpacity="0.45" />
                  <stop offset="100%" stopColor="#0F766E" stopOpacity="0.06" />
                </radialGradient>
                <radialGradient id="beam-anomaly-light" cx="0%" cy="0%" r="100%">
                  <stop offset="0%" stopColor="#E11D48" stopOpacity="0.65" />
                  <stop offset="100%" stopColor="#E11D48" stopOpacity="0.10" />
                </radialGradient>
              </defs>

              {gnbs.slice(0, GNB_ANCHORS.length).map((gnb, gIdx) => {
                const anchor = GNB_ANCHORS[gIdx];
                const gnbCells = gnb.cells || [];
                const anyAnomaly = gnbCells.some(isCellInAnomaly);

                return (
                  <g key={gnb.gnb_id} transform={`translate(${anchor.x}, ${anchor.y})`}>
                    {gnbCells.map((cell) => {
                      const anomalous = isCellInAnomaly(cell);
                      const isSel = selectedCell?.cell_id === cell.cell_id;
                      const pathD = buildSectorPath(cell.azimuth_deg, Math.min(72, (360 / gnbCells.length) * 0.9));

                      return (
                        <path
                          key={cell.cell_id}
                          d={pathD}
                          role="button"
                          tabIndex={0}
                          aria-label={`Select cell ${cell.cell_id}`}
                          fill={anomalous ? 'url(#beam-anomaly-light)' : 'url(#beam-nominal-light)'}
                          stroke={isSel ? '#1C1917' : anomalous ? '#E11D48' : '#0F766E'}
                          strokeWidth={isSel ? '2' : '1'}
                          strokeOpacity={isSel ? 0.9 : 0.45}
                          className="cursor-pointer transition-opacity focus:outline-none"
                          onClick={() => setSelectedCellId(cell.cell_id)}
                          onKeyDown={(e) => {
                            if (e.key === 'Enter' || e.key === ' ') {
                              e.preventDefault();
                              setSelectedCellId(cell.cell_id);
                            }
                          }}
                        />
                      );
                    })}

                    <circle r="13" fill="#FFFFFF" stroke={anyAnomaly ? '#E11D48' : anchor.accent} strokeWidth="3" />
                    <circle r="5.5" fill={anyAnomaly ? '#E11D48' : anchor.accent} />
                    {anyAnomaly && (
                      <circle r="21" fill="none" stroke="#E11D48" strokeWidth="2" className="animate-ping" />
                    )}
                    <text
                      x="0"
                      y={98}
                      textAnchor="middle"
                      fill="#1C1917"
                      fontSize="11"
                      fontWeight="bold"
                      fontFamily="monospace"
                    >
                      {gnb.gnb_id}
                    </text>
                  </g>
                );
              })}
            </svg>
          </div>

          {/* Cell selector */}
          <div className="relative z-10 space-y-2">
            <div className="flex flex-wrap gap-1.5">
              {allCells.map((cell) => {
                const anomalous = isCellInAnomaly(cell);
                const active = selectedCell?.cell_id === cell.cell_id;
                return (
                  <button
                    key={cell.cell_id}
                    type="button"
                    onClick={() => setSelectedCellId(cell.cell_id)}
                    className={`px-2.5 py-1 rounded-lg text-[11px] font-mono font-bold border transition cursor-pointer ${
                      active
                        ? 'bg-[#1C1917] text-white border-[#1C1917]'
                        : anomalous
                        ? 'bg-[#FFF1F2] text-[#9F1239] border-[#FECDD3]'
                        : 'bg-[#FFFFFF] text-[#57534E] border-[#E7E2D8] hover:border-[#0F766E]'
                    }`}
                  >
                    {cell.cell_id}
                  </button>
                );
              })}
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-[#57534E]">
              <span className="flex items-center gap-1.5">
                <Info className="w-3.5 h-3.5 text-[#0F766E]" />
                Click any cone or badge to see that cell's live metrics.
              </span>
            </div>
          </div>
        </div>

        {/* Right Column: Cell Inspector Drawer */}
        <div className="lg:col-span-4 bg-white p-6 rounded-2xl border border-[#E7E2D8] shadow-cream-sm flex flex-col justify-between space-y-6">
          <div className="space-y-4">
            <div className="flex items-center justify-between border-b border-[#EAE5DA] pb-3.5">
              <div className="flex items-center gap-2">
                <Signal className="w-5 h-5 text-[#0F766E]" />
                <h3 className="text-sm font-extrabold text-[#1C1917]">Cell Sector Inspector</h3>
              </div>
              {selectedCell && (
                <span
                  className={`px-2 py-0.5 rounded text-[11px] font-mono font-bold ${
                    isCellInAnomaly(selectedCell)
                      ? 'bg-[#FFE4E6] text-[#9F1239]'
                      : 'bg-[#ECFDF5] text-[#065F46]'
                  }`}
                >
                  {isCellInAnomaly(selectedCell) ? 'ANOMALY DETECTED' : 'HEALTHY'}
                </span>
              )}
            </div>

            {selectedCell ? (
              <div className="space-y-4">
                <div className="p-3.5 rounded-xl bg-[#FAF8F5] border border-[#E7E2D8]">
                  <span className="text-[11px] text-[#57534E] uppercase font-bold tracking-wider block">
                    Cell Identifier
                  </span>
                  <h4 className="text-base font-extrabold text-[#1C1917] font-mono">{selectedCell.cell_id}</h4>
                  <span className="text-xs text-[#0F766E] font-medium">Site {selectedCell.gnb_id}</span>
                </div>

                {selectedLiveMetrics && (
                  <div className="p-3 rounded-xl bg-[#FAF8F5] border border-[#E7E2D8] grid grid-cols-2 gap-2 text-[11px] font-mono">
                    <span>
                      PRB DL: <strong className="text-[#1C1917]">{Number(selectedLiveMetrics.prb_util_dl ?? 0).toFixed(1)}%</strong>
                    </span>
                    <span>
                      SINR: <strong className="text-[#0F766E]">{Number(selectedLiveMetrics.sinr_avg ?? 0).toFixed(1)} dB</strong>
                    </span>
                    <span>
                      Latency: <strong className="text-[#D97706]">{Number(selectedLiveMetrics.latency_ms ?? 0).toFixed(1)} ms</strong>
                    </span>
                    <span>
                      UEs: <strong className="text-[#1C1917]">{selectedLiveMetrics.connected_ues ?? 0}</strong>
                    </span>
                  </div>
                )}

                {isCellInAnomaly(selectedCell) ? (
                  <div className="p-3.5 rounded-xl bg-[#FFF1F2] border border-[#FECDD3] text-[#9F1239] text-xs space-y-1">
                    <div className="flex items-center gap-1.5 font-bold">
                      <AlertTriangle className="w-4 h-4 text-[#E11D48]" />
                      <span>Active Fault Detected</span>
                    </div>
                    <p className="text-[11px] text-[#BE123C] leading-snug">
                      Telemetry degradation on this sector. Open Closed-Loop RIC to execute mitigation.
                    </p>
                  </div>
                ) : (
                  <div className="p-3.5 rounded-xl bg-[#ECFDF5] border border-[#A7F3D0] text-[#065F46] text-xs space-y-1">
                    <div className="flex items-center gap-1.5 font-bold">
                      <CheckCircle2 className="w-4 h-4 text-[#059669]" />
                      <span>Nominal Radio Health</span>
                    </div>
                    <p className="text-[11px] text-[#047857] leading-snug">
                      Latest reading is within the monitoring thresholds.
                    </p>
                  </div>
                )}
              </div>
            ) : (
              <div className="py-12 text-center text-[#57534E] text-xs">
                Select any sector from the map to view technical telemetry.
              </div>
            )}
          </div>

          {selectedCell && onSelectCell && (
            <button
              type="button"
              onClick={() => onSelectCell(selectedCell.cell_id)}
              className="w-full py-2.5 rounded-xl text-xs font-bold bg-[#1C1917] hover:bg-[#292524] text-white shadow-md transition cursor-pointer"
            >
              Focus Telemetry on {selectedCell.cell_id}
            </button>
          )}
        </div>
      </div>
    </div>
  );
};

export default CellTopologyMap;
