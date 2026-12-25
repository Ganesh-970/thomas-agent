import React, { useEffect, useRef, useState } from 'react';
import { apiGet, apiPost, apiUpload } from '../api/client';

export const ImageStudio: React.FC<{ lastEvent: any }> = ({ lastEvent }) => {
  const [tab, setTab] = useState<'generate' | 'edit' | 'inpaint'>('generate');
  const [prompt, setPrompt] = useState('');
  const [model, setModel] = useState('flux2-klein-4b');
  const [quality, setQuality] = useState<'draft' | 'hq'>('draft');
  const [width, setWidth] = useState(1024);
  const [height, setHeight] = useState(1024);
  const [batch, setBatch] = useState(1);
  const [guidance, setGuidance] = useState(1.5);
  const [outputPath, setOutputPath] = useState('');
  const [uploadedPaths, setUploadedPaths] = useState<string[]>([]);
  const [status, setStatus] = useState('');
  const [gallery, setGallery] = useState<any[]>([]);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const [drawing, setDrawing] = useState(false);

  const loadGallery = async () => {
    const res = await apiGet<{ items: any[] }>('/api/media/gallery');
    setGallery(res.items || []);
  };

  useEffect(() => {
    loadGallery();
  }, []);

  useEffect(() => {
    if (!lastEvent) return;
    if (lastEvent.kind === 'gpu_swap_status') {
      setStatus(`GPU Swap: ${lastEvent.data.phase} ${lastEvent.data.reason || ''}`);
    } else if (lastEvent.kind === 'image_done') {
      setStatus(`Done in ${lastEvent.data.elapsed_s}s (seed=${lastEvent.data.seed})`);
      loadGallery();
    } else if (lastEvent.kind === 'error' && lastEvent.data.source === 'media') {
      setStatus(`Error: ${lastEvent.data.error}`);
    }
  }, [lastEvent]);

  const handleUpload = async (files: FileList | null) => {
    if (!files) return;
    const out: string[] = [];
    for (const f of Array.from(files).slice(0, 4)) {
      const up = await apiUpload(f);
      out.push(up.path);
    }
    setUploadedPaths(out);
  };

  const runGenerate = async () => {
    setStatus('Starting generation (Safe GPU Swap)...');
    await apiPost('/api/media/generate', {
      prompt,
      model,
      quality,
      width,
      height,
      batch_count: batch,
    });
  };

  const runEdit = async () => {
    if (uploadedPaths.length === 0) return setStatus('Upload 1-4 reference images first.');
    setStatus('Starting local edit / composition...');
    await apiPost('/api/media/edit', {
      prompt,
      images: uploadedPaths,
      guidance_scale: guidance,
      quality,
      output_path: outputPath.trim() || null,
    });
  };

  const runInpaint = async () => {
    if (!uploadedPaths[0] || !canvasRef.current) return setStatus('Upload a base image and paint a mask.');
    const blob = await new Promise<Blob | null>((resolve) => canvasRef.current!.toBlob(resolve, 'image/png'));
    if (!blob) return;
    const maskFile = new File([blob], 'mask.png', { type: 'image/png' });
    const up = await apiUpload(maskFile);
    setStatus('Starting local mask inpainting...');
    await apiPost('/api/media/inpaint', {
      prompt,
      image: uploadedPaths[0],
      mask: up.path,
      quality,
    });
  };

  return (
    <div className="section-pad">
      <div className="row">
        <button className={`tab-btn ${tab === 'generate' ? 'active' : ''}`} onClick={() => setTab('generate')}>Generate</button>
        <button className={`tab-btn ${tab === 'edit' ? 'active' : ''}`} onClick={() => setTab('edit')}>Edit / Compose (1–4 refs)</button>
        <button className={`tab-btn ${tab === 'inpaint' ? 'active' : ''}`} onClick={() => setTab('inpaint')}>Inpaint Mask</button>
        <span style={{ fontSize: 12, color: '#8b95ad' }}>{status}</span>
      </div>

      <textarea
        rows={3}
        value={prompt}
        onChange={(e) => setPrompt(e.target.value)}
        placeholder={
          tab === 'generate'
            ? 'a cat wearing a spacesuit on Mars'
            : tab === 'edit'
            ? 'put the person from image 1 into the scene from image 2, matching lighting'
            : 'replace masked area with a wooden table'
        }
      />

      <div className="row">
        <select value={quality} onChange={(e) => setQuality(e.target.value as 'draft' | 'hq')}>
          <option value="draft">Draft (fast)</option>
          <option value="hq">HQ (higher steps)</option>
        </select>

        {tab === 'generate' && (
          <>
            <select value={model} onChange={(e) => setModel(e.target.value)}>
              <option value="flux2-klein-4b">FLUX.2 Klein 4B (default fast)</option>
              <option value="flux2-klein-9b">FLUX.2 Klein 9B</option>
              <option value="flux1-dev">FLUX.1 [dev]</option>
            </select>
            <input type="number" style={{ width: 78 }} value={width} onChange={(e) => setWidth(Number(e.target.value))} />
            <span>×</span>
            <input type="number" style={{ width: 78 }} value={height} onChange={(e) => setHeight(Number(e.target.value))} />
            <label style={{ fontSize: 12 }}>Batch:</label>
            <input type="number" min={1} max={8} style={{ width: 58 }} value={batch} onChange={(e) => setBatch(Number(e.target.value))} />
            <button className="btn primary" onClick={runGenerate}>Generate</button>
          </>
        )}

        {tab !== 'generate' && (
          <>
            <input type="file" multiple={tab === 'edit'} accept="image/png,image/jpeg,image/webp" onChange={(e) => handleUpload(e.target.files)} />
            <label style={{ fontSize: 12 }}>Guidance:</label>
            <input type="number" step={0.1} style={{ width: 68 }} value={guidance} onChange={(e) => setGuidance(Number(e.target.value))} />
            {tab === 'edit' ? (
              <button className="btn primary" onClick={runEdit}>Run Edit</button>
            ) : (
              <button className="btn primary" onClick={runInpaint}>Run Inpaint</button>
            )}
          </>
        )}
      </div>

      {tab === 'edit' && (
        <input
          placeholder="Optional save path or folder (e.g. C:\\Users\\you\\Downloads\\edited_1.jpg)"
          value={outputPath}
          onChange={(e) => setOutputPath(e.target.value)}
        />
      )}

      {uploadedPaths.length > 0 && (
        <div style={{ fontSize: 11, color: '#8b95ad' }}>Local inputs: {uploadedPaths.join(', ')}</div>
      )}

      {tab === 'inpaint' && (
        <div className="row">
          <canvas
            ref={canvasRef}
            width={320}
            height={320}
            style={{ background: '#000', border: '1px solid #2a3142', borderRadius: 6, cursor: 'crosshair' }}
            onMouseDown={() => setDrawing(true)}
            onMouseUp={() => setDrawing(false)}
            onMouseLeave={() => setDrawing(false)}
            onMouseMove={(e) => {
              if (!drawing || !canvasRef.current) return;
              const rect = canvasRef.current.getBoundingClientRect();
              const ctx = canvasRef.current.getContext('2d')!;
              ctx.fillStyle = '#fff';
              ctx.beginPath();
              ctx.arc(e.clientX - rect.left, e.clientY - rect.top, 14, 0, Math.PI * 2);
              ctx.fill();
            }}
          />
          <button
            className="btn small"
            onClick={() => {
              const ctx = canvasRef.current?.getContext('2d');
              if (ctx && canvasRef.current) {
                ctx.fillStyle = '#000';
                ctx.fillRect(0, 0, canvasRef.current.width, canvasRef.current.height);
              }
            }}
          >
            Clear Mask
          </button>
        </div>
      )}

      <div className="gallery-grid">
        {gallery.map((g) => (
          <div key={g.filename} className="gallery-item">
            <img src={`/media/${g.filename}`} alt={g.prompt || g.filename} />
            <div className="gallery-meta">
              <div>{g.prompt || g.filename}</div>
              <div>{g.model || ''} · seed {g.seed ?? '—'} · {g.elapsed_s ? `${g.elapsed_s}s` : ''}</div>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
};
