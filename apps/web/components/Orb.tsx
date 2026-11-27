'use client';
import { useMemo, useState } from 'react';
import type { LogEntry, VoiceStatus } from '@/lib/voice';
import { VOICE_START_TH } from '@/lib/voice';

const LABEL: Record<VoiceStatus, string> = {
  off: 'Nhấn để bắt đầu trò chuyện bằng giọng nói',
  connecting: 'Đang kết nối tới máy chủ AI…',
  listening: 'Đang lắng nghe… (dừng câu 0.5s sẽ tự động gửi)',
  recording: '🔴 Đang ghi âm… (Bấm nút bên dưới để gửi)',
  thinking: 'Đang suy nghĩ câu trả lời…',
  speaking: 'AI đang nói… (bạn có thể nói để ngắt lời)',
};

const COLOR: Record<VoiceStatus, string> = {
  off: 'bg-zinc-400 hover:bg-zinc-500',
  connecting: 'bg-amber-400',
  listening: 'bg-emerald-500',
  recording: 'bg-rose-500',
  thinking: 'bg-indigo-500',
  speaking: 'bg-fuchsia-500',
};

export default function Orb({
  status,
  level,
  micLabel,
  logs = [],
  onClick,
  onSendNow,
  onManualToggle,
  onClearLogs,
}: {
  status: VoiceStatus;
  level: number;
  micLabel?: string;
  logs?: LogEntry[];
  onClick: () => void;
  onSendNow?: () => void;
  onManualToggle?: () => void;
  onClearLogs?: () => void;
}) {
  const [showLogs, setShowLogs] = useState(false);
  const active = status !== 'off';
  const scale = 1 + Math.min(level * 3.5, 0.4);

  // Tính phần trăm âm lượng (ngưỡng nhạy maxRef = 0.040)
  const maxRef = 0.040;
  const volumePercent = Math.min(Math.max(Math.round((level / maxRef) * 100), 0), 100);
  const thresholdPercent = Math.round((VOICE_START_TH / maxRef) * 100);
  const isSpeaking = level >= VOICE_START_TH;

  // 12 vạch equalizer mô phỏng sóng âm
  const eqMultipliers = useMemo(() => [0.4, 0.7, 1.0, 1.4, 1.8, 2.0, 1.9, 1.5, 1.1, 0.8, 0.5, 0.3], []);

  return (
    <div className="flex flex-col items-center gap-3 w-full max-w-md">
      {/* Nút Orb trung tâm */}
      <button
        type="button"
        onClick={onClick}
        aria-label={active ? 'Dừng trò chuyện' : 'Bắt đầu trò chuyện'}
        className="relative grid h-24 w-24 place-items-center rounded-full focus:outline-none focus-visible:ring-4 ring-indigo-400 transition-transform active:scale-95"
      >
        {active && (
          <span
            className={`absolute inset-0 rounded-full opacity-35 ${COLOR[status]}`}
            style={{ animation: 'pulse-ring 1.6s ease-out infinite' }}
          />
        )}
        <span
          className={`relative grid h-20 w-20 place-items-center rounded-full text-white shadow-lg transition-transform duration-75 ${COLOR[status]} ${
            status === 'thinking' ? 'animate-pulse' : ''
          }`}
          style={{ transform: `scale(${status === 'listening' || status === 'recording' || status === 'speaking' ? scale : 1})` }}
        >
          <svg width="30" height="30" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
            {active ? (
              <rect x="6" y="6" width="12" height="12" rx="2" fill="currentColor" />
            ) : (
              <>
                <rect x="9" y="3" width="6" height="12" rx="3" />
                <path d="M5 11a7 7 0 0 0 14 0M12 18v3" />
              </>
            )}
          </svg>
        </span>
      </button>

      {/* Trạng thái chính */}
      <div className="text-sm font-medium text-zinc-700 dark:text-zinc-300 text-center" aria-live="polite">
        {LABEL[status]}
      </div>

      {/* Tên Micro thiết bị */}
      {active && micLabel && (
        <div className="text-xs text-zinc-400 dark:text-zinc-500 flex items-center gap-1.5 truncate max-w-xs">
          <span>🎤 Micro:</span>
          <span className="font-medium text-zinc-600 dark:text-zinc-300 truncate" title={micLabel}>
            {micLabel}
          </span>
          <span className="text-[10px] text-emerald-600 dark:text-emerald-400 bg-emerald-50 dark:bg-emerald-950/60 px-1.5 py-0.5 rounded font-mono">
            Gain x2.5
          </span>
        </div>
      )}

      {/* Thanh âm độ & Visualizer khi Micro đang hoạt động */}
      {active && (
        <div className="w-full space-y-2.5 rounded-2xl bg-zinc-50 p-3.5 border border-zinc-200 shadow-sm dark:bg-zinc-900 dark:border-zinc-800 transition-all">
          {/* Huy hiệu nhận diện tiếng nói & % volume */}
          <div className="flex items-center justify-between text-xs">
            <span className="flex items-center gap-1.5 font-medium">
              <span
                className={`h-2.5 w-2.5 rounded-full transition-colors ${
                  isSpeaking || status === 'recording'
                    ? 'bg-emerald-500 animate-ping'
                    : 'bg-zinc-300 dark:bg-zinc-600'
                }`}
              />
              <span
                className={
                  isSpeaking || status === 'recording'
                    ? 'text-emerald-600 dark:text-emerald-400 font-semibold'
                    : 'text-zinc-500'
                }
              >
                {status === 'recording'
                  ? 'Đang ghi âm thủ công…'
                  : isSpeaking
                  ? '🟢 Đang nói… (dừng câu tự động gửi)'
                  : '⚪ Đang chờ bạn nói'}
              </span>
            </span>
            <span className="text-zinc-500 font-mono text-xs font-semibold">{volumePercent}%</span>
          </div>

          {/* Equalizer bars (12 vạch âm thanh nhảy theo giọng nói) */}
          <div className="flex h-7 items-end justify-between gap-1 px-1">
            {eqMultipliers.map((m, i) => {
              const barHeight = Math.min(Math.max(Math.round(volumePercent * m), 8), 100);
              return (
                <div
                  key={i}
                  className={`w-1.5 rounded-full transition-all duration-75 ${
                    isSpeaking || status === 'recording'
                      ? 'bg-gradient-to-t from-emerald-500 to-teal-400'
                      : 'bg-zinc-300 dark:bg-zinc-700'
                  }`}
                  style={{ height: `${barHeight}%` }}
                />
              );
            })}
          </div>

          {/* Thanh mức âm lượng ngang kèm vạch ngưỡng nói */}
          <div className="relative h-2.5 w-full overflow-hidden rounded-full bg-zinc-200 dark:bg-zinc-800">
            <div
              className={`h-full transition-all duration-75 rounded-full ${
                isSpeaking || status === 'recording'
                  ? 'bg-gradient-to-r from-teal-400 to-emerald-500'
                  : 'bg-zinc-400 dark:bg-zinc-600'
              }`}
              style={{ width: `${volumePercent}%` }}
            />
            {/* Vạch ngưỡng tối thiểu để bắt đầu thu âm */}
            <div
              className="absolute top-0 bottom-0 w-1 bg-red-400"
              style={{ left: `${thresholdPercent}%` }}
              title={`Ngưỡng bắt đầu nói (${thresholdPercent}%)`}
            />
          </div>

          <div className="flex justify-between text-[10px] text-zinc-400 px-0.5">
            <span>Im lặng</span>
            <span className="text-red-500 font-medium">Ngưỡng bắt âm ({thresholdPercent}%)</span>
            <span>Nói lớn</span>
          </div>

          {/* Các nút điều khiển thủ công & gửi ngay */}
          <div className="grid grid-cols-2 gap-2 pt-1">
            {status === 'recording' ? (
              <button
                type="button"
                onClick={onManualToggle}
                className="w-full py-1.5 px-2 text-xs font-medium rounded-xl bg-rose-600 hover:bg-rose-700 text-white shadow-sm transition-all flex items-center justify-center gap-1.5 animate-pulse"
              >
                <span>⏹️ Dừng & Gửi ngay</span>
              </button>
            ) : (
              <button
                type="button"
                onClick={onManualToggle}
                className="w-full py-1.5 px-2 text-xs font-medium rounded-xl bg-zinc-200 hover:bg-zinc-300 text-zinc-800 dark:bg-zinc-800 dark:hover:bg-zinc-700 dark:text-zinc-200 transition-colors flex items-center justify-center gap-1.5"
              >
                <span>🎙️ Bấm giữ để nói</span>
              </button>
            )}

            <button
              type="button"
              onClick={onSendNow}
              disabled={status === 'thinking'}
              className="w-full py-1.5 px-2 text-xs font-medium rounded-xl bg-indigo-50 hover:bg-indigo-100 text-indigo-700 dark:bg-indigo-950/60 dark:hover:bg-indigo-900/60 dark:text-indigo-300 border border-indigo-200 dark:border-indigo-800 transition-colors flex items-center justify-center gap-1.5"
            >
              <span>🚀 Gửi câu hỏi</span>
            </button>
          </div>
        </div>
      )}

      {/* Drawer xem Live Log âm thanh để debug & kiểm tra */}
      <div className="w-full text-xs">
        <div className="flex items-center justify-between text-zinc-400 px-1 py-1">
          <button
            type="button"
            onClick={() => setShowLogs(!showLogs)}
            className="hover:text-zinc-600 dark:hover:text-zinc-200 transition-colors flex items-center gap-1 text-[11px]"
          >
            <span>{showLogs ? '▼ Thu gọn nhật ký mic' : '▶ 📋 Xem nhật ký mic & STT (Live Log)'}</span>
            {logs.length > 0 && (
              <span className="rounded-full bg-zinc-200 dark:bg-zinc-800 px-1.5 py-0.2 text-[10px] text-zinc-600 dark:text-zinc-300">
                {logs.length}
              </span>
            )}
          </button>
          {showLogs && logs.length > 0 && (
            <button
              type="button"
              onClick={onClearLogs}
              className="text-[10px] hover:text-red-500 transition-colors"
            >
              Xóa log
            </button>
          )}
        </div>

        {showLogs && (
          <div className="mt-1.5 max-h-40 overflow-y-auto rounded-xl bg-zinc-900 text-zinc-300 p-2.5 font-mono text-[11px] space-y-1 border border-zinc-800 shadow-inner">
            {logs.length === 0 ? (
              <div className="text-zinc-500 italic">Chưa có nhật ký âm thanh nào. Nhấn vào micro để bắt đầu.</div>
            ) : (
              logs.slice(-25).map((log) => (
                <div key={log.id} className="flex items-start gap-1.5 leading-relaxed">
                  <span className="text-zinc-500 text-[10px] shrink-0">[{log.time}]</span>
                  <span
                    className={
                      log.level === 'error'
                        ? 'text-red-400'
                        : log.level === 'warn'
                        ? 'text-amber-300'
                        : log.level === 'success'
                        ? 'text-emerald-400'
                        : 'text-zinc-300'
                    }
                  >
                    {log.text}
                  </span>
                </div>
              ))
            )}
          </div>
        )}
      </div>
    </div>
  );
}
