import React, { useEffect, useMemo, useRef, useState } from 'react';
import { apiDelete, apiGet, apiPost, apiUploadSkill } from '../api/client';

export type ExtSubTab = 'plugins' | 'skills' | 'mcps';

interface Props {
  initialTab?: ExtSubTab;
  appName: string;
  onUseInChat: (prompt: string) => void;
}

interface PluginItem {
  id: string;
  name: string;
  category: string;
  description: string;
  icon: string;
  kind: 'builtin' | 'mcp_stdio' | 'mcp_http';
  enabled: boolean;
  authenticated: boolean;
  auth_method: string;
  auth_detail: string;
  oauth_supported: boolean;
  console_url: string;
  client_id_configured: boolean;
  cli_auth_available: boolean;
  mcp_name: string;
  mcp_configured: boolean;
  required_cli: string;
  builtin_tools: string[];
  cli_available: boolean;
  missing_env: string[];
  ready: boolean;
  readiness_note: string;
  env_fields: { key: string; label: string; placeholder: string }[];
  env_keys_set: string[];
  note: string;
}

interface SkillItem {
  name: string;
  description: string;
  scope: 'system' | 'personal';
  path: string;
  bytes: number;
  instructions: string;
}

interface MCPItem {
  name: string;
  transport: 'stdio' | 'http';
  command: string;
  args: string[];
  env: Record<string, string>;
  env_passthrough: string[];
  cwd: string;
  url: string;
  headers: Record<string, string>;
  connected: boolean;
  tools: string[];
  resources: string[];
  stderr_tail: string[];
  last_error: string | null;
}

function extractError(err: unknown): string {
  const msg = err instanceof Error ? err.message : String(err);
  try {
    const parsed = JSON.parse(msg);
    if (parsed?.detail) return String(parsed.detail);
  } catch {
    // plain text
  }
  return msg;
}

function PluginIcon({ icon }: { icon: string }) {
  if (icon === 'github') {
    return (
      <svg width="22" height="22" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
        <path d="M12 2C6.48 2 2 6.58 2 12.23c0 4.52 2.87 8.35 6.84 9.7.5.1.68-.22.68-.49 0-.24-.01-.88-.01-1.72-2.78.62-3.37-1.37-3.37-1.37-.45-1.18-1.11-1.5-1.11-1.5-.91-.64.07-.62.07-.62 1 .07 1.53 1.06 1.53 1.06.89 1.56 2.34 1.11 2.91.85.09-.66.35-1.11.63-1.37-2.22-.26-4.56-1.14-4.56-5.06 0-1.12.39-2.03 1.03-2.75-.1-.26-.45-1.3.1-2.71 0 0 .84-.28 2.75 1.05A9.34 9.34 0 0 1 12 6.84c.85 0 1.71.12 2.51.35 1.91-1.33 2.75-1.05 2.75-1.05.55 1.41.2 2.45.1 2.71.64.72 1.03 1.63 1.03 2.75 0 3.93-2.34 4.8-4.57 5.05.36.32.68.94.68 1.9 0 1.37-.01 2.48-.01 2.81 0 .27.18.6.69.49A10.24 10.24 0 0 0 22 12.23C22 6.58 17.52 2 12 2Z" />
      </svg>
    );
  }
  if (icon === 'supabase') {
    return (
      <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="#3ecf8e" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
        <path d="M13 2 4 14h7l-1 8 10-12h-7l1-8z" />
      </svg>
    );
  }
  if (icon === 'notion') {
    return (
      <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round">
        <rect x="4" y="3" width="16" height="18" rx="2" />
        <path d="M8.5 16V8l7 8V8" />
      </svg>
    );
  }
  const glyphs: Record<string, string> = {
    gdrive: '📂',
    gcal: '📅',
    gmail: '✉',
    canva: '🎨',
    figma: '❖',
    folder: '📁',
    git: '⎇',
    docker: '🐳',
    database: '🗄',
    linear: '◈',
    slack: '#',
    memory: '🧠',
    browser: '🌐',
    globe: '🌍',
  };
  return <span style={{ fontSize: 17, lineHeight: 1 }}>{glyphs[icon] || '🔌'}</span>;
}

function WrenchIcon() {
  return (
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
      <path d="M14.7 6.3a1 1 0 0 0 0 1.4l1.6 1.6a1 1 0 0 0 1.4 0l3.77-3.77a6 6 0 0 1-7.94 7.94l-6.91 6.91a2.12 2.12 0 0 1-3-3l6.91-6.91a6 6 0 0 1 7.94-7.94l-3.76 3.76z" />
    </svg>
  );
}

