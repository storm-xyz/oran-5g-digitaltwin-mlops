import React, { useState, useRef, useCallback, useEffect } from 'react';
import {
  UploadCloud,
  FileText,
  CheckCircle2,
  AlertCircle,
  RefreshCw,
  Cpu,
  Database,
  Layers,
  Sparkles,
  X
} from 'lucide-react';
import { useApi } from '../hooks/useApi';
import { apiPost } from '../api/client';

const STATUS_CONFIG = {
  idle:       { icon: UploadCloud,  color: 'text-[#57534E]', label: 'Ready for CSV ingestion' },
  processing: { icon: RefreshCw,    color: 'text-[#D97706]', label: 'Validating & Parsing Columns...', spin: true },
  training:   { icon: Cpu,          color: 'text-[#0F766E]', label: 'AutoML Training in progress (XGBoost)...', spin: true },
  ready:      { icon: CheckCircle2, color: 'text-[#059669]', label: 'Model Retrained & Promoted to Champion!' },
  error:      { icon: AlertCircle,  color: 'text-[#E11D48]', label: 'Ingestion / Training Pipeline Failed' },
};

export const DataUploadPanel = ({ onTrainingComplete }) => {
  const [dragActive, setDragActive] = useState(false);
  const [selectedFile, setSelectedFile] = useState(null);
  const [targetColumn, setTargetColumn] = useState('is_anomaly');
  const [uploading, setUploading] = useState(false);
  const [uploadResponse, setUploadResponse] = useState(null);
  const [error, setError] = useState(null);
  const fileInputRef = useRef(null);

  const [isTraining, setIsTraining] = useState(false);
  const { data: trainingStatus } = useApi(
    isTraining ? '/api/data/status' : null,
    2000
  );

  useEffect(() => {
    if (trainingStatus && (trainingStatus.status === 'ready' || trainingStatus.status === 'error')) {
      setIsTraining(false);
      setUploading(false);
      if (trainingStatus.status === 'ready' && onTrainingComplete) {
        onTrainingComplete(trainingStatus);
      }
    }
  }, [trainingStatus, onTrainingComplete]);

  const validateAndSetFile = (file) => {
    setError(null);
    setUploadResponse(null);
    if (!file.name.toLowerCase().endsWith('.csv')) {
      setError('Only CSV dataset files are supported. Please select a valid .csv file.');
      return;
    }
    if (file.size > 100 * 1024 * 1024) {
      setError('Dataset exceeds server limit. Maximum file size is 100 MB.');
      return;
    }
    setSelectedFile(file);
  };

  const handleDrag = useCallback((e) => {
    e.preventDefault();
    e.stopPropagation();
    if (e.type === 'dragenter' || e.type === 'dragover') setDragActive(true);
    else if (e.type === 'dragleave') setDragActive(false);
  }, []);

  const handleDrop = useCallback((e) => {
    e.preventDefault();
    e.stopPropagation();
    setDragActive(false);
    const files = e.dataTransfer.files;
    if (files?.[0]) validateAndSetFile(files[0]);
  }, []);

  const handleFileSelect = useCallback((e) => {
    const files = e.target.files;
    if (files?.[0]) validateAndSetFile(files[0]);
  }, []);

  const handleUpload = async () => {
    if (!selectedFile) return;
    setUploading(true);
    setError(null);
    setUploadResponse(null);

    const formData = new FormData();
    formData.append('file', selectedFile);
    formData.append('target_column', targetColumn);

    try {
      const parsed = await apiPost('/api/data/upload', formData, {
        includeApiKey: true,
        timeout: 300000,
      });
      setUploadResponse(parsed);
      setIsTraining(true);
    } catch (err) {
      setError(`Upload failed: ${err.message}`);
      setUploading(false);
    }
  };

  const handleReset = () => {
    setSelectedFile(null);
    setUploadResponse(null);
    setError(null);
    setUploading(false);
    setIsTraining(false);
    if (fileInputRef.current) fileInputRef.current.value = '';
  };

  const currentStatus = trainingStatus?.status || 'idle';
  const statusCfg = STATUS_CONFIG[currentStatus] || STATUS_CONFIG.idle;
  const StatusIcon = statusCfg.icon;

  return (
    <div className="space-y-6 animate-fade-in">
      {/* Intro Box */}
      <div className="rounded-2xl border border-[#A7F3D0] bg-[#ECFDF5] p-4 flex items-start gap-3 shadow-cream-sm">
        <div className="w-9 h-9 rounded-xl bg-[#FFFFFF] border border-[#A7F3D0] flex items-center justify-center text-[#065F46] flex-shrink-0 shadow-sm">
          <Database className="w-4 h-4" />
        </div>
        <p className="text-xs text-[#065F46] leading-relaxed font-medium">
          <strong>Self-Service MLOps Pipeline:</strong> Ingest any custom 5G telemetry CSV dataset.
          The engine validates columns, isolates numeric features and target labels, trains an XGBoost classifier, logs metrics to MLflow, and hot-reloads the <code className="font-mono font-bold">@champion</code> model.
        </p>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        {/* Left: Upload Studio */}
        <div className="lg:col-span-6 rounded-2xl border border-[#E7E2D8] bg-[#FFFFFF] p-6 space-y-5 shadow-cream-sm">
          <div className="flex items-center justify-between pb-3 border-b border-[#EAE5DA]">
            <h3 className="font-extrabold text-[#1C1917] text-sm flex items-center gap-2">
              <UploadCloud className="w-4 h-4 text-[#0F766E]" />
              <span>Dataset Ingestion Studio</span>
            </h3>
            <span className="text-[11px] font-mono text-[#57534E] font-semibold">Max 100MB · UTF-8 CSV</span>
          </div>

          {/* Drag & Drop Area (keyboard accessible) */}
          <div
            role="button"
            tabIndex={0}
            aria-label="Choose or drop CSV dataset file"
            className={`relative rounded-2xl flex flex-col items-center justify-center gap-3 cursor-pointer transition-all duration-150 p-6 ${
              dragActive
                ? 'border-2 border-dashed border-[#0F766E] bg-[#ECFDF5]'
                : selectedFile
                ? 'border border-[#A7F3D0] bg-[#F0FDF4]'
                : 'border-2 border-dashed border-[#DDD5C7] hover:border-[#A89B87] bg-[#FAF8F5]'
            }`}
            onDragEnter={handleDrag}
            onDragLeave={handleDrag}
            onDragOver={handleDrag}
            onDrop={handleDrop}
            onClick={() => fileInputRef.current?.click()}
            onKeyDown={(e) => {
              if (e.key === 'Enter' || e.key === ' ') {
                e.preventDefault();
                fileInputRef.current?.click();
              }
            }}
          >
            <input
              ref={fileInputRef}
              type="file"
              accept=".csv"
              onChange={handleFileSelect}
              className="hidden"
            />

            {selectedFile ? (
              <div className="flex items-center justify-between w-full">
                <div className="flex items-center gap-3 min-w-0">
                  <div className="w-10 h-10 rounded-xl bg-[#FFFFFF] border border-[#A7F3D0] flex items-center justify-center text-[#065F46] flex-shrink-0 shadow-sm">
                    <FileText className="w-5 h-5" />
                  </div>
                  <div className="min-w-0">
                    <p className="text-sm font-bold text-[#1C1917] truncate">{selectedFile.name}</p>
                    <p className="text-xs font-mono text-[#57534E]">{(selectedFile.size / (1024 * 1024)).toFixed(2)} MB</p>
                  </div>
                </div>
                <button
                  type="button"
                  aria-label="Remove selected file"
                  onClick={(e) => {
                    e.stopPropagation();
                    handleReset();
                  }}
                  className="p-1.5 rounded-lg text-[#57534E] hover:text-[#E11D48] hover:bg-white/70 transition-colors cursor-pointer"
                >
                  <X className="w-5 h-5" />
                </button>
              </div>
            ) : (
              <>
                <div className="w-12 h-12 rounded-2xl bg-[#FFFFFF] border border-[#E7E2D8] flex items-center justify-center text-[#0F766E] shadow-sm">
                  <UploadCloud className="w-6 h-6 text-[#0F766E]" />
                </div>
                <p className="text-sm text-[#1C1917] text-center font-bold">
                  <span className="text-[#0F766E] underline">Browse CSV dataset</span> or drag and drop file here
                </p>
                <p className="text-xs text-[#57534E] font-mono">Supports O-RAN 5G telemetry logs (, or ; delimited)</p>
              </>
            )}
          </div>

          {/* Target Column Selector */}
          <div className="space-y-1.5">
            <label htmlFor="target-column-input" className="text-xs font-bold text-[#1C1917] flex items-center justify-between">
              <span>Target Binary Ground Truth Column:</span>
              <span className="text-[#57534E] font-mono text-[11px] font-normal">(0: Normal, 1: Anomaly)</span>
            </label>
            <input
              id="target-column-input"
              type="text"
              value={targetColumn}
              onChange={(e) => setTargetColumn(e.target.value)}
              placeholder="is_anomaly"
              className="w-full px-3.5 py-2.5 rounded-xl bg-[#FAF8F5] border border-[#DDD5C7] text-[#1C1917] font-mono text-xs focus:border-[#0F766E] focus:outline-none transition-colors"
            />
          </div>

          {error && (
            <div className="p-3.5 rounded-xl bg-[#FFF1F2] border border-[#FECDD3] text-[#9F1239] text-xs flex items-center gap-2 font-medium">
              <AlertCircle className="w-4 h-4 flex-shrink-0 text-[#E11D48]" />
              <span>{error}</span>
            </div>
          )}

          {/* Submit Button */}
          <button
            type="button"
            onClick={handleUpload}
            disabled={!selectedFile || uploading}
            className="w-full py-3.5 rounded-xl text-xs font-bold bg-[#1C1917] hover:bg-[#292524] text-[#FAF8F5] shadow-md shadow-[#1C1917]/15 disabled:opacity-40 disabled:cursor-not-allowed transition-all flex items-center justify-center gap-2 cursor-pointer active:scale-95"
          >
            {uploading ? (
              <>
                <div className="w-4 h-4 rounded-full border-2 border-white border-t-transparent animate-spin" />
                <span>Training Pipeline on Cluster...</span>
              </>
            ) : (
              <>
                <Sparkles className="w-4 h-4 text-[#34D399]" />
                <span>Start Ingestion &amp; Training</span>
              </>
            )}
          </button>
        </div>

        {/* Right: Training Telemetry Status */}
        <div className="lg:col-span-6 rounded-2xl border border-[#E7E2D8] bg-[#FFFFFF] p-6 space-y-5 shadow-cream-sm">
          <div className="flex items-center justify-between pb-3 border-b border-[#EAE5DA]">
            <h3 className="font-extrabold text-[#1C1917] text-sm flex items-center gap-2">
              <Layers className="w-4 h-4 text-[#0F766E]" />
              <span>Pipeline Execution Monitor</span>
            </h3>
            <span className="text-[11px] font-mono text-[#57534E] font-semibold">MLflow Tracking</span>
          </div>

          {/* Status Banner */}
          <div className="p-4 rounded-xl bg-[#FAF8F5] border border-[#E7E2D8] flex items-center gap-3">
            <StatusIcon className={`w-6 h-6 shrink-0 ${statusCfg.color} ${statusCfg.spin ? 'animate-spin' : ''}`} />
            <div>
              <p className={`text-xs font-bold ${statusCfg.color}`}>{statusCfg.label}</p>
              {trainingStatus?.message && (
                <p className="text-xs text-[#57534E] mt-0.5 leading-snug font-medium">{trainingStatus.message}</p>
              )}
            </div>
          </div>

          {/* Upload Metadata Preview */}
          {(uploadResponse || trainingStatus?.filename) && (
            <div className="p-3.5 rounded-xl bg-[#FAF8F5] border border-[#E7E2D8] space-y-2 text-xs">
              <p className="text-[11px] font-mono text-[#57534E] font-bold uppercase">Dataset Summary</p>
              <div className="grid grid-cols-2 gap-2 font-mono font-medium">
                <div>Dataset: <strong className="text-[#1C1917]">{uploadResponse?.filename || trainingStatus?.filename || '—'}</strong></div>
                <div>Records: <strong className="text-[#059669]">{uploadResponse?.rows ?? trainingStatus?.rows ?? '—'}</strong></div>
                <div>Features: <strong className="text-[#0F766E]">{uploadResponse?.columns ?? trainingStatus?.columns ?? '—'}</strong></div>
                <div>Target: <strong className="text-[#D97706]">{uploadResponse?.target_column || targetColumn}</strong></div>
              </div>
            </div>
          )}

          {/* Model Performance Result Cards */}
          {trainingStatus?.training_result && (
            <div className="space-y-3 pt-2">
              <p className="text-[11px] font-mono text-[#57534E] font-bold uppercase">Validation Metrics</p>
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5">
                {[
                  { label: 'Accuracy', value: trainingStatus.training_result.accuracy, color: 'text-[#059669]' },
                  { label: 'F1-Score', value: trainingStatus.training_result.f1_score, color: 'text-[#0F766E]' },
                  { label: 'Precision', value: trainingStatus.training_result.precision, color: 'text-[#7C3AED]' },
                  { label: 'Recall', value: trainingStatus.training_result.recall, color: 'text-[#D97706]' },
                ].map((m, i) => (
                  <div key={i} className="p-3 rounded-xl bg-[#FAF8F5] border border-[#E7E2D8] text-center">
                    <p className={`text-xl font-extrabold font-mono ${m.color}`}>
                      {(Number(m.value) * 100).toFixed(1)}%
                    </p>
                    <p className="text-[11px] text-[#57534E] mt-0.5 font-bold">{m.label}</p>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Feature list preview */}
          {trainingStatus?.training_result?.features_used && (
            <div className="space-y-1.5 pt-1">
              <p className="text-[11px] font-mono text-[#57534E] font-bold">
                Features Selected for Training ({trainingStatus.training_result.features_used.length}):
              </p>
              <div className="flex flex-wrap gap-1 max-h-20 overflow-y-auto">
                {trainingStatus.training_result.features_used.map((f) => (
                  <span key={f} className="text-[11px] font-mono px-2 py-0.5 rounded bg-[#FAF8F5] border border-[#E7E2D8] text-[#57534E] font-medium">
                    {f}
                  </span>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>

      {/* Pipeline Flow Roadmap */}
      <div className="rounded-2xl border border-[#E7E2D8] bg-[#FFFFFF] p-5 shadow-cream-sm">
        <h4 className="font-extrabold text-[#1C1917] text-xs uppercase tracking-wider mb-4">
          Automated End-to-End MLOps Pipeline Flow
        </h4>
        <div className="grid grid-cols-1 sm:grid-cols-4 gap-4">
          {[
            { step: '01', title: 'Data Ingestion', desc: 'Validates CSV schema, detects delimiter, and validates minimum rows.' },
            { step: '02', title: 'Feature Selection', desc: 'Isolates numeric telecom KPIs and prepares training & test splits.' },
            { step: '03', title: 'Model Training', desc: 'Trains class-balanced XGBoost classifier and evaluates F1/Precision/Recall.' },
            { step: '04', title: 'MLflow Champion Deploy', desc: 'Registers model artifact & hot-reloads @champion alias for inference.' },
          ].map((st) => (
            <div key={st.step} className="p-4 rounded-xl bg-[#FAF8F5] border border-[#E7E2D8] space-y-1.5">
              <span className="text-[11px] font-mono font-bold text-[#0F766E]">PHASE {st.step}</span>
              <p className="text-xs font-bold text-[#1C1917]">{st.title}</p>
              <p className="text-[11px] text-[#57534E] leading-snug font-medium">{st.desc}</p>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
};

export default DataUploadPanel;
