import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import presetsModule from '../chat/presets.js?v=20261027b9';
import { documentModule } from '../ui/boot/lazyModules.js';
import sessionModule from '../chat/sessions.js';
import { _startFreshChat, _syncResearchIndicator } from './composerModes.js';
import { _createDirectChatFromPreferredModel } from './defaultChat.js';
import { el } from './env.js';

export function wireNewChat({ _deactivateIncognito }) {
  async function _handleNewChatAction({ preferModel = true, focus = true, carryDocument = true } = {}) {
      if (!sessionModule) return;
      if (focus) { try { window.odyDockAreas?.revealChat?.(); } catch (_) {} }
      window.homeDashboard?.setHome?.(false);
      const hasOpenDocument = carryDocument && !!(
        documentModule
        && documentModule.isPanelOpen
        && documentModule.isPanelOpen()
        && documentModule.getCurrentDocId
        && documentModule.getCurrentDocId()
      );
      const shouldCarryDocument = hasOpenDocument && !!(
        await uiModule.styledConfirm('Bring open document to new chat?', {
          title: 'New chat',
          confirmText: 'Bring →',
          cancelText: 'Drop',
        })
      );
      _deactivateIncognito();
      if (presetsModule && presetsModule.deactivateOverrides) presetsModule.deactivateOverrides({ save: true });
      const _resChk = el('research-toggle');
      if (_resChk && _resChk.checked) _syncResearchIndicator(false);
      if (preferModel && await _createDirectChatFromPreferredModel({ keepDocument: shouldCarryDocument })) {
        if (shouldCarryDocument) {
          try {
            await sessionModule.materializePendingSession();
            await documentModule.moveActiveDocumentToCurrentChat?.({ quiet: true });
          } catch (e) {
            console.warn('Failed to carry document into new chat:', e);
            uiModule?.showError?.('Could not bring document into the new chat');
          }
        }
        return;
      }
      _startFreshChat();
      const docBtn3 = el('overflow-doc-btn');
      if (docBtn3) docBtn3.classList.remove('active', 'has-docs');
      document.querySelectorAll('.session-item.active').forEach(s => s.classList.remove('active'));
      if (focus) {
        const input = el('message');
        if (input) { try { input.focus(); } catch (_) {} }
      }
  }

  window.newChat = (opts) => _handleNewChatAction(opts || {});
}
