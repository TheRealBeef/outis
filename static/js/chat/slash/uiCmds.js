import { BRAND_NAME } from '../../ui/theme/branding.js';
import uiModule from '../../ui/widgets/ui.js?v=20261027b9';
import sessionModule from '../sessions.js';
import themeModule from '../../ui/theme/index.js?v=20261027b9';
import { documentModule } from '../../ui/boot/lazyModules.js';
import workspaceModule from '../../workspace/index.js';
import settingsModule from '../../settings/index.js?v=20261027b9';
import { slashTargets, windowByKey, openWindow } from '../../ui/window/registry.js';
import { presetSlug, nameProblem } from '../../ui/theme/presets.js';
import { esc as _escText } from '../../ui/widgets/escape.js';
import { _applyToggle, _quickToggle, slashReply, typewriterReply } from './shared.js';


export async function _cmdToggleWeb(args, ctx) { const v = (args[0]||'').toLowerCase(); if (v === 'on' || v === 'off') _applyToggle('web', v); else _quickToggle('web'); return true; }
export async function _cmdToggleBash(args, ctx) { const v = (args[0]||'').toLowerCase(); if (v === 'on' || v === 'off') _applyToggle('bash', v); else _quickToggle('bash'); return true; }
export async function _cmdToggleResearch(args, ctx) { const v = (args[0]||'').toLowerCase(); if (v === 'on' || v === 'off') _applyToggle('research', v); else _quickToggle('research'); return true; }
async function _cmdToggleIncognito(args, ctx) {
  const sessions = sessionModule.getSessions();
  const sess = ctx.sid ? sessions.find(s => s.id === ctx.sid) : null;
  if (sess && sess.message_count > 0) {
    slashReply(`Can't toggle Nobody mode mid-conversation — start a new session first`);
    return true;
  }
  const v = (args[0]||'').toLowerCase();
  if (v === 'on' || v === 'off') _applyToggle('incognito', v); else _quickToggle('incognito');
  return true;
}

export async function _cmdToggleDoc(args, ctx) {
  if (documentModule) {
    if (documentModule.isPanelOpen()) {
      documentModule.closePanel();
      const btn = document.getElementById('overflow-doc-btn');
      if (btn) btn.classList.remove('active');
      slashReply('Document editor: closed');
    } else {
      const sessionId = sessionModule && sessionModule.getCurrentSessionId();
      if (sessionId) {
        await documentModule.loadSessionDocs(sessionId);
      } else {
        await documentModule.ensureDocPanel();
      }
      const btn = document.getElementById('overflow-doc-btn');
      if (btn) btn.classList.add('active');
      slashReply('Document editor: opened');
    }
  } else { slashReply('Document module not available'); }
  return true;
}

export async function _cmdWorkspace(args, ctx) {
  const sub = (args[0] || '').toLowerCase();
  const rest = args.slice(1).join(' ').trim();
  const cur = workspaceModule.getWorkspace();
  if (!sub || sub === 'show' || sub === 'status' || sub === 'info') {
    slashReply(cur ? `Workspace: <code>${uiModule.esc(cur)}</code>` : 'No workspace set. Configure a backend default or use <code>/workspace &lt;path&gt;</code> / <code>/workspace pick</code>.');
    return true;
  }
  const setWorkspace = (path) => {
    if (!path) { slashReply('Usage: <code>/workspace &lt;path&gt;</code>'); return true; }
    // Validate server-side first so pill never shows refused workspace.
    workspaceModule.vetAndSetWorkspace(path).then(({ ok, path: resolvedPath }) => {
      if (ok) slashReply(`Workspace set: <code>${uiModule.esc(resolvedPath)}</code>`);
      else slashReply(`Not a usable workspace folder on the ${BRAND_NAME} backend: <code>${uiModule.esc(path)}</code>. If ${BRAND_NAME} is running in Docker, use the container path, usually <code>/app</code>, or use <code>/workspace pick</code>.`);
    });
    return true;
  };
  if (sub === 'set' || sub === 'cd' || sub === 'use') {
    return setWorkspace(rest);
  }
  if (sub === 'clear' || sub === 'off' || sub === 'none' || sub === 'unset') {
    workspaceModule.clearWorkspace();
    slashReply('Workspace cleared.');
    return true;
  }
  if (sub === 'pick' || sub === 'browse' || sub === 'open') {
    workspaceModule.openWorkspaceBrowser();
    return true;
  }
  return setWorkspace(args.join(' ').trim());
}

