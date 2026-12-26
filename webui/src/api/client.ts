const API = '';

export async function apiGet<T>(path: string): Promise<T> {
  const res = await fetch(`${API}${path}`);
  if (!res.ok) throw new Error(await res.text());
  return res.json();
}

export async function apiPost<T>(path: string, body: unknown): Promise<T> {
  const res = await fetch(`${API}${path}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  if (!res.ok) throw new Error(await res.text());
  return res.json();
}

export async function apiDelete<T>(path: string): Promise<T> {
  const res = await fetch(`${API}${path}`, { method: 'DELETE' });
  if (!res.ok) throw new Error(await res.text());
  return res.json();
}

export async function apiUpload(file: File): Promise<{ path: string; filename: string }> {
  const form = new FormData();
  form.append('file', file);
  const res = await fetch(`${API}/api/media/upload`, { method: 'POST', body: form });
  if (!res.ok) throw new Error(await res.text());
  return res.json();
}

export async function apiUploadSkill(
  file: File,
  name = '',
  scope = 'personal',
): Promise<{ ok: boolean; skill: Record<string, any> }> {
  const form = new FormData();
  form.append('file', file);
  form.append('name', name);
  form.append('scope', scope);
  const res = await fetch(`${API}/api/skills/import/upload`, { method: 'POST', body: form });
  if (!res.ok) throw new Error(await res.text());
  return res.json();
}
