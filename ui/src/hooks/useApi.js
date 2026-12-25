import { useState, useEffect, useRef, useCallback } from 'react';
import { apiGet } from '../api/client';

export const useApi = (url, interval = 5000, dependencies = []) => {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(Boolean(url));
  const [error, setError] = useState(null);
  const [tick, setTick] = useState(0);
  const failCountRef = useRef(0);
  const timerRef = useRef(null);
  const prevUrlRef = useRef(url);

  const refetch = useCallback(() => {
    setTick((t) => t + 1);
  }, []);

  useEffect(() => {
    if (!url) {
      setLoading(false);
      setError(null);
      return;
    }

    let cancelled = false;
    const controller = new AbortController();

    const clearTimer = () => {
      if (timerRef.current !== null) {
        clearTimeout(timerRef.current);
        timerRef.current = null;
      }
    };

    const fetchData = async () => {
      try {
        const json = await apiGet(url, { signal: controller.signal, timeout: 12000 });
        if (cancelled) return;
        setData(json);
        setError(null);
        failCountRef.current = 0;
      } catch (err) {
        if (cancelled || err.name === 'AbortError') return;
        setError(err.message || 'Network error');
        failCountRef.current += 1;
      } finally {
        if (!cancelled) {
          setLoading(false);
        }
      }
    };

    const schedule = () => {
      if (cancelled || interval <= 0) return;
      const fails = failCountRef.current;
      const delay = fails > 0 ? Math.min(interval * 2 ** fails, 30000) : interval;
      clearTimer();
      timerRef.current = setTimeout(() => {
        timerRef.current = null;
        if (cancelled) return;
        fetchData().then(() => { if (!cancelled) schedule(); });
      }, delay);
    };

    const urlChanged = prevUrlRef.current !== url;
    prevUrlRef.current = url;
    if (data === null || urlChanged) {
      setLoading(true);
    }
    fetchData().then(() => { if (!cancelled) schedule(); });

    return () => {
      cancelled = true;
      clearTimer();
      controller.abort();
    };
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [url, interval, tick, ...dependencies]);

  return { data, loading, error, refetch };
};
