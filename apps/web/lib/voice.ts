import { getWsUrl, getToken } from './api';

export type VoiceStatus = 'off' | 'connecting' | 'listening' | 'recording' | 'thinking' | 'speaking';

export interface LogEntry {
  id: string;
  time: string;
  text: string;
  level: 'info' | 'warn' | 'success' | 'error';
}

export interface VoiceHandlers {
  onStatus(s: VoiceStatus): void;
  onLevel(level: number): void;
  onEvent(e: any): void; // transcript | token | citations | conversation | title | done | error | notice
  onLog?(log: LogEntry): void;
  onDeviceChange?(info: { label: string; muted: boolean; gain: number }): void;
}

export const VOICE_START_TH = 0.012; // Ngưỡng bắt đầu nói cơ sở
export const VOICE_BARGE_TH = 0.050; // Ngưỡng ngắt lời AI khi đang phát loa
const SILENCE_MS = 500;              // 500ms (0.5s) - Dừng nói nửa giây là TỰ ĐỘNG GỬI NGAY
const MIN_AUDIO_MS = 200;            // Thời gian phát âm tối thiểu

export interface AudioOutputDeviceInfo {
  deviceId: string;
  label: string;
}

export async function getAudioOutputDevices(): Promise<AudioOutputDeviceInfo[]> {
  if (typeof navigator === 'undefined' || !navigator.mediaDevices?.enumerateDevices) {
    return [];
  }
  try {
    const devices = await navigator.mediaDevices.enumerateDevices();
    return devices
      .filter((d) => d.kind === 'audiooutput')
      .map((d, i) => ({
        deviceId: d.deviceId,
        label: d.label || `Thiết bị đầu ra âm thanh ${i + 1}`,
      }));
  } catch {
    return [];
  }
}

let globalAudioPlayer: HTMLAudioElement | null = null;

export async function playBlobAudio(blob: Blob, outputDeviceId?: string): Promise<void> {
  if (typeof window === 'undefined') return;
  if (!globalAudioPlayer) {
    globalAudioPlayer = new Audio();
  }
  const url = URL.createObjectURL(blob);
  globalAudioPlayer.src = url;
  if (outputDeviceId && 'setSinkId' in globalAudioPlayer) {
    await (globalAudioPlayer as any).setSinkId(outputDeviceId).catch(() => {});
  }
  return new Promise((resolve) => {
    const finish = () => {
      URL.revokeObjectURL(url);
      resolve();
    };
    globalAudioPlayer!.onended = finish;
    globalAudioPlayer!.onerror = finish;
    globalAudioPlayer!.play().catch((err) => {
      console.warn('Autoplay error:', err);
      finish();
    });
  });
}

/**
 * Chuyển đổi mảng mẫu âm thanh PCM Float32Array sang file WAV 16kHz 16-bit Mono tiêu chuẩn.
 * Header chuẩn RIFF WAVE 44 bytes, tương thích 100% với Groq Whisper mà không cần qua ffmpeg.
 */
function encodeWav(samples: Float32Array, inputSampleRate: number): ArrayBuffer {
  const targetRate = 16000;
  let pcm16: Int16Array;

  if (inputSampleRate === targetRate) {
    pcm16 = new Int16Array(samples.length);
    for (let i = 0; i < samples.length; i++) {
      const s = Math.max(-1, Math.min(1, samples[i]));
      pcm16[i] = s < 0 ? s * 0x8000 : s * 0x7fff;
    }
  } else {
    // Resample xuống 16kHz
    const ratio = inputSampleRate / targetRate;
    const newLen = Math.round(samples.length / ratio);
    pcm16 = new Int16Array(newLen);
    for (let i = 0; i < newLen; i++) {
      const idx = Math.floor(i * ratio);
      const s = Math.max(-1, Math.min(1, samples[idx]));
      pcm16[i] = s < 0 ? s * 0x8000 : s * 0x7fff;
    }
  }

  const dataByteLen = pcm16.length * 2;
  const buffer = new ArrayBuffer(44 + dataByteLen);
  const view = new DataView(buffer);

  // 1. "RIFF" chunk descriptor
  view.setUint32(0, 0x52494646, false); // "RIFF"
  view.setUint32(4, 36 + dataByteLen, true);
  view.setUint32(8, 0x57415645, false); // "WAVE"

  // 2. "fmt " sub-chunk
  view.setUint32(12, 0x666d7420, false); // "fmt "
  view.setUint32(16, 16, true);          // 16 for PCM
  view.setUint16(20, 1, true);           // PCM format = 1
  view.setUint16(22, 1, true);           // 1 channel (mono)
  view.setUint32(24, targetRate, true);  // 16000 Hz
  view.setUint32(28, targetRate * 2, true); // Byte rate (16000 * 1 * 2)
  view.setUint16(32, 2, true);           // Block align (1 * 2)
  view.setUint16(34, 16, true);          // 16 bits per sample

  // 3. "data" sub-chunk
  view.setUint32(36, 0x64617461, false); // "data"
  view.setUint32(40, dataByteLen, true);

  // Ghi dữ liệu mẫu PCM 16-bit
  const pcmBytes = new Int16Array(buffer, 44, pcm16.length);
  pcmBytes.set(pcm16);

  return buffer;
}

