// Offline voice helpers. Microphone audio is captured as raw PCM in the browser, converted to a
// 16 kHz mono WAV and sent to the local backend (Vosk). Speech output comes from the backend's
// OS voice; if that is unavailable we use browser voices flagged localService (on-device) only.
import { getBlob, upload } from "./api.js";

const TARGET_RATE = 16000;

export class Recorder {
  async start() {
    this.stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true } });
    const Ctx = window.AudioContext || window.webkitAudioContext;
    this.ctx = new Ctx();
    this.source = this.ctx.createMediaStreamSource(this.stream);
    this.node = this.ctx.createScriptProcessor(4096, 1, 1);
    this.buffers = [];
    this.node.onaudioprocess = (e) => this.buffers.push(new Float32Array(e.inputBuffer.getChannelData(0)));
    this.source.connect(this.node);
    this.node.connect(this.ctx.destination);
  }

  async stop() {
    const rate = this.ctx.sampleRate;
    this.node.disconnect();
    this.source.disconnect();
    this.stream.getTracks().forEach((t) => t.stop());
    await this.ctx.close();
    const length = this.buffers.reduce((n, b) => n + b.length, 0);
    const all = new Float32Array(length);
    let offset = 0;
    for (const b of this.buffers) { all.set(b, offset); offset += b.length; }
    return encodeWav(downsample(all, rate, TARGET_RATE), TARGET_RATE);
  }
}

function downsample(samples, from, to) {
  if (from === to) return samples;
  const ratio = from / to;
  const out = new Float32Array(Math.floor(samples.length / ratio));
  for (let i = 0; i < out.length; i++) {
    const start = Math.floor(i * ratio);
    const end = Math.min(samples.length, Math.floor((i + 1) * ratio));
    let sum = 0;
    for (let j = start; j < end; j++) sum += samples[j];
    out[i] = sum / Math.max(1, end - start);
  }
  return out;
}

function encodeWav(samples, rate) {
  const view = new DataView(new ArrayBuffer(44 + samples.length * 2));
  const text = (pos, s) => { for (let i = 0; i < s.length; i++) view.setUint8(pos + i, s.charCodeAt(i)); };
  text(0, "RIFF"); view.setUint32(4, 36 + samples.length * 2, true); text(8, "WAVE"); text(12, "fmt ");
  view.setUint32(16, 16, true); view.setUint16(20, 1, true); view.setUint16(22, 1, true);
  view.setUint32(24, rate, true); view.setUint32(28, rate * 2, true); view.setUint16(32, 2, true);
  view.setUint16(34, 16, true); text(36, "data"); view.setUint32(40, samples.length * 2, true);
  for (let i = 0; i < samples.length; i++) {
    const s = Math.max(-1, Math.min(1, samples[i]));
    view.setInt16(44 + i * 2, s < 0 ? s * 0x8000 : s * 0x7fff, true);
  }
  return new Blob([view], { type: "audio/wav" });
}

export async function transcribe(wavBlob) {
  return (await upload("/api/voice/transcribe", wavBlob, "speech.wav")).text;
}

let current = null;

export function stopSpeaking() {
  if (current) { current.pause(); current = null; }
  if (window.speechSynthesis) window.speechSynthesis.cancel();
}

export async function speak(text) {
  stopSpeaking();
  try {
    const blob = await getBlob("/api/voice/speak", { text });
    const audio = new Audio(URL.createObjectURL(blob));
    current = audio;
    await audio.play();
    return "server";
  } catch (serverError) {
    const voices = window.speechSynthesis ? window.speechSynthesis.getVoices().filter((v) => v.localService) : [];
    if (!voices.length) throw serverError;
    const u = new SpeechSynthesisUtterance(text.replace(/[#*_`>|]/g, ""));
    u.voice = voices.find((v) => v.lang.startsWith(navigator.language.slice(0, 2))) || voices[0];
    window.speechSynthesis.speak(u);
    return "browser-local";
  }
}
