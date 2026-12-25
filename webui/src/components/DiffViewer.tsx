import React from 'react';

export const DiffViewer: React.FC<{ diffText: string; title?: string }> = ({ diffText, title }) => {
  const lines = (diffText || '').split('\n');
  return (
    <div className="section-pad">
      {title && <strong>{title}</strong>}
      <pre style={{ margin: 0, maxHeight: '70vh', overflowY: 'auto' }}>
        {lines.map((line, i) => {
          let cls = '';
          if (line.startsWith('+') && !line.startsWith('+++')) cls = 'diff-add';
          else if (line.startsWith('-') && !line.startsWith('---')) cls = 'diff-del';
          else if (line.startsWith('@@')) cls = 'diff-hunk';
          return (
            <div key={i} className={cls}>
              {line}
            </div>
          );
        })}
      </pre>
    </div>
  );
};
