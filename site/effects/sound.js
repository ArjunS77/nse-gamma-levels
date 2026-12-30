// Sounds made on the spot, with no audio files. Off on every visit until the button is pressed.

let audio = null;
let output = null;
let hum = null;
let on = false;

export const isOn = () => on;

export function setSound(next) {
  on = next;
  if (on && !audio) {
    audio = new AudioContext();
    output = audio.createGain();
    output.gain.value = 0;
    output.connect(audio.destination);
  }
  if (!audio) return;
  if (on) audio.resume();
  output.gain.setTargetAtTime(on ? 0.3 : 0, audio.currentTime, 0.08);
  if (on && !hum) startHum();
  if (!on) setTimeout(() => on || audio.suspend(), 500);
}

/** A tone that slides from one pitch to another and fades out. */
function tone({ from, to = from, length, volume = 0.3, type = "sine", delay = 0 }) {
  const start = audio.currentTime + delay;
  const [voice, gain] = [audio.createOscillator(), audio.createGain()];
  voice.type = type;
  voice.frequency.setValueAtTime(from, start);
  voice.frequency.exponentialRampToValueAtTime(to, start + length);
  gain.gain.setValueAtTime(0, start);
  gain.gain.linearRampToValueAtTime(volume, start + Math.min(0.012, length / 4));
  gain.gain.exponentialRampToValueAtTime(0.0001, start + length);
  voice.connect(gain).connect(output);
  voice.start(start);
  voice.stop(start + length + 0.02);
}

function startHum() {
  hum = audio.createGain();
  hum.gain.value = 0.05;
  const filter = audio.createBiquadFilter();
  Object.assign(filter, { type: "lowpass" });
  filter.frequency.value = 170;
  for (const pitch of [55, 55.4, 82.5]) {
    const voice = audio.createOscillator();
    voice.type = "sawtooth";
    voice.frequency.value = pitch;
    voice.connect(filter);
    voice.start();
  }
  filter.connect(hum).connect(output);
}

const SOUNDS = {
  hover: () => tone({ from: 1900, to: 2300, length: 0.05, volume: 0.07 }),
  click: () => {
    tone({ from: 880, to: 210, length: 0.16, volume: 0.22, type: "triangle" });
    tone({ from: 95, to: 42, length: 0.3, volume: 0.4 });
  },
  charge: () => tone({ from: 60, to: 620, length: 1.9, volume: 0.2, type: "sawtooth" }),
  open: () => {
    tone({ from: 130, to: 30, length: 1.1, volume: 0.7 });
    tone({ from: 1500, to: 240, length: 0.5, volume: 0.13, type: "triangle" });
  },
  data: () => [660, 880, 1320].forEach((from, index) => tone({ from, length: 0.22, volume: 0.16, delay: index * 0.09 })),
};

/** Plays a sound by name if sound is on. */
export function sound(name) {
  if (on && audio?.state === "running") SOUNDS[name]();
}
