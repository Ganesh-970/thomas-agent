import React, { useState } from 'react';

interface ApprovalProps {
  req: Record<string, any>;
  onResolve: (id: string, approved: boolean, typed?: string) => void;
}

export const ApprovalBanner: React.FC<ApprovalProps> = ({ req, onResolve }) => {
  const [typed, setTyped] = useState('');
  const destructive = Boolean(req.destructive);

  return (
    <div className={`approval-card ${destructive ? 'destructive' : ''}`}>
      <div className="row" style={{ justifyContent: 'space-between' }}>
        <strong>{destructive ? 'DESTRUCTIVE ACTION' : 'Approval Required'} — {req.tool_name}</strong>
        <span className="badge plan">{req.preview_kind}</span>
      </div>
      <div style={{ margin: '6px 0', fontSize: 13 }}>{req.summary}</div>
      {req.symlink_notice && <div style={{ color: '#f6b93b', fontSize: 12 }}>{req.symlink_notice}</div>}
      {req.outside_root && <div style={{ color: '#f05a5a', fontSize: 12 }}>Target path is outside active project root.</div>}
      <pre style={{ maxHeight: 240, overflowY: 'auto' }}>{String(req.preview || '')}</pre>
      <div className="row">
        {destructive && (
          <input
            placeholder={`Type ${req.confirm_phrase || 'CONFIRM'}`}
            value={typed}
            onChange={(e) => setTyped(e.target.value)}
          />
        )}
        <button
          className={`btn ${destructive ? 'danger' : 'primary'}`}
          onClick={() => onResolve(req.id, true, typed)}
        >
          Approve
        </button>
        <button className="btn" onClick={() => onResolve(req.id, false)}>
          Deny
        </button>
      </div>
    </div>
  );
};
