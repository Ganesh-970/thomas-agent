import React, { useState } from 'react';
import { apiPost } from '../api/client';

export interface WorkflowNode {
  key: string;
  role: 'research' | 'architect' | 'developer' | 'tester' | 'security' | 'reviewer';
  title: string;
  depends_on: string[];
  owned_files: string[];
}

const DEFAULT_WORKFLOW: WorkflowNode[] = [
  { key: 'n1', role: 'research', title: 'Inspect codebase & constraints', depends_on: [], owned_files: [] },
  { key: 'n2', role: 'architect', title: 'Design minimal architecture', depends_on: ['n1'], owned_files: ['ARCHITECTURE.md'] },
  { key: 'n3', role: 'developer', title: 'Implement feature changes', depends_on: ['n2'], owned_files: ['src/'] },
  { key: 'n4', role: 'tester', title: 'Run unit & integration tests', depends_on: ['n3'], owned_files: ['tests/'] },
  { key: 'n5', role: 'security', title: 'Audit security & permissions', depends_on: ['n3'], owned_files: [] },
  { key: 'n6', role: 'reviewer', title: 'Final quality review', depends_on: ['n4', 'n5'], owned_files: [] },
];

const ROLE_COLORS: Record<string, string> = {
  research: '#60a5fa',
  architect: '#a78bfa',
  developer: '#4ade80',
  tester: '#f6b93b',
  security: '#f87171',
  reviewer: '#38bdf8',
};

export function WorkflowBuilder({ onExecuted }: { onExecuted: (run: any) => void }) {
  const [nodes, setNodes] = useState<WorkflowNode[]>(DEFAULT_WORKFLOW);
  const [goal, setGoal] = useState('Build and verify a new feature');
  const [busy, setBusy] = useState(false);

  const addNode = () => {
    const idx = nodes.length + 1;
    const prev = nodes[nodes.length - 1]?.key;
    setNodes([
      ...nodes,
      {
        key: `n${Date.now()}_${idx}`,
        role: 'developer',
        title: `Custom step ${idx}`,
        depends_on: prev ? [prev] : [],
        owned_files: [],
      },
    ]);
  };

  const removeNode = (key: string) => {
    setNodes(
      nodes
        .filter((n) => n.key !== key)
        .map((n) => ({ ...n, depends_on: n.depends_on.filter((d) => d !== key) })),
    );
  };

  const move = (idx: number, dir: -1 | 1) => {
    const next = idx + dir;
    if (next < 0 || next >= nodes.length) return;
    const copy = [...nodes];
    const [item] = copy.splice(idx, 1);
    copy.splice(next, 0, item);
    setNodes(copy);
  };

  const toggleDep = (nodeKey: string, depKey: string) => {
    setNodes(
      nodes.map((n) => {
        if (n.key !== nodeKey) return n;
        const has = n.depends_on.includes(depKey);
        return {
          ...n,
          depends_on: has ? n.depends_on.filter((d) => d !== depKey) : [...n.depends_on, depKey],
        };
      }),
    );
  };

  const runWorkflow = async () => {
    setBusy(true);
    try {
      const res = await apiPost<any>('/api/os/multiagent/custom-run', { goal, nodes });
      if (res.run) onExecuted(res.run);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="ext-card-detail" style={{ borderRadius: 12, borderTop: '1px solid #2b2b2b' }}>
      <div className="row" style={{ justifyContent: 'space-between', marginBottom: 10 }}>
        <strong>Visual Agent Workflow Builder</strong>
        <div className="row">
          <button className="btn small" onClick={addNode}>+ Add Agent Node</button>
          <button className="btn small primary" disabled={busy || nodes.length === 0} onClick={runWorkflow}>
            {busy ? 'Running…' : 'Execute Workflow'}
          </button>
        </div>
      </div>

      <input
        style={{ width: '100%', marginBottom: 10 }}
        value={goal}
        onChange={(e) => setGoal(e.target.value)}
        placeholder="Workflow goal..."
      />

      {/* Horizontal visual chain preview */}
      <div className="row" style={{ overflowX: 'auto', paddingBottom: 8, gap: 6 }}>
        {nodes.map((n, i) => (
          <React.Fragment key={n.key}>
            <span
              className="ext-badge"
              style={{
                border: `1px solid ${ROLE_COLORS[n.role] || '#555'}`,
                color: ROLE_COLORS[n.role] || '#eee',
                background: '#141720',
                padding: '4px 10px',
              }}
            >
              {n.role}
            </span>
            {i < nodes.length - 1 && <span style={{ color: '#666' }}>→</span>}
          </React.Fragment>
        ))}
      </div>

      {/* Editable node list */}
      <div style={{ display: 'flex', flexDirection: 'column', gap: 8, marginTop: 8 }}>
        {nodes.map((n, i) => (
          <div key={n.key} className="ext-card" style={{ flexDirection: 'column', alignItems: 'stretch', gap: 6 }}>
            <div className="row">
              <select
                value={n.role}
                onChange={(e) =>
                  setNodes(nodes.map((x) => (x.key === n.key ? { ...x, role: e.target.value as WorkflowNode['role'] } : x)))
                }
              >
                {Object.keys(ROLE_COLORS).map((r) => (
                  <option key={r} value={r}>{r}</option>
                ))}
              </select>
              <input
                style={{ flex: 1 }}
                value={n.title}
                onChange={(e) =>
                  setNodes(nodes.map((x) => (x.key === n.key ? { ...x, title: e.target.value } : x)))
                }
              />
              <button className="btn small" onClick={() => move(i, -1)} disabled={i === 0}>↑</button>
              <button className="btn small" onClick={() => move(i, 1)} disabled={i === nodes.length - 1}>↓</button>
              <button className="btn small danger" onClick={() => removeNode(n.key)}>✕</button>
            </div>
            {i > 0 && (
              <div className="row" style={{ gap: 6 }}>
                <span className="ext-muted-path">Depends on:</span>
                {nodes.slice(0, i).map((prev) => {
                  const checked = n.depends_on.includes(prev.key);
                  return (
                    <button
                      key={prev.key}
                      className={`btn small ${checked ? 'primary' : ''}`}
                      onClick={() => toggleDep(n.key, prev.key)}
                    >
                      {prev.role}
                    </button>
                  );
                })}
              </div>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}
