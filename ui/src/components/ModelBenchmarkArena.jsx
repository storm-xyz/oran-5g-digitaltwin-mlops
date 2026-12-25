import React, { useState, useEffect } from 'react';
import {
  Trophy,
  Layers,
  Clock,
  Info,
  Sparkles,
  BarChart2,
  AlertTriangle
} from 'lucide-react';
import {
  ResponsiveContainer,
  BarChart,
  Bar,
  XAxis,
  YAxis,
  Tooltip,
  Legend,
  CartesianGrid
} from 'recharts';
import { apiGet } from '../api/client';

export const ModelBenchmarkArena = () => {
  const [benchmarkData, setBenchmarkData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [fetchError, setFetchError] = useState(null);

  useEffect(() => {
    setLoading(true);
    apiGet('/api/models/benchmark', { timeout: 10000 })
      .then((data) => {
        if (data?.models?.length) {
          setBenchmarkData(data);
          setFetchError(null);
        }
      })
      .catch((err) => {
        setFetchError(err.message || 'Benchmark API unreachable');
      })
      .finally(() => setLoading(false));
  }, []);

  // Real MLflow results only — the static FALLBACK_MODELS table is no longer
  // shown, so the UI can never present invented numbers as real ones.
  const models = benchmarkData?.models || [];
  const datasetName = benchmarkData?.dataset_name || 'no MLflow evaluation run yet';
  const evaluatedRecords = benchmarkData?.evaluated_records;
  const pct = (v) => (typeof v === 'number' ? `${(v * 100).toFixed(1)}%` : '—');
  const orDash = (v, unit) => (typeof v === 'number' ? `${v}${unit}` : '—');

  if (!loading && models.length === 0) {
    return (
      <div className="p-6 rounded-2xl bg-white border border-[#E7E2D8] text-sm text-[#57534E] flex items-center gap-2">
        <AlertTriangle className="w-4 h-4 text-[#D97706]" />
        <span>
          No real benchmark available{fetchError ? ` (${fetchError})` : ''}. Run training so MLflow has an
          <code className="font-mono mx-1">automl_comparison</code> run to compare.
        </span>
      </div>
    );
  }

  const chartData = models.map((m) => ({
    name: m.name.split(' ')[0],
    f1_score: Math.round(m.f1_score * 1000) / 10,
    accuracy: Math.round(m.accuracy * 1000) / 10,
    latency_ms: m.inference_latency_ms,
    train_sec: m.training_time_sec,
    is_champion: m.is_current_champion,
  }));

  const championModel = models.find((m) => m.is_current_champion) || models[0] || { name: '—' };

  return (
    <div className="space-y-6 animate-fade-in">
      {/* Top Banner — harmonized with Creamy Light Studio */}
      <div className="p-6 rounded-2xl bg-[#FFFFFF] border border-[#E7E2D8] shadow-cream-sm flex flex-col md:flex-row md:items-center justify-between gap-6">
        <div className="space-y-2">
          <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-[#E6F4F1] border border-[#BCE3DB] text-[#0F766E] text-xs font-mono font-bold uppercase tracking-wider">
            <Trophy className="w-3.5 h-3.5 text-[#059669]" />
            <span>Multi-Model Evaluation &amp; Benchmarking Arena</span>
          </div>
          <h2 className="text-xl sm:text-2xl font-extrabold tracking-tight text-[#1C1917]">
            Algorithm Comparison (labels come from a threshold rule)
          </h2>
          <p className="text-xs sm:text-sm text-[#57534E] max-w-2xl leading-relaxed">
            Held-out test metrics from <strong className="text-[#1C1917]">{datasetName}</strong>
            {evaluatedRecords ? ` (${Number(evaluatedRecords).toLocaleString()} records)` : ''}.
          </p>
        </div>

        <div className="p-4 rounded-xl bg-[#ECFDF5] border border-[#A7F3D0] flex items-center gap-4 shrink-0">
          <div className="p-3 rounded-xl bg-[#0F766E] text-white">
            <Sparkles className="w-6 h-6" />
          </div>
          <div>
            <span className="text-[11px] text-[#065F46] font-mono font-bold block uppercase">
              {championModel.is_current_champion ? 'Serving Champion' : 'Best in latest run (not serving)'}
            </span>
            <h4 className="text-base font-extrabold text-[#1C1917] font-mono">{championModel.name}</h4>
            <span className="text-xs text-[#059669] font-bold font-mono">
              F1: {pct(championModel.f1_score)} | AUC: {pct(championModel.auc_roc)}
            </span>
          </div>
        </div>
      </div>

      {/* Main Comparative Matrix Table */}
      <div className="bg-white p-6 rounded-2xl border border-[#E7E2D8] shadow-cream-sm space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#EAE5DA] pb-3.5">
          <div className="flex items-center gap-2">
            <Layers className="w-5 h-5 text-[#0F766E]" />
            <h3 className="text-sm font-extrabold text-[#1C1917]">Comprehensive Benchmark Evaluation Matrix</h3>
          </div>
          <span className="text-xs font-mono text-[#57534E]">
            {loading
              ? 'Loading benchmark...'
              : `${evaluatedRecords ? `${Number(evaluatedRecords).toLocaleString()} Records · ` : ''}${models.length} Candidates`}
          </span>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-[#EAE5DA] text-[11px] font-mono uppercase text-[#57534E]">
                <th className="pb-3 font-bold">Model Architecture</th>
                <th className="pb-3 font-bold">Role / Stage</th>
                <th className="pb-3 font-bold">F1-Score</th>
                <th className="pb-3 font-bold">Accuracy</th>
                <th className="pb-3 font-bold">Precision</th>
                <th className="pb-3 font-bold">Recall</th>
                <th className="pb-3 font-bold">AUC-ROC</th>
                <th className="pb-3 font-bold">Inference Latency</th>
                <th className="pb-3 font-bold">Train Time</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#EAE5DA]">
              {models.map((model, idx) => (
                <tr
                  key={idx}
                  className={`transition ${model.is_current_champion ? 'bg-[#F0FDF4]/70 font-semibold' : 'hover:bg-[#FAF8F5]'}`}
                >
                  <td className="py-3 font-bold text-[#1C1917] flex items-center gap-2">
                    {model.is_current_champion && <Trophy className="w-4 h-4 text-[#059669] shrink-0" />}
                    <span>{model.name}</span>
                  </td>
                  <td className="py-3">
                    <span
                      className={`px-2 py-0.5 rounded text-[11px] font-mono font-bold ${
                        model.is_current_champion ? 'bg-[#059669] text-white' : 'bg-[#F5F1EB] text-[#57534E]'
                      }`}
                    >
                      {model.tag}
                    </span>
                  </td>
                  <td className="py-3 font-mono font-bold text-[#0F766E]">{pct(model.f1_score)}</td>
                  <td className="py-3 font-mono text-[#1C1917]">{pct(model.accuracy)}</td>
                  <td className="py-3 font-mono text-[#57534E]">{pct(model.precision)}</td>
                  <td className="py-3 font-mono text-[#57534E]">{pct(model.recall)}</td>
                  <td className="py-3 font-mono text-[#0F766E] font-bold">{pct(model.auc_roc)}</td>
                  <td className="py-3 font-mono text-[#57534E]">{orDash(model.inference_latency_ms, ' ms')}</td>
                  <td className="py-3 font-mono text-[#57534E]">{orDash(model.training_time_sec, 's')}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* Visual Charts Grid */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="bg-white p-6 rounded-2xl border border-[#E7E2D8] shadow-cream-sm space-y-4">
          <div className="flex items-center justify-between">
            <h4 className="text-xs font-extrabold text-[#1C1917] flex items-center gap-2">
              <BarChart2 className="w-4 h-4 text-[#0F766E]" />
              <span>Model Classification Metrics (F1 &amp; Accuracy %)</span>
            </h4>
            <span className="text-[11px] font-mono text-[#57534E]">Higher is Better</span>
          </div>

          <div className="h-64 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={chartData} margin={{ top: 10, right: 10, left: -20, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#EAE5DA" />
                <XAxis dataKey="name" stroke="#57534E" tick={{ fontSize: 11 }} />
                <YAxis domain={[(dataMin) => Math.max(0, Math.floor((dataMin - 5) / 5) * 5), 100]} stroke="#57534E" tick={{ fontSize: 11 }} />
                <Tooltip
                  contentStyle={{ backgroundColor: '#FFFFFF', border: '1px solid #E7E2D8', borderRadius: '12px', color: '#1C1917', fontSize: '11px' }}
                />
                <Legend wrapperStyle={{ fontSize: '11px', paddingTop: '10px' }} />
                <Bar dataKey="f1_score" name="F1-Score (%)" fill="#0F766E" radius={[6, 6, 0, 0]} />
                <Bar dataKey="accuracy" name="Accuracy (%)" fill="#0284C7" radius={[6, 6, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="bg-white p-6 rounded-2xl border border-[#E7E2D8] shadow-cream-sm space-y-4">
          <div className="flex items-center justify-between">
            <h4 className="text-xs font-extrabold text-[#1C1917] flex items-center gap-2">
              <Clock className="w-4 h-4 text-[#E11D48]" />
              <span>Inference Latency vs. Training Time</span>
            </h4>
            <span className="text-[11px] font-mono text-[#57534E]">Lower is Faster</span>
          </div>

          <div className="h-64 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={chartData} margin={{ top: 10, right: 10, left: -20, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#EAE5DA" />
                <XAxis dataKey="name" stroke="#57534E" tick={{ fontSize: 11 }} />
                <YAxis stroke="#57534E" tick={{ fontSize: 11 }} />
                <Tooltip
                  contentStyle={{ backgroundColor: '#FFFFFF', border: '1px solid #E7E2D8', borderRadius: '12px', color: '#1C1917', fontSize: '11px' }}
                />
                <Legend wrapperStyle={{ fontSize: '11px', paddingTop: '10px' }} />
                <Bar dataKey="latency_ms" name="Inference Latency (ms)" fill="#E11D48" radius={[6, 6, 0, 0]} />
                <Bar dataKey="train_sec" name="Training Time (sec)" fill="#D97706" radius={[6, 6, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      {/* Rationale Callout */}
      <div className="p-6 rounded-2xl bg-[#FAF8F5] border border-[#E7E2D8] space-y-3">
        <div className="flex items-center gap-2 text-xs font-extrabold text-[#0F766E]">
          <Info className="w-4 h-4" />
          <span>How to read this table</span>
        </div>
        <p className="text-xs text-[#57534E] leading-relaxed">
          1. <strong>What the scores mean:</strong> agreement with a threshold rule on the held-out slice, so values near 100% are expected and do not show value over the rule.
          <br />
          2. <strong>Latency:</strong> median time of one single-row prediction, measured during training. Runs older than this measurement show <code className="font-mono">—</code>.
          <br />
          3. <strong>TreeSHAP Compatibility:</strong> Exact Shapley attribution enables per-cell root cause ranking on detected anomalies.
        </p>
      </div>
    </div>
  );
};

export default ModelBenchmarkArena;
