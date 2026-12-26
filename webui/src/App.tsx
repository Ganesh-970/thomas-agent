import React, { useEffect, useState } from 'react';
import { apiGet, apiPost } from './api/client';
import { ChatItem, ChatPanel } from './components/ChatPanel';
import { DiffViewer } from './components/DiffViewer';
import { ExtensionsPanel, ExtSubTab } from './components/ExtensionsPanel';
import { FileTree } from './components/FileTree';
import { ImageStudio } from './components/ImageStudio';
import { ModelManager } from './components/ModelManager';
import {
  ComputerUsePanel,
  KnowledgeBrainPanel,
  MultiAgentPanel,
  PRReviewerPanel,
  ProjectBuilderPanel,
  SettingsPanel,
  TerminalPanel,
} from './components/OSPanels';
import { RedMascot } from './components/RedMascot';
import { StatusBar } from './components/StatusBar';
import { StreamEvent, useSessionStream } from './hooks/useSessionStream';

type Tab =
  | 'chat'
  | 'builder'
  | 'reviewer'
  | 'brain'
  | 'multiagent'
  | 'computer'
  | 'diff'
  | 'media'
  | 'models'
  | 'extensions'
  | 'terminal'
  | 'settings';

export default function App() {
  const [tab, setTab] = useState<Tab>('chat');
  const [extTab, setExtTab] = useState<ExtSubTab>('plugins');
  const [appName, setAppName] = useState('LocalAgent');
  const [mode, setMode] = useState<'normal' | 'plan'>('normal');
  const [autoApprove, setAutoApprove] = useState(false);
  const [activeModel, setActiveModel] = useState('coder:fast');
  const [cwd, setCwd] = useState('.');
  const [entries, setEntries] = useState<any[]>([]);
  const [modelInfo, setModelInfo] = useState<any>(null);
  const [chatItems, setChatItems] = useState<ChatItem[]>([]);
  const [preparing, setPreparing] = useState(false);
  const [streaming, setStreaming] = useState(false);
  const [pendingApproval, setPendingApproval] = useState<Record<string, any> | null>(null);
  const [diffText, setDiffText] = useState('');
  const [diffTitle, setDiffTitle] = useState('');
  const [metrics, setMetrics] = useState<any>(null);
  const [lastMediaEvent, setLastMediaEvent] = useState<any>(null);

  const loadFiles = async () => {
    const res = await apiGet<any>('/api/files/tree?depth=2');
    setCwd(res.cwd || '.');
    setEntries(res.listing?.result?.entries || []);
  };

  const loadModels = async () => {
    const res = await apiGet<any>('/api/models');
    setModelInfo(res);
    setActiveModel(res.active_alias || 'coder:fast');
  };

  useEffect(() => {
    // Startup prefetch so panels open instantly
    Promise.all([
      apiGet<any>('/api/chat/state').then((s) => {
        setAppName(s.app_name || 'LocalAgent');
        setMode(s.mode || 'normal');
        setAutoApprove(Boolean(s.auto_approve));
        setActiveModel(s.active_model || 'coder:fast');
        setCwd(s.cwd || '.');
      }),
      loadFiles(),
      loadModels(),
    ]).catch(() => {});
  }, []);

  const handleEvent = (evt: StreamEvent) => {
    if (evt.kind === 'gpu_swap_status' || evt.kind === 'image_done') {
      setLastMediaEvent(evt);
    }
    if (evt.kind === 'preparing') {
      setPreparing(true);
      setStreaming(true);
    } else if (evt.kind === 'model_route') {
      setActiveModel(evt.data.model);
    } else if (evt.kind === 'token') {
      setPreparing(false);
      setChatItems((prev) => {
        const last = prev[prev.length - 1];
        if (last && last.role === 'assistant' && last.id.startsWith('stream_')) {
          return [...prev.slice(0, -1), { ...last, text: last.text + evt.data.text }];
        }
        return [...prev, { id: `stream_${Date.now()}`, role: 'assistant', text: evt.data.text }];
      });
    } else if (evt.kind === 'tool_start') {
      setPreparing(false);
      setChatItems((prev) => [
        ...prev,
        { id: `tool_${evt.data.call_id}`, role: 'tool', text: `▶ ${evt.data.tool} ${JSON.stringify(evt.data.arguments).slice(0, 140)}` },
      ]);
    } else if (evt.kind === 'tool_result') {
      setChatItems((prev) => [
        ...prev,
        {
          id: `res_${evt.data.call_id}_${Date.now()}`,
          role: 'tool',
          text: `${evt.data.ok ? '✓' : '✗'} ${evt.data.tool} (${evt.data.dispatch_ms} ms)${evt.data.error ? ` — ${evt.data.error}` : ''}`,
        },
      ]);
    } else if (evt.kind === 'approval_request') {
      setPendingApproval(evt.data);
    } else if (evt.kind === 'error') {
      setPreparing(false);
      setStreaming(false);
      setLastMediaEvent(evt);
      setChatItems((prev) => [...prev, { id: `err_${Date.now()}`, role: 'error', text: evt.data.error }]);
    } else if (evt.kind === 'done') {
      setPreparing(false);
      setStreaming(false);
      setMetrics(evt.data);
    }
  };

  const { connected } = useSessionStream(handleEvent);

  const sendMessage = async (text: string) => {
    setChatItems((prev) => [...prev, { id: `u_${Date.now()}`, role: 'user', text }]);
    setPreparing(true);
    await apiPost('/api/chat/send', { text });
  };

  const toggleMode = async () => {
    const next = mode === 'normal' ? 'plan' : 'normal';
    setMode(next);
    await apiPost('/api/chat/mode', { mode: next });
  };

  const toggleAuto = async () => {
    const next = !autoApprove;
    setAutoApprove(next);
    await apiPost('/api/chat/mode', { auto_approve: next });
  };

  const openFile = async (path: string) => {
    const res = await apiGet<any>(`/api/files/read?path=${encodeURIComponent(path)}`);
    setDiffTitle(path);
    setDiffText(res.result?.numbered_content || res.error || '');
    setTab('diff');
  };

  const loadGitDiff = async () => {
    const res = await apiGet<any>('/api/files/git');
    setDiffTitle('git diff');
    setDiffText(res.diff?.result?.diff || res.status?.result?.porcelain || 'Clean working tree.');
    setTab('diff');
  };

  const gpuText = modelInfo?.hardware
    ? `${modelInfo.hardware.backend.toUpperCase()} ${modelInfo.hardware.vram_free_gb?.toFixed(1)}/${modelInfo.hardware.vram_total_gb?.toFixed(1)}GB`
    : 'GPU: …';

  return (
    <div className="app-shell">
      <div className="topbar" style={{ overflowX: 'auto' }}>
        <span className="brand">
          <RedMascot active={preparing || streaming} />
          {appName}
        </span>
        <button className={`tab-btn ${tab === 'chat' ? 'active' : ''}`} onClick={() => setTab('chat')}>Chat</button>
        <button className={`tab-btn ${tab === 'builder' ? 'active' : ''}`} onClick={() => setTab('builder')}>Builder</button>
        <button className={`tab-btn ${tab === 'reviewer' ? 'active' : ''}`} onClick={() => setTab('reviewer')}>PR Review</button>
        <button className={`tab-btn ${tab === 'brain' ? 'active' : ''}`} onClick={() => setTab('brain')}>Knowledge</button>
        <button className={`tab-btn ${tab === 'multiagent' ? 'active' : ''}`} onClick={() => setTab('multiagent')}>Agents</button>
        <button className={`tab-btn ${tab === 'computer' ? 'active' : ''}`} onClick={() => setTab('computer')}>Desktop</button>
        <button className={`tab-btn ${tab === 'media' ? 'active' : ''}`} onClick={() => setTab('media')}>Media</button>
        <button className={`tab-btn ${tab === 'models' ? 'active' : ''}`} onClick={() => setTab('models')}>Models</button>
        <button
          className={`tab-btn ${tab === 'extensions' ? 'active' : ''}`}
          onClick={() => {
            setExtTab('plugins');
            setTab('extensions');
          }}
        >
          Marketplace
        </button>
        <button className={`tab-btn ${tab === 'terminal' ? 'active' : ''}`} onClick={() => setTab('terminal')}>Terminal</button>
        <button className={`tab-btn ${tab === 'diff' ? 'active' : ''}`} onClick={loadGitDiff}>Files</button>
        <button className={`tab-btn ${tab === 'settings' ? 'active' : ''}`} onClick={() => setTab('settings')}>Settings</button>
        <div style={{ marginLeft: 'auto' }} className="row">
          <button className="btn small" onClick={toggleMode}>Mode: {mode.toUpperCase()}</button>
          <button className="btn small" onClick={toggleAuto}>Auto-Approve: {autoApprove ? 'ON' : 'OFF'}</button>
        </div>
      </div>

      <div className="main-area">
        <div className="sidebar">
          <FileTree
            cwd={cwd}
            entries={entries}
            onSelectFile={openFile}
            onChangeCwd={async (p) => {
              await apiPost('/api/files/cwd', { path: p });
              await loadFiles();
            }}
            onRefresh={loadFiles}
          />
        </div>

        <div className="workspace">
          {tab === 'chat' && (
            <ChatPanel
              items={chatItems}
              preparing={preparing}
              streaming={streaming}
              pendingApproval={pendingApproval}
              onSend={sendMessage}
              onCancel={() => apiPost('/api/chat/cancel', {})}
              onClear={async () => {
                await apiPost('/api/chat/clear', {});
                setChatItems([]);
              }}
              onResolveApproval={async (id, approved, typed) => {
                await apiPost('/api/chat/approval', { request_id: id, approved, typed_confirmation: typed });
                setPendingApproval(null);
              }}
            />
          )}
          {tab === 'builder' && <ProjectBuilderPanel />}
          {tab === 'reviewer' && <PRReviewerPanel />}
          {tab === 'brain' && <KnowledgeBrainPanel />}
          {tab === 'multiagent' && <MultiAgentPanel />}
          {tab === 'computer' && <ComputerUsePanel />}
          {tab === 'diff' && <DiffViewer diffText={diffText} title={diffTitle} />}
          {tab === 'media' && <ImageStudio lastEvent={lastMediaEvent} />}
          {tab === 'models' && <ModelManager info={modelInfo} onRefresh={loadModels} />}
          {tab === 'terminal' && <TerminalPanel />}
          {tab === 'settings' && <SettingsPanel />}
          {tab === 'extensions' && (
            <ExtensionsPanel
              initialTab={extTab}
              appName={appName}
              onUseInChat={(prompt) => {
                setTab('chat');
                sendMessage(prompt);
              }}
            />
          )}
        </div>
      </div>

      <StatusBar
        mode={mode}
        activeModel={activeModel}
        cwd={cwd}
        connected={connected}
        gpuText={gpuText}
        metrics={metrics}
      />
    </div>
  );
}
