/**
 * Windtunnel Minimal Web Audio Micro-Haptics (Zero external files, 100% toggleable)
 * Provides subtle Teenage-Engineering / Linear tactile ticks, crash thuds, and WASM lock chimes.
 */

const SOUND_KEY = "windtunnel_sound_enabled_v1";
let audioCtx = null;
let enabled = (() => {
  try {
    const v = localStorage.getItem(SOUND_KEY);
    return v === null ? true : v === "1";
  } catch {
    return true;
  }
})();

function ctx() {
  if (!enabled) return null;
  if (!audioCtx && typeof window !== "undefined") {
    const AC = window.AudioContext || window.webkitAudioContext;
    if (AC) audioCtx = new AC();
  }
  if (audioCtx && audioCtx.state === "suspended") {
    audioCtx.resume().catch(() => {});
  }
  return audioCtx;
}

export function isSoundEnabled() {
  return enabled;
}

export function setSoundEnabled(val) {
  enabled = Boolean(val);
  try {
    localStorage.setItem(SOUND_KEY, enabled ? "1" : "0");
  } catch {}
  return enabled;
}

export function playTick(freq = 2200, gainPeak = 0.045) {
  const c = ctx();
  if (!c) return;
  const now = c.currentTime;
  const osc = c.createOscillator();
  const g = c.createGain();
  osc.type = "triangle";
  osc.frequency.setValueAtTime(freq, now);
  osc.frequency.exponentialRampToValueAtTime(freq * 0.45, now + 0.014);
  g.gain.setValueAtTime(0.0001, now);
  g.gain.linearRampToValueAtTime(gainPeak, now + 0.002);
  g.gain.exponentialRampToValueAtTime(0.0001, now + 0.016);
  osc.connect(g).connect(c.destination);
  osc.start(now);
  osc.stop(now + 0.018);
}

export function playKeyClick() {
  playTick(1850 + Math.random() * 280, 0.032);
}

export function playCrashThud() {
  const c = ctx();
  if (!c) return;
  const now = c.currentTime;
  const osc = c.createOscillator();
  const g = c.createGain();
  osc.type = "sine";
  osc.frequency.setValueAtTime(128, now);
  osc.frequency.exponentialRampToValueAtTime(48, now + 0.14);
  g.gain.setValueAtTime(0.0001, now);
  g.gain.linearRampToValueAtTime(0.08, now + 0.008);
  g.gain.exponentialRampToValueAtTime(0.0001, now + 0.16);
  osc.connect(g).connect(c.destination);
  osc.start(now);
  osc.stop(now + 0.18);
}

export function playLockChime() {
  const c = ctx();
  if (!c) return;
  const now = c.currentTime;
  [587.33, 880.0].forEach((f, i) => {
    const osc = c.createOscillator();
    const g = c.createGain();
    osc.type = "sine";
    osc.frequency.setValueAtTime(f, now + i * 0.045);
    g.gain.setValueAtTime(0.0001, now + i * 0.045);
    g.gain.linearRampToValueAtTime(0.04, now + i * 0.045 + 0.01);
    g.gain.exponentialRampToValueAtTime(0.0001, now + i * 0.045 + 0.24);
    osc.connect(g).connect(c.destination);
    osc.start(now + i * 0.045);
    osc.stop(now + i * 0.045 + 0.26);
  });
}