export class VoiceClient {
  private ws?: WebSocket;
  private stream?: MediaStream;
  private ctx?: AudioContext;
  private gainNode?: GainNode;
  private processor?: ScriptProcessorNode;
  private preRollBuffers: Float32Array[] = [];
  private recordedBuffers: Float32Array[] = [];
  private totalRecordedSamples = 0;
  private recStart = 0;
  private lastVoice = 0;
  private noiseFloor = 0.006;
  private recording = false;
  private isManualMode = false;
  private status: VoiceStatus = 'off';
  private queue: Blob[] = [];
  private player?: HTMLAudioElement;
  private outputDeviceId = '';
  private playing = false;
  private serverIdle = true;
  private bargeInCount = 0;
  private speakingStartTime = 0;
  public micLabel = '';

  constructor(
    private h: VoiceHandlers,
    private opts: { conversationId?: string | null; speed?: number; voice?: string; language?: string } = {},
  ) {}

  public setOutputDevice(deviceId: string) {
    this.outputDeviceId = deviceId;
    if (this.player && 'setSinkId' in this.player) {
      (this.player as any).setSinkId(deviceId).catch((err: any) => {
        this.log(`Lỗi gán thiết bị đầu ra âm thanh: ${err.message}`, 'warn');
      });
    }
  }

  // Mở khóa âm thanh trước cho thiết bị di động (Autoplay Policy unlock)
  public unlockAudio() {
    if (typeof window !== 'undefined') {
      if (!this.player) {
        this.player = new Audio();
      }
      this.player.src = 'data:audio/wav;base64,UklGRigAAABXQVZFZm10IBIAAAABAAEARKwAAIhYAQACABAAAABkYXRhAgAAAAEA';
      this.player.play().then(() => this.player?.pause()).catch(() => {});
    }
  }

  private log(text: string, level: 'info' | 'warn' | 'success' | 'error' = 'info') {
    const entry: LogEntry = {
      id: Math.random().toString(36).substring(2, 9),
      time: new Date().toLocaleTimeString(),
      text,
      level,
    };
    console.log(`[VoiceAI ${entry.time}]`, text);
    this.h.onLog?.(entry);
  }

  private set(s: VoiceStatus) {
    if (this.status !== s) {
      this.status = s;
      if (s === 'speaking') {
        this.speakingStartTime = performance.now();
        this.bargeInCount = 0;
      }
      this.h.onStatus(s);
    }
  }