export function ExtensionsPanel({ initialTab = 'plugins', appName, onUseInChat }: Props) {
  const [subTab, setSubTab] = useState<ExtSubTab>(initialTab);
  const [banner, setBanner] = useState<{ kind: 'ok' | 'err'; text: string } | null>(null);

  // Plugins state
  const [plugins, setPlugins] = useState<PluginItem[]>([]);
  const [pluginSearch, setPluginSearch] = useState('');
  const [configuringPlugin, setConfiguringPlugin] = useState<PluginItem | null>(null);
  const [pluginEnvDraft, setPluginEnvDraft] = useState<Record<string, string>>({});
  const [oauthStatusText, setOauthStatusText] = useState<string>('');
  const [oauthBusy, setOauthBusy] = useState(false);

  // Skills state
  const [skills, setSkills] = useState<SkillItem[]>([]);
  const [featuredSkills, setFeaturedSkills] = useState<any[]>([]);
  const [skillCategories, setSkillCategories] = useState<string[]>([]);
  const [skillCategory, setSkillCategory] = useState<string>('all');
  const [skillSearch, setSkillSearch] = useState('');
  const [skillScope, setSkillScope] = useState<'all' | 'system' | 'personal'>('all');
  const [expandedSkill, setExpandedSkill] = useState<string | null>(null);
  const [showAddSkill, setShowAddSkill] = useState(false);
  const [skillSource, setSkillSource] = useState<'github' | 'local'>('github');
  const [githubUrl, setGithubUrl] = useState('');
  const [localSkillPath, setLocalSkillPath] = useState('');
  const [skillCustomName, setSkillCustomName] = useState('');
  const [skillBusy, setSkillBusy] = useState(false);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  // MCP state
  const [mcps, setMcps] = useState<MCPItem[]>([]);
  const [mcpSearch, setMcpSearch] = useState('');
  const [expandedMcp, setExpandedMcp] = useState<string | null>(null);
  const [showAddMcp, setShowAddMcp] = useState(false);
  const [mcpFormMode, setMcpFormMode] = useState<'form' | 'json'>('form');
  const [mcpName, setMcpName] = useState('');
  const [mcpTransport, setMcpTransport] = useState<'stdio' | 'http'>('stdio');
  const [mcpCommand, setMcpCommand] = useState('');
  const [mcpArgs, setMcpArgs] = useState<string[]>([]);
  const [mcpEnv, setMcpEnv] = useState<{ key: string; value: string }[]>([]);
  const [mcpEnvPass, setMcpEnvPass] = useState<string[]>([]);
  const [mcpCwd, setMcpCwd] = useState('');
  const [mcpUrl, setMcpUrl] = useState('');
  const [mcpHeaders, setMcpHeaders] = useState<{ key: string; value: string }[]>([]);
  const [mcpJsonText, setMcpJsonText] = useState(
    '{\n  "mcpServers": {\n    "filesystem": {\n      "command": "npx",\n      "args": ["-y", "@modelcontextprotocol/server-filesystem", "."]\n    }\n  }\n}',
  );
  const [mcpBusy, setMcpBusy] = useState(false);

  useEffect(() => {
    setSubTab(initialTab);
  }, [initialTab]);

  const showMsg = (kind: 'ok' | 'err', text: string) => {
    setBanner({ kind, text });
    if (kind === 'ok') {
      setTimeout(() => setBanner((prev) => (prev?.text === text ? null : prev)), 4000);
    }
  };

  const loadPlugins = async () => {
    const res = await apiGet<{ plugins: PluginItem[] }>('/api/plugins');
    setPlugins(res.plugins || []);
  };

  const loadSkills = async () => {
    const [res, disc] = await Promise.all([
      apiGet<{ skills: SkillItem[] }>('/api/os/marketplace/skills'),
      apiGet<{ featured: any[]; categories: string[] }>('/api/os/marketplace/discover').catch(() => ({ featured: [], categories: [] })),
    ]);
    setSkills(res.skills || []);
    setFeaturedSkills(disc.featured || []);
    setSkillCategories(disc.categories || []);
  };

  const loadMcps = async () => {
    const res = await apiGet<{ servers: MCPItem[] }>('/api/mcps');
    setMcps(res.servers || []);
  };

  useEffect(() => {
    Promise.all([loadPlugins(), loadSkills(), loadMcps()]).catch((e) => showMsg('err', extractError(e)));
  }, []);

  // Filtered lists
  const groupedPlugins = useMemo(() => {
    const q = pluginSearch.trim().toLowerCase();
    const filtered = plugins.filter(
      (p) => !q || p.name.toLowerCase().includes(q) || p.description.toLowerCase().includes(q) || p.category.toLowerCase().includes(q),
    );
    const map: Record<string, PluginItem[]> = {};
    for (const p of filtered) {
      if (!map[p.category]) map[p.category] = [];
      map[p.category].push(p);
    }
    return map;
  }, [plugins, pluginSearch]);

  const filteredSkills = useMemo(() => {
    const q = skillSearch.trim().toLowerCase();
    return skills.filter((s: any) => {
      if (skillScope !== 'all' && s.scope !== skillScope) return false;
      if (skillCategory !== 'all' && (s.category || '').toLowerCase() !== skillCategory.toLowerCase()) return false;
      if (!q) return true;
      return s.name.toLowerCase().includes(q) || (s.description || '').toLowerCase().includes(q);
    });
  }, [skills, skillSearch, skillScope, skillCategory]);

  const filteredMcps = useMemo(() => {
    const q = mcpSearch.trim().toLowerCase();
    return mcps.filter((m) => !q || m.name.toLowerCase().includes(q) || m.command.toLowerCase().includes(q) || m.url.toLowerCase().includes(q));
  }, [mcps, mcpSearch]);

  // Actions: Plugins
  const handleConnectPlugin = async () => {
    if (!configuringPlugin) return;
    try {
      const res = await apiPost<any>(`/api/plugins/${configuringPlugin.id}/connect`, {
        env: pluginEnvDraft,
        register_mcp: true,
      });
      await Promise.all([loadPlugins(), loadMcps()]);
      if (res.mcp_error) {
        showMsg('err', `${configuringPlugin.name} saved, but MCP start failed: ${res.mcp_error}`);
      } else if (res.mounted_tools?.length) {
        showMsg('ok', `Connected ${configuringPlugin.name} (${res.mounted_tools.length} live MCP tools).`);
      } else {
        showMsg('ok', `Connected ${configuringPlugin.name} plugin.`);
      }
      setConfiguringPlugin(null);
      setPluginEnvDraft({});
    } catch (e) {
      showMsg('err', extractError(e));
    }
  };

  const handleTestPlugin = async (p: PluginItem) => {
    try {
      const res = await apiPost<any>(`/api/plugins/${p.id}/test`, {});
      showMsg(res.ok ? 'ok' : 'err', `${p.name}: ${res.message}`);
      await loadMcps();
    } catch (e) {
      showMsg('err', extractError(e));
    }
  };

  const handleAuthorizeInBrowser = async (p: PluginItem) => {
    setOauthBusy(true);
    setOauthStatusText('Opening authorization page in your browser…');
    try {
      const cidKey = Object.keys(pluginEnvDraft).find((k) => k.endsWith('_CLIENT_ID')) || '';
      const csecKey = Object.keys(pluginEnvDraft).find((k) => k.endsWith('_CLIENT_SECRET')) || '';
      const res = await apiPost<any>(`/api/plugins/${p.id}/oauth/start`, {
        client_id: cidKey ? pluginEnvDraft[cidKey] : '',
        client_secret: csecKey ? pluginEnvDraft[csecKey] : '',
        open_browser: true,
      });
      setOauthStatusText(res.message || '');
      if (res.auth_url) {
        window.open(res.auth_url, '_blank', 'noopener,noreferrer');
      }
      if (!res.ok) {
        showMsg('err', res.message || `Setup required for ${p.name}`);
        setOauthBusy(false);
        return;
      }
      // Poll OAuth status for up to 3 minutes
      const pid = p.id;
      const poll = async (attempt: number) => {
        if (attempt > 90) {
          setOauthBusy(false);
          return;
        }
        try {
          const st = await apiGet<any>(`/api/plugins/${pid}/oauth/status`);
          if (st.plugins) setPlugins(st.plugins);
          if (st.flow?.status === 'connected' || st.auth?.authenticated) {
            setOauthBusy(false);
            setOauthStatusText('');
            showMsg('ok', `Authorized ${p.name} via browser!`);
            setConfiguringPlugin(null);
            await loadPlugins();
            return;
          }
          if (st.flow?.status === 'error') {
            setOauthBusy(false);
            setOauthStatusText(st.flow.message || 'Authorization failed.');
            showMsg('err', st.flow.message || 'Authorization failed.');
            return;
          }
        } catch {
          // keep polling briefly
        }
        setTimeout(() => poll(attempt + 1), 2000);
      };
      setTimeout(() => poll(0), 2000);
    } catch (e) {
      setOauthBusy(false);
      showMsg('err', extractError(e));
    }
  };

  const handleDisconnectPlugin = async (p: PluginItem) => {
    try {
      await apiPost(`/api/plugins/${p.id}/disconnect`, {});
      await Promise.all([loadPlugins(), loadMcps()]);
      showMsg('ok', `Disconnected ${p.name}.`);
    } catch (e) {
      showMsg('err', extractError(e));
    }
  };

  // Actions: Skills
  const handleImportSkill = async () => {
    setSkillBusy(true);
    try {
      if (skillSource === 'github') {
        if (!githubUrl.trim()) throw new Error('Enter a GitHub SKILL.md URL or owner/repo.');
        await apiPost('/api/skills/import/github', {
          url_or_repo: githubUrl.trim(),
          name: skillCustomName.trim() || undefined,
          scope: 'personal',
        });
      } else {
        if (!localSkillPath.trim()) throw new Error('Enter a local folder, SKILL.md, or ZIP archive path.');
        await apiPost('/api/skills/import/local', {
          path: localSkillPath.trim(),
          name: skillCustomName.trim() || undefined,
          scope: 'personal',
        });
      }
      await loadSkills();
      showMsg('ok', 'Skill imported to personal library (~/.thomas-agent/skills).');
      setShowAddSkill(false);
      setGithubUrl('');
      setLocalSkillPath('');
      setSkillCustomName('');
    } catch (e) {
      showMsg('err', extractError(e));
    } finally {
      setSkillBusy(false);
    }
  };

  const handleUploadSkillFile = async (file: File) => {
    setSkillBusy(true);
    try {
      await apiUploadSkill(file, skillCustomName.trim(), 'personal');
      await loadSkills();
      showMsg('ok', `Imported ${file.name} into personal skills.`);
      setShowAddSkill(false);
      setSkillCustomName('');
    } catch (e) {
      showMsg('err', extractError(e));
    } finally {
      setSkillBusy(false);
    }
  };

  const handleDeleteSkill = async (s: SkillItem) => {
    try {
      await apiDelete(`/api/skills/${encodeURIComponent(s.name)}?scope=${s.scope}`);
      await loadSkills();
      showMsg('ok', `Removed skill "${s.name}".`);
    } catch (e) {
      showMsg('err', extractError(e));
    }
  };

  // Actions: MCPs
  const resetMcpModal = () => {
    setMcpName('');
    setMcpTransport('stdio');
    setMcpCommand('');
    setMcpArgs([]);
    setMcpEnv([]);
    setMcpEnvPass([]);
    setMcpCwd('');
    setMcpUrl('');
    setMcpHeaders([]);
    setMcpFormMode('form');
  };

  const handleSaveMcp = async () => {
    setMcpBusy(true);
    try {
      if (mcpFormMode === 'json') {
        let parsed: any;
        try {
          parsed = JSON.parse(mcpJsonText);
        } catch {
          throw new Error('Invalid JSON syntax.');
        }
        await apiPost('/api/mcps/json', { raw_json: parsed });
      } else {
        const envObj: Record<string, string> = {};
        for (const pair of mcpEnv) {
          if (pair.key.trim()) envObj[pair.key.trim()] = pair.value;
        }
        const hdrObj: Record<string, string> = {};
        for (const pair of mcpHeaders) {
          if (pair.key.trim()) hdrObj[pair.key.trim()] = pair.value;
        }
        await apiPost('/api/mcps', {
          name: mcpName.trim(),
          transport: mcpTransport,
          command: mcpCommand.trim(),
          args: mcpArgs.map((a) => a.trim()).filter(Boolean),
          env: envObj,
          env_passthrough: mcpEnvPass.map((v) => v.trim()).filter(Boolean),
          cwd: mcpCwd.trim(),
          url: mcpUrl.trim(),
          headers: hdrObj,
        });
      }
      await loadMcps();
      showMsg('ok', 'MCP server saved.');
      setShowAddMcp(false);
      resetMcpModal();
    } catch (e) {
      showMsg('err', extractError(e));
    } finally {
      setMcpBusy(false);
    }
  };

  const handleToggleMcpConnect = async (m: MCPItem) => {
    try {
      if (m.connected) {
        await apiPost(`/api/mcps/${encodeURIComponent(m.name)}/disconnect`, {});
        showMsg('ok', `Disconnected ${m.name}.`);
      } else {
        const res = await apiPost<any>(`/api/mcps/${encodeURIComponent(m.name)}/connect`, {});
        if (res.ok) {
          showMsg('ok', `Connected ${m.name} (${res.mounted_tools?.length || 0} tools).`);
        } else {
          showMsg('err', res.error || `Failed to connect ${m.name}`);
        }
      }
      await loadMcps();
    } catch (e) {
      showMsg('err', extractError(e));
    }
  };

  const handleDeleteMcp = async (name: string) => {
    try {
      await apiDelete(`/api/mcps/${encodeURIComponent(name)}`);
      await loadMcps();
      showMsg('ok', `Removed MCP server "${name}".`);
    } catch (e) {
      showMsg('err', extractError(e));
    }
  };

  const canSaveMcp =
    mcpFormMode === 'json'
      ? mcpJsonText.trim().length > 0
      : Boolean(mcpName.trim() && (mcpTransport === 'stdio' ? mcpCommand.trim() : mcpUrl.trim()));

  return (
    <div className="ext-page">
      {/* Top pill navigation matching Plugins | Skills | MCPs screenshots */}
      <div className="ext-subnav">
        <button className={`ext-pill ${subTab === 'plugins' ? 'active' : ''}`} onClick={() => setSubTab('plugins')}>
          Plugins
        </button>
        <button className={`ext-pill ${subTab === 'skills' ? 'active' : ''}`} onClick={() => setSubTab('skills')}>
          Skills
        </button>
        <button className={`ext-pill ${subTab === 'mcps' ? 'active' : ''}`} onClick={() => setSubTab('mcps')}>
          MCPs
        </button>
      </div>

      {banner && (
        <div className={`ext-banner ${banner.kind === 'err' ? 'err' : 'ok'}`}>
          <span>{banner.text}</span>
          <button className="ext-icon-btn" onClick={() => setBanner(null)}>✕</button>
        </div>
      )}

      {/* ==================== PLUGINS ==================== */}
      {subTab === 'plugins' && (
        <div className="ext-section">
          <div className="ext-header">
            <div>
              <h2 className="ext-title">Plugins</h2>
              <p className="ext-subtitle">Connect plugins to let {appName} work across your tools</p>
            </div>
            <input
              className="ext-search"
              placeholder="Search plugins"
              value={pluginSearch}
              onChange={(e) => setPluginSearch(e.target.value)}
            />
          </div>

          {Object.keys(groupedPlugins).length === 0 && (
            <div className="ext-empty">No plugins match your search.</div>
          )}

          {Object.entries(groupedPlugins).map(([category, items]) => (
            <div key={category} className="ext-group">
              <div className="ext-group-title">{category} ›</div>
              <div className="ext-grid">
                {items.map((p) => (
                  <div key={p.id} className="ext-card">
                    <div className="ext-card-icon">
                      <PluginIcon icon={p.icon} />
                    </div>
                    <div className="ext-card-body">
                      <div className="ext-card-title-row">
                        <span className="ext-card-title">{p.name}</span>
                        {(p.authenticated || (p.enabled && p.kind === 'builtin')) && (
                          <span className="ext-badge ok">Connected</span>
                        )}
                        {p.enabled && !p.authenticated && p.kind !== 'builtin' && (
                          <span className="ext-badge">Needs Auth</span>
                        )}
                        {!p.enabled && !p.authenticated && p.kind === 'builtin' && (
                          <span className="ext-badge system">Built-in</span>
                        )}
                        {!p.enabled && !p.authenticated && p.oauth_supported && (
                          <span className="ext-badge personal">Browser OAuth</span>
                        )}
                      </div>
                      <div className="ext-card-desc">{p.description}</div>
                    </div>
                    <div className="ext-card-actions row">
                      {p.enabled || p.authenticated ? (
                        <>
                          {p.oauth_supported && !p.authenticated && (
                            <button
                              className="btn small primary"
                              onClick={() => {
                                setOauthStatusText('');
                                setOauthBusy(false);
                                setConfiguringPlugin(p);
                                setPluginEnvDraft({});
                              }}
                            >
                              Authorize
                            </button>
                          )}
                          <button className="btn small" onClick={() => handleTestPlugin(p)} title="Verify connection">
                            Test
                          </button>
                          <button
                            className="btn small"
                            onClick={() => handleDisconnectPlugin(p)}
                            title="Disconnect plugin"
                          >
                            Remove
                          </button>
                        </>
                      ) : (
                        <button
                          className="ext-plus-btn"
                          onClick={() => {
                            setOauthStatusText('');
                            setOauthBusy(false);
                            setConfiguringPlugin(p);
                            setPluginEnvDraft({});
                          }}
                          title={`Connect ${p.name}`}
                        >
                          +
                        </button>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          ))}
        </div>
      )}

      {/* ==================== SKILLS ==================== */}
      {subTab === 'skills' && (
        <div className="ext-section">
          <div className="ext-header">
            <div>
              <h2 className="ext-title">Skills</h2>
              <p className="ext-subtitle">Extend {appName} with task-specific skills</p>
            </div>
            <div className="row">
              <input
                className="ext-search"
                placeholder="Search skills"
                value={skillSearch}
                onChange={(e) => setSkillSearch(e.target.value)}
              />
              <select
                value={skillScope}
                onChange={(e) => setSkillScope(e.target.value as 'all' | 'system' | 'personal')}
              >
                <option value="all">This computer</option>
                <option value="system">System only</option>
                <option value="personal">Personal only</option>
              </select>
              <button className="btn white-primary" onClick={() => setShowAddSkill(true)}>
                + Add Skill
              </button>
            </div>
          </div>

          <div className="ext-filter-pills" style={{ flexWrap: 'wrap' }}>
            {(['all', 'system', 'personal'] as const).map((sc) => (
              <button
                key={sc}
                className={`ext-filter-pill ${skillScope === sc ? 'active' : ''}`}
                onClick={() => setSkillScope(sc)}
              >
                {sc === 'all' ? 'All' : sc === 'system' ? 'System' : 'Personal'}
              </button>
            ))}
            {skillCategories.length > 0 && (
              <select value={skillCategory} onChange={(e) => setSkillCategory(e.target.value)} style={{ marginLeft: 8 }}>
                <option value="all">All Categories ({featuredSkills.length} featured)</option>
                {skillCategories.map((cat) => (
                  <option key={cat} value={cat}>{cat}</option>
                ))}
              </select>
            )}
          </div>

          <div className="ext-grid">
            {filteredSkills.map((s) => {
              const key = `${s.scope}:${s.name}`;
              const open = expandedSkill === key;
              return (
                <div key={key} className="ext-card-wrap">
                  <div className="ext-card clickable" onClick={() => setExpandedSkill(open ? null : key)}>
                    <div className="ext-card-icon">
                      <WrenchIcon />
                    </div>
                    <div className="ext-card-body">
                      <div className="ext-card-title-row">
                        <span className="ext-card-title">{s.name}</span>
                        <span className={`ext-badge ${s.scope}`}>{s.scope === 'system' ? 'System' : 'Personal'}</span>
                      </div>
                      <div className="ext-card-desc">{s.description || 'Reusable SKILL.md workflow'}</div>
                    </div>
                    <div className="ext-chevron">{open ? '▴' : '▾'}</div>
                  </div>
                  {open && (
                    <div className="ext-card-detail">
                      <div className="row" style={{ justifyContent: 'space-between', marginBottom: 8 }}>
                        <span className="ext-muted-path">{s.path}</span>
                        <div className="row">
                          <button
                            className="btn small primary"
                            onClick={() =>
                              onUseInChat(`Use the "${s.name}" skill (load_skill name="${s.name}") to help me with: `)
                            }
                          >
                            Use in chat
                          </button>
                          {s.scope === 'personal' && (
                            <button className="btn small danger" onClick={() => handleDeleteSkill(s)}>
                              Delete
                            </button>
                          )}
                        </div>
                      </div>
                      <pre className="ext-pre">{s.instructions || '(No body instructions)'}</pre>
                    </div>
                  )}
                </div>
              );
            })}
          </div>

          {filteredSkills.length === 0 && (
            <div className="ext-empty">No skills found. Click "+ Add Skill" to import one.</div>
          )}

          <button
            className="ext-create-chat-btn"
            onClick={() =>
              onUseInChat(
                'Use the skill-creator skill to help me design and save a new reusable personal SKILL.md skill. Ask me what workflow I want to automate.',
              )
            }
          >
            💬 Create in chat
          </button>
        </div>
      )}

      {/* ==================== MCPs ==================== */}
      {subTab === 'mcps' && (
        <div className="ext-section">
          <div className="ext-header">
            <div>
              <h2 className="ext-title">MCPs</h2>
              <p className="ext-subtitle">Connect external Model Context Protocol servers via STDIO or Streamable HTTP</p>
            </div>
            <div className="row">
              <input
                className="ext-search"
                placeholder="Search MCP servers"
                value={mcpSearch}
                onChange={(e) => setMcpSearch(e.target.value)}
              />
              <button
                className="btn white-primary"
                onClick={() => {
                  resetMcpModal();
                  setShowAddMcp(true);
                }}
              >
                + Add MCP
              </button>
            </div>
          </div>

          {filteredMcps.length === 0 && (
            <div className="ext-empty">
              No MCP servers configured yet. Click "+ Add MCP" to connect a STDIO or Streamable HTTP server.
            </div>
          )}

          <div className="ext-grid one-col">
            {filteredMcps.map((m) => {
              const open = expandedMcp === m.name;
              return (
                <div key={m.name} className="ext-card-wrap">
                  <div className="ext-card">
                    <div className="ext-card-icon">
                      <span className={`ext-dot ${m.connected ? 'on' : 'off'}`} />
                    </div>
                    <div className="ext-card-body clickable" onClick={() => setExpandedMcp(open ? null : m.name)}>
                      <div className="ext-card-title-row">
                        <span className="ext-card-title">{m.name}</span>
                        <span className="ext-badge">{m.transport === 'http' ? 'Streamable HTTP' : 'STDIO'}</span>
                        {m.connected && <span className="ext-badge ok">{m.tools.length} tools</span>}
                      </div>
                      <div className="ext-card-desc">
                        {m.transport === 'http'
                          ? m.url
                          : `${m.command} ${(m.args || []).join(' ')}`.trim()}
                      </div>
                    </div>
                    <div className="row">
                      <button className="btn small" onClick={() => handleToggleMcpConnect(m)}>
                        {m.connected ? 'Disconnect' : 'Connect'}
                      </button>
                      <button className="btn small danger" onClick={() => handleDeleteMcp(m.name)}>
                        Delete
                      </button>
                    </div>
                  </div>
                  {open && (
                    <div className="ext-card-detail">
                      {m.last_error && (
                        <div className="ext-banner err" style={{ marginBottom: 8 }}>
                          <span>{m.last_error}</span>
                        </div>
                      )}
                      {m.tools.length > 0 && (
                        <div style={{ marginBottom: 8 }}>
                          <div className="ext-label">Mounted Tools</div>
                          <div className="ext-tool-chips">
                            {m.tools.map((t) => (
                              <span key={t} className="ext-badge">{t}</span>
                            ))}
                          </div>
                        </div>
                      )}
                      {m.cwd && <div className="ext-muted-path">cwd: {m.cwd}</div>}
                      {m.env_passthrough.length > 0 && (
                        <div className="ext-muted-path">passthrough: {m.env_passthrough.join(', ')}</div>
                      )}
                      {m.stderr_tail.length > 0 && (
                        <pre className="ext-pre">{m.stderr_tail.join('\n')}</pre>
                      )}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* ==================== MODAL: CONNECT PLUGIN ==================== */}
      {configuringPlugin && (
        <div className="ext-modal-backdrop" onClick={() => setConfiguringPlugin(null)}>
          <div className="ext-modal" onClick={(e) => e.stopPropagation()}>
            <div className="ext-modal-header">
              <h3>Connect {configuringPlugin.name}</h3>
              <button className="ext-icon-btn" onClick={() => setConfiguringPlugin(null)}>✕</button>
            </div>
            <p className="ext-modal-sub">{configuringPlugin.note}</p>
            {configuringPlugin.console_url && (
              <div className="ext-muted-path">
                Developer Console:{' '}
                <a href={configuringPlugin.console_url} target="_blank" rel="noreferrer" style={{ color: '#60a5fa' }}>
                  {configuringPlugin.console_url}
                </a>
                <br />
                Redirect URI: <code>http://127.0.0.1:8765/callback</code>
              </div>
            )}
            {configuringPlugin.env_fields.map((f) => (
              <div key={f.key} className="ext-field">
                <label className="ext-label">{f.label}</label>
                <input
                  type="password"
                  placeholder={f.placeholder}
                  value={pluginEnvDraft[f.key] || ''}
                  onChange={(e) => setPluginEnvDraft((prev) => ({ ...prev, [f.key]: e.target.value }))}
                />
              </div>
            ))}
            {oauthStatusText && (
              <div className="ext-banner ok" style={{ whiteSpace: 'pre-wrap' }}>
                <span>{oauthStatusText}</span>
              </div>
            )}
            <div className="ext-modal-footer">
              <button className="btn" onClick={() => setConfiguringPlugin(null)}>Cancel</button>
              {configuringPlugin.oauth_supported && (
                <button
                  className="btn white-primary"
                  disabled={oauthBusy}
                  onClick={() => handleAuthorizeInBrowser(configuringPlugin)}
                >
                  {oauthBusy ? 'Waiting for browser…' : 'Authorize in Browser'}
                </button>
              )}
              <button className="btn primary" onClick={handleConnectPlugin}>
                {configuringPlugin.oauth_supported ? 'Save Token' : 'Connect'}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* ==================== MODAL: ADD SKILL ==================== */}
      {showAddSkill && (
        <div className="ext-modal-backdrop" onClick={() => setShowAddSkill(false)}>
          <div className="ext-modal" onClick={(e) => e.stopPropagation()}>
            <div className="ext-modal-header">
              <h3>Add Skill</h3>
              <button className="ext-icon-btn" onClick={() => setShowAddSkill(false)}>✕</button>
            </div>
            <p className="ext-modal-sub">Import skills from GitHub, local folders, ZIP archives, or other tools.</p>

            <div className="ext-field">
              <div className="ext-label-strong">Installation location</div>
              <div className="ext-label-strong" style={{ marginTop: 4 }}>Personal</div>
              <div className="ext-modal-sub" style={{ marginBottom: 0 }}>
                Save to <code>~/.thomas-agent/skills</code> and use these skills across projects on this device.
              </div>
            </div>

            <div className="ext-seg">
              <button
                className={`ext-seg-btn ${skillSource === 'github' ? 'active' : ''}`}
                onClick={() => setSkillSource('github')}
              >
                GitHub
              </button>
              <button
                className={`ext-seg-btn ${skillSource === 'local' ? 'active' : ''}`}
                onClick={() => setSkillSource('local')}
              >
                Local
              </button>
            </div>

            {skillSource === 'github' ? (
              <div className="ext-field">
                <label className="ext-label"><span className="req">*</span> SKILL.md URL</label>
                <input
                  placeholder="https://github.com/owner/repo/blob/main/skill/SKILL.md"
                  value={githubUrl}
                  onChange={(e) => setGithubUrl(e.target.value)}
                />
              </div>
            ) : (
              <div className="ext-field">
                <label className="ext-label"><span className="req">*</span> Local folder, SKILL.md, or ZIP path</label>
                <input
                  placeholder="C:\path\to\skill-folder or skill.zip"
                  value={localSkillPath}
                  onChange={(e) => setLocalSkillPath(e.target.value)}
                />
                <div className="row" style={{ marginTop: 8 }}>
                  <input
                    ref={fileInputRef}
                    type="file"
                    accept=".zip,.md"
                    style={{ display: 'none' }}
                    onChange={(e) => {
                      const f = e.target.files?.[0];
                      if (f) handleUploadSkillFile(f);
                    }}
                  />
                  <button className="btn small" onClick={() => fileInputRef.current?.click()} disabled={skillBusy}>
                    Upload .zip or SKILL.md
                  </button>
                </div>
              </div>
            )}

            <div className="ext-field">
              <label className="ext-label">Custom name (optional)</label>
              <input
                placeholder="Auto-detected from SKILL.md"
                value={skillCustomName}
                onChange={(e) => setSkillCustomName(e.target.value)}
              />
            </div>

            <div className="ext-modal-footer">
              <button className="btn" onClick={() => setShowAddSkill(false)}>Cancel</button>
              <button
                className="btn white-primary"
                onClick={handleImportSkill}
                disabled={skillBusy || (skillSource === 'github' ? !githubUrl.trim() : !localSkillPath.trim())}
              >
                {skillBusy ? 'Importing…' : 'Import'}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* ==================== MODAL: ADD MCP ==================== */}
      {showAddMcp && (
        <div className="ext-modal-backdrop" onClick={() => setShowAddMcp(false)}>
          <div className="ext-modal ext-modal-wide" onClick={(e) => e.stopPropagation()}>
            <div className="ext-modal-header">
              <h3>Add MCP</h3>
              <button className="ext-icon-btn" onClick={() => setShowAddMcp(false)}>✕</button>
            </div>

            <div className="ext-inline-tabs">
              <button className={`ext-pill ${mcpFormMode === 'form' ? 'active' : ''}`} onClick={() => setMcpFormMode('form')}>
                Form
              </button>
              <button className={`ext-pill ${mcpFormMode === 'json' ? 'active' : ''}`} onClick={() => setMcpFormMode('json')}>
                JSON
              </button>
            </div>

            {mcpFormMode === 'json' ? (
              <div className="ext-field">
                <label className="ext-label">MCP JSON configuration</label>
                <textarea
                  rows={10}
                  style={{ fontFamily: 'monospace', width: '100%' }}
                  value={mcpJsonText}
                  onChange={(e) => setMcpJsonText(e.target.value)}
                />
              </div>
            ) : (
              <>
                <div className="ext-field">
                  <label className="ext-label-strong">Name</label>
                  <input placeholder="my-mcp-server" value={mcpName} onChange={(e) => setMcpName(e.target.value)} />
                </div>

                <div className="ext-field">
                  <label className="ext-label-strong">Transport</label>
                  <div className="ext-inline-tabs">
                    <button
                      className={`ext-pill ${mcpTransport === 'stdio' ? 'active' : ''}`}
                      onClick={() => setMcpTransport('stdio')}
                    >
                      STDIO
                    </button>
                    <button
                      className={`ext-pill ${mcpTransport === 'http' ? 'active' : ''}`}
                      onClick={() => setMcpTransport('http')}
                    >
                      Streamable HTTP
                    </button>
                  </div>
                </div>

                {mcpTransport === 'stdio' ? (
                  <>
                    <div className="ext-field">
                      <label className="ext-label-strong">Command</label>
                      <input placeholder="npx" value={mcpCommand} onChange={(e) => setMcpCommand(e.target.value)} />
                    </div>

                    <div className="ext-field">
                      <label className="ext-label-strong">Arguments</label>
                      {mcpArgs.map((arg, idx) => (
                        <div key={idx} className="ext-kv-row">
                          <input
                            placeholder="-y"
                            value={arg}
                            onChange={(e) => setMcpArgs((prev) => prev.map((x, i) => (i === idx ? e.target.value : x)))}
                          />
                          <button
                            className="btn small"
                            onClick={() => setMcpArgs((prev) => prev.filter((_, i) => i !== idx))}
                          >
                            ✕
                          </button>
                        </div>
                      ))}
                      <button className="btn small ext-add-row" onClick={() => setMcpArgs((prev) => [...prev, ''])}>
                        + Add argument
                      </button>
                    </div>

                    <div className="ext-field">
                      <label className="ext-label-strong">Environment variables</label>
                      {mcpEnv.map((pair, idx) => (
                        <div key={idx} className="ext-kv-row">
                          <input
                            placeholder="KEY"
                            value={pair.key}
                            onChange={(e) =>
                              setMcpEnv((prev) => prev.map((p, i) => (i === idx ? { ...p, key: e.target.value } : p)))
                            }
                          />
                          <input
                            placeholder="value"
                            value={pair.value}
                            onChange={(e) =>
                              setMcpEnv((prev) => prev.map((p, i) => (i === idx ? { ...p, value: e.target.value } : p)))
                            }
                          />
                          <button
                            className="btn small"
                            onClick={() => setMcpEnv((prev) => prev.filter((_, i) => i !== idx))}
                          >
                            ✕
                          </button>
                        </div>
                      ))}
                      <button
                        className="btn small ext-add-row"
                        onClick={() => setMcpEnv((prev) => [...prev, { key: '', value: '' }])}
                      >
                        + Add environment variable
                      </button>
                    </div>

                    <div className="ext-field">
                      <label className="ext-label-strong">Environment variables to pass through</label>
                      {mcpEnvPass.map((v, idx) => (
                        <div key={idx} className="ext-kv-row">
                          <input
                            placeholder="OPENAI_API_KEY"
                            value={v}
                            onChange={(e) =>
                              setMcpEnvPass((prev) => prev.map((x, i) => (i === idx ? e.target.value : x)))
                            }
                          />
                          <button
                            className="btn small"
                            onClick={() => setMcpEnvPass((prev) => prev.filter((_, i) => i !== idx))}
                          >
                            ✕
                          </button>
                        </div>
                      ))}
                      <button className="btn small ext-add-row" onClick={() => setMcpEnvPass((prev) => [...prev, ''])}>
                        + Add variable name
                      </button>
                    </div>

                    <div className="ext-field">
                      <label className="ext-label-strong">Working directory (optional)</label>
                      <input placeholder="C:\path\to\project" value={mcpCwd} onChange={(e) => setMcpCwd(e.target.value)} />
                    </div>
                  </>
                ) : (
                  <>
                    <div className="ext-field">
                      <label className="ext-label-strong">Server URL</label>
                      <input placeholder="https://example.com/mcp" value={mcpUrl} onChange={(e) => setMcpUrl(e.target.value)} />
                    </div>
                    <div className="ext-field">
                      <label className="ext-label-strong">Headers (optional)</label>
                      {mcpHeaders.map((pair, idx) => (
                        <div key={idx} className="ext-kv-row">
                          <input
                            placeholder="Authorization"
                            value={pair.key}
                            onChange={(e) =>
                              setMcpHeaders((prev) => prev.map((p, i) => (i === idx ? { ...p, key: e.target.value } : p)))
                            }
                          />
                          <input
                            placeholder="Bearer ..."
                            value={pair.value}
                            onChange={(e) =>
                              setMcpHeaders((prev) => prev.map((p, i) => (i === idx ? { ...p, value: e.target.value } : p)))
                            }
                          />
                          <button
                            className="btn small"
                            onClick={() => setMcpHeaders((prev) => prev.filter((_, i) => i !== idx))}
                          >
                            ✕
                          </button>
                        </div>
                      ))}
                      <button
                        className="btn small ext-add-row"
                        onClick={() => setMcpHeaders((prev) => [...prev, { key: '', value: '' }])}
                      >
                        + Add header
                      </button>
                    </div>
                  </>
                )}
              </>
            )}

            <div className="ext-modal-footer">
              <button className="btn" onClick={() => setShowAddMcp(false)}>Cancel</button>
              <button className="btn white-primary" onClick={handleSaveMcp} disabled={mcpBusy || !canSaveMcp}>
                {mcpBusy ? 'Saving…' : 'Save'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
