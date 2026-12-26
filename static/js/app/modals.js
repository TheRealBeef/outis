// Modal wiring: presets modal, Escape order, outside-click dismiss, rename / memory modals.
import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import presetsModule from '../chat/presets.js?v=20261027b9';
import { calendarModule, documentModule } from '../ui/boot/lazyModules.js';
import searchChatModule from '../search/palette.js';
import sessionModule from '../chat/sessions.js';
import memoryModule from '../memory/index.js';
import themeModule from '../ui/theme/index.js?v=20261027b9';
import { apiJson } from '../ui/boot/http.js';
import { API_BASE, el } from './env.js';
import { registerOpener } from '../ui/window/registry.js';

function dismissModal(modal) {
  if (!modal || modal.classList.contains('hidden')) return;
  if (modal.dataset.toolWindow === 'shell' || modal.id === 'doclib-modal') {
    modal.querySelector(':scope > .modal-content > .modal-header > .close-btn')?.click();
    return;
  }
  const content = modal.querySelector('.modal-content') || modal.querySelector('#theme-popup');
  if (content && !content.classList.contains('modal-closing')) {
    content.classList.remove('sheet-ready');
    content.style.transform = '';
    content.style.transition = '';
    content.classList.add('modal-closing');
    // Only while this close runs: a reopen's own animationend must not hide it.
    const onEnd = () => {
      if (!content.classList.contains('modal-closing')) return;
      modal.classList.add('hidden');
      content.classList.remove('modal-closing');
    };
    content.addEventListener('animationend', onEnd, { once: true });
    setTimeout(() => {
      content.removeEventListener('animationend', onEnd);
      if (modal.parentElement && !modal.classList.contains('hidden') && content.classList.contains('modal-closing')) {
        modal.classList.add('hidden'); content.classList.remove('modal-closing');
      }
    }, 250);
  } else {
    if (content) content.classList.remove('sheet-ready', 'modal-closing');
    modal.classList.add('hidden');
  }
}

export { dismissModal };

export function wireModals() {
  const closeCustomPreset = el('close-custom-preset');
  const cancelCustomPreset = el('cancel-custom-preset');
  const saveCustomPreset = el('save-custom-preset');

  if (closeCustomPreset) {
    closeCustomPreset.addEventListener('click', () => {
      el('custom-preset-modal').classList.add('hidden');
    });
  }

  if (cancelCustomPreset) {
    cancelCustomPreset.addEventListener('click', () => {
      el('custom-preset-modal').classList.add('hidden');
    });
  }

  if (saveCustomPreset) {
    saveCustomPreset.addEventListener('click', async () => {
      const activeTab = document.querySelector('.preset-tab.active');
      if (activeTab && activeTab.dataset.chartab === 'group') return;
      await presetsModule.saveCustomPreset(uiModule.showToast, uiModule.showError);
    });
  }


  


  // Close popups one by one with Escape key (topmost first)
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && !e.defaultPrevented) {
      // If a styled dialog is open, let it handle the Escape
      if (uiModule.isStyledDialogOpen?.()) return;

      const editingMemory = document.querySelector('.memory-item-editing');
      if (editingMemory) {
        if (window.memoryModule) window.memoryModule.renderMemoryList();
        return;
      }


      if (searchChatModule && searchChatModule.isOpen()) {
        searchChatModule.closeSearch();
        return;
      }

      const themeModal = document.getElementById('theme-modal');
      if (themeModal && !themeModal.classList.contains('hidden')) {
        themeModule.closePopup();
        return;
      }

      // Calendar.js owns its inner Escape layers.
      if (calendarModule && calendarModule.isCalendarOpen()) {
        return;
      }

      const modelPickerMenu = document.getElementById('model-picker-menu');
      if (modelPickerMenu && modelPickerMenu.classList.contains('open')) {
        modelPickerMenu.classList.remove('open');
        return;
      }

      const modalItemMap = {
        'rename-session-modal': null,
        'rename-ai-modal': null,
        'custom-preset-modal': null,
        'memory-modal': null,
      };

      // Esc in front windowShell window's field closes it via X. Library, Email, Gallery Edit handle own field
      // Escape.
      const own = e.target?.closest?.('.modal[data-tool-window="shell"]');
      if (own && ['gallery-modal', 'automations-modal', 'todos-modal', 'entities-modal'].includes(own.id)) {
        if (window.zOrder?.isFrontWindow && !window.zOrder.isFrontWindow(own)) return;
        own.querySelector(':scope > .modal-content > .modal-header > .close-btn')?.click();
        return;
      }

      for (const modalId of Object.keys(modalItemMap)) {
        const modal = el(modalId);
        if (modal && !modal.classList.contains('hidden')) {
          dismissModal(modal);
          return;
        }
      }

      if (documentModule && documentModule.isPanelOpen()) {
        // If there's a text selection in the document editor, let Escape clear that first
        if (documentModule.hasTextSelection?.()) return;
        documentModule.closePanel('down');
        return;
      }
    }
  });

  document.addEventListener('click', (e) => {
    if (uiModule.isTouchInsideModal()) return;
    const modal = e.target.closest('.modal');
    if (!modal || modal.classList.contains('hidden')) return;
    if (e.target.closest('.modal-content')) return;
    if (modal.classList.contains('small-dialog-overlay')) return;
    dismissModal(modal);
  });
}

