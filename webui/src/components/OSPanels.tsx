import React, { useEffect, useRef, useState } from 'react';
import { apiDelete, apiGet, apiPost } from '../api/client';
import { WorkflowBuilder } from './WorkflowBuilder';

function msgOf(e: unknown): string {
  const s = e instanceof Error ? e.message : String(e);
  try {
    const j = JSON.parse(s);
    if (j?.detail) return String(j.detail);
  } catch {
    // ignore
  }
  return s;
}

/* ==================== 1. PROJECT BUILDER ==================== */
export function ProjectBuilderPanel() {
  const [projects, setProjects] = useState<any[]>([]);
  const [selected, setSelected] = useState<any>(null);
  const [name, setName] = useState('');
  const [desc, setDesc] = useState('');
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState('');

  const load = async () => {
    const res = await apiGet<any>('/api/os/builder/projects');
    setProjects(res.projects || []);
    if (selected) {
      const fresh = (res.projects || []).find((p: any) => p.id === selected.id);
      if (fresh) setSelected(fresh);
    }
  };

  useEffect(() => {
    load().catch(() => {});
  }, []);

  const create = async () => {
    setBusy(true);
    setNote('');
    try {
      const res = await apiPost<any>('/api/os/builder/projects', { name, description: desc });
      setSelected(res.project);
      setName('');
      setDesc('');
      await load();
    } catch (e) {
      setNote(msgOf(e));
    } finally {
      setBusy(false);
    }
  };

  const run = async (id: string, checkpoint = false) => {
    setBusy(true);
    try {
      const res = await apiPost<any>(`/api/os/builder/projects/${id}/run?checkpoint=${checkpoint}`, {});
      setSelected(res.project);
      await load();
    } catch (e) {
      setNote(msgOf(e));
    } finally {
      setBusy(false);
    }
  };

  const approveNext = async (id: string) => {
    setBusy(true);
    try {
      const res = await apiPost<any>(`/api/os/builder/projects/${id}/approve`, {});
      setSelected(res.project);
      await load();
    } catch (e) {
      setNote(msgOf(e));
    } finally {
      setBusy(false);
    }
  };

  const control = async (id: string, action: 'pause' | 'resume' | 'cancel') => {
    try {
      const res = await apiPost<any>(`/api/os/builder/projects/${id}/control`, { action });
      if (res.project) setSelected(res.project);
      await load();
    } catch (e) {
      setNote(msgOf(e));
    }
  };

  return (
    <div className="ext-page">
      <div className="ext-section">
        <div>
          <h2 className="ext-title">Autonomous Project Builder</h2>
          <p className="ext-subtitle">Describe an app → architecture, real files, SQLite DB, tests, security audit, and report.</p>
        </div>
        {note && <div className="ext-banner err"><span>{note}</span></div>}
        <div className="ext-card" style={{ flexDirection: 'column', alignItems: 'stretch' }}>
          <input placeholder="Project name (e.g. Expense Tracker)" value={name} onChange={(e) => setName(e.target.value)} />
          <textarea rows={3} placeholder="Build a complete expense tracker using React, FastAPI, SQLite, authentication, charts and a responsive dashboard." value={desc} onChange={(e) => setDesc(e.target.value)} />
          <div className="row">
            <button className="btn white-primary" disabled={busy || !name.trim() || !desc.trim()} onClick={create}>
              Plan Project
            </button>
          </div>
        </div>

        <div className="ext-grid">
          {projects.map((p) => (
            <div key={p.id} className="ext-card clickable" onClick={() => setSelected(p)}>
              <div className="ext-card-body">
                <div className="ext-card-title-row">
                  <span className="ext-card-title">{p.name}</span>
                  <span className={`ext-badge ${p.status === 'completed' ? 'ok' : ''}`}>{p.status}</span>
                </div>
                <div className="ext-card-desc">{p.target_dir}</div>
              </div>
            </div>
          ))}
        </div>

        {selected && (
          <div className="ext-card-detail" style={{ borderRadius: 12, borderTop: '1px solid #2b2b2b' }}>
            <div className="row" style={{ justifyContent: 'space-between', marginBottom: 10 }}>
              <strong>{selected.name} — {selected.status}</strong>
              <div className="row">
                {selected.status !== 'completed' && (
                  <>
                    <button className="btn small primary" disabled={busy} onClick={() => run(selected.id, false)}>Execute Build</button>
                    <button className="btn small" disabled={busy} onClick={() => approveNext(selected.id)}>Approve Next Stage</button>
                  </>
                )}
                <button className="btn small" onClick={() => control(selected.id, 'pause')}>Pause</button>
                <button className="btn small" onClick={() => control(selected.id, 'resume')}>Resume</button>
                <button className="btn small danger" onClick={() => control(selected.id, 'cancel')}>Cancel</button>
              </div>
            </div>
            <div className="ext-muted-path" style={{ marginBottom: 8 }}>Target: {selected.target_dir}</div>
            <div className="ext-muted-path" style={{ marginBottom: 10 }}>Stack: {JSON.stringify(selected.stack)}</div>
            {(selected.tasks || []).map((t: any) => (
              <div key={t.id} style={{ fontSize: 12, padding: '4px 0', borderBottom: '1px solid #222' }}>
                <span className={`ext-badge ${t.status === 'done' ? 'ok' : ''}`}>{t.status}</span>{' '}
                <strong>{t.seq}. {t.title}</strong>
                {t.output && <div className="ext-muted-path">{t.output}</div>}
                {t.error && <div style={{ color: '#f87171' }}>{t.error}</div>}
              </div>
            ))}
            {selected.report_md && <pre className="ext-pre" style={{ marginTop: 10 }}>{selected.report_md}</pre>}
          </div>
        )}
      </div>
    </div>
  );
}

