import { apiJson } from '../ui/boot/http.js';
import { el } from '../ui/widgets/dom.js';
import { onlineDot, wakeButton, machineStatuses, machineGit, repoFor, gitStateChip, gitStateText } from './state.js';
import { actionButton } from './actions.js';

const VIEW_TTL_MS = 30000;
const _views = new Map();

function _view(pid, refresh) {
  const hit = _views.get(pid);
  if (hit && Date.now() - hit.at < VIEW_TTL_MS) return hit.promise;
  const promise = apiJson(`/api/machines/projects/${encodeURIComponent(pid)}?refresh=${refresh}`).catch(() => null);
  _views.set(pid, { at: Date.now(), promise });
  return promise;
}

export async function mountLocationExtras(slot, { pid } = {}) {
  if (!slot || !pid) return;
  for (const d of slot.querySelectorAll('[data-loc] .project-repo-online[data-machine]')) {
    if (!d.firstChild) d.append(onlineDot(d.dataset.machine));
  }
  const view = await _view(pid, 'stale');
  if (!view || !slot.isConnected) return;
  const status = await machineStatuses();
  for (const row of slot.querySelectorAll('[data-loc]')) {
    const line = row.querySelector('.project-repo-mstate');
    if (!line) continue;
    const loc = (view.locations || []).find(l => l.id === row.dataset.loc);
    if (!loc) continue;
    const parts = [];
    if (loc.git) parts.push(gitStateChip(loc.git));
    const st = status[loc.machine];
    if (st && st.state === 'offline' && st.can_wake) parts.push(wakeButton(loc.machine));
    for (const a of (view.actions || []).filter(x => x.location_id === loc.id)) parts.push(actionButton(a));
    line.replaceChildren(...parts.filter(Boolean));
  }
}

function _short(st) {
  if (!st || !st.ok) return st ? 'git: not readable' : '';
  let t = st.detached ? 'detached' : (st.branch || '?');
  if (st.ahead) t += ` +${st.ahead}`;
  if (st.behind) t += ` -${st.behind}`;
  if (st.uncommitted) t += ` · ${st.uncommitted} changed`;
  return t;
}

export function mountCardMachines(card) {
  for (const chip of card.querySelectorAll('.project-card-place[data-machine]')) {
    const m = chip.dataset.machine;
    chip.prepend(onlineDot(m));
    machineGit(m, 'stale').then((git) => {
      const st = git && repoFor(git, chip.dataset.path);
      if (!st || !chip.isConnected) return;
      chip.after(el('span', { class: 'project-badge machine-git-chip', title: `${m} ${chip.dataset.path}: ${gitStateText(st)}` }, _short(st)));
    });
  }
}