export async function _cmdToggleShow(args, ctx) {
  const name = (args[0] || '').toLowerCase();
  const val = (args[1] || '').toLowerCase();
  const toggleMap = { web: 'web-toggle', bash: 'bash-toggle', research: 'research-toggle' };
  if (!name || !toggleMap[name]) {
    const status = Object.keys(toggleMap).map(k => {
      const chk = document.getElementById(toggleMap[k]);
      return `  ${k}: ${chk && chk.checked ? 'on' : 'off'}`;
    }).join('\n');
    slashReply(`<pre>Toggles:\n${status}\n\nUsage: /toggle &lt;name&gt; [on|off]</pre>`);
    return true;
  }
  _applyToggle(name, val);
  return true;
}


function _openTargetsText() {
  return slashTargets().map(w => w.key).join(', ');
}

export async function _cmdOpenTarget(key, params = {}) {
  const w = windowByKey(key);
  if (w?.gate && !window.outisWindowGates?.[w.gate]) {
    slashReply(`${w.label}: nothing in this chat yet. Ask the agent to make one.`);
    return true;
  }
  try {
    if (openWindow(key, params)) return true;
  } catch (e) {
    console.warn('/open failed', key, e);
  }
  slashReply(`Could not open ${windowByKey(key)?.label || key}.`);
  return true;
}

async function _cmdOpenUnknown(args, ctx) {
  const raw = (args[0] || '').trim();
  const q = raw.indexOf('?');
  if (q > 0) {
    const key = raw.slice(0, q).toLowerCase();
    if (slashTargets().some(w => w.key === key)) {
      const params = {};
      for (const [k, v] of new URLSearchParams(raw.slice(q + 1))) if (k === 'view' && v) params.view = v.toLowerCase();
      return _cmdOpenTarget(key, params);
    }
  }
  const target = raw.toLowerCase();
  if (!target) slashReply(`Open what? /open ${_openTargetsText()}`);
  else slashReply(`No window called "${ctx.esc(target)}". Try: ${_openTargetsText()}`);
  return true;
}

export function _openSubs() {
  const subs = {
    _unknown: { handler: _cmdOpenUnknown, help: '' },
    settings: { handler: _cmdSettings, alias: [], help: 'Open Settings', usage: '/open settings' },
  };
  for (const w of slashTargets()) {
    const of = w.of ? windowByKey(w.of) : null;
    subs[w.key] = {
      handler: () => _cmdOpenTarget(w.key),
      alias: [],
      help: of ? `Open ${of.label} on its ${w.label} ${w.of === 'library' ? 'tab' : 'view'}` : `Open ${w.label}`,
      usage: w.key === 'tasks' ? '/open tasks[?view=board|matrix|gantt]' : `/open ${w.key}`,
    };
  }
  return subs;
}

export async function _cmdSettings(args, ctx) {
  const tab = (args[0] || '').toLowerCase() || undefined;
  try {
    if (settingsModule && typeof settingsModule.open === 'function') {
      settingsModule.open(tab);
    }
  } catch (e) {
    console.warn('/settings open failed', e);
    slashReply('Could not open Settings.');
    return true;
  }
  return true;
}


/** Settings > Appearance at its Layout card. */
export function openLayoutSettings() {
  try { settingsModule.open('appearance'); } catch (_) { return false; }
  setTimeout(() => document.getElementById('appearance-layout-card')?.scrollIntoView({ block: 'start' }), 0);
  return true;
}

