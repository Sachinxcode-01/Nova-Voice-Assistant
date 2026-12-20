// Real-time RMS speech loudness AudioWorkletProcessor
class RmsMeterProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this._acc = 0;
    this._count = 0;
    this._windowSamples = 512;
  }

  process(inputs) {
    const input = inputs[0];
    if (!input || !input.length) return true;
    const ch = input[0];
    if (!ch || !ch.length) return true;

    let sum = 0;
    for (let i = 0; i < ch.length; i++) {
      const v = ch[i];
      sum += v * v;
    }
    this._acc += sum;
    this._count += ch.length;

    if (this._count >= this._windowSamples) {
      const rms = Math.sqrt(this._acc / this._count);
      this.port.postMessage({ rms });
      this._acc = 0;
      this._count = 0;
    }
    return true;
  }
}

registerProcessor('rms-meter', RmsMeterProcessor);
