import chatWizard, { startChatWizard, stopChatWizard } from '../settings/wizards/chatWizard.js';

/** Whether open chat is in automation wizard (as last seen). */
export function isActive() { return chatWizard.isActive('automation'); }

export async function stopAutomationWizard() { return stopChatWizard(); }

/** Start wizard. `text` goes straight to chat; empty shows gallery. `opts.direct`: skip gallery. */
export async function startAutomationWizard(text = '', opts = {}) {
  const t = String(text || '').trim();
  if (t || opts.direct) return startChatWizard('automation', { text: t });
  const mod = await import('../settings/wizards/wizardRunner.js');
  return mod.openWizard('automation');
}

const automationWizard = { startAutomationWizard, stopAutomationWizard, isActive };
window.automationWizard = automationWizard;
export default automationWizard;