  async start() {
    this.unlockAudio();
    this.set('connecting');
    this.log('Đang yêu cầu quyền truy cập micro từ trình duyệt...', 'info');

    try {
      this.stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
        },
      });
    } catch (err: any) {
      this.set('off');
      this.log(`Lỗi truy cập micro: ${err.message}`, 'error');
      throw new Error('Không truy cập được micro. Hãy cấp quyền micro cho trình duyệt trên localhost hoặc HTTPS.');
    }

    const track = this.stream.getAudioTracks()[0];
    if (track) {
      this.micLabel = track.label || 'Microphone mặc định';
      this.log(`Micro đã sẵn sàng: "${this.micLabel}" (WAV 16kHz PCM)`, 'success');
      if (track.muted) {
        this.log('Cảnh báo: Micro đang bị tắt tiếng (Muted) trong hệ điều hành!', 'warn');
      }
      track.onmute = () => this.log('Micro vừa bị MUTE trong hệ điều hành!', 'warn');
      track.onunmute = () => this.log('Micro đã được UNMUTE!', 'info');
      this.h.onDeviceChange?.({ label: this.micLabel, muted: track.muted, gain: 2.2 });
    }

    // Khởi tạo Web Audio API
    const AudioContextClass = window.AudioContext || (window as any).webkitAudioContext;
    this.ctx = new AudioContextClass();
    if (this.ctx.state === 'suspended') {
      await this.ctx.resume();
    }

    const source = this.ctx.createMediaStreamSource(this.stream);

    // Khuếch đại 2.2x cho mic laptop
    this.gainNode = this.ctx.createGain();
    this.gainNode.gain.value = 2.2;
    source.connect(this.gainNode);

    // Dùng ScriptProcessorNode nhận mẫu PCM âm thanh trực tiếp
    this.processor = this.ctx.createScriptProcessor(4096, 1, 1);
    this.gainNode.connect(this.processor);

    // Đưa ra destination câm để chuỗi Web Audio được kích hoạt mà không vọng loa
    const silentDest = this.ctx.createMediaStreamDestination();
    this.processor.connect(silentDest);

    this.processor.onaudioprocess = (e) => this.onAudioProcess(e);

    const token = getToken();
    const baseWs = getWsUrl();
    const wsUrl = token ? `${baseWs}/voice?token=${encodeURIComponent(token)}` : `${baseWs}/voice`;
    this.log(`Đang kết nối WebSocket tới: ${wsUrl}`, 'info');
    this.ws = new WebSocket(wsUrl);
    this.ws.binaryType = 'arraybuffer';

    this.ws.onopen = () => {
      this.log('WebSocket đã kết nối. Sẵn sàng trò chuyện (Dừng nói 0.5s sẽ tự động gửi)!', 'success');
      this.ws!.send(
        JSON.stringify({
          type: 'config',
          mime: 'audio/wav',
          conversation_id: this.opts.conversationId,
          speed: this.opts.speed,
          voice: this.opts.voice,
          language: this.opts.language || 'vi',
        }),
      );
      this.set('listening');
    };

    this.ws.onmessage = (m) => this.onMessage(m);
    this.ws.onclose = () => {
      this.log('WebSocket đã đóng kết nối.', 'info');
      this.stop();
    };
    this.ws.onerror = () => {
      this.log('Lỗi kết nối WebSocket tới máy chủ AI.', 'error');
      this.h.onEvent({ type: 'error', message: 'Mất kết nối tới máy chủ AI.' });
    };
  }

  // Xử lý luồng PCM âm thanh thời gian thực (mỗi 4096 mẫu ~85ms)
  private onAudioProcess(e: AudioProcessingEvent) {
    const input = e.inputBuffer.getChannelData(0);
    const now = performance.now();

    // 1. Tính toán biên độ âm lượng thực tế (RMS)
    let sum = 0;
    for (let i = 0; i < input.length; i++) {
      sum += input[i] * input[i];
    }
    const rms = Math.sqrt(sum / input.length);
    this.h.onLevel(Math.min(rms * 4.0, 1.0));

    // Không can thiệp nếu AI đang suy nghĩ
    if (this.status === 'thinking') {
      return;
    }

    // Ngắt lời khi AI đang phát loa (Barge-in)
    if (this.status === 'speaking' && this.playing) {
      // Cho AI thời gian phát âm ít nhất 800ms để tránh âm loa ban đầu tự dội vào mic gây ngắt nhầm
      if (now - this.speakingStartTime < 800) {
        return;
      }
      // Yêu cầu âm lượng đủ lớn (> 0.080) và duy trì liên tục ít nhất 3 frame (~250ms) để loại trừ tạp âm loa
      if (rms > 0.080) {
        this.bargeInCount++;
        if (this.bargeInCount >= 3) {
          this.log(`Phát hiện người dùng chủ động nói chen (${Math.round(rms * 100)}%) -> Ngắt lời AI (Barge-in)`, 'info');
          this.bargeInCount = 0;
          this.interrupt();
        }
      } else {
        this.bargeInCount = Math.max(0, this.bargeInCount - 1);
      }
      return;
    }

    // Nếu đang ở chế độ thủ công: thu âm liên tục cho tới khi bấm Dừng
    if (this.isManualMode) {
      if (this.recording) {
        this.recordedBuffers.push(new Float32Array(input));
        this.totalRecordedSamples += input.length;
      }
      return;
    }

    // Cập nhật mức ồn nền động
    if (!this.recording && this.status === 'listening') {
      this.noiseFloor = Math.min(Math.max(this.noiseFloor * 0.94 + rms * 0.06, 0.003), 0.020);
    }

    const startTh = Math.max(this.noiseFloor * 2.2, VOICE_START_TH);
    const stopTh = Math.max(this.noiseFloor * 1.35, 0.008);

    // 2. PHÁT HIỆN BẮT ĐẦU NÓI:
    if (!this.recording) {
      // Giữ bộ đệm trượt 2 chunk (~170ms) để không bị mất âm đầu
      this.preRollBuffers.push(new Float32Array(input));
      if (this.preRollBuffers.length > 2) {
        this.preRollBuffers.shift();
      }

      if (this.status === 'listening' && rms > startTh) {
        this.recording = true;
        this.recStart = now;
        this.lastVoice = now;
        // Bắt đầu thu âm với pre-roll đệm âm tiết đầu
        this.recordedBuffers = [...this.preRollBuffers, new Float32Array(input)];
        this.totalRecordedSamples = this.recordedBuffers.reduce((acc, b) => acc + b.length, 0);
        this.preRollBuffers = [];
        this.log(`Bắt đầu phát âm (${Math.round(rms * 100)}%) -> Tự động thu âm`, 'info');
      }
      return;
    }

    // 3. ĐANG TRONG PHIÊN THU ÂM:
    if (this.recording) {
      this.recordedBuffers.push(new Float32Array(input));
      this.totalRecordedSamples += input.length;

      if (rms > stopTh) {
        this.lastVoice = now; // Người dùng vẫn đang nói
      }

      // KHI NGƯỜI DÙNG DỨT CÂU: Im lặng quá SILENCE_MS (500ms = 0.5 giây) -> TỰ ĐỘNG GỬI NGAY!
      const silenceDuration = now - this.lastVoice;
      if (this.lastVoice > 0 && silenceDuration >= SILENCE_MS) {
        const spokenDuration = this.lastVoice - this.recStart;
        if (spokenDuration >= MIN_AUDIO_MS && this.totalRecordedSamples > 1600) {
          this.log(`Dứt câu (${Math.round(silenceDuration)}ms im lặng) -> TỰ ĐỘNG GỬI NGAY TỚI AI!`, 'success');
          this.stopAndSend();
        } else {
          // Tiếng động quá ngắn, hủy phiên thu âm và lắng nghe tiếp
          this.recording = false;
          this.recordedBuffers = [];
          this.totalRecordedSamples = 0;
          this.lastVoice = 0;
        }
      }
    }
  }

  // Đóng gói PCM sang WAV 16kHz và gửi qua WebSocket
  private stopAndSend() {
    if (!this.recording || this.totalRecordedSamples === 0) return;
    this.recording = false;
    this.isManualMode = false;

    // Gộp toàn bộ buffers thành một mảng Float32Array
    const fullSamples = new Float32Array(this.totalRecordedSamples);
    let offset = 0;
    for (const buf of this.recordedBuffers) {
      fullSamples.set(buf, offset);
      offset += buf.length;
    }
    this.recordedBuffers = [];
    this.totalRecordedSamples = 0;
    this.lastVoice = 0;

    const sampleRate = this.ctx?.sampleRate || 48000;
    const wavBuffer = encodeWav(fullSamples, sampleRate);

    this.serverIdle = false;
    this.set('thinking');
    this.log(`Đang gửi ${wavBuffer.byteLength} bytes (${(wavBuffer.byteLength / 1024).toFixed(1)} KB) WAV 16kHz chuẩn lên máy chủ...`, 'info');

    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(wavBuffer);
    }
  }

  stop() {
    this.stopPlayback();
    this.recording = false;
    this.isManualMode = false;
    this.recordedBuffers = [];
    this.preRollBuffers = [];
    this.totalRecordedSamples = 0;

    if (this.processor) {
      this.processor.onaudioprocess = null;
      this.processor.disconnect();
      this.processor = undefined;
    }
    if (this.gainNode) {
      this.gainNode.disconnect();
      this.gainNode = undefined;
    }

    this.stream?.getTracks().forEach((t) => t.stop());
    this.ctx?.close().catch(() => {});
    if (this.ws && this.ws.readyState <= 1) this.ws.close();
    this.set('off');
    this.h.onLevel(0);
    this.log('Đã dừng Voice Client.', 'info');
  }

  interrupt() {
    this.stopPlayback();
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify({ type: 'interrupt' }));
    }
    this.serverIdle = true;
    this.recording = false;
    this.recordedBuffers = [];
    this.totalRecordedSamples = 0;
    this.set('listening');
  }

  sendText(text: string) {
    this.stopPlayback();
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify({ type: 'text', text }));
    }
  }

  // Chế độ ghi âm thủ công (Bấm để nói / Dừng để gửi)
  startManualRecord() {
    this.stopPlayback();
    this.isManualMode = true;
    this.recording = true;
    this.recordedBuffers = [];
    this.totalRecordedSamples = 0;
    this.recStart = performance.now();
    this.lastVoice = performance.now();
    this.set('recording');
    this.log('Bắt đầu ghi âm thủ công (Bấm Dừng để gửi)...', 'info');
  }

  stopManualRecord() {
    if (this.isManualMode) {
      this.log('Kết thúc ghi âm thủ công. Đang gửi âm thanh...', 'info');
      this.stopAndSend();
    }
  }

  // Nút gửi ngay lập tức
  sendNow() {
    if (this.recording) {
      this.log('Người dùng bấm gửi ngay.', 'info');
      this.stopAndSend();
    }
  }

  private onMessage(m: MessageEvent) {
    if (m.data instanceof Blob || m.data instanceof ArrayBuffer) {
      const blob = m.data instanceof Blob ? m.data : new Blob([m.data], { type: 'audio/mpeg' });
      this.queue.push(blob);
      this.playNext();
      return;
    }
    const e = JSON.parse(m.data);
    if (e.type === 'status') {
      if (e.value === 'thinking') this.set('thinking');
      if (e.value === 'speaking') this.set('speaking');
      if (e.value === 'idle') {
        this.serverIdle = true;
        if (!this.playing && !this.queue.length) {
          this.set('listening');
        }
      }
    } else if (e.type === 'transcript') {
      this.log(`Đã nhận dạng giọng nói: "${e.text}"`, 'success');
      this.h.onEvent(e);
    } else if (e.type === 'notice') {
      this.log(`Thông báo: ${e.message}`, 'warn');
      this.h.onEvent(e);
    } else if (e.type === 'error') {
      this.log(`Lỗi từ máy chủ: ${e.message}`, 'error');
      this.h.onEvent(e);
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
    if (!this.player) {
      this.player = new Audio();
    }
    if (this.outputDeviceId && 'setSinkId' in this.player) {
      (this.player as any).setSinkId(this.outputDeviceId).catch(() => {});
    }
    this.player.src = url;
    this.playing = true;
    this.set('speaking');
    const done = () => {
      URL.revokeObjectURL(url);
      this.playing = false;
      if (this.queue.length) {
        this.playNext();
      } else if (this.serverIdle) {
        this.set('listening');
      }
    };
    this.player.onended = done;
    this.player.onerror = () => {
      this.log('Lỗi phát âm thanh trên thiết bị đầu ra.', 'warn');
      done();
    };
    const p = this.player.play();
    if (p !== undefined) {
      p.catch((err) => {
        this.log(`Trình duyệt chặn tự động phát âm thanh (Autoplay): ${err.message}. Hãy chạm vào màn hình để cấp quyền phát âm thanh.`, 'warn');
        done();
      });
    }
  }

  private stopPlayback() {
    this.queue = [];
    if (this.player) {
      this.player.pause();
      this.player = undefined;
    }
    this.playing = false;
    if (typeof speechSynthesis !== 'undefined') {
      speechSynthesis.cancel();
    }
  }

  private speakFallback(text: string) {
    const u = new SpeechSynthesisUtterance(text);
    u.lang = this.opts.language || 'vi-VN';
    window.speechSynthesis.speak(u);
  }
}
