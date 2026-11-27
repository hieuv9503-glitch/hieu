import { WS, getToken } from './api';

export type VoiceStatus = 'off' | 'connecting' | 'listening' | 'thinking' | 'speaking';

export interface VoiceHandlers {
  onStatus(s: VoiceStatus): void;
  onLevel(rms: number): void;
  onEvent(e: any): void; // transcript | token | citations | conversation | title | done | error
}

const START_TH = 0.035;   // ngưỡng bắt đầu nói
const BARGE_TH = 0.06;    // ngưỡng ngắt lời AI (cao hơn để tránh vọng loa)
const SILENCE_MS = 900;   // im lặng bao lâu thì coi là hết câu
const MIN_MS = 450;       // bỏ qua tiếng động quá ngắn

export class VoiceClient {
  private ws?: WebSocket;
  private stream?: MediaStream;
  private ctx?: AudioContext;
  private analyser?: AnalyserNode;
  private rec?: MediaRecorder;
  private chunks: Blob[] = [];
  private timer?: number;
  private recStart = 0;
  private lastVoice = 0;
  private recording = false;
  private status: VoiceStatus = 'off';
  private queue: Blob[] = [];
  private player?: HTMLAudioElement;
  private playing = false;
  private serverIdle = true;
  private mime = '';

  constructor(private h: VoiceHandlers, private opts: { conversationId?: string | null; speed?: number; voice?: string; language?: string } = {}) {}

  private set(s: VoiceStatus) { if (this.status !== s) { this.status = s; this.h.onStatus(s); } }

  async start() {
    this.set('connecting');
    this.stream = await navigator.mediaDevices.getUserMedia({
      audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
    });
    this.ctx = new AudioContext();
    this.analyser = this.ctx.createAnalyser();
    this.analyser.fftSize = 1024;
    this.ctx.createMediaStreamSource(this.stream).connect(this.analyser);
    this.mime = ['audio/webm;codecs=opus', 'audio/webm', 'audio/mp4'].find((m) => MediaRecorder.isTypeSupported(m)) || '';

    this.ws = new WebSocket(`${WS}/ws/voice?token=${encodeURIComponent(getToken())}`);
    this.ws.binaryType = 'blob';
    this.ws.onopen = () => {
      this.ws!.send(JSON.stringify({
        type: 'config', mime: (this.mime || 'audio/webm').split(';')[0], conversation_id: this.opts.conversationId,
        speed: this.opts.speed, voice: this.opts.voice, language: this.opts.language,
      }));
      this.set('listening');
      this.timer = window.setInterval(() => this.tick(), 50);
    };
    this.ws.onmessage = (m) => this.onMessage(m);
    this.ws.onclose = () => this.stop();
    this.ws.onerror = () => this.h.onEvent({ type: 'error', message: 'Mất kết nối tới máy chủ.' });
  }

  stop() {
    window.clearInterval(this.timer);
    this.stopPlayback();
    if (this.rec && this.rec.state !== 'inactive') { this.rec.onstop = null; this.rec.stop(); }
    this.recording = false;
    this.stream?.getTracks().forEach((t) => t.stop());
    this.ctx?.close().catch(() => {});
    if (this.ws && this.ws.readyState <= 1) this.ws.close();
    this.set('off');
    this.h.onLevel(0);
  }

  interrupt() {
    this.stopPlayback();
    this.ws?.send(JSON.stringify({ type: 'interrupt' }));
    this.serverIdle = true;
    this.set('listening');
  }

  sendText(text: string) {
    this.stopPlayback();
    this.ws?.send(JSON.stringify({ type: 'text', text }));
  }

  private rms(): number {
    const buf = new Float32Array(this.analyser!.fftSize);
    this.analyser!.getFloatTimeDomainData(buf);
    let s = 0;
    for (const v of buf) s += v * v;
    return Math.sqrt(s / buf.length);
  }

  private tick() {
    if (!this.analyser) return;
    const level = this.rms();
    this.h.onLevel(level);
    const now = performance.now();
    const aiBusy = this.status === 'thinking' || this.status === 'speaking';
    const th = aiBusy ? BARGE_TH : START_TH;

    if (!this.recording && level > th) {
      if (aiBusy) this.interrupt(); // barge-in: người dùng chen vào
      this.beginRecording(now);
    }
    if (this.recording) {
      if (level > START_TH) this.lastVoice = now;
      if (now - this.lastVoice > SILENCE_MS) this.endRecording(now - this.recStart - SILENCE_MS >= MIN_MS);
    }
  }

  private beginRecording(now: number) {
    this.chunks = [];
    this.rec = new MediaRecorder(this.stream!, this.mime ? { mimeType: this.mime } : undefined);
    this.rec.ondataavailable = (e) => e.data.size && this.chunks.push(e.data);
    this.rec.start();
    this.recording = true;
    this.recStart = this.lastVoice = now;
    this.set('listening');
  }

  private endRecording(valid: boolean) {
    this.recording = false;
    const rec = this.rec!;
    rec.onstop = async () => {
      if (!valid) return;
      const blob = new Blob(this.chunks, { type: rec.mimeType });
      this.serverIdle = false;
      this.set('thinking');
      this.ws?.send(await blob.arrayBuffer());
    };
    rec.stop();
  }

  private onMessage(m: MessageEvent) {
    if (m.data instanceof Blob) { this.queue.push(m.data); this.playNext(); return; }
    const e = JSON.parse(m.data);
    if (e.type === 'status') {
      if (e.value === 'thinking') this.set('thinking');
      if (e.value === 'speaking') this.set('speaking');
      if (e.value === 'idle') { this.serverIdle = true; if (!this.playing && !this.queue.length) this.set('listening'); }
    } else if (e.type === 'tts_fallback') {
      this.speakFallback(e.text);
    } else {
      this.h.onEvent(e);
    }
  }

  private playNext() {
    if (this.playing || !this.queue.length) return;
    const blob = this.queue.shift()!;
    const url = URL.createObjectURL(blob);
    this.player = new Audio(url);
    this.playing = true;
    this.set('speaking');
    const done = () => {
      URL.revokeObjectURL(url);
      this.playing = false;
      if (this.queue.length) this.playNext();
      else if (this.serverIdle) this.set('listening');
    };
    this.player.onended = done;
    this.player.onerror = done;
    this.player.play().catch(done);
  }

  private speakFallback(text: string) {
    const u = new SpeechSynthesisUtterance(text);
    u.lang = this.opts.language === 'en' ? 'en-US' : 'vi-VN';
    u.rate = this.opts.speed || 1;
    u.onend = () => { if (!speechSynthesis.speaking && this.serverIdle) this.set('listening'); };
    this.set('speaking');
    speechSynthesis.speak(u);
  }

  private stopPlayback() {
    this.queue = [];
    if (this.player) { this.player.pause(); this.player = undefined; }
    this.playing = false;
    if (typeof speechSynthesis !== 'undefined') speechSynthesis.cancel();
  }
}
