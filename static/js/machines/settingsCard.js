// Settings > Integrations > Machines (card "integrations.machines" in settings/cardDefs.js). Rows of the
// `machines` setting through /api/machines (admin, browser only), host-key trust (fingerprint shown first, never
// accepted on first contact) and a guard check per machine. Online dot + Wake per row; Details = the machine card
// (git state of its repos, run actions).

import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import { apiJson } from '../ui/boot/http.js';
import { el, btn } from '../ui/widgets/dom.js';
import { errorText } from '../ui/widgets/panelStates.js';
import { compactTable } from '../settings/kit.js';
import { emitSettingsChanged } from '../settings/bus.js';
import { onlineDot, wakeButton, machineGit, gitStateChip, refreshMachineStatus } from './state.js';
import { actionButton } from './actions.js';

const KINDS = [['server', 'Server'], ['desktop', 'Desktop'], ['laptop', 'Laptop'], ['other', 'Other']];
const WOL_VIA = [['auto', 'Automatic'], ['outis', 'Outis container (host networking)'], ['host', 'Run on host machine']];

function _note(text, attrs = {}) {
  return el('div', { class: 'admin-toggle-sub', ...attrs }, text);
}

function _field(label, input) {
  return el('label', { class: 'settings-row' }, el('span', { class: 'settings-label' }, label), input);
}

function _manualLink(text = 'Set-up steps: Manual > Machines') {
  return btn(text, 'admin-btn-sm', () => { try { window.libraryModule?.openPage?.('Manual/Machines.md'); } catch (_) { /* Library not ready */ } },
    { attrs: { 'data-machine-manual': '' } });
}

async function _sshKeys() {
  try { return ((await apiJson('/api/keyvault/entries')).entries || []).filter(e => e.kind === 'ssh').map(e => e.name); } catch (_) { return null; }
}

