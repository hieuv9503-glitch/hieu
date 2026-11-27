'use client';
import { useCallback, useEffect, useRef, useState } from 'react';
import { api, getToken, getUser } from '@/lib/api';

type Doc = { id: string; title: string; source_type: string; status: string; error?: string; chunk_count: number; size: number };
const BADGE: Record<string, string> = {
  ready: 'bg-emerald-100 text-emerald-700 dark:bg-emerald-950 dark:text-emerald-300',
  processing: 'bg-amber-100 text-amber-700 dark:bg-amber-950 dark:text-amber-300',
  pending: 'bg-zinc-200 text-zinc-700 dark:bg-zinc-800 dark:text-zinc-300',
  failed: 'bg-red-100 text-red-700 dark:bg-red-950 dark:text-red-300',
};
const LABEL: Record<string, string> = { ready: 'Sẵn sàng', processing: 'Đang xử lý', pending: 'Chờ xử lý', failed: 'Lỗi' };

export default function Admin() {
  const [tab, setTab] = useState<'dash' | 'docs' | 'ai' | 'users'>('dash');
  const [ok, setOk] = useState(false);
  const [toast, setToast] = useState<{ t: string; err?: boolean } | null>(null);
  const notify = (t: string, err = false) => { setToast({ t, err }); setTimeout(() => setToast(null), 4000); };

  useEffect(() => {
    setOk(true);
  }, []);
  if (!ok) return null;

  const tabs = [['dash', 'Tổng quan'], ['docs', 'Kiến thức'], ['ai', 'Cấu hình AI'], ['users', 'Người dùng']] as const;
  return (
    <div className="mx-auto max-w-5xl p-4">
      <div className="mb-4 flex items-center justify-between">
        <h1 className="text-xl font-semibold">Quản trị</h1>
        <a className="btn btn-ghost" href="/">← Về chat</a>
      </div>
      <nav className="mb-4 flex gap-2 overflow-x-auto">
        {tabs.map(([k, l]) => <button key={k} className={`btn ${tab === k ? 'btn-primary' : 'btn-ghost'}`} onClick={() => setTab(k)}>{l}</button>)}
      </nav>
      {toast && <div role="status" className={`fixed bottom-4 right-4 z-50 rounded-xl px-4 py-2 text-sm text-white shadow-lg ${toast.err ? 'bg-red-600' : 'bg-emerald-600'}`}>{toast.t}</div>}
      {tab === 'dash' && <Dash />}
      {tab === 'docs' && <Docs notify={notify} />}
      {tab === 'ai' && <Profile notify={notify} />}
      {tab === 'users' && <Users notify={notify} />}
    </div>
  );
}

function Dash() {
  const [s, setS] = useState<any>(null);
  const [e, setE] = useState('');
  useEffect(() => { api('/admin/stats').then(setS).catch((x) => setE(x.message)); }, []);
  if (e) return <p className="text-red-500">{e}</p>;
  if (!s) return <p className="text-zinc-500">Đang tải…</p>;
  const items = [
    ['Người dùng', s.users],
    ['Tài liệu', s.documents],
    ['Cuộc trò chuyện', s.conversations],
    ['Tin nhắn', s.messages],
    ['LLM (GROQ)', s.llm_model],
    ['Whisper STT (GROQ)', s.whisper_model],
    ['Embedding chính', s.embedding_model],
    ['Embedding fallback', s.embedding_fallback_model],
    ['Token (ước tính)', s.tokens_estimated.toLocaleString()],
  ];
  return (
    <div className="grid grid-cols-2 gap-3 md:grid-cols-3">
      {items.map(([k, v]) => (
        <div key={k} className="card">
          <div className="text-xs text-zinc-500">{k}</div>
          <div className="mt-1 text-sm md:text-base font-semibold truncate" title={String(v)}>{v}</div>
        </div>
      ))}
    </div>
  );
}

