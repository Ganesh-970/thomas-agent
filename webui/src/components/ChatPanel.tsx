import React, { useState } from 'react';
import { ApprovalBanner } from './ApprovalBanner';
import { RedMascot } from './RedMascot';

export interface ChatItem {
  id: string;
  role: 'user' | 'assistant' | 'tool' | 'error' | 'status';
  text: string;
  meta?: string;
}

interface ChatPanelProps {
  items: ChatItem[];
  preparing: boolean;
  streaming: boolean;
  pendingApproval: Record<string, any> | null;
  onSend: (text: string) => void;
  onCancel: () => void;
  onClear: () => void;
  onResolveApproval: (id: string, approved: boolean, typed?: string) => void;
}

export const ChatPanel: React.FC<ChatPanelProps> = ({
  items,
  preparing,
  streaming,
  pendingApproval,
  onSend,
  onCancel,
  onClear,
  onResolveApproval,
}) => {
  const [text, setText] = useState('');

  const submit = () => {
    const trimmed = text.trim();
    if (!trimmed) return;
    setText('');
    onSend(trimmed);
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', height: '100%' }}>
      <div className="chat-log">
        {items.length === 0 && (
          <div style={{ color: '#8b95ad', fontSize: 13 }}>
            LocalAgent is running 100% offline against <code>http://127.0.0.1:8090/v1</code>. Zero cloud calls, zero refusal layer.
          </div>
        )}
        {items.map((item) =>
          item.role === 'tool' ? (
            <div key={item.id} className="tool-card">
              {item.text}
            </div>
          ) : (
            <div key={item.id} className={`msg ${item.role}`}>
              {item.text}
              {item.meta && <div style={{ fontSize: 11, color: '#8b95ad', marginTop: 4 }}>{item.meta}</div>}
            </div>
          )
        )}
        {preparing && (
          <div className="loader-card">
            <div className="row" style={{ gap: 10 }}>
              <RedMascot active={true} />
              <strong style={{ color: '#ff8a7a', fontSize: 13 }}>Thinking & working on task…</strong>
              <span style={{ fontSize: 11, color: '#8b95ad' }}>Esc / Stop to cancel</span>
            </div>
            <div className="loader-track"><div className="loader-bar" /></div>
          </div>
        )}
      </div>

      {pendingApproval && <ApprovalBanner req={pendingApproval} onResolve={onResolveApproval} />}

      <div className="chat-composer">
        <textarea
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && !e.shiftKey) {
              e.preventDefault();
              submit();
            }
          }}
          placeholder="Ask anything, refactor code, or run local shell/git commands…"
        />
        <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
          {streaming ? (
            <button className="btn danger" onClick={onCancel}>Stop</button>
          ) : (
            <button className="btn primary" onClick={submit}>Send</button>
          )}
          <button className="btn small" onClick={onClear}>Clear</button>
        </div>
      </div>
    </div>
  );
};
