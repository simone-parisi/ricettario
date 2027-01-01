export function createAlarm(url, stopButton) {
  let context;
  let sample;
  let ringing;
  const sources = new Set();

  // Unlock audio during the user's click, before the countdown begins.
  function prepare() {
    try {
      context ??= new AudioContext();
      context.resume().catch(() => {});
      sample ??= fetch(url)
        .then(response => response.arrayBuffer())
        .then(bytes => context.decodeAudioData(bytes))
        .catch(() => {
          sample = undefined;
          return null;
        });
    } catch {
      // The visible timer still works without Web Audio.
    }
  }

  function stop() {
    ringing = null;
    stopButton.hidden = true;
    for (const source of sources) source.stop();
    sources.clear();
  }

  async function ring(timer) {
    stop();
    ringing = timer;
    const buffer = await sample;
    if (!buffer || ringing !== timer || context.state === 'closed') return;
    if (context.state !== 'running') context.resume().catch(() => {});
    const gain = context.createGain();
    gain.gain.value = 0.7;
    gain.connect(context.destination);
    stopButton.hidden = false;
    const start = context.currentTime;
    for (const delay of [0, 5, 10]) {
      const source = context.createBufferSource();
      source.buffer = buffer;
      source.connect(gain);
      sources.add(source);
      source.onended = () => {
        sources.delete(source);
        if (!sources.size && ringing === timer) stop();
      };
      source.start(start + delay);
    }
  }

  stopButton.addEventListener('click', stop);
  window.addEventListener('pagehide', stop);
  return { prepare, ring, stop };
}
