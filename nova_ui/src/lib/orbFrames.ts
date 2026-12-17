import type { EffortLevel } from '../types/ultron';

export interface OrbControlFrame {
  effort?: EffortLevel;
  tool?: 'start' | 'end';
  toolName?: string;
  error?: string | boolean;
}

/**
 * Strips `\x1e{...}\n` status frames out of streamed LLM replies without
 * displaying or speaking frame bytes, and invokes callbacks for each frame.
 */
export function extractOrbFrames(
  rawChunk: string,
  onFrame: (frame: OrbControlFrame) => void,
): string {
  if (!rawChunk || !rawChunk.includes('\x1e')) return rawChunk;

  let clean = '';
  let idx = 0;
  while (idx < rawChunk.length) {
    const start = rawChunk.indexOf('\x1e', idx);
    if (start === -1) {
      clean += rawChunk.slice(idx);
      break;
    }
    clean += rawChunk.slice(idx, start);
    const end = rawChunk.indexOf('\n', start + 1);
    if (end === -1) {
      // Partial frame at end of stream; suppress raw bytes from display
      const maybeJson = rawChunk.slice(start + 1).trim();
      if (maybeJson.endsWith('}')) {
        try {
          onFrame(JSON.parse(maybeJson) as OrbControlFrame);
        } catch {
          // ignore malformed partial frame
        }
      }
      break;
    }
    const payload = rawChunk.slice(start + 1, end).trim();
    if (payload) {
      try {
        onFrame(JSON.parse(payload) as OrbControlFrame);
      } catch {
        // ignore invalid frame JSON
      }
    }
    idx = end + 1;
  }
  return clean;
}
