import { useState, useEffect, useRef, useCallback } from 'react';
import { apiGet } from '../api/client';

export const useApi = (url, interval = 5000, dependencies = []) => {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(Boolean(url));
  const [error, setError] = useState(null);
  const failCountRef = useRef(0);
  const timerRef = useRef(null);
  const prevUrlRef = useRef(url);
  const inFlightRef = useRef(false);
  const queuedRef = useRef(false);
  const triggerRef = useRef(null);

  const refetch = useCallback(() => {
    if (inFlightRef.current) {
      queuedRef.current = true;
      return;
    }
    triggerRef.current?.();
  }, []);

  useEffect(() => {
    if (!url) {
      setLoading(false);
      setError(null);
      triggerRef.current = null;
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

    const schedule = () => {
      if (cancelled || interval <= 0) return;
      const fails = failCountRef.current;
      const delay = fails > 0 ? Math.min(interval * 2 ** fails, 30000) : interval;
      clearTimer();
      timerRef.current = setTimeout(() => {
        timerRef.current = null;
        if (cancelled) return;
        runFetch();
      }, delay);
    };

    const fetchData = async () => {
      inFlightRef.current = true;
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
        inFlightRef.current = false;
        if (!cancelled) {
          setLoading(false);
        }
      }
    };

    const runFetch = () => {
      if (cancelled) return;
      clearTimer();
      if (inFlightRef.current) {
        queuedRef.current = true;
        return;
      }
      fetchData().then(() => {
        if (cancelled) return;
        if (queuedRef.current) {
          queuedRef.current = false;
          runFetch();
        } else {
          schedule();
        }
      });
    };

    triggerRef.current = runFetch;

    const urlChanged = prevUrlRef.current !== url;
    prevUrlRef.current = url;
    if (data === null || urlChanged) {
      setLoading(true);
    }
    runFetch();

    return () => {
      cancelled = true;
      inFlightRef.current = false;
      queuedRef.current = false;
      triggerRef.current = null;
      clearTimer();
      controller.abort();
    };
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [url, interval, ...dependencies]);

  return { data, loading, error, refetch };
};
