import React, { useState } from 'react';

interface FileTreeProps {
  cwd: string;
  entries: Array<{ path: string; name: string; type: string }>;
  onSelectFile: (path: string) => void;
  onChangeCwd: (path: string) => void;
  onRefresh: () => void;
}

export const FileTree: React.FC<FileTreeProps> = ({ cwd, entries, onSelectFile, onChangeCwd, onRefresh }) => {
  const [cwdInput, setCwdInput] = useState(cwd);

  return (
    <>
      <div style={{ fontSize: 12, fontWeight: 600, color: '#8b95ad' }}>PROJECT ROOT</div>
      <div className="row">
        <input
          style={{ flex: 1, fontSize: 11 }}
          value={cwdInput}
          onChange={(e) => setCwdInput(e.target.value)}
          onKeyDown={(e) => e.key === 'Enter' && onChangeCwd(cwdInput)}
        />
        <button className="btn small" onClick={() => onChangeCwd(cwdInput)}>Go</button>
        <button className="btn small" onClick={onRefresh}>↻</button>
      </div>
      <div style={{ marginTop: 4 }}>
        {entries.map((e) => (
          <div
            key={e.path}
            className="file-row"
            onClick={() => (e.type === 'file' ? onSelectFile(e.path) : undefined)}
            title={e.path}
          >
            {e.type === 'dir' ? '📁 ' : '📄 '}
            {e.path}
          </div>
        ))}
      </div>
    </>
  );
};
