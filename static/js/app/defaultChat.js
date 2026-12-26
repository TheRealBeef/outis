import Storage from '../ui/boot/storage.js';
import sessionModule from '../chat/sessions.js';

export let _defaultChat = null;
export function primeDefaultChat() {
  const cachedDefaultChat = Storage.getJSON('outis-default-chat-cache', null);
  if (cachedDefaultChat && cachedDefaultChat.endpoint_url && cachedDefaultChat.model) {
    _defaultChat = cachedDefaultChat;
    window.__outisDefaultChat = cachedDefaultChat;
  }
  // Prime cache for sync readers; later call _refreshDefaultChat(). Redraw picker only on shown new chat (cold
  // load would break #<chat> link).
  _refreshDefaultChat().then(d => {
    if (!d) return;
    try {
      if (sessionModule?.hasPendingChat?.() && !sessionModule?.getCurrentSessionId?.()) sessionModule.updateModelPicker?.();
    } catch (_) {}
  });
}

async function _refreshDefaultChat() {
  try {
    const early = window.__outisDefaultChatFetch;
    window.__outisDefaultChatFetch = null;
    const d = early ? await early : await (await fetch('/api/default-chat')).json();
    if (d && d.endpoint_url && d.model) {
      _defaultChat = d;
      window.__outisDefaultChat = d;
      Storage.setJSON('outis-default-chat-cache', d);
      return d;
    }
  } catch (_) {}
  return null;
}

async function _createDirectChatFromPreferredModel(opts = {}) {
  if (!sessionModule) return false;

  const pending = sessionModule.getPendingChat && sessionModule.getPendingChat();
  if (pending && pending.url && pending.modelId && pending.endpointId) {
    sessionModule.createDirectChat(pending.url, pending.modelId, pending.endpointId, { source: pending.source || 'manual', keepDocument: !!opts.keepDocument });
    return true;
  }

  const sessions = sessionModule.getSessions();
  const currentId = sessionModule.getCurrentSessionId();
  const current = sessions.find(s => s.id === currentId);
  if (current && current.endpoint_url && current.model && current.endpoint_id) {
    sessionModule.createDirectChat(current.endpoint_url, current.model, current.endpoint_id, { keepDocument: !!opts.keepDocument });
    return true;
  }

  const dc = await _refreshDefaultChat();
  if (dc) {
    sessionModule.createDirectChat(dc.endpoint_url, dc.model, dc.endpoint_id, { source: 'default', keepDocument: !!opts.keepDocument });
    return true;
  }

  const withModel = sessions.filter(s => s.endpoint_url && s.model);
  if (withModel.length > 0) {
    const last = withModel[0];
    sessionModule.createDirectChat(last.endpoint_url, last.model, last.endpoint_id, { keepDocument: !!opts.keepDocument });
    return true;
  }

  return false;
}

export { _refreshDefaultChat, _createDirectChatFromPreferredModel };
