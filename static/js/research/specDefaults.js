import { loadSpecs, loadValues } from '../settings/cards.js';

export const SPEC_SETTING_KEYS = Object.freeze({
  format: 'research_default_format',
  style: 'research_default_style',
  length: 'research_default_length',
  depth: 'research_default_depth',
  citation_style: 'research_citation_style',
  questions: 'research_questions',
  followup_questions: 'research_followup_questions',
  personal_context: 'research_personal_context',
});

let _cache = null;

/** {choices: {field: [[value, label]]}, values: {field: settings value}}; null when unreachable. */
export async function researchDefaults({ fresh = false } = {}) {
  if (_cache && !fresh) return _cache;
  try {
    const [specs, settings] = await Promise.all([loadSpecs(), loadValues({ fresh })]);
    const choices = {};
    const values = {};
    for (const [field, key] of Object.entries(SPEC_SETTING_KEYS)) {
      const spec = specs[key] || {};
      choices[field] = (spec.choices || []).map(c => [c.value, c.label]);
      values[field] = settings[key] !== undefined ? settings[key] : spec.default;
    }
    _cache = { choices, values };
    return _cache;
  } catch (_) {
    return null;
  }
}

/** "Default (Full report)" label for ``field``. */
export function defaultLabel(data, field) {
  if (!data) return 'Default';
  const value = data.values[field];
  if (typeof value === 'boolean') return `Default (${value ? 'on' : 'off'})`;
  const hit = (data.choices[field] || []).find(([v]) => v === value);
  return `Default (${hit ? hit[1] : String(value ?? '')})`;
}

/** Forget cached values (Settings change). */
export function invalidateResearchDefaults() { _cache = null; }

if (typeof document !== 'undefined') {
  import('../settings/bus.js').then(({ onSettingsChanged }) => onSettingsChanged(({ keys }) => {
    if (keys.includes('*') || keys.some(k => Object.values(SPEC_SETTING_KEYS).includes(k))) _cache = null;
  })).catch(() => {});
}
