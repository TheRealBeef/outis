import { apiJson } from '../../ui/boot/http.js';
import { slashReply } from './shared.js';

let _cache = { at: 0, rows: [] };
const CACHE_MS = 20000;

/** Projects for the switcher and the autocomplete: [{id, name, category, status}]. */
export async function projectNames({ fresh = false } = {}) {
  if (!fresh && Date.now() - _cache.at < CACHE_MS) return _cache.rows;
  const data = await apiJson('/api/projects?status=all');
  _cache = { at: Date.now(), rows: (data.projects || []).map(p => ({ id: p.id, name: p.name || '', category: p.category || '',
    status: p.board_status || p.status || '', tags: p.nav?.tags || [] })) };
  return _cache.rows;
}

/** Exact name (case folded) wins, else the only name containing every word; null when none or several. */
export function pickProject(rows, query) {
  const q = String(query || '').trim().toLowerCase();
  if (!q) return { one: null, some: [] };
  const exact = rows.filter(p => p.name.toLowerCase() === q);
  if (exact.length === 1) return { one: exact[0], some: exact };
  const words = q.split(/\s+/);
  const some = rows.filter(p => words.every(w => p.name.toLowerCase().includes(w)));
  return { one: some.length === 1 ? some[0] : null, some };
}

async function _open(pid) {
  const pm = window.projectsModule || await import('../../projects/index.js');
  await pm.openProject(pid);
}

export async function _cmdProject(args, ctx) {
  const query = (args || []).join(' ').trim();
  const sw = window.chatSwitcher;
  if (!query) { sw?.openProjectSwitcher?.(); return true; }
  let rows = [];
  try { rows = await projectNames({ fresh: true }); } catch (e) { slashReply(`Could not read your projects: ${ctx.esc(e.message || String(e))}`); return true; }
  const { one, some } = pickProject(rows, query);
  if (one) { await _open(one.id); return true; }
  if (!some.length) { slashReply(`No project called "${ctx.esc(query)}". Type /project to pick one.`); return true; }
  sw?.openProjectSwitcher?.(query);
  return true;
}
