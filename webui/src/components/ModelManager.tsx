import React, { useState } from 'react';
import { apiPost } from '../api/client';

interface ModelManagerProps {
  info: any;
  onRefresh: () => void;
}

export const ModelManager: React.FC<ModelManagerProps> = ({ info, onRefresh }) => {
  const [repo, setRepo] = useState('');
  const [filename, setFilename] = useState('');
  const [alias, setAlias] = useState('coder');
  const [msg, setMsg] = useState('');
  const [bench, setBench] = useState<any>(null);

  const swap = async (target: string) => {
    setMsg(`Hot-swapping to ${target}...`);
    const res = await apiPost<any>('/api/models/swap', { alias: target });
    setMsg(res.ok ? `Switched to ${target} in ${res.elapsed_ms} ms` : `Error: ${res.error}`);
    onRefresh();
  };

  const pull = async () => {
    if (!repo.trim()) return;
    await apiPost('/api/models/pull', { repo_id: repo.trim(), filename: filename.trim() || null, alias });
    setMsg(`Started explicit Hugging Face download: ${repo}`);
  };

  const runBench = async () => {
    setMsg('Running /bench...');
    const res = await apiPost<any>('/api/models/bench', {});
    setBench(res);
    setMsg('Benchmark complete.');
  };

  return (
    <div className="section-pad">
      <div className="notice">{info?.notice || 'LocalAgent runs standard open-weight GGUF models locally. Verify generated code and commands before approving execution.'}</div>

      <div className="row">
        <button className="btn small" onClick={() => swap('coder:fast')}>coder:fast</button>
        <button className="btn small" onClick={() => swap('coder')}>coder</button>
        <button className="btn small" onClick={() => swap('architect:fast')}>architect:fast</button>
        <button className="btn small" onClick={() => swap('architect')}>architect</button>
        <button className="btn small" onClick={runBench}>Run /bench</button>
        <button className="btn small" onClick={onRefresh}>Refresh</button>
        <span style={{ fontSize: 12, color: '#8b95ad' }}>{msg}</span>
      </div>

      {info?.hardware && (
        <pre>
          {`GPU: ${info.hardware.gpu_name} (${info.hardware.backend}) | VRAM: ${info.hardware.vram_free_gb?.toFixed(1)}/${info.hardware.vram_total_gb?.toFixed(1)} GB | RAM: ${info.hardware.ram_available_gb?.toFixed(1)}/${info.hardware.ram_total_gb?.toFixed(1)} GB | Tier: ${info.hardware.recommended_tier}`}
          {`\nServer: ${info.server_status} | Online: ${info.server_online}`}
        </pre>
      )}

      <strong>Pull GGUF from Hugging Face (explicit user action only)</strong>
      <div className="row">
        <input style={{ flex: 2 }} placeholder="owner/repo-GGUF" value={repo} onChange={(e) => setRepo(e.target.value)} />
        <input style={{ flex: 2 }} placeholder="model-Q4_K_M.gguf" value={filename} onChange={(e) => setFilename(e.target.value)} />
        <select value={alias} onChange={(e) => setAlias(e.target.value)}>
          <option value="coder">coder</option>
          <option value="architect">architect</option>
          <option value="embed">embed</option>
          <option value="rerank">rerank</option>
        </select>
        <button className="btn primary" onClick={pull}>Pull</button>
      </div>

      <strong>Recommended Open-Weight Model Catalog</strong>
      <pre>
        {(info?.catalog || []).map((c: any) => `${c.alias.padEnd(10)} ${String(c.vram_gb + 'GB').padEnd(7)} ${c.name} — ${c.filename}`).join('\n')}
      </pre>

      {bench && (
        <>
          <strong>/bench Results</strong>
          <pre>
            {(bench.results || []).map((r: any) => `${r.metric.padEnd(28)} ${(r.value != null ? `${r.value} ${r.unit}` : 'n/a').padEnd(14)} ${r.budget.padEnd(14)} ${r.passed === true ? 'PASS' : r.passed === false ? 'MISS' : 'SKIP'}`).join('\n')}
          </pre>
        </>
      )}
    </div>
  );
};