function Docs({ notify }: { notify: (t: string, e?: boolean) => void }) {
  const [docs, setDocs] = useState<Doc[] | null>(null);
  const [q, setQ] = useState('');
  const [url, setUrl] = useState('');
  const [tt, setTt] = useState({ title: '', content: '' });
  const [view, setView] = useState<{ id: string; chunks: any[] } | null>(null);
  const [up, setUp] = useState(false);
  const file = useRef<HTMLInputElement>(null);

  const load = useCallback(() => api(`/documents?q=${encodeURIComponent(q)}`).then(setDocs).catch((e) => notify(e.message, true)), [q]);
  useEffect(() => { load(); }, [load]);
  useEffect(() => { // tự làm mới khi còn tài liệu đang xử lý
    if (!docs?.some((d) => d.status === 'pending' || d.status === 'processing')) return;
    const t = setInterval(load, 2500); return () => clearInterval(t);
  }, [docs, load]);

  async function upload(files: FileList | null) {
    if (!files?.length) return;
    setUp(true);
    for (const f of Array.from(files)) {
      const fd = new FormData(); fd.append('file', f);
      try { await api('/documents', { method: 'POST', body: fd }); notify(`Đã tải lên ${f.name}`); } catch (e: any) { notify(`${f.name}: ${e.message}`, true); }
    }
    setUp(false); if (file.current) file.current.value = ''; load();
  }
  const act = async (fn: () => Promise<any>, msg: string) => { try { await fn(); notify(msg); load(); } catch (e: any) { notify(e.message, true); } };

  return (
    <div className="space-y-4">
      <div className="grid gap-3 md:grid-cols-3">
        <div className="card space-y-2">
          <div className="text-sm font-medium">Tải file</div>
          <p className="text-xs text-zinc-500">PDF, DOCX, XLSX, TXT, CSV, MD, ảnh (OCR). Tối đa 25MB.</p>
          <input ref={file} type="file" multiple className="text-sm" onChange={(e) => upload(e.target.files)} disabled={up} />
          {up && <p className="text-xs text-zinc-500">Đang tải lên…</p>}
        </div>
        <div className="card space-y-2">
          <div className="text-sm font-medium">Nội dung từ URL</div>
          <input className="input" placeholder="https://…" value={url} onChange={(e) => setUrl(e.target.value)} />
          <button className="btn btn-primary" disabled={!url} onClick={() => act(async () => { await api('/documents/url', { method: 'POST', json: { url } }); setUrl(''); }, 'Đã thêm URL')}>Thêm</button>
        </div>
        <div className="card space-y-2">
          <div className="text-sm font-medium">Nhập văn bản</div>
          <input className="input" placeholder="Tiêu đề" value={tt.title} onChange={(e) => setTt({ ...tt, title: e.target.value })} />
          <textarea className="input" rows={2} placeholder="Nội dung" value={tt.content} onChange={(e) => setTt({ ...tt, content: e.target.value })} />
          <button className="btn btn-primary" disabled={!tt.title || !tt.content} onClick={() => act(async () => { await api('/documents/text', { method: 'POST', json: tt }); setTt({ title: '', content: '' }); }, 'Đã thêm văn bản')}>Thêm</button>
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-2">
        <input className="input flex-1" placeholder="Tìm tài liệu…" value={q} onChange={(e) => setQ(e.target.value)} />
        <button
          className="btn btn-ghost border border-zinc-200 dark:border-zinc-800"
          title="Quét và đồng bộ tài liệu từ thư mục /documents"
          onClick={() => act(async () => {
            const res = await api('/documents/sync', { method: 'POST' });
            notify(res.message);
          }, 'Đang đồng bộ thư mục documents...')}
        >
          🔄 Đồng bộ thư mục documents
        </button>
      </div>
      <div className="card overflow-x-auto p-0">
        <table className="w-full text-sm">
          <thead className="text-left text-xs text-zinc-500"><tr><th className="p-3">Tài liệu</th><th>Loại</th><th>Trạng thái</th><th>Đoạn</th><th /></tr></thead>
          <tbody>
            {docs === null && <tr><td className="p-3 text-zinc-500" colSpan={5}>Đang tải…</td></tr>}
            {docs?.length === 0 && <tr><td className="p-6 text-center text-zinc-500" colSpan={5}>Chưa có tài liệu. Hãy nạp tài liệu đầu tiên để AI có kiến thức riêng.</td></tr>}
            {docs?.map((d) => (
              <tr key={d.id} className="border-t border-zinc-200 dark:border-zinc-800">
                <td className="max-w-xs truncate p-3" title={d.title}>{d.title}{d.error && <div className="truncate text-xs text-red-500" title={d.error}>{d.error}</div>}</td>
                <td>{d.source_type}</td>
                <td><span className={`rounded-full px-2 py-0.5 text-xs ${BADGE[d.status]}`}>{LABEL[d.status]}</span></td>
                <td>{d.chunk_count}</td>
                <td className="space-x-1 whitespace-nowrap p-2 text-right">
                  <button className="btn btn-ghost" onClick={async () => setView({ id: d.id, chunks: await api(`/documents/${d.id}/chunks`) })}>Xem</button>
                  <button className="btn btn-ghost" onClick={() => act(() => api(`/documents/${d.id}/reprocess`, { method: 'POST' }), 'Đang xử lý lại')}>Xử lý lại</button>
                  <button className="btn btn-ghost" onClick={() => confirm('Xóa tài liệu và toàn bộ đoạn đã lập chỉ mục?') && act(() => api(`/documents/${d.id}`, { method: 'DELETE' }), 'Đã xóa')}>Xóa</button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {view && (
        <div className="fixed inset-0 z-40 grid place-items-center bg-black/50 p-4" onClick={() => setView(null)}>
          <div className="card max-h-[80vh] w-full max-w-2xl overflow-y-auto bg-white dark:bg-zinc-900" onClick={(e) => e.stopPropagation()}>
            <div className="mb-2 flex justify-between"><b>Nội dung đã ghi nhận ({view.chunks.length} đoạn)</b><button onClick={() => setView(null)}>✕</button></div>
            {view.chunks.map((c) => <pre key={c.idx} className="mb-2 whitespace-pre-wrap rounded-lg bg-zinc-100 p-2 text-xs dark:bg-zinc-800">#{c.idx} · ~{c.tokens} token{'\n'}{c.content}</pre>)}
          </div>
        </div>
      )}
    </div>
  );
}

function Profile({ notify }: { notify: (t: string, e?: boolean) => void }) {
  const [p, setP] = useState<any>(null);
  useEffect(() => { api('/admin/profile').then(setP).catch((e) => notify(e.message, true)); }, []);
  if (!p) return <p className="text-zinc-500">Đang tải…</p>;
  const f = (k: string, label: string, area = false) => (
    <label className="block text-sm"><span className="mb-1 block text-zinc-500">{label}</span>
      {area ? <textarea className="input" rows={3} value={p[k]} onChange={(e) => setP({ ...p, [k]: e.target.value })} />
        : <input className="input" value={p[k]} onChange={(e) => setP({ ...p, [k]: e.target.value })} />}
    </label>
  );
  return (
    <form className="card grid gap-3 md:grid-cols-2" onSubmit={async (e) => { e.preventDefault(); try { await api('/admin/profile', { method: 'PUT', json: p }); notify('Đã lưu cấu hình AI'); } catch (x: any) { notify(x.message, true); } }}>
      {f('name', 'Tên AI')}{f('role', 'Vai trò')}{f('personality', 'Tính cách', true)}{f('style', 'Phong cách giao tiếp', true)}
      {f('language', 'Ngôn ngữ')}
      <label className="block text-sm"><span className="mb-1 block text-zinc-500">Độ dài câu trả lời</span>
        <select className="input" value={p.verbosity} onChange={(e) => setP({ ...p, verbosity: e.target.value })}><option value="short">Ngắn</option><option value="medium">Vừa</option><option value="long">Chi tiết</option></select></label>
      {f('allowed_topics', 'Chủ đề được phép (để trống = tất cả)', true)}{f('blocked_topics', 'Chủ đề không được trả lời', true)}
      <div className="md:col-span-2">{f('system_prompt', 'System prompt bổ sung', true)}</div>
      {f('voice', 'Giọng đọc TTS (vd: vi-VN-HoaiMyNeural, vi-VN-NamMinhNeural, en-US-JennyNeural)')}
      <label className="block text-sm"><span className="mb-1 block text-zinc-500">Tốc độ nói: {p.speed}</span><input type="range" min="0.5" max="2" step="0.1" className="w-full" value={p.speed} onChange={(e) => setP({ ...p, speed: +e.target.value })} /></label>
      <label className="block text-sm"><span className="mb-1 block text-zinc-500">Độ sáng tạo (temperature): {p.temperature}</span><input type="range" min="0" max="1.5" step="0.1" className="w-full" value={p.temperature} onChange={(e) => setP({ ...p, temperature: +e.target.value })} /></label>
      <div className="md:col-span-2"><button className="btn btn-primary">Lưu</button></div>
    </form>
  );
}

function Users({ notify }: { notify: (t: string, e?: boolean) => void }) {
  const [u, setU] = useState<any[] | null>(null);
  const load = () => api('/admin/users').then(setU).catch((e) => notify(e.message, true));
  useEffect(() => { load(); }, []);
  const act = async (fn: () => Promise<any>, m: string) => { try { await fn(); notify(m); load(); } catch (e: any) { notify(e.message, true); } };
  if (!u) return <p className="text-zinc-500">Đang tải…</p>;
  return (
    <div className="card divide-y divide-zinc-200 p-0 dark:divide-zinc-800">
      {u.map((x) => (
        <div key={x.id} className="flex items-center justify-between gap-2 p-3 text-sm">
          <span className="truncate">{x.email} <span className="ml-2 rounded-full bg-zinc-200 px-2 py-0.5 text-xs dark:bg-zinc-800">{x.role}</span></span>
          <span className="space-x-1 whitespace-nowrap">
            <button className="btn btn-ghost" onClick={() => act(() => api(`/admin/users/${x.id}`, { method: 'PATCH', json: { role: x.role === 'admin' ? 'user' : 'admin' } }), 'Đã đổi quyền')}>Đổi quyền</button>
            <button className="btn btn-ghost" onClick={() => confirm(`Xóa ${x.email} và toàn bộ dữ liệu hội thoại?`) && act(() => api(`/admin/users/${x.id}`, { method: 'DELETE' }), 'Đã xóa người dùng')}>Xóa</button>
          </span>
        </div>
      ))}
    </div>
  );
}
