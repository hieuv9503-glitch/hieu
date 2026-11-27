'use client';
import { useCallback, useEffect, useRef, useState } from 'react';
import Orb from '@/components/Orb';
import { api, clearSession, fetchTTS, getToken, getUser, streamChat } from '@/lib/api';
import { AudioOutputDeviceInfo, getAudioOutputDevices, LogEntry, playBlobAudio, VoiceClient, VoiceStatus } from '@/lib/voice';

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
  const [micLabel, setMicLabel] = useState('');
  const [logs, setLogs] = useState<LogEntry[]>([]);
  const [err, setErr] = useState('');
  const [notice, setNotice] = useState('');
  const [loading, setLoading] = useState(true);
  const [sidebar, setSidebar] = useState(false);
  const [busy, setBusy] = useState(false);
  const [outputDevices, setOutputDevices] = useState<AudioOutputDeviceInfo[]>([]);
  const [selectedSinkId, setSelectedSinkId] = useState<string>('');
  const [playingMsgId, setPlayingMsgId] = useState<number | null>(null);
  const voice = useRef<VoiceClient | null>(null);
  const cidRef = useRef<string | null>(null);
  const endRef = useRef<HTMLDivElement>(null);
  cidRef.current = cid;

  const loadConvs = useCallback(async () => setConvs(await api('/conversations')), []);

  useEffect(() => {
    setUser(getUser());
    loadConvs().catch((e) => setErr(e.message)).finally(() => setLoading(false));
    getAudioOutputDevices().then((devs) => {
      setOutputDevices(devs);
      if (devs.length > 0) setSelectedSinkId(devs[0].deviceId);
    });
    return () => voice.current?.stop();
  }, [loadConvs]);

  function handleDeviceChange(deviceId: string) {
    setSelectedSinkId(deviceId);
    voice.current?.setOutputDevice(deviceId);
  }

  async function speakMessage(idx: number, content: string) {
    if (playingMsgId === idx) {
      setPlayingMsgId(null);
      return;
    }
    setPlayingMsgId(idx);
    try {
      const blob = await fetchTTS(content);
      await playBlobAudio(blob, selectedSinkId);
    } catch (e: any) {
      setNotice(`Không thể phát âm thanh: ${e.message}`);
    } finally {
      setPlayingMsgId((cur) => (cur === idx ? null : cur));
    }
  }

  useEffect(() => { endRef.current?.scrollIntoView({ behavior: 'smooth' }); }, [msgs]);

  async function open(id: string) {
    voice.current?.stop(); setCid(id); setSidebar(false); setErr(''); setNotice('');
    try { setMsgs(await api(`/conversations/${id}/messages`)); } catch (e: any) { setErr(e.message); }
  }
  function newChat() { voice.current?.stop(); setCid(null); setMsgs([]); setSidebar(false); setNotice(''); }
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
    else if (e.type === 'notice') {
      setNotice(e.message);
      setTimeout(() => setNotice(''), 7000);
    }
    else if (e.type === 'error') setErr(e.message);
  }, [loadConvs]);

  async function toggleVoice() {
    setErr('');
    setNotice('');
    if (voice.current && status !== 'off') { voice.current.stop(); return; }
    voice.current = new VoiceClient(
      {
        onStatus: setStatus,
        onLevel: setLevel,
        onEvent,
        onLog: (l) => setLogs((prev) => [...prev.slice(-30), l]),
        onDeviceChange: (info) => setMicLabel(info.label),
      },
      { conversationId: cidRef.current, language: 'vi' }
    );
    if (selectedSinkId) {
      voice.current.setOutputDevice(selectedSinkId);
    }
    try { await voice.current.start(); }
    catch { setStatus('off'); setErr('Không truy cập được micro. Hãy cấp quyền micro cho trình duyệt (cần HTTPS hoặc localhost) hoặc dùng ô nhập văn bản bên dưới.'); }
  }

  function toggleManual() {
    if (!voice.current || status === 'off') {
      toggleVoice();
      return;
    }
    if (status === 'recording') {
      voice.current.stopManualRecord();
    } else {
      voice.current.startManualRecord();
    }
  }

  async function sendText(e: React.FormEvent) {
    e.preventDefault();
    const t = text.trim();
    if (!t || busy) return;
    setText(''); setErr(''); setNotice('');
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
          <div className="truncate text-zinc-500">{user?.email || 'Admin'}</div>
          <a className="btn btn-ghost block text-center" href="/admin">Quản trị</a>
          <button className="btn btn-ghost w-full" onClick={toggleTheme}>Sáng/Tối</button>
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
              <div className="pt-12 text-center text-zinc-500">
                <p className="text-lg font-medium text-zinc-800 dark:text-zinc-200">Xin chào 👋</p>
                <p className="mt-1 text-sm">Nhấn micro bên dưới và nói chuyện tự nhiên, hoặc bấm giữ để thu âm.</p>
              </div>
            )}
            {msgs.map((m, i) => (
              <div key={i} className={`flex ${m.role === 'user' ? 'justify-end' : ''}`}>
                <div className={`max-w-[85%] whitespace-pre-wrap rounded-2xl px-4 py-2.5 text-sm ${m.role === 'user' ? 'bg-indigo-600 text-white' : 'bg-zinc-100 dark:bg-zinc-800'}`}>
                  {m.content || <span className="animate-pulse text-zinc-400">…</span>}
                  {m.role === 'assistant' && !!m.content && (
                    <div className="mt-2 flex items-center justify-between border-t border-zinc-200/60 pt-2 text-xs text-zinc-500 dark:border-zinc-700/60">
                      <button
                        type="button"
                        onClick={() => speakMessage(i, m.content)}
                        className="inline-flex items-center gap-1.5 rounded-lg bg-zinc-200/80 px-2.5 py-1 text-xs font-medium text-zinc-700 hover:bg-zinc-300 dark:bg-zinc-700 dark:text-zinc-200 dark:hover:bg-zinc-600 transition-colors"
                        title="Phát giọng thuyết minh ra loa thiết bị"
                      >
                        {playingMsgId === i ? '⏹ Dừng đọc' : '🔊 Nghe thuyết minh'}
                      </button>
                    </div>
                  )}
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
          {err && <p role="alert" className="mx-auto mb-3 max-w-2xl rounded-lg bg-red-50 p-2.5 text-sm text-red-600 dark:bg-red-950 dark:text-red-300 border border-red-200 dark:border-red-900">{err}</p>}
          {notice && <p role="status" className="mx-auto mb-3 max-w-2xl rounded-lg bg-amber-50 p-2.5 text-sm text-amber-700 dark:bg-amber-950 dark:text-amber-300 border border-amber-200 dark:border-amber-900 flex items-center gap-2"><span>💡</span><span>{notice}</span></p>}
          
          {outputDevices.length > 1 && (
            <div className="mx-auto mb-2 flex max-w-2xl items-center justify-end gap-2 text-xs text-zinc-500">
              <label htmlFor="sink-select" className="flex items-center gap-1">
                <span>🔈 Thiết bị đầu ra (Loa):</span>
              </label>
              <select
                id="sink-select"
                className="rounded border border-zinc-300 bg-white px-2 py-0.5 text-xs text-zinc-700 dark:border-zinc-700 dark:bg-zinc-900 dark:text-zinc-300"
                value={selectedSinkId}
                onChange={(e) => handleDeviceChange(e.target.value)}
              >
                {outputDevices.map((d) => (
                  <option key={d.deviceId} value={d.deviceId}>{d.label}</option>
                ))}
              </select>
            </div>
          )}

          <div className="mx-auto flex max-w-2xl flex-col items-center gap-4">
            <Orb
              status={status}
              level={level}
              micLabel={micLabel}
              logs={logs}
              onClick={toggleVoice}
              onSendNow={() => voice.current?.sendNow()}
              onManualToggle={toggleManual}
              onClearLogs={() => setLogs([])}
            />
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
