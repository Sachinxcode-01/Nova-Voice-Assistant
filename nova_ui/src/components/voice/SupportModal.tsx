import { createSignal } from 'solid-js';
import { ultronStore } from '../../state/ultronStore';

export function SupportModal() {
  const [copied, setCopied] = createSignal(false);
  const s = () => ultronStore.settings();
  const assistantName = () => (s().assistantName || 'Nova').trim() || 'Nova';
  const creatorName = () => (s().createdBy || 'Sachin').trim() || 'Sachin';
  const ownerName = () => (s().ownerName || creatorName()).trim() || 'Sachin';
  const wrapped = () => ultronStore.wrappedStats();

  const copyCredits = () => {
    const info = `${assistantName()} Voice Assistant — Built by ${creatorName()} (Creator & Owner: ${ownerName()})`;
    navigator.clipboard?.writeText(info).catch(() => {});
    setCopied(true);
    window.setTimeout(() => setCopied(false), 1800);
  };

  return (
    <div class="jv-modal-backdrop" role="dialog" aria-modal="true" aria-label={`About ${assistantName()}`}>
      <div class="jv-support">
        <div style={{ 'font-family': 'var(--mono)', 'font-size': '11px', 'letter-spacing': '0.2em', color: 'var(--acc)', 'margin-bottom': '6px' }}>
          {wrapped().actions > 0
            ? `${assistantName().toUpperCase()} // YOUR MONTH, WRAPPED`
            : `${assistantName().toUpperCase()} // BUILT BY ${creatorName().toUpperCase()}`}
        </div>

        <h2 style={{ margin: '0 0 6px', 'font-size': '24px' }}>
          {`${assistantName()} Voice Assistant`}
        </h2>
        <p style={{ margin: 0, color: 'var(--muted)', 'font-size': '13.5px' }}>
          {`Built by ${creatorName()} · Creator & Owner: ${ownerName()} · Real-time voice & desktop AI companion on your Windows PC.`}
        </p>

        <div class="jv-wrapped">
          <div style={{ border: '1px solid var(--line)', 'border-radius': '12px', padding: '14px', background: 'rgba(255,255,255,0.03)' }}>
            <div style={{ 'font-family': 'var(--mono)', 'font-size': '28px', 'font-weight': 700, color: 'var(--acc)' }}>
              {wrapped().actions}
            </div>
            <div style={{ 'font-size': '12.5px', color: 'var(--muted)' }}>things I did for you</div>
          </div>
          <div style={{ border: '1px solid var(--line)', 'border-radius': '12px', padding: '14px', background: 'rgba(255,255,255,0.03)' }}>
            <div style={{ 'font-family': 'var(--mono)', 'font-size': '28px', 'font-weight': 700, color: 'var(--acc)' }}>
              {wrapped().days}
            </div>
            <div style={{ 'font-size': '12.5px', color: 'var(--muted)' }}>day(s) we worked together</div>
          </div>
          <div style={{ border: '1px solid var(--line)', 'border-radius': '12px', padding: '14px', background: 'rgba(255,255,255,0.03)' }}>
            <div style={{ 'font-family': 'var(--mono)', 'font-size': '28px', 'font-weight': 700, color: 'var(--acc)' }}>
              0
            </div>
            <div style={{ 'font-size': '12.5px', color: 'var(--muted)' }}>ads, trackers or paywalls</div>
          </div>
        </div>

        <div class="jv-wrapped">
          <div style={{ border: '1px solid var(--line)', 'border-radius': '12px', padding: '16px', display: 'flex', 'flex-direction': 'column', gap: '8px' }}>
            <span style={{ 'font-family': 'var(--mono)', 'font-size': '11px', color: 'var(--muted)' }}>Assistant</span>
            <strong>{`${assistantName()} Voice AI`}</strong>
            <span style={{ 'font-size': '12px', color: 'var(--muted)', 'margin-top': 'auto' }}>
              Voice, screen vision & 200+ desktop tools
            </span>
          </div>

          <div style={{ border: '1px solid var(--line)', 'border-radius': '12px', padding: '16px', display: 'flex', 'flex-direction': 'column', gap: '8px' }}>
            <span style={{ 'font-family': 'var(--mono)', 'font-size': '11px', color: 'var(--muted)' }}>Built By</span>
            <strong>{creatorName()}</strong>
            <span style={{ 'font-size': '12px', color: 'var(--muted)', 'margin-top': 'auto' }}>
              {`Creator & Owner: ${ownerName()}`}
            </span>
          </div>

          <div style={{ border: '1px solid var(--line)', 'border-radius': '12px', padding: '16px', display: 'flex', 'flex-direction': 'column', gap: '8px' }}>
            <span style={{ 'font-family': 'var(--mono)', 'font-size': '11px', color: 'var(--muted)' }}>Details</span>
            <strong>Desktop Edition</strong>
            <button type="button" class="jv-btn" style={{ 'margin-top': 'auto' }} onClick={copyCredits}>
              {copied() ? 'Copied!' : 'Copy details'}
            </button>
          </div>
        </div>

        <div style={{ display: 'flex', 'justify-content': 'space-between', 'align-items': 'center', gap: '8px', 'margin-top': '12px' }}>
          <div style={{ display: 'flex', gap: '8px' }}>
            <button
              type="button"
              class="jv-btn"
              onClick={() => {
                ultronStore.setSupportOpen(false);
                ultronStore.setSettingsOpen(true);
              }}
            >
              Open Settings
            </button>
            <button
              type="button"
              class="jv-btn"
              onClick={() => {
                ultronStore.setSupportOpen(false);
                ultronStore.navigate('/privacy');
              }}
            >
              Privacy & Terms
            </button>
          </div>
          <button type="button" class="jv-btn jv-btn-primary" onClick={() => ultronStore.setSupportOpen(false)}>
            Close
          </button>
        </div>
      </div>
    </div>
  );
}
