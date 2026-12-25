import { API_BASE } from '../config';

const OPERATOR_KEY_STORAGE = 'oran_operator_api_key';

export const getOperatorApiKey = () => {
  try {
    return sessionStorage.getItem(OPERATOR_KEY_STORAGE) || '';
  } catch {
    return '';
  }
};

export const setOperatorApiKey = (key) => {
  try {
    const trimmed = (key || '').trim();
    if (trimmed) {
      sessionStorage.setItem(OPERATOR_KEY_STORAGE, trimmed);
    } else {
      sessionStorage.removeItem(OPERATOR_KEY_STORAGE);
    }
  } catch {
    // Ignore storage errors in restricted contexts
  }
};

const sanitizeText = (text) =>
  (text || '')
    .replace(/<[^>]*>/g, ' ')
    .replace(/\s+/g, ' ')
    .trim()
    .slice(0, 180);

export const apiRequest = async (path, options = {}) => {
  const {
    method = 'GET',
    body,
    params,
    headers = {},
    timeout = 15000,
    signal,
    includeApiKey = false,
    apiKey,
  } = options;

  let url = path.startsWith('http') ? path : `${API_BASE}${path}`;
  if (params && typeof params === 'object') {
    const search = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== null) search.append(k, String(v));
    });
    const qs = search.toString();
    if (qs) url += (url.includes('?') ? '&' : '?') + qs;
  }

  const finalHeaders = { ...headers };
  let finalBody = body;

  if (body !== undefined && body !== null && !(body instanceof FormData) && typeof body === 'object') {
    if (!finalHeaders['Content-Type']) {
      finalHeaders['Content-Type'] = 'application/json';
    }
    finalBody = JSON.stringify(body);
  }

  const resolvedKey = apiKey !== undefined ? apiKey : (includeApiKey ? getOperatorApiKey() : '');
  if (resolvedKey) {
    finalHeaders['X-API-Key'] = resolvedKey;
  }

  const controller = new AbortController();
  const timeoutId = timeout > 0 ? setTimeout(() => controller.abort(new DOMException('Request timeout', 'TimeoutError')), timeout) : null;

  const onCallerAbort = () => controller.abort(signal?.reason);
  if (signal) {
    if (signal.aborted) {
      if (timeoutId) clearTimeout(timeoutId);
      throw new DOMException('Aborted', 'AbortError');
    }
    signal.addEventListener('abort', onCallerAbort, { once: true });
  }

  try {
    const response = await fetch(url, {
      method,
      headers: finalHeaders,
      body: finalBody,
      signal: controller.signal,
    });

    const rawText = await response.text();
    let parsed = null;
    if (rawText) {
      try {
        parsed = JSON.parse(rawText);
      } catch {
        parsed = null;
      }
    }

    if (!response.ok) {
      const rawDetail = parsed?.detail ?? parsed?.message;
      const detail = typeof rawDetail === 'string'
        ? rawDetail
        : rawDetail
        ? sanitizeText(JSON.stringify(rawDetail))
        : sanitizeText(rawText);
      const err = new Error(detail || `HTTP ${response.status}`);
      err.status = response.status;
      err.data = parsed;
      throw err;
    }

    return parsed !== null ? parsed : rawText;
  } catch (err) {
    if (err.name === 'TimeoutError') {
      const timeoutErr = new Error('Request timed out');
      timeoutErr.status = 408;
      throw timeoutErr;
    }
    throw err;
  } finally {
    if (timeoutId) clearTimeout(timeoutId);
    if (signal) signal.removeEventListener('abort', onCallerAbort);
  }
};

export const apiGet = (path, options = {}) => apiRequest(path, { ...options, method: 'GET' });
export const apiPost = (path, body, options = {}) => apiRequest(path, { ...options, method: 'POST', body });
