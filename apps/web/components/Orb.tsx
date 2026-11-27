'use client';
import type { VoiceStatus } from '@/lib/voice';

const LABEL: Record<VoiceStatus, string> = {
  off: 'Nhấn để bắt đầu', connecting: 'Đang kết nối…', listening: 'Đang nghe…',
  thinking: 'Đang suy nghĩ…', speaking: 'Đang trả lời…',
};
const COLOR: Record<VoiceStatus, string> = {
  off: 'bg-zinc-400', connecting: 'bg-amber-400', listening: 'bg-emerald-500',
  thinking: 'bg-indigo-500', speaking: 'bg-fuchsia-500',
};

export default function Orb({ status, level, onClick }: { status: VoiceStatus; level: number; onClick: () => void }) {
  const scale = 1 + Math.min(level * 6, 0.45);
  const active = status !== 'off';
  return (
    <div className="flex flex-col items-center gap-3">
      <button onClick={onClick} aria-label={active ? 'Dừng' : 'Bắt đầu nói chuyện'}
        className="relative grid h-24 w-24 place-items-center rounded-full focus:outline-none focus-visible:ring-4 ring-indigo-400">
        {active && <span className={`absolute inset-0 rounded-full opacity-40 ${COLOR[status]}`}
          style={{ animation: 'pulse-ring 1.6s ease-out infinite' }} />}
        <span className={`relative grid h-20 w-20 place-items-center rounded-full text-white shadow-lg transition-all duration-100 ${COLOR[status]} ${status === 'thinking' ? 'animate-pulse' : ''}`}
          style={{ transform: `scale(${status === 'listening' || status === 'speaking' ? scale : 1})` }}>
          <svg width="30" height="30" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
            {active ? <rect x="6" y="6" width="12" height="12" rx="2" /> : (<><rect x="9" y="3" width="6" height="12" rx="3" /><path d="M5 11a7 7 0 0 0 14 0M12 18v3" /></>)}
          </svg>
        </span>
      </button>
      <div className="text-sm text-zinc-500" aria-live="polite">{LABEL[status]}</div>
    </div>
  );
}