/* ==================== 2. GITHUB PR REVIEWER ==================== */
export function PRReviewerPanel() {
  const [meta, setMeta] = useState<any>({ remote_url: '', prs: [], reviews: [] });
  const [diffText, setDiffText] = useState('');
  const [title, setTitle] = useState('Local Diff Review');
  const [active, setActive] = useState<any>(null);
  const [note, setNote] = useState('');

  const load = async () => {
    setMeta(await apiGet<any>('/api/os/reviewer/meta'));
  };

  useEffect(() => {
    load().catch(() => {});
  }, []);

  const analyze = async (prNumber?: number, prTitle?: string) => {
    setNote('');
    try {
      const res = await apiPost<any>('/api/os/reviewer/analyze', {
        repo: meta.remote_url || 'local',
        title: prTitle || title,
        diff_text: prNumber ? '' : diffText,
        pr_number: prNumber ?? null,
      });
      setActive(res.review);
      await load();
    } catch (e) {
      setNote(msgOf(e));
    }
  };

  const openReview = async (id: string) => {
    const res = await apiGet<any>(`/api/os/reviewer/reviews/${id}`);
    setActive(res.review);
  };

  const applyPatch = async (fid: string) => {
    try {
      const res = await apiPost<any>(`/api/os/reviewer/findings/${fid}/apply`, {});
      setNote(`Applied patch to ${res.file}`);
      if (active) await openReview(active.id);
    } catch (e) {
      setNote(msgOf(e));
    }
  };

  const revertPatch = async (fid: string) => {
    try {
      const res = await apiPost<any>(`/api/os/reviewer/findings/${fid}/revert`, {});
      setNote(`Reverted ${res.reverted}`);
      if (active) await openReview(active.id);
    } catch (e) {
      setNote(msgOf(e));
    }
  };

  return (
    <div className="ext-page">
      <div className="ext-section">
        <div>
          <h2 className="ext-title">AI GitHub PR Reviewer</h2>
          <p className="ext-subtitle">Remote: {meta.remote_url || 'local workspace'} · Never submits reviews or pushes without approval.</p>
        </div>
        {note && <div className="ext-banner ok"><span>{note}</span></div>}
        <div className="ext-card" style={{ flexDirection: 'column', alignItems: 'stretch' }}>
          <input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Review title" />
          <textarea rows={4} value={diffText} onChange={(e) => setDiffText(e.target.value)} placeholder="Paste a unified git diff (or leave empty to analyze local `git diff HEAD`)." />
          <div className="row">
            <button className="btn white-primary" onClick={() => analyze()}>Run Code Review</button>
          </div>
        </div>

        {(meta.prs || []).length > 0 && (
          <div className="ext-card-detail" style={{ borderRadius: 12, borderTop: '1px solid #2b2b2b' }}>
            <strong>Open GitHub Pull Requests</strong>
            <div style={{ marginTop: 8, display: 'flex', flexDirection: 'column', gap: 6 }}>
              {meta.prs.map((pr: any) => (
                <div key={pr.number} className="row" style={{ justifyContent: 'space-between', fontSize: 13 }}>
                  <span><strong>#{pr.number}</strong> {pr.title} <span className="ext-muted-path">({pr.headRefName})</span></span>
                  <button className="btn small primary" onClick={() => analyze(pr.number, `PR #${pr.number}: ${pr.title}`)}>
                    Review PR #{pr.number}
                  </button>
                </div>
              ))}
            </div>
          </div>
        )}

        {(meta.reviews || []).length > 0 && (
          <div className="ext-grid">
            {meta.reviews.map((r: any) => (
              <div key={r.id} className="ext-card clickable" onClick={() => openReview(r.id)}>
                <div className="ext-card-body">
                  <div className="ext-card-title">{r.title}</div>
                  <div className="ext-card-desc">{r.summary}</div>
                </div>
              </div>
            ))}
          </div>
        )}

        {active && (
          <div className="ext-card-detail" style={{ borderRadius: 12, borderTop: '1px solid #2b2b2b' }}>
            <strong>{active.title}</strong> — <span className="ext-muted-path">{active.summary}</span>
            <div style={{ marginTop: 10, display: 'flex', flexDirection: 'column', gap: 8 }}>
              {(active.findings || []).length === 0 && <div className="ext-empty">No findings detected in this diff.</div>}
              {(active.findings || []).map((f: any) => (
                <div key={f.id} className="ext-card" style={{ flexDirection: 'column', alignItems: 'stretch', gap: 6 }}>
                  <div className="row" style={{ justifyContent: 'space-between' }}>
                    <span>
                      <span className="ext-badge">{f.severity}</span>{' '}
                      <span className="ext-badge system">{f.category}</span>{' '}
                      <strong>{f.file}:{f.line}</strong> ({f.confidence} confidence)
                    </span>
                    {f.patch_diff && (
                      <div className="row">
                        {!f.applied ? (
                          <button className="btn small primary" onClick={() => applyPatch(f.id)}>Apply Fix</button>
                        ) : (
                          <button className="btn small" onClick={() => revertPatch(f.id)}>Revert</button>
                        )}
                      </div>
                    )}
                  </div>
                  <div style={{ fontSize: 13 }}>{f.problem}</div>
                  <div className="ext-muted-path">Why: {f.why_it_matters} · Fix: {f.suggested_fix}</div>
                  {f.patch_diff && <pre className="ext-pre">{f.patch_diff}</pre>}
                </div>
              ))}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

/* ==================== 3. KNOWLEDGE BRAIN (LOCAL RAG) ==================== */
export function KnowledgeBrainPanel() {
  const [collections, setCollections] = useState<any[]>([]);
  const [colId, setColId] = useState('personal-docs');
  const [docs, setDocs] = useState<any[]>([]);
  const [query, setQuery] = useState('');
  const [searchRes, setSearchRes] = useState<any>(null);
  const [askRes, setAskRes] = useState<any>(null);
  const [newCol, setNewCol] = useState('');
  const [note, setNote] = useState('');
  const fileRef = useRef<HTMLInputElement | null>(null);

  const load = async (cid = colId) => {
    const [c, d] = await Promise.all([
      apiGet<any>('/api/os/brain/collections'),
      apiGet<any>(`/api/os/brain/documents?collection_id=${encodeURIComponent(cid)}`),
    ]);
    setCollections(c.collections || []);
    setDocs(d.documents || []);
  };

  useEffect(() => {
    load().catch(() => {});
  }, [colId]);

  const upload = async (file: File) => {
    const form = new FormData();
    form.append('file', file);
    form.append('collection_id', colId);
    const res = await fetch('/api/os/brain/upload', { method: 'POST', body: form });
    if (!res.ok) {
      setNote(await res.text());
      return;
    }
    const j = await res.json();
    setNote(`${file.name}: ${j.status} (${j.chunks ?? 0} chunks)`);
    await load();
  };

  const search = async () => {
    setAskRes(null);
    const res = await apiPost<any>('/api/os/brain/search', { query, collection_id: colId });
    setSearchRes(res);
  };

  const ask = async () => {
    setSearchRes(null);
    const res = await apiPost<any>('/api/os/brain/ask', { query, collection_id: colId });
    setAskRes(res);
  };

  const createCollection = async () => {
    if (!newCol.trim()) return;
    await apiPost('/api/os/brain/collections', { name: newCol.trim() });
    setNewCol('');
    await load();
  };

  return (
    <div className="ext-page">
      <div className="ext-section">
        <div>
          <h2 className="ext-title">Personal Knowledge Brain (Local RAG)</h2>
          <p className="ext-subtitle">Index PDF, DOCX, PPTX, XLSX, CSV, MD, TXT, and source code 100% locally with citations.</p>
        </div>
        {note && <div className="ext-banner ok"><span>{note}</span></div>}

        <div className="row">
          <select value={colId} onChange={(e) => setColId(e.target.value)}>
            {collections.map((c) => (
              <option key={c.id} value={c.id}>{c.name} ({c.doc_count} docs / {c.chunk_count} chunks)</option>
            ))}
          </select>
          <input ref={fileRef} type="file" style={{ display: 'none' }} onChange={(e) => { const f = e.target.files?.[0]; if (f) upload(f); }} />
          <button className="btn white-primary" onClick={() => fileRef.current?.click()}>+ Upload Document</button>
          <input placeholder="New collection..." value={newCol} onChange={(e) => setNewCol(e.target.value)} style={{ minWidth: 160 }} />
          <button className="btn small" onClick={createCollection}>Add Collection</button>
        </div>

        <div className="row">
          <input style={{ flex: 1 }} placeholder="Ask your documents (e.g. Summarize my research papers)..." value={query} onChange={(e) => setQuery(e.target.value)} />
          <button className="btn primary" onClick={search}>Search</button>
          <button className="btn white-primary" onClick={ask}>Ask (Cited)</button>
        </div>

        {askRes && (
          <div className="ext-card-detail" style={{ borderRadius: 12, borderTop: '1px solid #2b2b2b' }}>
            <pre className="ext-pre">{askRes.answer}</pre>
          </div>
        )}

        {searchRes && (
          <div className="ext-card-detail" style={{ borderRadius: 12, borderTop: '1px solid #2b2b2b' }}>
            {!searchRes.found ? (
              <div className="ext-empty">{searchRes.answer_note || 'No matching citations found.'}</div>
            ) : (
              (searchRes.results || []).map((r: any, i: number) => (
                <div key={i} style={{ padding: '8px 0', borderBottom: '1px solid #222' }}>
                  <div className="row" style={{ justifyContent: 'space-between' }}>
                    <strong>{r.citation}</strong>
                    <span className="ext-badge ok">score {r.score}</span>
                  </div>
                  <div className="ext-muted-path" style={{ marginTop: 4, whiteSpace: 'pre-wrap' }}>{r.snippet}</div>
                </div>
              ))
            )}
          </div>
        )}

        <div className="ext-grid one-col">
          {docs.map((d) => (
            <div key={d.id} className="ext-card">
              <div className="ext-card-body">
                <div className="ext-card-title">{d.filename}</div>
                <div className="ext-card-desc">{d.page_count} page(s) · {d.chunk_count} chunk(s) · sha256 {String(d.sha256).slice(0, 12)}…</div>
              </div>
              <button className="btn small danger" onClick={async () => { await apiDelete(`/api/os/brain/documents/${d.id}`); await load(); }}>
                Delete
              </button>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

/* ==================== 4. MULTI-AGENT CONTROL CENTER ==================== */
export function MultiAgentPanel() {
  const [agents, setAgents] = useState<Record<string, any>>({});
  const [runs, setRuns] = useState<any[]>([]);
  const [active, setActive] = useState<any>(null);
  const [goal, setGoal] = useState('');
  const [liveMode, setLiveMode] = useState(false);

  const load = async () => {
    const res = await apiGet<any>('/api/os/multiagent/agents');
    setAgents(res.agents || {});
    setRuns(res.runs || []);
  };

  useEffect(() => {
    load().catch(() => {});
  }, []);

  const createAndRun = async () => {
    if (!goal.trim()) return;
    const c = await apiPost<any>('/api/os/multiagent/runs', { goal });
    setActive(c.run);
    const e = await apiPost<any>(`/api/os/multiagent/runs/${c.run.id}/execute`, { live: liveMode });
    setActive(e.run);
    setGoal('');
    await load();
  };

  return (
    <div className="ext-page">
      <div className="ext-section">
        <div>
          <h2 className="ext-title">Multi-Agent Control Center</h2>
          <p className="ext-subtitle">Coordinated Architect, Developer, Tester, Security, Reviewer, and Research DAG.</p>
        </div>
        <div className="ext-grid">
          {Object.entries(agents).map(([k, v]: [string, any]) => (
            <div key={k} className="ext-card">
              <div className="ext-card-body">
                <div className="ext-card-title">{v.title}</div>
                <div className="ext-card-desc">{v.desc}</div>
              </div>
            </div>
          ))}
        </div>
        <div className="row">
          <input style={{ flex: 1 }} placeholder="Describe a coordinated multi-agent goal..." value={goal} onChange={(e) => setGoal(e.target.value)} />
          <label className="ext-label row" style={{ gap: 4 }}>
            <input type="checkbox" checked={liveMode} onChange={(e) => setLiveMode(e.target.checked)} />
            Live LLM
          </label>
          <button className="btn white-primary" onClick={createAndRun}>Run Agent Graph</button>
        </div>
        <WorkflowBuilder onExecuted={(r) => { setActive(r); load(); }} />
        {runs.length > 0 && (
          <div className="row">
            {runs.slice(0, 5).map((r) => (
              <button key={r.id} className="btn small" onClick={async () => setActive((await apiGet<any>(`/api/os/multiagent/runs/${r.id}`)).run)}>
                {r.id} ({r.status})
              </button>
            ))}
          </div>
        )}
        {active && (
          <div className="ext-card-detail" style={{ borderRadius: 12, borderTop: '1px solid #2b2b2b' }}>
            <strong>{active.goal}</strong> — <span className="ext-badge ok">{active.status}</span>
            <div style={{ marginTop: 10 }}>
              {(active.tasks || []).map((t: any) => (
                <div key={t.id} style={{ fontSize: 12, padding: '5px 0', borderBottom: '1px solid #222' }}>
                  <span className="ext-badge system">{t.agent_role}</span>{' '}
                  <span className={`ext-badge ${t.status === 'done' ? 'ok' : ''}`}>{t.status}</span>{' '}
                  <strong>{t.title}</strong>
                  {t.result_text && <div className="ext-muted-path">{t.result_text}</div>}
                </div>
              ))}
              {(active.messages || []).length > 0 && (
                <div style={{ marginTop: 10 }}>
                  <div className="ext-label">Inter-Agent Messages ({active.messages.length})</div>
                  <pre className="ext-pre" style={{ maxHeight: 140 }}>
                    {active.messages.slice(-12).map((m: any) => `[${m.from_agent} → ${m.to_agent}] ${m.kind}: ${JSON.stringify(m.payload)}`).join('\n')}
                  </pre>
                </div>
              )}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

/* ==================== 5. COMPUTER USE ==================== */
export function ComputerUsePanel() {
  const [sessions, setSessions] = useState<any[]>([]);
  const [active, setActive] = useState<any>(null);
  const [goal, setGoal] = useState('');
  const [url, setUrl] = useState('http://127.0.0.1:8091');
  const [note, setNote] = useState('');

  const load = async () => {
    const res = await apiGet<any>('/api/os/computer/sessions');
    setSessions(res.sessions || []);
  };

  useEffect(() => {
    load().catch(() => {});
  }, []);

  const start = async () => {
    const res = await apiPost<any>('/api/os/computer/sessions', { goal: goal || 'Desktop inspection', consent_granted: false });
    setActive(res.session);
    setGoal('');
    await load();
  };

  const act = async (action_type: string, params: Record<string, any>, approved = false) => {
    if (!active) return;
    const res = await apiPost<any>(`/api/os/computer/sessions/${active.id}/action`, { action_type, params, approved });
    setNote(res.ok ? res.result : res.error);
    setActive((await apiGet<any>(`/api/os/computer/sessions/${active.id}`)).session);
  };

  return (
    <div className="ext-page">
      <div className="ext-section">
        <div>
          <h2 className="ext-title">Computer Use & Desktop Automation</h2>
          <p className="ext-subtitle">Strictly consent-gated and approval-checked with full SQLite audit logs.</p>
        </div>
        {note && <div className="ext-banner ok"><span>{note}</span></div>}
        <div className="row">
          <input style={{ flex: 1 }} placeholder="Desktop task goal..." value={goal} onChange={(e) => setGoal(e.target.value)} />
          <button className="btn white-primary" onClick={start}>New Session</button>
        </div>
        {sessions.length > 0 && (
          <div className="row">
            {sessions.slice(0, 5).map((s) => (
              <button key={s.id} className="btn small" onClick={async () => setActive((await apiGet<any>(`/api/os/computer/sessions/${s.id}`)).session)}>
                {s.goal.slice(0, 24)} ({s.status})
              </button>
            ))}
          </div>
        )}
        {active && (
          <div className="ext-card-detail" style={{ borderRadius: 12, borderTop: '1px solid #2b2b2b' }}>
            <div className="row" style={{ justifyContent: 'space-between', marginBottom: 10 }}>
              <strong>{active.goal} — consent: {active.consent_granted ? 'GRANTED' : 'REQUIRED'}</strong>
              <div className="row">
                <button className="btn small primary" onClick={async () => setActive((await apiPost<any>(`/api/os/computer/sessions/${active.id}/consent`, { granted: !active.consent_granted })).session)}>
                  {active.consent_granted ? 'Revoke Consent' : 'Grant Screen Consent'}
                </button>
                <button className="btn small" onClick={async () => setActive((await apiPost<any>(`/api/os/computer/sessions/${active.id}/status`, { status: 'paused' })).session)}>Pause</button>
                <button className="btn small danger" onClick={async () => setActive((await apiPost<any>(`/api/os/computer/sessions/${active.id}/status`, { status: 'stopped' })).session)}>Stop</button>
              </div>
            </div>
            <div className="row" style={{ marginBottom: 10 }}>
              <button className="btn small" onClick={() => act('screenshot', {}, true)}>Capture Screenshot</button>
              <input value={url} onChange={(e) => setUrl(e.target.value)} style={{ minWidth: 220 }} />
              <button className="btn small" onClick={() => act('open_url', { url }, true)}>Open URL</button>
            </div>
            {(active.actions || []).map((a: any) => (
              <div key={a.id} style={{ fontSize: 12, padding: '4px 0', borderBottom: '1px solid #222' }}>
                <span className={`ext-badge ${a.status === 'done' ? 'ok' : ''}`}>{a.status}</span> <strong>{a.action_type}</strong> — {a.result_text}
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

/* ==================== 6. TERMINAL ==================== */
export function TerminalPanel() {
  const [cmd, setCmd] = useState('');
  const [history, setHistory] = useState<any[]>([]);

  const run = async () => {
    if (!cmd.trim()) return;
    try {
      const res = await apiPost<any>('/api/os/terminal/run', { command: cmd });
      setHistory((prev) => [{ cmd, ...res }, ...prev]);
    } catch (e) {
      setHistory((prev) => [{ cmd, ok: false, stdout: '', stderr: msgOf(e) }, ...prev]);
    }
    setCmd('');
  };

  return (
    <div className="ext-page">
      <div className="ext-section">
        <h2 className="ext-title">Terminal</h2>
        <div className="row">
          <input
            style={{ flex: 1, fontFamily: 'monospace' }}
            placeholder="Run a local command (destructive commands are blocked)..."
            value={cmd}
            onChange={(e) => setCmd(e.target.value)}
            onKeyDown={(e) => { if (e.key === 'Enter') run(); }}
          />
          <button className="btn white-primary" onClick={run}>Run</button>
        </div>
        {history.map((h, i) => (
          <div key={i} className="ext-card-detail" style={{ borderRadius: 10, borderTop: '1px solid #2b2b2b' }}>
            <div style={{ fontFamily: 'monospace', fontSize: 12, marginBottom: 4 }}>
              <span className={`ext-badge ${h.ok ? 'ok' : ''}`}>{h.ok ? 'OK' : 'ERR'}</span> $ {h.cmd}
            </div>
            {h.stdout && <pre className="ext-pre">{h.stdout}</pre>}
            {h.stderr && <pre className="ext-pre" style={{ color: '#fca5a5' }}>{h.stderr}</pre>}
          </div>
        ))}
      </div>
    </div>
  );
}

/* ==================== 7. SETTINGS & HARDWARE OPTIMIZER ==================== */
export function SettingsPanel() {
  const [settings, setSettings] = useState<any>(null);
  const [hw, setHw] = useState<any>(null);
  const [compat, setCompat] = useState<any[]>([]);
  const [providers, setProviders] = useState<any[]>([]);
  const [note, setNote] = useState('');

  const loadAll = () => {
    Promise.all([
      apiGet<any>('/api/os/settings').then(setSettings),
      apiGet<any>('/api/os/hardware/report').then(setHw),
      apiGet<any>('/api/os/hardware/compatibility').then((r) => setCompat(r.models || [])),
      apiGet<any>('/api/os/providers').then((r) => setProviders(r.providers || [])),
    ]).catch(() => {});
  };

  useEffect(() => {
    loadAll();
  }, []);

  const switchProvider = async (preset: string) => {
    const res = await apiPost<any>('/api/os/settings', { provider_preset: preset });
    setSettings(res);
    setNote(`Switched local LLM backend to ${preset} (${res.server.base_url})`);
    loadAll();
  };

  const save = async () => {
    const res = await apiPost<any>('/api/os/settings', {
      app_name: settings.app.name,
      default_mode: settings.app.default_mode,
      auto_approve: settings.app.auto_approve,
      ctx_size: Number(settings.server.ctx_size),
      gpu_layers: Number(settings.server.gpu_layers),
    });
    setSettings(res);
    setNote('Saved to config/localagent.toml');
  };

  return (
    <div className="ext-page">
      <div className="ext-section">
        <h2 className="ext-title">Settings & Hardware Optimizer</h2>
        {note && <div className="ext-banner ok"><span>{note}</span></div>}

        {providers.length > 0 && (
          <div className="ext-card-detail" style={{ borderRadius: 12, borderTop: '1px solid #2b2b2b' }}>
            <strong>Local LLM Provider (Loopback Only)</strong>
            <div className="row" style={{ marginTop: 8 }}>
              {providers.map((p) => (
                <button
                  key={p.id}
                  className={`btn small ${p.active ? 'primary' : ''}`}
                  onClick={() => switchProvider(p.id)}
                >
                  <span className={`ext-dot ${p.online ? 'on' : 'off'}`} style={{ marginRight: 6 }} />
                  {p.name} {p.active ? '(Active)' : ''}
                </button>
              ))}
            </div>
          </div>
        )}

        {hw && (
          <div className="ext-card-detail" style={{ borderRadius: 12, borderTop: '1px solid #2b2b2b' }}>
            <strong>Hardware Profile ({hw.tier})</strong>
            <div className="ext-muted-path" style={{ marginTop: 6 }}>
              {hw.hardware.os_name} ({hw.hardware.arch}) · {hw.hardware.cpu_count} cores · RAM {hw.hardware.ram_available_gb?.toFixed(1)}/{hw.hardware.ram_total_gb?.toFixed(1)} GB · Disk free {hw.hardware.disk_free_gb} GB
              <br />
              GPU: {hw.hardware.gpu_name} ({hw.hardware.backend.toUpperCase()}) · VRAM {hw.hardware.vram_free_gb?.toFixed(1)}/{hw.hardware.vram_total_gb?.toFixed(1)} GB
            </div>
            {(hw.warnings || []).map((w: string, i: number) => (
              <div key={i} style={{ color: '#f6b93b', fontSize: 12, marginTop: 4 }}>⚠ {w}</div>
            ))}
            <div className="ext-muted-path" style={{ marginTop: 8 }}>
              Recommended Tuning: <code>{JSON.stringify(hw.tuning)}</code>
            </div>
            <div className="ext-muted-path" style={{ marginTop: 6 }}>{hw.note}</div>
          </div>
        )}

        {compat.length > 0 && (
          <div className="ext-card-detail" style={{ borderRadius: 12, borderTop: '1px solid #2b2b2b' }}>
            <strong>Model Compatibility Matrix</strong>
            <div style={{ marginTop: 8, display: 'flex', flexDirection: 'column', gap: 4 }}>
              {compat.map((m: any) => (
                <div key={m.id} className="row" style={{ justifyContent: 'space-between', fontSize: 12 }}>
                  <span><strong>{m.id}</strong> <span className="ext-muted-path">({m.estimated_gb} GB · ngl={m.recommended_ngl})</span></span>
                  <span className={`ext-badge ${m.compatibility.startsWith('FIT') ? 'ok' : ''}`}>{m.compatibility}</span>
                </div>
              ))}
            </div>
          </div>
        )}

        {settings && (
          <div className="ext-card" style={{ flexDirection: 'column', alignItems: 'stretch' }}>
            <div className="ext-field">
              <label className="ext-label">App Name</label>
              <input value={settings.app.name} onChange={(e) => setSettings({ ...settings, app: { ...settings.app, name: e.target.value } })} />
            </div>
            <div className="row">
              <div className="ext-field" style={{ flex: 1 }}>
                <label className="ext-label">Context Size</label>
                <input type="number" value={settings.server.ctx_size} onChange={(e) => setSettings({ ...settings, server: { ...settings.server, ctx_size: e.target.value } })} />
              </div>
              <div className="ext-field" style={{ flex: 1 }}>
                <label className="ext-label">GPU Layers (-ngl)</label>
                <input type="number" value={settings.server.gpu_layers} onChange={(e) => setSettings({ ...settings, server: { ...settings.server, gpu_layers: e.target.value } })} />
              </div>
            </div>
            <button className="btn white-primary" onClick={save}>Save Settings</button>
          </div>
        )}
      </div>
    </div>
  );
}
