export const API = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';
export const WS = API.replace(/^http/, 'ws');

export const getToken = () => (typeof window === 'undefined' ? '' : localStorage.getItem('token') || '');
export const setSession = (token: string, user: any) => {
  localStorage.setItem('token', token);
  localStorage.setItem('user', JSON.stringify(user));
};
export const clearSession = () => { localStorage.removeItem('token'); localStorage.removeItem('user'); };
export const getUser = (): { id: string; email: string; role: string } | null => {
  try { return JSON.parse(localStorage.getItem('user') || 'null'); } catch { return null; }
};

export async function api<T = any>(path: string, opts: RequestInit & { json?: any } = {}): Promise<T> {
  const headers: Record<string, string> = { ...(opts.headers as any) };
  const t = getToken();
  if (t) headers.Authorization = `Bearer ${t}`;
  let body = opts.body;
  if (opts.json !== undefined) { headers['Content-Type'] = 'application/json'; body = JSON.stringify(opts.json); }
  const r = await fetch(API + path, { ...opts, headers, body });
  if (r.status === 401 && typeof window !== 'undefined' && !path.startsWith('/auth/')) {
    clearSession(); window.location.href = '/login'; throw new Error('Phiên đăng nhập hết hạn');
  }
  if (!r.ok) {
    let msg = `Lỗi ${r.status}`;
    try { const d = await r.json(); msg = typeof d.detail === 'string' ? d.detail : JSON.stringify(d.detail); } catch {}
    throw new Error(msg);
  }
  return r.status === 204 ? (undefined as T) : r.json();
}

export async function streamChat(convId: string, text: string, onEvent: (e: any) => void) {
  const r = await fetch(`${API}/chat/${convId}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${getToken()}` },
    body: JSON.stringify({ text }),
  });
  if (!r.ok || !r.body) throw new Error(`Lỗi ${r.status}`);
  const reader = r.body.getReader();
  const dec = new TextDecoder();
  let buf = '';
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    buf += dec.decode(value, { stream: true });
    const parts = buf.split('\n\n');
    buf = parts.pop() || '';
    for (const p of parts) if (p.startsWith('data: ')) onEvent(JSON.parse(p.slice(6)));
  }
}