export function wireRenameAndMemory() {
  const renameAiOption = el('rename-ai-option');
  const renameAiModal = el('rename-ai-modal');
  const closeRenameAi = el('close-rename-ai');
  const cancelRenameAi = el('cancel-rename-ai');
  const saveAiName = el('save-ai-name');
  const aiNameInput = el('ai-name-input');
  
  if (renameAiOption) {
    renameAiOption.addEventListener('click', () => {
      const currentName = aiNameInput.value;
      renameAiModal.classList.remove('hidden');
    });
  }
  
  if (closeRenameAi) {
    closeRenameAi.addEventListener('click', () => {
      renameAiModal.classList.add('hidden');
    });
  }
  
  if (cancelRenameAi) {
    cancelRenameAi.addEventListener('click', () => {
      renameAiModal.classList.add('hidden');
    });
  }
  
  if (saveAiName) {
    saveAiName.addEventListener('click', async () => {
      const newName = aiNameInput.value.trim();
      
      if (!newName) {
        uiModule.showError('Please enter a name for the AI');
        return;
      }
      
      try {
        const response = await fetch(`${API_BASE}/api/ai/name`, {
          method: 'POST',
          headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({ name: newName })
        });
        
        const result = await response.json();
        if (result.success) {
          uiModule.showToast(`AI renamed to ${newName}`);
          renameAiModal.classList.add('hidden');
          aiNameInput.value = '';
        }
      } catch (e) {
        uiModule.showError('Failed to rename AI: ' + e.message);
      }
    });
  }

  const memoryModal = el('memory-modal');
  const closeMemoryBtn = el('close-memory-modal');

  const closeThemeBtn = el('close-theme-popup');
  if (closeThemeBtn && themeModule) {
    closeThemeBtn.addEventListener('click', () => {
      themeModule.closePopup();
    });
  }

  const renameSessionModal = el('rename-session-modal');
  const closeRenameSession = el('close-rename-session');
  const cancelRenameSession = el('cancel-rename-session');
  const saveSessionName = el('save-session-name');
  const sessionNameInput = el('session-name-input');
  
  if (closeRenameSession) {
    closeRenameSession.addEventListener('click', () => {
      renameSessionModal.classList.add('hidden');
    });
  }
  
  if (cancelRenameSession) {
    cancelRenameSession.addEventListener('click', () => {
      renameSessionModal.classList.add('hidden');
    });
  }
  
  if (saveSessionName) {
    saveSessionName.addEventListener('click', async () => {
      const newName = sessionNameInput.value.trim();
      
      if (!newName) {
        uiModule.showError('Please enter a name for the session');
        return;
      }
      
      try {
        await apiJson(`${API_BASE}/api/session/${sessionModule.getCurrentSessionId()}`, {
          method: 'PATCH', body: { name: newName }, fallback: 'Failed to rename session',
        });
        uiModule.showToast(`Session renamed to ${newName}`);
        renameSessionModal.classList.add('hidden');
        sessionNameInput.value = '';
        const meta = sessionModule.getSessions().find(s => s.id === sessionModule.getCurrentSessionId());
        if (meta) {
          meta.name = newName;
          const ver = window._appVersion ? ` v${window._appVersion}` : '';
          el('current-meta').textContent = `Session: ${meta.name}${meta.model ? ' ' + meta.model.split('/').pop() : ''}${ver}`;
        }
        await sessionModule.loadSessions();
      } catch (e) {
        uiModule.showError(e.message);
      }
    });
  }
  
  if (closeMemoryBtn) {
    closeMemoryBtn.addEventListener('click', () => {
      dismissModal(memoryModal);
    });
  }

  if (memoryModal) {
    const openMemoryWindow = (mode) => {
      if (memoryModule && memoryModule.openMemoryModal) { memoryModule.openMemoryModal(mode === 'skills' ? 'skills' : 'browse'); return; }
      memoryModal.classList.remove('hidden');
      if (mode === 'skills') document.querySelector('.memory-tab[data-memory-tab="skills"]')?.click();
      else {
        if (memoryModule && memoryModule.renderMemoryList) memoryModule.renderMemoryList();
        if (memoryModule && memoryModule.updateMemoryCount) memoryModule.updateMemoryCount();
      }
    };
    registerOpener('memory', () => openMemoryWindow('memory'));
    registerOpener('skills', () => openMemoryWindow('skills'));
  }

  const addMemBtn = el('add-memory-btn');
  if (addMemBtn) {
    addMemBtn.addEventListener('click', memoryModule.addNewMemory);
  }
  
  const newMemoryInput = el('new-memory-input');
  if (newMemoryInput) {
    newMemoryInput.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' && !e.isComposing) {
        e.preventDefault();
        memoryModule.addNewMemory();
      }
    });
  }
  const newMemoryAddBtn = el('new-memory-add-btn');
  if (newMemoryAddBtn) {
    newMemoryAddBtn.addEventListener('click', () => memoryModule.addNewMemory());
  }
}
