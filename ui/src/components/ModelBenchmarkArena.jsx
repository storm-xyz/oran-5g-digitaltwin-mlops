import React, { useState, useEffect } from 'react';
import {
  Trophy,
  Layers,
  Clock,
  Info,
  Sparkles,
  BarChart2,
  AlertTriangle,
  Radio,
} from 'lucide-react';
import {
  ResponsiveContainer,
  BarChart,
  Bar,
  XAxis,
  YAxis,
  Tooltip,
  Legend,
  CartesianGrid,
} from 'recharts';
import { apiGet } from '../api/client';

export const ModelBenchmarkArena = () => {
  const [arenaMode, setArenaMode] = useState('5g'); // '5g' | 'lte'
  const [lteData, setLteData] = useState(null);
  const [lteLoading, setLteLoading] = useState(true);
  const [lteError, setLteError] = useState(null);

  const [oran5gData, setOran5gData] = useState(null);
  const [oran5gLoading, setOran5gLoading] = useState(true);
  const [oran5gError, setOran5gError] = useState(null);

  useEffect(() => {
    let active = true;
    setLteLoading(true);
    apiGet('/api/models/benchmark', { timeout: 10000 })
      .then((data) => {
        if (!active) return;
        if (data?.models?.length) {
          setLteData(data);
          setLteError(null);
        }
      })
      .catch((err) => {
        if (active) setLteError(err.message || 'Benchmark API unreachable');
      })
      .finally(() => {
        if (active) setLteLoading(false);
      });

    setOran5gLoading(true);
    apiGet('/api/5g/summary', { timeout: 15000 })
      .then((data) => {
        if (!active) return;
        setOran5gData(data);
        setOran5gError(null);
      })
      .catch((err) => {
        if (active) setOran5gError(err.message || '5G summary API unreachable');
      })
      .finally(() => {
        if (active) setOran5gLoading(false);
      });

    return () => { active = false; };
  }, []);

  const pct = (v) => (typeof v === 'number' ? `${(v * 100).toFixed(2)}%` : '—');
  const orDash = (v, unit) => (typeof v === 'number' ? `${v}${unit}` : '—');

  // --- 5G O-RAN Multi-Algorithm Arena (live from /api/5g/summary) ---
  const meta5g = oran5gData?.model_meta;
  const binComp5g = meta5g?.binary_comparison || {};
  const loaoComp5g = meta5g?.loao_comparison || {};
  const mulComp5g = meta5g?.multiclass_comparison || {};
  const models5g = Object.entries(binComp5g)
    .map(([name, m]) => ({
      name,
      isEnsemble: name === 'SoftVoting_Ensemble',
      isLoaoLeader: name === meta5g?.best_binary_loao,
      threshold: m.threshold,
      roc_auc: m.roc_auc,
      pr_auc: m.pr_auc,
      macro_f1: m.macro_f1 ?? m.f1,
      attack_f1: m.f1,
      benign_f1: m.benign_f1,
      loao_auc: loaoComp5g[name]?.mean_roc_auc ?? null,
      mul_macro_f1: mulComp5g[name]?.macro_f1 ?? null,
      train_sec: m.train_sec,
      infer_ms_per_1k: m.infer_ms_per_1k,
    }))
    .sort((a, b) => (b.macro_f1 ?? 0) - (a.macro_f1 ?? 0));

  const chart5gPerf = models5g.map((m) => ({
    name: m.name.replace('SoftVoting_Ensemble', 'Ensemble').replace('LogisticRegression', 'LogReg').replace('MLP_NeuralNet', 'MLP'),
    roc_auc: Math.round((m.roc_auc || 0) * 1000) / 10,
    benign_f1: Math.round((m.benign_f1 || 0) * 1000) / 10,
    loao_auc: m.loao_auc != null ? Math.round(m.loao_auc * 1000) / 10 : null,
  }));
  const chart5gSpeed = models5g.map((m) => ({
    name: m.name.replace('SoftVoting_Ensemble', 'Ensemble').replace('LogisticRegression', 'LogReg').replace('MLP_NeuralNet', 'MLP'),
    infer_ms_per_1k: m.infer_ms_per_1k ?? 0,
    train_sec: m.train_sec ?? 0,
  }));
  const champ5g = models5g.find((m) => m.isEnsemble) || models5g[0] || { name: '—' };

  // --- LTE Hourly MLflow AutoML Arena (live from /api/models/benchmark) ---
  const modelsLte = lteData?.models || [];
  const datasetNameLte = lteData?.dataset_name || 'no MLflow evaluation run yet';
  const evaluatedRecordsLte = lteData?.evaluated_records;
  const chartLte = modelsLte.map((m) => ({
    name: m.name.split(' ')[0],
    f1_score: Math.round(m.f1_score * 1000) / 10,
    accuracy: Math.round(m.accuracy * 1000) / 10,
    latency_ms: m.inference_latency_ms,
    train_sec: m.training_time_sec,
  }));
  const champLte = modelsLte.find((m) => m.is_current_champion) || modelsLte[0] || { name: '—' };

  return (
    <div className="space-y-6 animate-fade-in">
      {/* Arena Mode Switcher */}
      <div className="flex flex-wrap items-center justify-between gap-3 bg-white p-3 rounded-2xl border border-[#E7E2D8] shadow-cream-sm">
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => setArenaMode('5g')}
            className={`inline-flex items-center gap-2 px-4 py-2 rounded-xl text-xs font-extrabold border transition cursor-pointer ${
              arenaMode === '5g'
                ? 'bg-[#0F766E] text-white border-[#0F766E] shadow-sm'
                : 'bg-[#FAF8F5] text-[#1C1917] border-[#DDD5C7] hover:bg-[#F2ECE1]'
            }`}
          >
            <Radio className="w-3.5 h-3.5" />
            <span>5G O-RAN Flows (6 Models + Ensemble)</span>
          </button>
          <button
            type="button"
            onClick={() => setArenaMode('lte')}
            className={`inline-flex items-center gap-2 px-4 py-2 rounded-xl text-xs font-extrabold border transition cursor-pointer ${
              arenaMode === 'lte'
                ? 'bg-[#0F766E] text-white border-[#0F766E] shadow-sm'
                : 'bg-[#FAF8F5] text-[#1C1917] border-[#DDD5C7] hover:bg-[#F2ECE1]'
            }`}
          >
            <Layers className="w-3.5 h-3.5" />
            <span>LTE Hourly Telemetry (MLflow AutoML)</span>
          </button>
        </div>
        <span className="text-[11px] font-mono text-[#57534E] px-2">
          Two independent datasets · real API metrics only
        </span>
      </div>

      {arenaMode === '5g' ? (
        <>
          {!oran5gLoading && models5g.length === 0 ? (
            <div className="p-6 rounded-2xl bg-white border border-[#E7E2D8] text-sm text-[#57534E] flex items-center gap-2">
              <AlertTriangle className="w-4 h-4 text-[#D97706]" />
              <span>No 5G O-RAN multi-algorithm results loaded{oran5gError ? ` (${oran5gError})` : ''}.</span>
            </div>
          ) : (
            <>
              <div className="p-6 rounded-2xl bg-[#FFFFFF] border border-[#E7E2D8] shadow-cream-sm flex flex-col md:flex-row md:items-center justify-between gap-6">
                <div className="space-y-2">
                  <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-[#E6F4F1] border border-[#BCE3DB] text-[#0F766E] text-xs font-mono font-bold uppercase tracking-wider">
                    <Trophy className="w-3.5 h-3.5 text-[#059669]" />
                    <span>5G O-RAN Flow Arena (NetsLab-5GORAN-IDD)</span>
                  </div>
                  <h2 className="text-xl sm:text-2xl font-extrabold tracking-tight text-[#1C1917]">
                    6 Model Families + Soft-Voting Ensemble (Real Attack Labels)
                  </h2>
                  <p className="text-xs sm:text-sm text-[#57534E] max-w-2xl leading-relaxed">
                    Behavioral-only Zeek flows (no IPs/ports/UIDs). Strict{' '}
                    <strong className="text-[#1C1917]">60% train / 20% val / 20% test, no repeated flows across parts</strong>
                    {meta5g?.test_rows ? ` (${meta5g.test_rows.toLocaleString()} test flows)` : ''}. Decision threshold tuned strictly on <code className="font-mono">val</code>.
                  </p>
                </div>

                <div className="p-4 rounded-xl bg-[#ECFDF5] border border-[#A7F3D0] flex items-center gap-4 shrink-0">
                  <div className="p-3 rounded-xl bg-[#0F766E] text-white">
                    <Sparkles className="w-6 h-6" />
                  </div>
                  <div>
                    <span className="text-[11px] text-[#065F46] font-mono font-bold block uppercase">
                      Serving Ensemble
                    </span>
                    <h4 className="text-base font-extrabold text-[#1C1917] font-mono">{champ5g.name}</h4>
                    <span className="text-xs text-[#059669] font-bold font-mono">
                      Macro F1: {pct(champ5g.macro_f1)} | AUC: {pct(champ5g.roc_auc)}
                    </span>
                  </div>
                </div>
              </div>

              <div className="bg-white p-6 rounded-2xl border border-[#E7E2D8] shadow-cream-sm space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#EAE5DA] pb-3.5">
                  <div className="flex items-center gap-2">
                    <Layers className="w-5 h-5 text-[#0F766E]" />
                    <h3 className="text-sm font-extrabold text-[#1C1917]">5G Flow Benchmark Matrix (Test Split + Full Uncapped LOAO)</h3>
                  </div>
                  <span className="text-xs font-mono text-[#57534E]">
                    {oran5gLoading ? 'Loading...' : `${models5g.length} Candidates · LOAO Leader: ${meta5g?.best_binary_loao || '—'}`}
                  </span>
                </div>

                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead>
                      <tr className="border-b border-[#EAE5DA] text-[11px] font-mono uppercase text-[#57534E]">
                        <th className="pb-3 font-bold">Algorithm</th>
                        <th className="pb-3 font-bold">Role</th>
                        <th className="pb-3 font-bold">Thr (val)</th>
                        <th className="pb-3 font-bold">ROC-AUC</th>
                        <th className="pb-3 font-bold">PR-AUC</th>
                        <th className="pb-3 font-bold">Macro F1</th>
                        <th className="pb-3 font-bold">Benign F1</th>
                        <th className="pb-3 font-bold">LOAO AUC</th>
                        <th className="pb-3 font-bold">6-Class F1</th>
                        <th className="pb-3 font-bold">ms / 1k</th>
                        <th className="pb-3 font-bold">Train</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[#EAE5DA]">
                      {models5g.map((m) => (
                        <tr
                          key={m.name}
                          className={`transition ${m.isEnsemble ? 'bg-[#F0FDF4]/80 font-semibold' : 'hover:bg-[#FAF8F5]'}`}
                        >
                          <td className="py-3 font-bold text-[#1C1917] flex items-center gap-1.5">
                            {(m.isEnsemble || m.isLoaoLeader) && <Trophy className="w-3.5 h-3.5 text-[#059669] shrink-0" />}
                            <span>{m.name}</span>
                          </td>
                          <td className="py-3">
                            <span
                              className={`px-2 py-0.5 rounded text-[10px] font-mono font-bold ${
                                m.isEnsemble
                                  ? 'bg-[#0F766E] text-white'
                                  : m.isLoaoLeader
                                    ? 'bg-[#D97706] text-white'
                                    : (meta5g?.ensemble_members || []).includes(m.name)
                                      ? 'bg-[#E6F4F1] text-[#0F766E]'
                                      : 'bg-[#F5F1EB] text-[#57534E]'
                              }`}
                            >
                              {m.isEnsemble
                                ? 'Live Ensemble'
                                : m.isLoaoLeader
                                  ? 'LOAO Leader'
                                  : (meta5g?.ensemble_members || []).includes(m.name)
                                    ? 'Member'
                                    : 'Baseline'}
                            </span>
                          </td>
                          <td className="py-3 font-mono text-[#57534E]">{m.threshold != null ? m.threshold.toFixed(2) : '—'}</td>
                          <td className="py-3 font-mono font-bold text-[#0F766E]">{pct(m.roc_auc)}</td>
                          <td className="py-3 font-mono text-[#57534E]">{pct(m.pr_auc)}</td>
                          <td className="py-3 font-mono font-bold text-[#1C1917]">{pct(m.macro_f1)}</td>
                          <td className="py-3 font-mono font-bold text-[#0284C7]">{pct(m.benign_f1)}</td>
                          <td className="py-3 font-mono font-bold text-[#D97706]">{pct(m.loao_auc)}</td>
                          <td className="py-3 font-mono text-[#7C3AED]">{pct(m.mul_macro_f1)}</td>
                          <td className="py-3 font-mono text-[#57534E]">{orDash(m.infer_ms_per_1k, ' ms')}</td>
                          <td className="py-3 font-mono text-[#57534E]">{orDash(m.train_sec, 's')}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>

              <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
                <div className="bg-white p-6 rounded-2xl border border-[#E7E2D8] shadow-cream-sm space-y-4">
                  <h4 className="text-xs font-extrabold text-[#1C1917] flex items-center gap-2">
                    <BarChart2 className="w-4 h-4 text-[#0F766E]" />
                    <span>ROC-AUC vs Minority Benign F1 vs Unseen LOAO %</span>
                  </h4>
                  <div className="h-64 w-full">
                    <ResponsiveContainer width="100%" height="100%">
                      <BarChart data={chart5gPerf} margin={{ top: 10, right: 10, left: -15, bottom: 0 }}>
                        <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#EAE5DA" />
                        <XAxis dataKey="name" stroke="#57534E" tick={{ fontSize: 11 }} />
                        <YAxis domain={[50, 100]} stroke="#57534E" tick={{ fontSize: 11 }} unit="%" />
                        <Tooltip contentStyle={{ backgroundColor: '#FFFFFF', border: '1px solid #E7E2D8', borderRadius: '12px', fontSize: '11px' }} />
                        <Legend wrapperStyle={{ fontSize: '11px', paddingTop: '10px' }} />
                        <Bar dataKey="roc_auc" name="Stratified ROC-AUC %" fill="#0F766E" radius={[4, 4, 0, 0]} />
                        <Bar dataKey="benign_f1" name="Minority Benign F1 %" fill="#0284C7" radius={[4, 4, 0, 0]} />
                        <Bar dataKey="loao_auc" name="Unseen LOAO AUC %" fill="#D97706" radius={[4, 4, 0, 0]} />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                </div>

                <div className="bg-white p-6 rounded-2xl border border-[#E7E2D8] shadow-cream-sm space-y-4">
                  <h4 className="text-xs font-extrabold text-[#1C1917] flex items-center gap-2">
                    <Clock className="w-4 h-4 text-[#E11D48]" />
                    <span>Batch Latency (ms / 1k flows) vs Training Time (s)</span>
                  </h4>
                  <div className="h-64 w-full">
                    <ResponsiveContainer width="100%" height="100%">
                      <BarChart data={chart5gSpeed} margin={{ top: 10, right: 10, left: -15, bottom: 0 }}>
                        <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#EAE5DA" />
                        <XAxis dataKey="name" stroke="#57534E" tick={{ fontSize: 11 }} />
                        <YAxis stroke="#57534E" tick={{ fontSize: 11 }} />
                        <Tooltip contentStyle={{ backgroundColor: '#FFFFFF', border: '1px solid #E7E2D8', borderRadius: '12px', fontSize: '11px' }} />
                        <Legend wrapperStyle={{ fontSize: '11px', paddingTop: '10px' }} />
                        <Bar dataKey="infer_ms_per_1k" name="Infer ms / 1k flows" fill="#E11D48" radius={[4, 4, 0, 0]} />
                        <Bar dataKey="train_sec" name="Train Time (sec)" fill="#D97706" radius={[4, 4, 0, 0]} />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                </div>
              </div>

              <div className="p-6 rounded-2xl bg-[#FAF8F5] border border-[#E7E2D8] space-y-2 text-xs text-[#57534E]">
                <div className="flex items-center gap-2 font-extrabold text-[#0F766E]">
                  <Info className="w-4 h-4" />
                  <span>Honest methodology notes (5G O-RAN Flows)</span>
                </div>
                <p className="leading-relaxed">
                  1. <strong>Ground-truth labels:</strong> real cyber/traffic attacks (DoS, DDoS, Probe, BruteForce, Web), NOT commercial tower hardware trouble tickets.
                  <br />
                  2. <strong>Why Benign F1 matters:</strong> Attacks are ~90% of flows, so balanced weighting &amp; <code className="font-mono">val</code>-tuned threshold prevent hiding false alarms on Benign traffic.
                  <br />
                  3. <strong>MLP Convergence:</strong> {meta5g?.mlp_convergence_warnings === 0 ? `Converged cleanly in ${meta5g.mlp_n_iter} iterations (0 ConvergenceWarnings).` : `Convergence warnings: ${meta5g?.mlp_convergence_warnings ?? '—'}.`}
                  <br />
                  4. <strong>Ensemble Attribution:</strong> <code className="font-mono">/api/5g/predict</code> averages normalized TreeSHAP (XGBoost + LightGBM + CatBoost) and exact Grad×Input (MLP).
                </p>
              </div>
            </>
          )}
        </>
      ) : (
        <>
          {!lteLoading && modelsLte.length === 0 ? (
            <div className="p-6 rounded-2xl bg-white border border-[#E7E2D8] text-sm text-[#57534E] flex items-center gap-2">
              <AlertTriangle className="w-4 h-4 text-[#D97706]" />
              <span>
                No real LTE benchmark available{lteError ? ` (${lteError})` : ''}. Run training so MLflow has an
                <code className="font-mono mx-1">automl_comparison</code> run to compare.
              </span>
            </div>
          ) : (
            <>
              <div className="p-6 rounded-2xl bg-[#FFFFFF] border border-[#E7E2D8] shadow-cream-sm flex flex-col md:flex-row md:items-center justify-between gap-6">
                <div className="space-y-2">
                  <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-[#E6F4F1] border border-[#BCE3DB] text-[#0F766E] text-xs font-mono font-bold uppercase tracking-wider">
                    <Trophy className="w-3.5 h-3.5 text-[#059669]" />
                    <span>Multi-Model Evaluation &amp; Benchmarking Arena</span>
                  </div>
                  <h2 className="text-xl sm:text-2xl font-extrabold tracking-tight text-[#1C1917]">
                    LTE Algorithm Comparison (labels come from a threshold rule)
                  </h2>
                  <p className="text-xs sm:text-sm text-[#57534E] max-w-2xl leading-relaxed">
                    Held-out test metrics from <strong className="text-[#1C1917]">{datasetNameLte}</strong>
                    {evaluatedRecordsLte ? ` (${Number(evaluatedRecordsLte).toLocaleString()} records)` : ''}.
                  </p>
                </div>

                <div className="p-4 rounded-xl bg-[#ECFDF5] border border-[#A7F3D0] flex items-center gap-4 shrink-0">
                  <div className="p-3 rounded-xl bg-[#0F766E] text-white">
                    <Sparkles className="w-6 h-6" />
                  </div>
                  <div>
                    <span className="text-[11px] text-[#065F46] font-mono font-bold block uppercase">
                      {champLte.is_current_champion ? 'Serving Champion' : 'Best in latest run (not serving)'}
                    </span>
                    <h4 className="text-base font-extrabold text-[#1C1917] font-mono">{champLte.name}</h4>
                    <span className="text-xs text-[#059669] font-bold font-mono">
                      F1: {pct(champLte.f1_score)} | AUC: {pct(champLte.auc_roc)}
                    </span>
                  </div>
                </div>
              </div>

              <div className="bg-white p-6 rounded-2xl border border-[#E7E2D8] shadow-cream-sm space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#EAE5DA] pb-3.5">
                  <div className="flex items-center gap-2">
                    <Layers className="w-5 h-5 text-[#0F766E]" />
                    <h3 className="text-sm font-extrabold text-[#1C1917]">Comprehensive Benchmark Evaluation Matrix</h3>
                  </div>
                  <span className="text-xs font-mono text-[#57534E]">
                    {lteLoading
                      ? 'Loading benchmark...'
                      : `${evaluatedRecordsLte ? `${Number(evaluatedRecordsLte).toLocaleString()} Records · ` : ''}${modelsLte.length} Candidates`}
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
                      {modelsLte.map((model, idx) => (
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
                      <BarChart data={chartLte} margin={{ top: 10, right: 10, left: -20, bottom: 0 }}>
                        <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#EAE5DA" />
                        <XAxis dataKey="name" stroke="#57534E" tick={{ fontSize: 11 }} />
                        <YAxis domain={[(dataMin) => Math.max(0, Math.floor((dataMin - 5) / 5) * 5), 100]} stroke="#57534E" tick={{ fontSize: 11 }} />
                        <Tooltip contentStyle={{ backgroundColor: '#FFFFFF', border: '1px solid #E7E2D8', borderRadius: '12px', color: '#1C1917', fontSize: '11px' }} />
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
                      <BarChart data={chartLte} margin={{ top: 10, right: 10, left: -20, bottom: 0 }}>
                        <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#EAE5DA" />
                        <XAxis dataKey="name" stroke="#57534E" tick={{ fontSize: 11 }} />
                        <YAxis stroke="#57534E" tick={{ fontSize: 11 }} />
                        <Tooltip contentStyle={{ backgroundColor: '#FFFFFF', border: '1px solid #E7E2D8', borderRadius: '12px', color: '#1C1917', fontSize: '11px' }} />
                        <Legend wrapperStyle={{ fontSize: '11px', paddingTop: '10px' }} />
                        <Bar dataKey="latency_ms" name="Inference Latency (ms)" fill="#E11D48" radius={[6, 6, 0, 0]} />
                        <Bar dataKey="train_sec" name="Training Time (sec)" fill="#D97706" radius={[6, 6, 0, 0]} />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                </div>
              </div>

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
            </>
          )}
        </>
      )}
    </div>
  );
};

export default ModelBenchmarkArena;
