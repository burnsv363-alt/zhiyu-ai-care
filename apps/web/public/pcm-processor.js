/**
 * AudioWorkletProcessor：采集 16kHz 单声道 PCM16。
 * 通过 MessagePort 把每帧 Int16Array 传回主线程（Transferable，零拷贝）。
 * 此文件必须放在 public/ 才能被 AudioWorklet 以绝对路径加载。
 */
class PcmProcessor extends AudioWorkletProcessor {
  process(inputs) {
    const ch = inputs[0]?.[0];
    if (!ch || ch.length === 0) return true;

    const pcm = new Int16Array(ch.length);
    let sumSq = 0;
    for (let i = 0; i < ch.length; i++) {
      const v = ch[i] < -1 ? -1 : ch[i] > 1 ? 1 : ch[i];
      pcm[i] = v < 0 ? (v * 0x8000) | 0 : (v * 0x7fff) | 0;
      sumSq += v * v;
    }
    const rms = Math.sqrt(sumSq / ch.length);

    // Transfer buffer 给主线程（零拷贝）
    this.port.postMessage({ pcm: pcm.buffer, rms }, [pcm.buffer]);
    return true;
  }
}

registerProcessor("pcm-processor", PcmProcessor);
