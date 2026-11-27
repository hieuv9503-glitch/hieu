'use client';
import { useState } from 'react';
import { api, setSession } from '@/lib/api';

export default function Login() {
  const [mode, setMode] = useState<'login' | 'register'>('login');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [err, setErr] = useState('');
  const [busy, setBusy] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true); setErr('');
    try {
      const d = await api(`/auth/${mode}`, { method: 'POST', json: { email, password } });
      setSession(d.token, d.user);
      window.location.href = '/';
    } catch (e: any) { setErr(e.message); } finally { setBusy(false); }
  }

  return (
    <main className="grid min-h-screen place-items-center p-4">
      <form onSubmit={submit} className="card w-full max-w-sm space-y-4">
        <h1 className="text-xl font-semibold">{mode === 'login' ? 'Đăng nhập' : 'Tạo tài khoản'}</h1>
        {mode === 'register' && <p className="text-xs text-zinc-500">Tài khoản đầu tiên của hệ thống sẽ là Admin.</p>}
        <input className="input" type="email" placeholder="Email" value={email} onChange={(e) => setEmail(e.target.value)} required />
        <input className="input" type="password" placeholder="Mật khẩu (tối thiểu 8 ký tự)" minLength={8} value={password} onChange={(e) => setPassword(e.target.value)} required />
        {err && <p role="alert" className="text-sm text-red-500">{err}</p>}
        <button className="btn btn-primary w-full" disabled={busy}>{busy ? 'Đang xử lý…' : mode === 'login' ? 'Đăng nhập' : 'Đăng ký'}</button>
        <button type="button" className="w-full text-sm text-zinc-500 underline" onClick={() => setMode(mode === 'login' ? 'register' : 'login')}>
          {mode === 'login' ? 'Chưa có tài khoản? Đăng ký' : 'Đã có tài khoản? Đăng nhập'}
        </button>
      </form>
    </main>
  );
}