export async function _cmdLayout(args) {
  const name = args.join(' ').trim();
  const L = window.odyLayouts;
  if (!name && openLayoutSettings()) return true;
  if (!L) { slashReply('Layouts are not ready yet.'); return true; }
  if (name && L.apply(name)) return true;
  const list = L.list();
  const builtins = list.filter(p => p.builtin).map(p => p.id).join(', ');
  const saved = list.filter(p => !p.builtin).map(p => _escText(p.name)).join(', ');
  slashReply(`${name ? `No layout "${_escText(name)}". ` : ''}Usage: /layout &lt;name&gt;\nPresets: ${builtins}${saved ? `\nSaved: ${saved}` : ''}`);
  return true;
}

export async function _cmdTheme(args, ctx) {
  const tm = themeModule;
  const sub = (args[0] || '').toLowerCase();
  const custom = tm && tm.getCustomThemes ? tm.getCustomThemes() : {};
  const customNames = Object.keys(custom);
  const presetNames = tm && tm.THEMES ? Object.keys(tm.THEMES) : [];
  if (!sub && openWindow('theme')) return true;
  if (!sub || !tm || !tm.THEMES) {
    const customLabel = customNames.length ? `\nCustom: ${customNames.join(', ')}` : '';
    slashReply(`Usage:\n  /theme &lt;name&gt; — Apply a preset or custom theme\n  /theme save &lt;name&gt; — Save current colors as a custom theme\n  /theme delete &lt;name&gt; — Delete a custom theme\nPresets: ${presetNames.join(', ')}${customLabel}`);
    return true;
  }
  if (sub === 'save' && args[1]) {
    const saveName = presetSlug(args.slice(1).join(' '));
    const s = tm.getSaved();
    const problem = nameProblem(saveName, custom, tm.THEMES, { except: (s && s.name) || '' });
    if (problem) { slashReply(problem); return true; }
    const colors = s ? s.colors : tm.THEMES.dark;
    const look = tm.currentLook ? tm.currentLook() : {};
    if (tm.saveCustomTheme(saveName, colors, { ...(s || {}), ...look }) === 'limit') {
      slashReply('Max custom themes reached. Delete one first.');
      return true;
    }
    if (tm.applyThemeByName) tm.applyThemeByName(saveName, colors);
    else tm.save(saveName, colors);
    await typewriterReply(`Custom theme "${saveName}" saved`);
    return true;
  }
  if (sub === 'delete' || sub === 'del' || sub === 'rm' || sub === 'remove') {
    if (!args[1]) { slashReply('Usage: /theme delete &lt;name&gt; or /theme delete all'); return true; }
    const delArg = args[1].toLowerCase().replace(/\s+/g, '-');
    if (delArg === 'all') {
      if (!customNames.length) { slashReply('No custom themes to delete'); return true; }
      tm.deleteCustomThemesWithUndo(customNames);
      await typewriterReply(`Deleted ${customNames.length} custom theme${customNames.length !== 1 ? 's' : ''}`);
      return true;
    }
    if (!custom[delArg]) { slashReply(`No custom theme "${delArg}"`); return true; }
    tm.deleteCustomThemesWithUndo([delArg]);
    await typewriterReply(`Theme "${delArg}" deleted`);
    return true;
  }
  const name = sub;
  const colors = tm.THEMES[name] || custom[name];
  if (!colors) {
    const customLabel = customNames.length ? ` | Custom: ${customNames.join(', ')}` : '';
    slashReply(`Unknown theme "${name}". Available: ${presetNames.join(', ')}${customLabel}`);
    return true;
  }
  if (tm.applyThemeByName) { tm.applyThemeByName(name, colors); }
  else { tm.applyColors(colors); tm.save(name, colors); }
  const grid = document.getElementById('themeGrid');
  if (grid) {
    grid.querySelectorAll('.theme-swatch').forEach(s => s.classList.remove('active'));
    const sw = grid.querySelector(`[data-theme="${name}"]`);
    if (sw) sw.classList.add('active');
  }
  await typewriterReply(`Theme: ${name}`);
  return true;
}
