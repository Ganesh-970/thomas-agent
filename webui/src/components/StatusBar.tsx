import React from 'react';

interface StatusBarProps {
  mode: string;
  activeModel: string;
  cwd: string;
  connected: boolean;
  gpuText: string;
  metrics: any;
}

export const StatusBar: React.FC<StatusBarProps> = ({ mode, activeModel, cwd, connected, gpuText, metrics }) => (
  <div className="statusbar">
    <span className={`badge ${mode === 'plan' ? 'plan' : 'normal'}`}>{mode.toUpperCase()}</span>
    <span>model: <strong>{activeModel}</strong></span>
    <span>{gpuText}</span>
    <span>ws: {connected ? 'live' : 'offline'}</span>
    {metrics?.ttft_ms ? <span>TTFT {metrics.ttft_ms}ms · {metrics.tokens_per_sec} tok/s</span> : null}
    <span style={{ marginLeft: 'auto', maxWidth: 420, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{cwd}</span>
  </div>
);
