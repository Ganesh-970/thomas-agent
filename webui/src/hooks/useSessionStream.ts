import { useEffect, useRef, useState } from 'react';

export interface StreamEvent {
  kind: string;
  data: Record<string, any>;
  ts?: number;
}

export function useSessionStream(onEvent: (evt: StreamEvent) => void) {
  const [connected, setConnected] = useState(false);
  const cbRef = useRef(onEvent);
  cbRef.current = onEvent;

  useEffect(() => {
    const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    const ws = new WebSocket(`${proto}//${window.location.host}/ws`);
    ws.onopen = () => setConnected(true);
    ws.onclose = () => setConnected(false);
    ws.onmessage = (e) => {
      try {
        cbRef.current(JSON.parse(e.data));
      } catch {
        // Ignore malformed frame
      }
    };
    return () => ws.close();
  }, []);

  return { connected };
}
