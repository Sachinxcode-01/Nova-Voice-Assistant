import { render } from 'solid-js/web';
import './styles/tokens.css';
import './styles/voice-hud.css';
import './styles/workspace.css';
import './styles/audio-monitor.css';
import App from './App';

const root = document.getElementById('root');
if (root) {
  render(() => <App />, root);
}
