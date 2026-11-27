'use client';
import { useCallback, useEffect, useRef, useState } from 'react';
import Orb from '@/components/Orb';
import { API, api, clearSession, getToken, getUser, streamChat } from '@/lib/api';
import { BrowserVoiceClient } from '@/lib/browserVoice';
import { VoiceClient, VoiceStatus } from '@/lib/voice';

type Voice = { start(): Promise<void>; stop(): void; interrupt(): void; sendText(t: string): void };

type Cite = { n: number; title: string; snippet: string };
type Msg = { id?: string; role: 'user' | 'assistant'; content: string; citations?: Cite[] };
type Conv = { id: string; title: string };

export default function Chat() {
  const [user, setUser] = useState<ReturnType<typeof getUser>>(null);
  const [convs, setConvs] = useState<Conv[]>([]);
  const [cid, setCid] = useState<string | null>(null);
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [text, setText] = useState('');
  const [status, setStatus] = useState<VoiceStatus>('off');
  const [level, setLevel] = useState(0);
  const [err, setErr] = useState('');
  const [loading, setLoading] = useState(true);
  const [sidebar, setSidebar] = useState(false);
  const [busy, setBusy] = useState(false);
  const voice = useRef<Voice | null>(null);
  const [bargeIn, setBargeIn] = useState(false);
  const cidRef = useRef<string | null>(null);
  const endRef = useRef<HTMLDivElement>(null);
  cidRef.current = cid;

  const loadConvs = useCallback(async () => setConvs(await api('/conversations')), []);

  useEffect(() => {
    if (!getToken()) { window.location.href = '/login'; return; }
    setUser(getUser());
    loadConvs().catch((e) => setErr(e.message)).finally(() => setLoading(false));
    return () => voice.current?.stop();
  }, [loadConvs]);

  useEffect(() => { endRef.current?.scrollIntoView({ behavior: 'smooth' }); }, [msgs]);

  async function open(id: string) {
    voice.current?.stop(); setCid(id); setSidebar(false); setErr('');
    try { setMsgs(await api(`/conversations/${id}/messages`)); } catch (e: any) { setErr(e.message); }
  }
  function newChat() { voice.current?.stop(); setCid(null); setMsgs([]); setSidebar(false); }
  async function remove(id: string) {
    if (!confirm('Xóa cuộc trò chuyện này?')) return;
    await api(`/conversations/${id}`, { method: 'DELETE' });
    if (cid === id) newChat();
    loadConvs();
  }
  async function rename(c: Conv) {
    const title = prompt('Tên cuộc trò chuyện', c.title);
    if (title?.trim()) { await api(`/conversations/${c.id}`, { method: 'PATCH', json: { title } }); loadConvs(); }
  }

  // áp dụng sự kiện từ server (dùng chung cho voice và text)
  const onEvent = useCallback((e: any) => {
    if (e.type === 'transcript') setMsgs((m) => [...m, { role: 'user', content: e.text }, { role: 'assistant', content: '' }]);
    else if (e.type === 'token') setMsgs((m) => { const c = [...m]; const l = c[c.length - 1]; if (l?.role === 'assistant') c[c.length - 1] = { ...l, content: l.content + e.text }; return c; });
    else if (e.type === 'citations') setMsgs((m) => { const c = [...m]; const l = c[c.length - 1]; if (l?.role === 'assistant') c[c.length - 1] = { ...l, citations: e.items }; return c; });
    else if (e.type === 'conversation') setCid(e.id);
    else if (e.type === 'title' || e.type === 'done') loadConvs();
    else if (e.type === 'error') setErr(e.message);
  }, [loadConvs]);

  async function toggleVoice() {
    setErr('');
    if (voice.current && status !== 'off') {
      // đang nói/suy nghĩ: bấm để ngắt AI; đang nghe: bấm để dừng hẳn
      if (status === 'speaking' || status === 'thinking') voice.current.interrupt(); else voice.current.stop();
      return;
    }
    let useServerAudio = false; // chỉ openai mới nghe/nói ở máy chủ; còn lại dùng giọng của trình duyệt
    try { useServerAudio = (await (await fetch(`${API}/health`)).json()).provider === 'openai'; } catch {}
    const handlers = { onStatus: setStatus, onLevel: setLevel, onEvent };
    voice.current = useServerAudio
      ? new VoiceClient(handlers, { conversationId: cidRef.current, language: 'vi' })
      : new BrowserVoiceClient(handlers, { conversationId: cidRef.current, language: 'vi', bargeIn });
    try { await voice.current.start(); }
    catch (e: any) { setStatus('off'); setErr(e?.message?.includes('hỗ trợ') ? e.message : 'Không truy cập được micro. Hãy cấp quyền micro cho trình duyệt (cần HTTPS hoặc localhost) hoặc dùng ô nhập văn bản bên dưới.'); }
  }

  async function sendText(e: React.FormEvent) {
    e.preventDefault();
    const t = text.trim();
    if (!t || busy) return;
    setText(''); setErr('');
    if (voice.current && status !== 'off') { voice.current.sendText(t); return; }
    setBusy(true);
    let id = cid;
    try {
      if (!id) { id = (await api('/conversations', { method: 'POST' })).id; setCid(id); }
      setMsgs((m) => [...m, { role: 'user', content: t }, { role: 'assistant', content: '' }]);
      await streamChat(id!, t, onEvent);
    } catch (e: any) { setErr(e.message); } finally { setBusy(false); }
  }

  function toggleTheme() {
    const d = document.documentElement.classList.toggle('dark');
    localStorage.theme = d ? 'dark' : 'light';
  }

  return (
    <div className="flex h-screen">
      <aside className={`${sidebar ? 'flex' : 'hidden'} fixed inset-y-0 left-0 z-20 w-72 flex-col border-r border-zinc-200 bg-white p-3 dark:border-zinc-800 dark:bg-zinc-950 md:static md:flex`}>
        <button className="btn btn-primary mb-3" onClick={newChat}>+ Cuộc trò chuyện mới</button>
        <div className="flex-1 space-y-1 overflow-y-auto">
          {loading && <p className="p-2 text-sm text-zinc-500">Đang tải…</p>}
          {!loading && !convs.length && <p className="p-2 text-sm text-zinc-500">Chưa có cuộc trò chuyện nào.</p>}
          {convs.map((c) => (
            <div key={c.id} className={`group flex items-center rounded-lg px-2 py-1.5 text-sm ${c.id === cid ? 'bg-zinc-100 dark:bg-zinc-800' : 'hover:bg-zinc-50 dark:hover:bg-zinc-900'}`}>
              <button className="flex-1 truncate text-left" onClick={() => open(c.id)}>{c.title}</button>
              <button className="px-1 opacity-0 group-hover:opacity-100" title="Đổi tên" onClick={() => rename(c)}>✎</button>
              <button className="px-1 opacity-0 group-hover:opacity-100" title="Xóa" onClick={() => remove(c.id)}>🗑</button>
            </div>
          ))}
        </div>
        <div className="mt-3 space-y-2 border-t border-zinc-200 pt-3 text-sm dark:border-zinc-800">
          <div className="truncate text-zinc-500">{user?.email}</div>
          {user?.role === 'admin' && <a className="btn btn-ghost block text-center" href="/admin">Quản trị</a>}
          <div className="flex gap-2">
            <button className="btn btn-ghost flex-1" onClick={toggleTheme}>Sáng/Tối</button>
            <button className="btn btn-ghost flex-1" onClick={() => { clearSession(); window.location.href = '/login'; }}>Thoát</button>
          </div>
        </div>
      </aside>

      <main className="flex min-w-0 flex-1 flex-col">
        <header className="flex items-center gap-2 border-b border-zinc-200 p-3 dark:border-zinc-800 md:hidden">
          <button className="btn btn-ghost" onClick={() => setSidebar(!sidebar)}>☰</button>
          <span className="font-medium">Voice AI</span>
        </header>

        <div className="flex-1 overflow-y-auto px-4 py-6">
          <div className="mx-auto max-w-2xl space-y-4">
            {!msgs.length && (
              <div className="pt-16 text-center text-zinc-500">
                <p className="text-lg font-medium text-zinc-800 dark:text-zinc-200">Xin chào 👋</p>
                <p className="mt-1 text-sm">Nhấn micro bên dưới và nói chuyện tự nhiên, hoặc gõ câu hỏi.</p>
              </div>
            )}
            {msgs.map((m, i) => (
              <div key={i} className={`flex ${m.role === 'user' ? 'justify-end' : ''}`}>
                <div className={`max-w-[85%] whitespace-pre-wrap rounded-2xl px-4 py-2.5 text-sm ${m.role === 'user' ? 'bg-indigo-600 text-white' : 'bg-zinc-100 dark:bg-zinc-800'}`}>
                  {m.content || <span className="animate-pulse text-zinc-400">…</span>}
                  {!!m.citations?.length && (
                    <details className="mt-2 text-xs opacity-80">
                      <summary className="cursor-pointer">Nguồn ({m.citations.length})</summary>
                      <ul className="mt-1 space-y-1">{m.citations.map((c) => <li key={c.n}>[{c.n}] <b>{c.title}</b>: {c.snippet}…</li>)}</ul>
                    </details>
                  )}
                </div>
              </div>
            ))}
            <div ref={endRef} />
          </div>
        </div>

        <div className="border-t border-zinc-200 p-4 dark:border-zinc-800">
          {err && <p role="alert" className="mx-auto mb-3 max-w-2xl rounded-lg bg-red-50 p-2 text-sm text-red-600 dark:bg-red-950 dark:text-red-300">{err}</p>}
          <div className="mx-auto flex max-w-2xl flex-col items-center gap-4">
            <Orb status={status} level={level} onClick={toggleVoice} />
            <label className="flex items-center gap-2 text-xs text-zinc-500">
              <input type="checkbox" checked={bargeIn} disabled={status !== 'off'} onChange={(e) => setBargeIn(e.target.checked)} />
              Tôi đang dùng tai nghe (cho phép nói chen để ngắt AI)
            </label>
            <form onSubmit={sendText} className="flex w-full gap-2">
              <input className="input" placeholder="Hoặc nhập câu hỏi…" value={text} onChange={(e) => setText(e.target.value)} maxLength={4000} />
              <button className="btn btn-primary" disabled={busy || !text.trim()}>Gửi</button>
            </form>
          </div>
        </div>
      </main>
    </div>
  );
}