export function machinesCard(ctx) {
  const id = (s) => (ctx.isPage ? s : null);
  const list = el('div', { class: 'set-machines', id: id('set-machines'), 'data-setting-key': 'machines' });
  const detail = el('div', { class: 'settings-col', 'aria-live': 'polite' });
  const add = btn('Add machine', 'admin-btn-sm', () => edit(null), { attrs: { 'data-machine-add': '' } });
  let rows = [];
  let sig = null;

  async function load() {
    try {
      rows = (await apiJson('/api/machines')).machines || [];
      draw();
    } catch (e) {
      list.replaceChildren(_note(e.status === 403 ? 'Admin access is required.' : errorText(e, 'Could not load the machines.'), { role: 'alert' }));
    }
  }

  function draw() {
    if (!rows.length) {
      list.replaceChildren(el('div', { class: 'settings-col' },
        _note('No machines yet. Add the PCs and servers your projects live on; give one an SSH target and a Keys entry to start Claude Code there.'),
        el('div', { class: 'settings-row' }, _manualLink())));
      return;
    }
    list.replaceChildren(compactTable({
      label: 'Machines',
      columns: [{ key: 'on', label: '' }, { key: 'name', label: 'Name' }, { key: 'kind', label: 'Kind' }, { key: 'ssh', label: 'SSH' },
        { key: 'hk', label: 'Host key' }, { key: 'act', label: '' }],
      rows: rows.map((m) => ({ cells: {
        on: el('span', { class: 'set-machine-status' }, onlineDot(m.name), m.mac ? wakeButton(m.name) : null),
        name: el('span', { title: m.notes || null }, m.name, m.run_on_host ? el('span', { class: 'admin-toggle-sub' }, ' (Run on host)') : null),
        kind: (KINDS.find(([k]) => k === m.kind) || [m.kind, m.kind])[1],
        ssh: m.ssh_target ? `${m.ssh_target}${m.port ? ':' + m.port : ''} · ${m.key || 'no Keys entry'}` : 'none',
        hk: !m.ssh_target ? '' : (m.host_keys || []).length ? `trusted (${m.host_keys.map((k) => k.fingerprint).join(', ')})` : 'not trusted',
        act: el('span', { class: 'set-machine-actions' },
          btn('Details', 'admin-btn-sm', () => card(m), { attrs: { 'data-machine-details': m.name } }),
          btn('Edit', 'admin-btn-sm', () => edit(m), { attrs: { 'data-machine-edit': m.name } }),
          m.ssh_target ? btn('Host key', 'admin-btn-sm', () => hostKey(m), { attrs: { 'data-machine-hostkey': m.name } }) : null,
          m.ssh_target && m.key ? btn('Check guard', 'admin-btn-sm', () => check(m), { attrs: { 'data-machine-check': m.name } }) : null,
          btn('Remove', 'admin-btn-sm', () => remove(m), { attrs: { 'data-machine-remove': m.name } })),
      } })),
    }));
  }

  function changed() {
    emitSettingsChanged(['machines'], { source: 'machines' });
  }

  function edit(m) {
    const name = el('input', { class: 'settings-select', value: m ? m.name : '', placeholder: 'desktop', maxlength: '32', 'data-machine-field': 'name' });
    const kind = el('select', { class: 'settings-select', 'data-machine-field': 'kind' },
      KINDS.map(([v, label]) => el('option', { value: v, selected: (m ? m.kind : 'desktop') === v || null }, label)));
    const target = el('input', { class: 'settings-select', value: m ? m.ssh_target : '', placeholder: 'user@host (empty = no SSH)', 'data-machine-field': 'ssh_target' });
    const port = el('input', { class: 'settings-select', type: 'number', min: '0', max: '65535', value: m && m.port ? String(m.port) : '', placeholder: '22', 'data-machine-field': 'port' });
    const key = el('select', { class: 'settings-select', 'data-machine-field': 'key' }, el('option', { value: m ? m.key : '' }, m && m.key ? m.key : 'Loading Keys…'));
    _sshKeys().then((names) => {
      const cur = m ? m.key : '';
      const list = names && cur && !names.includes(cur) ? [cur, ...names] : (names || (cur ? [cur] : []));
      key.replaceChildren(el('option', { value: '' }, names && !names.length ? 'No SSH keys in Keys yet' : 'None (no SSH)'),
        ...list.map(n => el('option', { value: n, selected: n === cur || null }, n)));
    });
    const notes = el('textarea', { class: 'settings-select', rows: '2', maxlength: '500', placeholder: 'Where it is, what lives there', 'data-machine-field': 'notes' }, m ? m.notes : '');
    const mac = el('input', { class: 'settings-select', value: m ? m.mac || '' : '', placeholder: 'aa:bb:cc:dd:ee:ff (empty = no Wake)', 'data-machine-field': 'mac' });
    const bcast = el('input', { class: 'settings-select', value: m ? m.wol_broadcast || '' : '', placeholder: "255.255.255.255 or your LAN's .255 address", 'data-machine-field': 'wol_broadcast' });
    const via = el('select', { class: 'settings-select', 'data-machine-field': 'wol_via' },
      WOL_VIA.map(([v, label]) => el('option', { value: v, selected: ((m && m.wol_via) || 'auto') === v || null }, label)));
    const onHost = el('input', { type: 'checkbox', checked: m && m.run_on_host ? true : null, 'data-machine-field': 'run_on_host' });
    const msg = el('div', { class: 'admin-toggle-sub', role: 'status' });
    const save = btn('Save', 'admin-btn-sm primary', async () => {
      save.disabled = true;
      try {
        const body = { name: name.value.trim(), kind: kind.value, ssh_target: target.value.trim(),
          port: Number(port.value || 0), key: key.value.trim(), notes: notes.value,
          mac: mac.value.trim(), wol_broadcast: bcast.value.trim(), wol_via: via.value, run_on_host: onHost.checked };
        if (m) body.replace = m.name;
        await apiJson('/api/machines', { body, fallback: 'Not saved' });
        detail.replaceChildren();
        changed();
        await load();
      } catch (e) {
        msg.textContent = errorText(e, 'Not saved');
      } finally {
        save.disabled = false;
      }
    });
    const cancel = btn('Cancel', 'admin-btn-sm', () => detail.replaceChildren());
    detail.replaceChildren(
      el('div', { class: 'settings-label' }, m ? `Edit ${m.name}` : 'New machine'),
      _field('Name', name), _field('Kind', kind), _field('SSH target', target), _field('Port', port),
      _field('Keys entry', key), _field('Notes', notes),
      _field('Run on host', el('span', { class: 'settings-row' }, onHost, el('span', { class: 'admin-toggle-sub' }, 'This is the machine "Run on host" reaches: its project folders get git state over that SSH.'))),
      _field('MAC address', mac), _field('Wake broadcast', bcast), _field('Wake sent from', via),
      _note('Wake needs Wake-on-LAN on in the machine\'s firmware / network card. Automatic sends from Outis when it runs on host networking, else from the Run on host machine.'),
      _note('The SSH key only runs the Outis guard on that machine: it can start, stop, report and (if the machine allows it) save Claude Code sessions, read git state and run the actions you stored there, nothing else.'),
      el('div', { class: 'settings-row set-row-actions' }, _manualLink(), cancel, save), msg);
    name.focus();
  }

  async function remove(m) {
    const ok = await uiModule.styledConfirm(`Remove ${m.name}? Its trusted host key is forgotten; project locations that name it keep the name.`,
      { title: 'Remove machine', confirmText: 'Remove', danger: true });
    if (!ok) return;
    try {
      await apiJson(`/api/machines/${encodeURIComponent(m.name)}`, { method: 'DELETE' });
      detail.replaceChildren();
      changed();
      await load();
    } catch (e) {
      uiModule.showToast(errorText(e, 'Not removed'), { kind: 'error' });
    }
  }

  async function hostKey(m) {
    const box = el('div', { class: 'settings-col', 'data-machine-hostkeys': m.name });
    detail.replaceChildren(el('div', { class: 'settings-label' }, `Host key of ${m.name}`), box);
    box.replaceChildren(_note('Asking the machine for its host key…'));
    let scan;
    try {
      scan = await apiJson(`/api/machines/${encodeURIComponent(m.name)}/host-key`);
    } catch (e) {
      box.replaceChildren(_note(errorText(e, 'No host key came back.'), { role: 'alert' }));
      return;
    }
    const keys = scan.keys || [];
    const rowsEl = keys.map((k) => el('div', { class: 'settings-row' },
      el('span', { class: 'set-machine-keys', style: 'flex:1' }, `${k.type} ${k.fingerprint}${k.trusted ? ' (trusted)' : ''}`),
      k.trusted ? null : btn('Trust this host key', 'admin-btn-sm', () => trust([k.fingerprint]), { attrs: { 'data-machine-trust': k.fingerprint } })));
    const forget = (m.host_keys || []).length
      ? btn('Forget trusted key', 'admin-btn-sm', async () => {
        try { await apiJson(`/api/machines/${encodeURIComponent(m.name)}/host-key`, { method: 'DELETE' }); detail.replaceChildren(); await load(); }
        catch (e) { uiModule.showToast(errorText(e, 'Not forgotten'), { kind: 'error' }); }
      }) : null;
    box.replaceChildren(
      _note(`Compare before trusting: on ${m.name} run  ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub  (or the ecdsa / rsa file). Trust only a fingerprint that matches exactly; a changed key without a reason you know of may mean someone is in between.`),
      ...rowsEl, ...(forget ? [el('div', { class: 'settings-row set-row-actions' }, forget)] : []));

    async function trust(fps) {
      try {
        await apiJson(`/api/machines/${encodeURIComponent(m.name)}/host-key`, { body: { fingerprints: fps }, fallback: 'Not trusted' });
        detail.replaceChildren(_note(`Host key of ${m.name} trusted.`));
        await load();
      } catch (e) {
        uiModule.showToast(errorText(e, 'Not trusted'), { kind: 'error' });
      }
    }
  }

  async function check(m) {
    const line = _note('Asking the guard…', { 'data-machine-guard': m.name });
    detail.replaceChildren(el('div', { class: 'settings-label' }, `Guard on ${m.name}`), line);
    try {
      const r = await apiJson(`/api/machines/${encodeURIComponent(m.name)}/sessions`);
      const names = (r.sessions || []).map((s) => `${s.session}${s.running ? ' (running)' : ''}`);
      line.textContent = `The guard answered. Sessions: ${names.length ? names.join(', ') : 'none yet'}. Saving sessions from Outis (Push commands): ${r.allow_push ? 'allowed' : 'off on that machine'}.`;
    } catch (e) {
      line.textContent = errorText(e, 'The guard did not answer.');
      line.setAttribute('role', 'alert');
    }
  }

  async function card(m) {
    const repos = el('div', { class: 'settings-col', 'data-machine-repos': m.name });
    const acts = el('div', { class: 'settings-col', 'data-machine-acts': m.name });
    const refresh = btn('Read git state again', 'admin-btn-sm', () => drawGit('force'), { attrs: { 'data-machine-git-refresh': m.name } });
    detail.replaceChildren(el('div', { class: 'set-machine-card', 'data-machine-card': m.name },
      el('div', { class: 'settings-label' }, el('span', { class: 'set-machine-status' }, onlineDot(m.name), ` ${m.name}`)),
      el('div', { class: 'settings-label' }, 'Repositories'), repos,
      el('div', { class: 'settings-row set-row-actions' }, refresh),
      el('div', { class: 'settings-label' }, 'Actions'), acts));
    refreshMachineStatus();

    async function drawGit(mode) {
      repos.replaceChildren(_note('Reading git state…'));
      refresh.disabled = true;
      const g = await machineGit(m.name, mode);
      refresh.disabled = false;
      if (!g) { repos.replaceChildren(_note('Could not read the git state.', { role: 'alert' })); return; }
      if (g.state === 'off' || g.state === 'offline') { repos.replaceChildren(_note(g.message || 'Git state is off on this machine.')); return; }
      if (g.state === 'error') { repos.replaceChildren(_note(g.message || 'Could not read the git state.', { role: 'alert' })); return; }
      if (!(g.repos || []).length) {
        repos.replaceChildren(_note(g.source === 'host' ? 'No project location on this machine yet.' : 'The guard file names no folders (sessions or repos).'));
        return;
      }
      repos.replaceChildren(el('ul', { class: 'set-machine-repos' }, (g.repos || []).map(r => el('li', { 'data-repo-path': r.path },
        el('span', { class: 'set-machine-keys' }, r.name ? `${r.name}  ${r.path}` : r.path), gitStateChip(r)))));
    }

    async function drawActions() {
      if (!m.ssh_target || !m.key) { acts.replaceChildren(_note('Actions live in the guard file of a machine with SSH.')); return; }
      acts.replaceChildren(_note('Asking the guard…'));
      try {
        const r = await apiJson(`/api/machines/${encodeURIComponent(m.name)}/actions`);
        const list = r.actions || [];
        acts.replaceChildren(
          list.length ? el('div', { class: 'set-machine-actions', style: 'justify-content:flex-start' }, list.map(a => actionButton({ machine: m.name, ...a })))
            : el('div', { class: 'settings-row' }, _note('No actions on this machine yet: add them in its guard file, or turn on saving actions from Outis there.'), _manualLink('How: Manual > Machines')),
          r.allow_action_push ? pushForm() : null);
      } catch (e) {
        acts.replaceChildren(_note(errorText(e, 'The guard did not answer.'), { role: 'alert' }));
      }
    }

    function pushForm() {
      const name = el('input', { class: 'settings-select', placeholder: 'build', maxlength: '48', 'data-action-field': 'name' });
      const cwd = el('input', { class: 'settings-select', placeholder: '/home/you/src/project', 'data-action-field': 'cwd' });
      const cmds = el('textarea', { class: 'settings-select', rows: '2', placeholder: 'One command per line', 'data-action-field': 'commands' });
      const mode = el('select', { class: 'settings-select', 'data-action-field': 'mode' },
        el('option', { value: 'capture' }, 'Run and show the output'), el('option', { value: 'tmux' }, 'Start in tmux'));
      const save = btn('Save action', 'admin-btn-sm', async () => {
        const commands = cmds.value.split('\n').map(s => s.trim()).filter(Boolean);
        const ok = await uiModule.styledConfirm(`Save action ${name.value.trim()} on ${m.name}? Run executes exactly: ${commands.join(' && ')} in ${cwd.value.trim()}.`,
          { title: 'Save an action', confirmText: 'Save' });
        if (!ok) return;
        try {
          await apiJson(`/api/machines/${encodeURIComponent(m.name)}/actions/${encodeURIComponent(name.value.trim())}/push`,
            { body: { cwd: cwd.value.trim(), commands, mode: mode.value, timeout: 60 }, fallback: 'Not saved' });
          drawActions();
        } catch (e) {
          uiModule.showToast(errorText(e, 'Not saved'), { kind: 'error' });
        }
      });
      return el('details', { class: 'settings-col' }, el('summary', { class: 'admin-toggle-sub' }, 'Save an action on this machine (it allows saving actions from Outis)'),
        _field('Name', name), _field('Folder', cwd), _field('Commands', cmds), _field('Mode', mode),
        el('div', { class: 'settings-row set-row-actions' }, save));
    }

    drawGit('stale');
    drawActions();
  }

  ctx.onValues(() => {
    const now = JSON.stringify(ctx.values.machines ?? null);
    if (now === sig) return;
    sig = now;
    load();
  });
  return el('div', { class: 'settings-col' }, list, el('div', { class: 'settings-row set-row-actions' }, add), detail);
}
