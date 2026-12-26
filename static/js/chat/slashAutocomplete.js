import { loadSlashCommands } from '../ui/boot/lazyModules.js';
import { attachTriggerPopup } from './triggerPopup.js';
import { apiJson } from '../ui/boot/http.js';

const POPUP_ID = 'slash-autocomplete';
const MAX_VISIBLE = 14;

const EXCLUDED = new Set(['flip','roll','8ball','fortune','odyssey','ascii']);

function _flatten(COMMANDS) {
  const out = [];
  const seen = new Set();

  for (const [name, def] of Object.entries(COMMANDS)) {
    if (EXCLUDED.has(name)) continue;
    if (def.hidden) continue;
    if (def.handler) {
      seen.add(`/${name}`);
      out.push({
        token: `/${name}`,
        aliases: (def.alias || []).map(a => `/${a}`),
        category: def.category || '',
        help: def.help || '',
        usage: def.usage || '',
      });
    }
    if (def.subs) {
      for (const [sub, sdef] of Object.entries(def.subs)) {
        if (sub.startsWith('_')) continue;
        if (sdef.hidden) continue;
        const tok = `/${name} ${sub}`;
        seen.add(tok);
        out.push({
          token: tok,
          aliases: (sdef.alias || []).map(a => `/${name} ${a}`),
          category: def.category || '',
          help: sdef.help || '',
          usage: sdef.usage || '',
        });
      }
    }
  }

  return out;
}

async function _loadSkillEntries() {
  try {
    const data = await apiJson('/api/skills/slash-catalog');
    return (Array.isArray(data.skills) ? data.skills : []).map(s => ({
      token: s.token || `/${s.name}`,
      aliases: [],
      category: s.category || 'Skills',
      help: s.help || 'Run skill',
      usage: s.usage || `${s.token || `/${s.name}`} <request>`,
    })).filter(e => e.token && e.token.startsWith('/'));
  } catch {
    return [];
  }
}

async function _projectItems(q) {
  try {
    const { projectNames } = await import('./slash/projectCmd.js');
    const words = String(q || '').toLowerCase().split(/\s+/).filter(Boolean);
    return (await projectNames()).filter(p => words.every(w => p.name.toLowerCase().includes(w)))
      .slice(0, MAX_VISIBLE).map(p => ({ token: `/project ${p.name}`, aliases: [], category: 'Projects',
        help: [p.category, p.status && p.status !== 'active' ? p.status : ''].filter(Boolean).join(' · '), usage: '' }));
  } catch { return []; }
}

function _scoreMatch(entry, query) {
  const q = query.toLowerCase();
  const t = entry.token.toLowerCase();
  if (t === q) return 1000;
  if (t.startsWith(q)) return 500 + (50 - Math.min(50, t.length - q.length));
  for (const a of entry.aliases) {
    const al = a.toLowerCase();
    if (al === q) return 900;
    if (al.startsWith(q)) return 400;
  }
  if (t.includes(q)) return 100;
  if (entry.help.toLowerCase().includes(q.slice(1))) return 25;
  return 0;
}

function _exactCommandGroupItems(all, query) {
  const q = query.toLowerCase();
  if (!/^\/[a-z0-9_-]+$/i.test(q)) return [];
  const parent = all.find(entry => entry.token.toLowerCase() === q);
  if (!parent) return [];
  const prefix = q + ' ';
  const children = all.filter(entry => entry.token.toLowerCase().startsWith(prefix));
  if (!children.length) return [];
  return children.concat(parent);
}

export function initSlashAutocomplete(textarea) {
  if (!textarea || textarea._slashAcWired) return;
  textarea._slashAcWired = true;

  let all = [];
  let skills = [];
  let commands = null;
  const merge = () => {
    const base = commands ? _flatten(commands) : [];
    const seen = new Set(base.map(e => e.token));
    for (const entry of skills) {
      if (seen.has(entry.token)) continue;
      seen.add(entry.token);
      base.push(entry);
    }
    all = base;
  };
  let loading = null;
  const ensureCommands = () => {
    if (commands) return Promise.resolve();
    if (!loading) {
      loading = loadSlashCommands().then((m) => {
        commands = m.COMMANDS || {};
        merge();
      }).catch(() => { loading = null; });
    }
    return loading;
  };

  const popup = attachTriggerPopup(textarea, {
    id: POPUP_ID,
    label: 'Slash commands',
    maxHeight: 360,
    width: { min: 280, max: 520 },
    clamp: false,
    refreshOn: ['focus'],
    match: (field) => {
      const v = field.value;
      if (!v.startsWith('/') || v.includes('\n')) return null;
      return { start: 0, end: v.length, query: v.trim() };
    },
    search: async (m) => {
      const proj = /^\/project\s+(.*)$/i.exec(m.query);
      if (proj) return _projectItems(proj[1]);
      await ensureCommands();
      const groupItems = _exactCommandGroupItems(all, m.query);
      if (groupItems.length) return groupItems.slice(0, MAX_VISIBLE);
      const ranked = all
        .map(e => ({ e, s: _scoreMatch(e, m.query) }))
        .filter(x => x.s > 0)
        .sort((a, b) => b.s - a.s)
        .slice(0, MAX_VISIBLE)
        .map(x => x.e);
      const order = [];
      for (const e of ranked) if (!order.includes(e.category || '')) order.push(e.category || '');
      return order.flatMap(c => ranked.filter(e => (e.category || '') === c));
    },
    row: (it) => ({ token: it.token, help: it.help, usage: it.usage, category: it.category || '' }),
    empty: (m) => (m.query.includes(' ') ? null : `No commands match ${m.query}`),
    passEnter: (m, items) => items.some(it => it.token === m.query || it.aliases.includes(m.query)),
    pick: (it) => {
      textarea.value = it.token + ' ';
      textarea.dispatchEvent(new Event('input', { bubbles: true }));
      textarea.focus();
      const len = textarea.value.length;
      textarea.setSelectionRange(len, len);
    },
  });

  _loadSkillEntries().then(skillEntries => {
    if (!skillEntries.length) return;
    skills = skillEntries;
    merge();
    if (popup.isOpen()) popup.refresh();
  });
}

export default { initSlashAutocomplete };
