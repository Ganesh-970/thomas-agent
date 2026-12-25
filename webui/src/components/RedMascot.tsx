import React, { useState } from 'react';

export const RedMascot: React.FC<{ active: boolean; error?: boolean }> = ({ active, error }) => {
  const [waving, setWaving] = useState(false);

  const handleClick = () => {
    setWaving(true);
    window.setTimeout(() => setWaving(false), 900);
  };

  return (
    <svg
      className={`red-mascot ${active || waving ? 'jumping' : 'idle'} ${error ? 'error' : ''}`}
      width="30"
      height="26"
      viewBox="0 0 15 13"
      fill="none"
      aria-label="LocalAgent mascot"
      role="button"
      style={{ cursor: 'pointer' }}
      onClick={handleClick}
    >
      {/* Cute original coral-red terminal critter with antennae */}
      <rect x="4" y="0.5" width="1.6" height="1.8" rx="0.4" fill="#ff7262" />
      <rect x="9.4" y="0.5" width="1.6" height="1.8" rx="0.4" fill="#ff7262" />
      <rect x="2.5" y="2" width="10" height="7" rx="1.2" fill="#ff5555" />
      <rect x="1.5" y="4" width="12" height="4" rx="0.6" fill="#ff5555" />
      <rect x="4.5" y="4.5" width="1.7" height="1.9" fill="#11131a" />
      <rect x="8.8" y="4.5" width="1.7" height="1.9" fill="#11131a" />
      <rect x="3" y="9" width="1.8" height="2.4" fill="#e0483e" />
      <rect x="5.5" y="9" width="1.5" height="2" fill="#e0483e" />
      <rect x="8" y="9" width="1.5" height="2" fill="#e0483e" />
      <rect x="10.2" y="9" width="1.8" height="2.4" fill="#e0483e" />
    </svg>
  );
};
