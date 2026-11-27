export const getApiUrl = () => {
  if (typeof window !== 'undefined') {
    // Khi chạy trên browser (ngrok, LAN IP hoặc localhost):
    // Luôn ưu tiên gọi qua proxy nội bộ cùng domain `/api_proxy`
    // để tránh triệt để lỗi Mixed Content (HTTPS sang HTTP) và CORS.
    return '/api_proxy';
  }
  return process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';
};

export const getWsUrl = () => {
  if (typeof window !== 'undefined') {
    const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    return `${proto}//${window.location.host}/ws`;
  }
  const base = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';
  return base.replace(/^http/, 'ws') + '/ws';
};

export const API = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';
export const WS = API.replace(/^http/, 'ws');

export const getToken = () => (typeof window === 'undefined' ? '' : localStorage.getItem('token') || '');
export const setSession = (token: string, user: any) => {
  localStorage.setItem('token', token);
  localStorage.setItem('user', JSON.stringify(user));
};
export const clearSession = () => { localStorage.removeItem('token'); localStorage.removeItem('user'); };
export const getUser = (): { id: string; email: string; role: string } | null => {
  try {
    const u = JSON.parse(localStorage.getItem('user') || 'null');
    if (u) return u;
  } catch {}
  return { id: 'admin', email: 'Admin', role: 'admin' };
};

export async function api<T = any>(path: string, opts: RequestInit & { json?: any } = {}): Promise<T> {
  const headers: Record<string, string> = {
    'ngrok-skip-browser-warning': '69420',
    ...(opts.headers as any),
  };
  const t = getToken();
  if (t) headers.Authorization = `Bearer ${t}`;
  let body = opts.body;
  if (opts.json !== undefined) {
    headers['Content-Type'] = 'application/json';
    body = JSON.stringify(opts.json);
  }
  const base = getApiUrl();
  const url = base.endsWith('/') || path.startsWith('/') ? `${base}${path}` : `${base}/${path}`;
  const r = await fetch(url, { ...opts, headers, body });
  if (r.status === 401 && typeof window !== 'undefined' && !path.startsWith('/auth/')) {
    clearSession();
    throw new Error('Phiên đăng nhập hết hạn');
  }
  if (!r.ok) {
    let msg = `Lỗi ${r.status}`;
    try { const d = await r.json(); msg = typeof d.detail === 'string' ? d.detail : JSON.stringify(d.detail); } catch {}
    throw new Error(msg);
  }
  return r.status === 204 ? (undefined as T) : r.json();
}

export async function streamChat(convId: string, text: string, onEvent: (e: any) => void) {
  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
    'ngrok-skip-browser-warning': '69420',
  };
  const t = getToken();
  if (t) headers.Authorization = `Bearer ${t}`;
  const base = getApiUrl();
  const r = await fetch(`${base}/chat/${convId}`, {
    method: 'POST',
    headers,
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

export async function fetchTTS(text: string, voice?: string, speed: number = 1.0): Promise<Blob> {
  const base = getApiUrl();
  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
    'ngrok-skip-browser-warning': '69420',
  };
  const t = getToken();
  if (t) headers.Authorization = `Bearer ${t}`;
  const r = await fetch(`${base}/tts`, {
    method: 'POST',
    headers,
    body: JSON.stringify({ text, voice, speed }),
  });
  if (!r.ok) {
    let msg = `Lỗi TTS ${r.status}`;
    try {
      const d = await r.json();
      msg = typeof d.detail === 'string' ? d.detail : JSON.stringify(d.detail);
    } catch {}
    throw new Error(msg);
  }
  return await r.blob();
}
