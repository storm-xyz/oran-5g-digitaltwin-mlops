import React, { useState, useEffect, useCallback, useRef } from 'react';
import {
  Bot,
  Sparkles,
  Send,
  RefreshCw,
  Globe,
  AlertTriangle,
  Loader2
} from 'lucide-react';
import { apiGet, apiPost } from '../api/client';

export const TelecomCopilot = ({ anomalyEvent = null }) => {
  const [contextMode, setContextMode] = useState('5g'); // '5g' | 'lte'
  const [lang, setLang] = useState('ar'); // 'ar' or 'en'
  const [copilotData, setCopilotData] = useState(null);
  const [loading, setLoading] = useState(false);
  const [explainError, setExplainError] = useState(null);
  const [customQuery, setCustomQuery] = useState('');
  const [conversation, setConversation] = useState([]);
  const [asking, setAsking] = useState(false);
  const lastExplainRef = useRef(0);

  const fetchCopilotExplanation = useCallback(() => {
    lastExplainRef.current = Date.now();
    setLoading(true);
    setExplainError(null);
    const url = contextMode === '5g' ? '/api/5g/copilot/explain' : '/api/copilot/explain';
    apiGet(url, { timeout: 15000 })
      .then((data) => {
        if (data) setCopilotData(data);
      })
      .catch((err) => {
        setExplainError(err.message || 'Unable to fetch AI Copilot summary.');
      })
      .finally(() => setLoading(false));
  }, [contextMode]);

  // Refresh immediately when switching context mode
  useEffect(() => {
    fetchCopilotExplanation();
  }, [contextMode, fetchCopilotExplanation]);

  // Throttle automatic refreshes triggered by high-frequency anomaly events
  useEffect(() => {
    if (Date.now() - lastExplainRef.current >= 10000) {
      fetchCopilotExplanation();
    }
  }, [anomalyEvent, fetchCopilotExplanation]);

  const ask = (questionEn, questionAr) => {
    const question = (lang === 'ar' ? questionAr : questionEn).trim();
    if (question.length < 2 || asking) return;

    setConversation((prev) => [...prev, { sender: 'user', text: question }]);
    setAsking(true);

    const askUrl = contextMode === '5g' ? '/api/5g/copilot/ask' : '/api/copilot/ask';
    apiPost(askUrl, { question, lang }, { timeout: 45000, includeApiKey: true })
      .then((data) =>
        setConversation((prev) => [
          ...prev,
          { sender: 'bot', text: data.answer, source: data.source },
        ])
      )
      .catch((err) =>
        setConversation((prev) => [
          ...prev,
          {
            sender: 'bot',
            isError: true,
            text:
              err.status === 401
                ? lang === 'ar'
                  ? 'يلزم إدخال مفتاح التشغيل (Operator API Key) في شريط الإعدادات لاستخدام المساعد.'
                  : 'Enter the Operator API Key first to use the Copilot.'
                : err.status === 429
                ? lang === 'ar'
                  ? 'تم تجاوز حد استخدام المساعد، أعد المحاولة بعد قليل.'
                  : 'Copilot rate limit reached — retry shortly.'
                : lang === 'ar'
                ? `تعذّر الوصول إلى خدمة المساعد (${err.message}).`
                : `Copilot service unreachable (${err.message}).`,
          },
        ])
      )
      .finally(() => setAsking(false));
  };

  const handleCustomSubmit = (e) => {
    e.preventDefault();
    const q = customQuery.trim();
    if (q.length < 2 || asking) return;
    setCustomQuery('');
    ask(q, q);
  };

  const isRtl = lang === 'ar';
  const summaryText = isRtl ? copilotData?.summary_ar : copilotData?.summary_en;
  const adviceText = isRtl ? copilotData?.action_advice_ar : copilotData?.action_advice_en;

  return (
    <div
      className="bg-white p-6 rounded-2xl border border-[#E7E2D8] shadow-cream-sm space-y-6 animate-fade-in"
      dir={isRtl ? 'rtl' : 'ltr'}
    >
      {/* Copilot Header */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#EAE5DA] pb-4">
        <div className="flex items-center gap-3">
          <div className="p-2.5 rounded-xl bg-gradient-to-br from-[#0F766E] to-[#115E59] text-white shadow-md shadow-[#0F766E]/20">
            <Bot className="w-5 h-5" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <h3 className="font-extrabold text-base text-[#1C1917]">
                {isRtl ? 'مساعد الذكاء الاصطناعي لشبكات 5G' : 'AI Telecom Copilot'}
              </h3>
              <span className="px-2 py-0.5 rounded text-[11px] font-mono font-bold bg-[#E6F4F1] text-[#0F766E] border border-[#BCE3DB]">
                GenAI &amp; RCA
              </span>
            </div>
            <p className="text-xs text-[#57534E]">
              {isRtl
                ? 'تحليل ذكي فوري باللغة الطبيعية لبيانات الشبكة وتوصيات المعالجة'
                : 'Natural language telemetry synthesis & engineering recommendations'}
            </p>
          </div>
        </div>

        {/* Context Switcher, Language Switcher & Refresh */}
        <div className="flex flex-wrap items-center gap-2">
          <div className="flex items-center rounded-lg border border-[#DDD5C7] overflow-hidden text-[11px] font-mono font-bold">
            <button
              type="button"
              onClick={() => setContextMode('5g')}
              className={`px-2.5 py-1.5 cursor-pointer ${contextMode === '5g' ? 'bg-[#0F766E] text-white' : 'bg-[#FAF8F5] text-[#57534E]'}`}
            >
              5G Security
            </button>
            <button
              type="button"
              onClick={() => setContextMode('lte')}
              className={`px-2.5 py-1.5 cursor-pointer ${contextMode === 'lte' ? 'bg-[#0F766E] text-white' : 'bg-[#FAF8F5] text-[#57534E]'}`}
            >
              LTE Radio
            </button>
          </div>
          <button
            type="button"
            onClick={() => setLang(lang === 'ar' ? 'en' : 'ar')}
            className="px-3 py-1.5 rounded-lg border border-[#DDD5C7] text-xs font-bold bg-[#FAF8F5] hover:bg-[#F2ECE1] text-[#1C1917] flex items-center gap-1.5 transition cursor-pointer"
          >
            <Globe className="w-3.5 h-3.5 text-[#0F766E]" />
            <span>{lang === 'ar' ? 'English' : 'عربي'}</span>
          </button>

          <button
            type="button"
            onClick={fetchCopilotExplanation}
            disabled={loading}
            aria-label={isRtl ? 'تحديث تحليل المساعد' : 'Refresh Copilot Analysis'}
            title={isRtl ? 'تحديث التحليل' : 'Refresh Copilot Analysis'}
            className="p-1.5 rounded-lg border border-[#DDD5C7] text-[#57534E] hover:bg-[#F2ECE1] transition cursor-pointer disabled:opacity-50"
          >
            <RefreshCw className={`w-4 h-4 ${loading ? 'animate-spin text-[#0F766E]' : ''}`} />
          </button>
        </div>
      </div>

      {/* Live AI Summary Card */}
      <div className="p-4 rounded-xl bg-gradient-to-br from-[#FAF8F5] to-[#F5F1EB] border border-[#E7E2D8] space-y-3">
        <div className="flex items-center justify-between gap-2">
          <span className="text-xs font-extrabold text-[#0F766E] flex items-center gap-1.5">
            <Sparkles className="w-4 h-4 text-[#D97706]" />
            {isRtl ? 'الملخص التنفيذي للحالة الراهنة' : 'Executive State Summary'}
          </span>
          <span
            className={`text-[11px] font-mono font-bold px-2 py-0.5 rounded ${
              explainError
                ? 'bg-[#FFF1F2] text-[#9F1239]'
                : copilotData?.status === 'ANOMALY_ACTIVE'
                ? 'bg-[#FFE4E6] text-[#9F1239]'
                : 'bg-[#ECFDF5] text-[#065F46]'
            }`}
          >
            {explainError ? 'UNAVAILABLE' : copilotData?.risk_assessment || (loading ? 'ANALYSING...' : 'STANDBY')}
          </span>
        </div>

        {loading && !summaryText ? (
          <div className="flex items-center gap-2 text-xs text-[#57534E] font-mono py-2">
            <Loader2 className="w-4 h-4 animate-spin text-[#0F766E]" />
            <span>{isRtl ? 'جاري جلب ملخص الشبكة...' : 'Loading live telemetry synthesis...'}</span>
          </div>
        ) : explainError && !summaryText ? (
          <div className="p-3 rounded-lg bg-[#FFF1F2] border border-[#FECDD3] text-xs text-[#9F1239] flex items-center gap-2 font-medium">
            <AlertTriangle className="w-4 h-4 shrink-0 text-[#E11D48]" />
            <span>
              {isRtl
                ? `تعذر تحميل الملخص التنفيذي من الخادم (${explainError}).`
                : `Could not load live summary from backend (${explainError}).`}
            </span>
          </div>
        ) : (
          <>
            <p className="text-xs text-[#1C1917] leading-relaxed font-medium">
              {summaryText || (isRtl ? 'لا توجد بيانات ملخص بعد.' : 'No summary available yet.')}
            </p>

            {adviceText && (
              <div className="p-3 rounded-lg bg-white border border-[#E7E2D8] text-xs text-[#065F46] font-medium space-y-0.5">
                <span className="font-bold block text-[#0F766E]">
                  {isRtl ? 'التوصية الهندسية:' : 'Engineering Recommendation:'}
                </span>
                <p>{adviceText}</p>
              </div>
            )}
          </>
        )}
      </div>

      {/* Quick Question Chips */}
      <div className="space-y-2">
        <span className="text-[11px] font-bold uppercase tracking-wider text-[#57534E] block">
          {isRtl ? 'أسئلة سريعة للمناقشة:' : 'Quick Discussion Inquiries:'}
        </span>
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            onClick={() =>
              contextMode === '5g'
                ? ask('What attacks were detected in the latest 5G Kafka stream?', 'ما هي الهجمات المكتشفة في آخر بث Kafka للـ 5G؟')
                : ask('What is the root cause of the current anomaly?', 'ما هو السبب الجذري للعطل الحالي في الشبكة؟')
            }
            disabled={asking}
            className="px-3 py-1.5 rounded-lg text-xs font-semibold bg-[#FAF8F5] hover:bg-[#F2ECE1] border border-[#DDD5C7] text-[#57534E] transition cursor-pointer disabled:opacity-40"
          >
            {contextMode === '5g'
              ? (isRtl ? 'حالة بث هجمات 5G' : 'Latest 5G Stream Attacks')
              : (isRtl ? 'ما هو السبب الجذري للعطل؟' : 'Explain Root Cause')}
          </button>

          <button
            type="button"
            onClick={() =>
              contextMode === '5g'
                ? ask('What is the latest 5G RF drift status?', 'ما حالة انحراف (Drift) بيانات 5G الحالية؟')
                : ask('How does this affect connected 5G users (QoS)?', 'كيف يؤثر هذا العطل على جودة خدمة المستخدمين (QoS)؟')
            }
            disabled={asking}
            className="px-3 py-1.5 rounded-lg text-xs font-semibold bg-[#FAF8F5] hover:bg-[#F2ECE1] border border-[#DDD5C7] text-[#57534E] transition cursor-pointer disabled:opacity-40"
          >
            {contextMode === '5g'
              ? (isRtl ? 'حالة انحراف 5G (Drift)' : '5G Drift Status')
              : (isRtl ? 'ما هو التأثير على المستخدمين؟' : 'User QoS Impact')}
          </button>

          <button
            type="button"
            onClick={() =>
              contextMode === '5g'
                ? ask('What simulated 5G Security xApp action is recommended?', 'ما إجراء Security xApp المحاكى الموصى به؟')
                : ask('What is the recommended O-RAN RIC mitigation?', 'ما هو الإجراء الموصى به لمعالجة هذا الخلل ذاتياً؟')
            }
            disabled={asking}
            className="px-3 py-1.5 rounded-lg text-xs font-semibold bg-[#FAF8F5] hover:bg-[#F2ECE1] border border-[#DDD5C7] text-[#57534E] transition cursor-pointer disabled:opacity-40"
          >
            {isRtl ? 'ما هو الإجراء الموصى به؟' : 'Suggested Remediation'}
          </button>
        </div>
      </div>

      {/* Conversation Thread */}
      {(conversation.length > 0 || asking) && (
        <div className="space-y-3 pt-2 border-t border-[#EAE5DA] max-h-60 overflow-y-auto pr-1">
          {conversation.map((msg, index) => {
            const bubbleMargin =
              msg.sender === 'user'
                ? isRtl
                  ? 'mr-6 ml-0'
                  : 'ml-6 mr-0'
                : isRtl
                ? 'ml-6 mr-0'
                : 'mr-6 ml-0';

            return (
              <div
                key={index}
                className={`p-3 rounded-xl text-xs whitespace-pre-line ${bubbleMargin} ${
                  msg.sender === 'user'
                    ? 'bg-[#F5F1EB] text-[#1C1917] font-semibold'
                    : msg.isError
                    ? 'bg-[#FFF1F2] border border-[#FECDD3] text-[#9F1239]'
                    : 'bg-[#ECFDF5] border border-[#A7F3D0] text-[#065F46] leading-relaxed'
                }`}
              >
                {msg.text}
                {msg.source && (
                  <span className="block mt-1.5 text-[11px] font-mono font-bold opacity-75">
                    {msg.source === 'gemini'
                      ? 'Gemini · grounded on live KPIs'
                      : 'Rule engine (RCA) · Gemini unavailable'}
                  </span>
                )}
              </div>
            );
          })}

          {asking && (
            <div
              className={`p-3 rounded-xl text-xs bg-[#ECFDF5] border border-[#A7F3D0] text-[#065F46] flex items-center gap-2 ${
                isRtl ? 'ml-6 mr-0' : 'mr-6 ml-0'
              }`}
            >
              <Loader2 className="w-3.5 h-3.5 animate-spin" />
              {isRtl ? 'جاري تحليل مؤشرات الشبكة...' : 'Analysing live KPIs...'}
            </div>
          )}
        </div>
      )}

      {/* Prompt Input Form */}
      <form onSubmit={handleCustomSubmit} className="flex items-center gap-2 pt-2 border-t border-[#EAE5DA]">
        <input
          type="text"
          value={customQuery}
          onChange={(e) => setCustomQuery(e.target.value)}
          maxLength={500}
          disabled={asking}
          placeholder={
            isRtl
              ? 'اكتب سؤالاً أو استفساراً حول أداء الشبكة والنموذج...'
              : 'Ask a technical question regarding network KPIs or model inferences...'
          }
          className="flex-1 px-4 py-2.5 rounded-xl border border-[#DDD5C7] text-xs bg-[#FAF8F5] text-[#1C1917] focus:outline-none focus:ring-2 focus:ring-[#0F766E] disabled:opacity-50"
        />
        <button
          type="submit"
          aria-label={isRtl ? 'إرسال السؤال' : 'Send question'}
          disabled={customQuery.trim().length < 2 || asking}
          className="p-2.5 rounded-xl bg-[#0F766E] hover:bg-[#115E59] text-white transition cursor-pointer disabled:opacity-40"
        >
          {asking ? <Loader2 className="w-4 h-4 animate-spin" /> : <Send className="w-4 h-4" />}
        </button>
      </form>
    </div>
  );
};

export default TelecomCopilot;
