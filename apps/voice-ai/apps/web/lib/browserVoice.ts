import { WS, getToken } from './api';
import type { VoiceHandlers, VoiceStatus } from './voice';

/**
 * Chế độ giọng nói miễn phí: Chrome/Edge tự nhận diện giọng (Web Speech API) và tự đọc (speechSynthesis).
 * Máy chủ chỉ lo phần AI + tra cứu tài liệu, gửi chữ qua WebSocket.
 * Mặc định tạm dừng nghe khi AI đang nói để khỏi nghe lại chính giọng AI. Bật bargeIn khi dùng tai nghe.
 */
export class BrowserVoiceClient {
  private ws?: WebSocket;
  private rec?: any;
  private recRunning = false;
  private active = false;
  private status: VoiceStatus = 'off';
  private serverIdle = true;
  private pending = 0; // số câu đang chờ đọc
  private gen = 0;     // đổi mỗi lần ngắt, để bỏ qua sự kiện của câu cũ

  constructor(
    private h: VoiceHandlers,
    private opts: { conversationId?: string | null; language?: string; speed?: number; bargeIn?: boolean } = {},
  ) {}

  private set(s: VoiceStatus) {
    if (this.status === s) return;
    this.status = s;
    this.h.onStatus(s);
    this.syncRec();
  }

  async start() {
    const SR = (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition;
    if (!SR) throw new Error('Trình duyệt này không hỗ trợ nhận diện giọng nói. Hãy dùng Chrome hoặc Edge.');
    this.set('connecting');
    // xin quyền micro sớm để báo lỗi rõ ràng
    const s = await navigator.mediaDevices.getUserMedia({ audio: true });
    s.getTracks().forEach((t) => t.stop());
    this.active = true;

    this.ws = new WebSocket(`${WS}/ws/voice?token=${encodeURIComponent(getToken())}`);
    this.ws.onopen = () => {
      this.ws!.send(JSON.stringify({ type: 'config', conversation_id: this.opts.conversationId, language: this.opts.language }));
      this.set('listening');
    };
    this.ws.onmessage = (m) => this.onMessage(m);
    this.ws.onclose = () => { if (this.active) this.stop(); };
    this.ws.onerror = () => this.h.onEvent({ type: 'error', message: 'Mất kết nối tới máy chủ.' });
  }

  stop() {
    this.active = false;
    this.cancelSpeech();
    try { this.rec?.abort(); } catch {}
    this.recRunning = false;
    if (this.ws && this.ws.readyState <= 1) this.ws.close();
    this.set('off');
    this.h.onLevel(0);
  }

  interrupt() {
    this.cancelSpeech();
    this.ws?.send(JSON.stringify({ type: 'interrupt' }));
    this.serverIdle = true;
    this.set('listening');
  }

  sendText(text: string) {
    this.cancelSpeech();
    this.serverIdle = false;
    this.set('thinking');
    this.ws?.send(JSON.stringify({ type: 'text', text }));
  }

  private syncRec() {
    if (!this.active) return;
    const shouldListen = this.status === 'listening' || (this.opts.bargeIn && this.status !== 'connecting');
    if (shouldListen && !this.recRunning) setTimeout(() => this.startRec(), 300);
    else if (!shouldListen && this.recRunning) { try { this.rec?.stop(); } catch {} }
  }

  private startRec() {
    if (!this.active || this.recRunning) return;
    const shouldListen = this.status === 'listening' || this.opts.bargeIn;
    if (!shouldListen) return;
    const SR = (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition;
    const r = new SR();
    r.lang = this.opts.language === 'en' ? 'en-US' : 'vi-VN';
    r.continuous = true;
    r.interimResults = true;
    r.onstart = () => { this.recRunning = true; };
    r.onend = () => { this.recRunning = false; if (this.active) this.syncRec(); };
    r.onerror = (e: any) => {
      if (e.error === 'not-allowed' || e.error === 'service-not-allowed') {
        this.h.onEvent({ type: 'error', message: 'Chưa được cấp quyền micro.' });
        this.stop();
      } else if (e.error === 'network') {
        this.h.onEvent({ type: 'error', message: 'Nhận diện giọng nói cần kết nối Internet.' });
      }
    };
    r.onresult = (ev: any) => {
      let fin = '', interim = '';
      for (let i = ev.resultIndex; i < ev.results.length; i++) {
        const res = ev.results[i];
        if (res.isFinal) fin += res[0].transcript; else interim += res[0].transcript;
      }
      const busy = this.status === 'thinking' || this.status === 'speaking';
      if (busy && (fin + interim).trim() && this.opts.bargeIn) this.interrupt(); // nói chen để ngắt AI
      if (fin.trim()) this.sendText(fin.trim());
    };
    this.rec = r;
    try { r.start(); } catch { /* đã chạy */ }
  }

  private onMessage(m: MessageEvent) {
    if (typeof m.data !== 'string') return;
    const e = JSON.parse(m.data);
    if (e.type === 'status') {
      if (e.value === 'thinking') this.set('thinking');
      if (e.value === 'speaking') this.set('speaking');
      if (e.value === 'idle') { this.serverIdle = true; if (this.pending === 0) this.set('listening'); }
    } else if (e.type === 'tts_fallback') {
      this.speak(e.text);
    } else if (e.type === 'transcript') {
      // giọng đã được nhận diện ở trình duyệt, nhưng vẫn cần hiển thị vào khung chat
      this.h.onEvent(e);
    } else {
      this.h.onEvent(e);
    }
  }

  private speak(text: string) {
    if (typeof speechSynthesis === 'undefined') return;
    const g = this.gen;
    const u = new SpeechSynthesisUtterance(text);
    u.lang = this.opts.language === 'en' ? 'en-US' : 'vi-VN';
    const v = speechSynthesis.getVoices().find((x) => x.lang.toLowerCase().startsWith(u.lang.slice(0, 2).toLowerCase()));
    if (v) u.voice = v;
    u.rate = this.opts.speed || 1;
    const done = () => {
      if (g !== this.gen) return;
      this.pending = Math.max(0, this.pending - 1);
      if (this.pending === 0 && this.serverIdle) this.set('listening');
    };
    u.onend = done;
    u.onerror = done;
    this.pending++;
    this.set('speaking');
    speechSynthesis.speak(u);
  }

  private cancelSpeech() {
    this.gen++;
    this.pending = 0;
    if (typeof speechSynthesis !== 'undefined') speechSynthesis.cancel();
  }
}
