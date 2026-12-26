import { postSettings } from './api.js';
import { errorText } from '../ui/widgets/panelStates.js';

/** POST one change via settings/api.js; resolves '' or server's reason. */
export async function postSetting(payload, { source = '' } = {}) {
  try {
    await postSettings(payload, { source });
    return '';
  } catch (e) {
    if (e && e.status === 403) return 'Admin access is required to change these settings.';
    return errorText(e, 'Failed to save.');
  }
}
