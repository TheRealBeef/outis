import { el } from '../ui/widgets/dom.js';
import { renderOpenItems } from './openItems.js';

let _host = null;

export function mountItems(panel) {
  if (!panel) return;
  if (!_host?.isConnected) {
    _host = el('div', 'lib-page-host lib-items');
    panel.replaceChildren(_host);
  }
  renderOpenItems(_host);
}

export function unmountItems() { _host = null; }
