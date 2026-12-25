import { useState, useEffect, useRef } from 'react';

export const useWebSocket = (url) => {
  const [data, setData] = useState(null);
  const [connected, setConnected] = useState(false);
  const [error, setError] = useState(null);
  const pingIntervalRef = useRef(null);

  useEffect(() => {
    let ws;
    let reconnectAttempts = 0;
    let reconnectTimer = null;
    let isMounted = true;

    const clearPing = () => {
      if (pingIntervalRef.current) {
        clearInterval(pingIntervalRef.current);
        pingIntervalRef.current = null;
      }
    };

    // Reconnect indefinitely with capped exponential backoff so the dashboard
    // recovers on its own after a long backend outage. Jitter (±25%) keeps many
    // clients from reconnecting in lockstep and stampeding the backend the
    // moment it comes back.
    const scheduleReconnect = () => {
      if (!isMounted) return;
      reconnectAttempts++;
      const base = Math.min(1000 * 2 ** Math.min(reconnectAttempts, 5), 30000);
      const delay = Math.round(base * (0.75 + Math.random() * 0.5));
      console.log(`Reconnecting in ${delay}ms (attempt ${reconnectAttempts})`);
      reconnectTimer = setTimeout(connect, delay);
    };

    const connect = () => {
      if (!isMounted) return;

      try {
        ws = new WebSocket(url);

        ws.onopen = () => {
          console.log('WebSocket connected');
          if (isMounted) {
            setConnected(true);
            setError(null);
          }
          reconnectAttempts = 0;

          // Clear any existing ping interval before creating new one
          clearPing();

          // Send periodic pings to keep connection alive
          pingIntervalRef.current = setInterval(() => {
            if (ws && ws.readyState === WebSocket.OPEN) {
              ws.send(JSON.stringify({ type: 'ping' }));
            }
          }, 30000);
        };

        ws.onmessage = (event) => {
          try {
            const message = JSON.parse(event.data);
            if (message.type !== 'pong' && isMounted) {
              setData(message);
            }
          } catch (e) {
            console.error('Failed to parse message:', e);
          }
        };

        ws.onerror = (error) => {
          console.error('WebSocket error:', error);
          if (isMounted) {
            setError('Connection error');
          }
        };

        ws.onclose = () => {
          console.log('WebSocket closed');
          clearPing();
          if (isMounted) {
            setConnected(false);
          }
          scheduleReconnect();
        };
      } catch (err) {
        // A synchronous throw (e.g. a malformed url) must not leave the
        // dashboard disconnected forever — fall back to the same backoff.
        console.error('WebSocket connection error:', err);
        if (isMounted) {
          setError(err.message);
          scheduleReconnect();
        }
      }
    };

    connect();

    return () => {
      isMounted = false;
      clearPing();
      if (reconnectTimer) clearTimeout(reconnectTimer);
      if (ws) {
        // Detach handlers before closing so the close below cannot schedule a
        // reconnect or set state on an unmounted component.
        ws.onopen = null;
        ws.onmessage = null;
        ws.onerror = null;
        ws.onclose = null;
        ws.close();
      }
    };
  }, [url]);

  return { data, connected, error };
};
