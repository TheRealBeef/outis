import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import { invalidateSettings } from '../ui/boot/appConfig.js';
import { emitSettingsChanged } from './bus.js';
import { ApiError, apiJson } from '../ui/boot/http.js';

export async function postSettings(body, { source = '' } = {}) {
  let ok = false;
  try {
    let response;
    try {
      response = await apiJson('/api/auth/settings', { body, raw: true, fallback: 'Failed to save' });
    } catch (e) {
      if (e.status !== 403) throw e;
      const error = new ApiError('Admin access is required to change these settings.', 403, e.data);
      uiModule.showError(error.message);
      throw error;
    }
    ok = true;
    return response;
  } finally {
    invalidateSettings();
    if (ok && body && typeof body === 'object') emitSettingsChanged(Object.keys(body), { source });
  }
}
