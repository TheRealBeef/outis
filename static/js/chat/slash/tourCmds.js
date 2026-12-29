import Storage from '../../ui/boot/storage.js';
import { BRAND_NAME } from '../../ui/theme/branding.js';
import { PROMPT_IDEAS } from '../promptIdeas.js';
import { openWindow } from '../../ui/window/registry.js';
import { runTour, waitForVisible } from '../../ui/widgets/tour.js';
import { apiJson } from '../../ui/boot/http.js';
import { slashState } from './state.js';
import { slashReply, typewriterReply } from './shared.js';
import { _cmdSettings } from './uiCmds.js';
import { _pickFlow } from './flowCmds.js';


async function _hasConfiguredModels() {
  if (document.querySelector('#models .models-row')) return true;
  try {
    const data = await apiJson(`${slashState.API_BASE}/api/models`);
    return (data.items || []).some(item =>
      ((item.models || []).length > 0 || (item.models_extra || []).length > 0) && item.url);
  } catch {
    return false;
  }
}

function _tour(opts) {
  return runTour({ say: typewriterReply, notify: slashReply, ...opts });
}

const _click = (sel) => document.querySelector(sel)?.click();

export async function _cmdDemo(args, ctx) {
  if (!(await _hasConfiguredModels())) {
    await typewriterReply('Before the tour, add your first AI endpoint with /setup or in /settings.');
    return true;
  }
  await _tour({
    clearComposer: false,
    outline: true,
    haloAlways: false,
    stream: true,
    arrow: true,
    skipMissing: true,
    advanceOnPress: true,
    beforeDelay: 0,
    stepGap: 750,
    async intro(tour) {
      await typewriterReply('Welcome to ' + BRAND_NAME + '! Lets begin the tour!');
      await tour.sleep(900);
      try {
        const st = Storage.getJSON(Storage.KEYS.TOGGLES, {});
        st.web_chat = false;
        st.web_agent = false;
        Storage.setJSON(Storage.KEYS.TOGGLES, st);
        const wbtn = document.getElementById('web-toggle-btn');
        if (wbtn && wbtn.classList.contains('active')) wbtn.click();
        wbtn?.classList.remove('active');
        const webCb = document.getElementById('web-toggle');
        if (webCb) webCb.checked = false;
      } catch {}
    },
    steps: [
      { sel: '#top-new-chat', text: 'Start a new chat here. <b>Click it.</b> You can do it!', click: 'only' },
      { sel: '#model-picker-btn', text: 'Pick your LLM, Local or API.', click: 'also', event: 'outis:model-picked' },
      { sel: '#persona-chip', text: '<b>Personas</b> decide how ' + BRAND_NAME + ' works: most can use tools (create a theme, download a model, make a daily automation, organise things), some only talk. Edit them in Settings &gt; Personas.', click: 'also' },
      { sel: '#chat-type-btn', text: 'What should this chat do? <b>Auto</b> lets the agent pick; <b>Ask</b> only looks and answers; <b>Plan</b> makes a plan first; <b>Goal</b> keeps working until it is done; <b>Research</b> writes a report.', click: 'also' },
      { sel: '#web-toggle-btn', text: 'Toggle tools like <b>web search</b>. ' + BRAND_NAME + ' comes with private built-in <b>SearXNG</b> search.', click: 'only' },
      { sel: '#overflow-plus-btn', text: 'More tools can be found here, or on the stripes at the window edges. <b>Click to peek.</b>',
        click: 'also', pulseNext: true, afterDelay: 2200 },
      { sel: '#message', text: 'Write your prompt here. Drag and drop files to attach them. <b>@</b> picks an entity; <b>#</b> a note, to-do or doc; <b>+</b> a file; <b>~</b> a chat. <b>/prompt</b> for random prompt, <b>/help</b> for more.',
        enter: true, finishLabel: true,
        before() { document.getElementById('overflow-menu')?.classList.add('hidden'); },
        async afterNext(tour) {
          if (!slashState._isStreamingFn()) return;
          tour.hideTip();
          await tour.until(() => !slashState._isStreamingFn(), 300);
          await tour.sleep(400);
        } },
    ],
    doneText: BRAND_NAME + ' is yours to explore, enjoy the voyage!',
  });
  return true;
}

export async function _cmdTourTheme(args, ctx) {
  const tab = (id) => _click('#theme-modal .admin-tab[data-tab="' + id + '"]');
  const custom = () => tab('theme-tab-customize');
  await _tour({
    window: '#theme-modal',
    open: () => openWindow('theme'),
    openFail: 'Could not open Theme. Try Settings > Appearance > Theme...',
    steps: [
      { sel: '#theme-popup',
        text: '<b>Welcome to Theme.</b> ' + BRAND_NAME + ' is yours to customise!',
        placement: 'center-above',
        before: () => tab('theme-tab-browse') },
      { sel: '#themeGrid',
        text: 'Try a <b>default theme</b> — or build your own with <b>Customise</b>.',
        extraSel: '#theme-tabs .lib-tab[data-tab="theme-tab-customize"]',
        click: 'also' },
      { sel: '#theme-harmony-card',
        text: 'Build a quick theme with <b>colour harmony</b> — pick one accent colour, hit Generate, and a matching palette falls out.',
        before: custom, click: 'also' },
      { sel: '#themeCustom',
        text: 'Want finer control? <b>Edit each colour individually</b> here — the page updates live.',
        before: custom, click: 'also' },
      { sel: '#theme-bg-pattern-select',
        text: 'Add a <b>background animation</b> — rain, petals, constellations, sparkles, embers…',
        before: custom, click: 'also' },
      { sel: '#theme-opacity-wrap',
        text: '<b>Peek</b> fades this window so you can see the page behind it while you tweak.',
        before: custom, click: 'also' },
    ],
    doneText: 'That’s Theme. Make it yours.',
  });
  return true;
}

export async function _cmdTourSettings(args, ctx) {
  const nav = (tab) => _click('#settings-modal .settings-nav-item[data-settings-tab="' + tab + '"]');
  const navStep = (tab, text) => ({
    sel: '#settings-modal .settings-nav-item[data-settings-tab="' + tab + '"]', text, before: () => nav(tab),
  });
  await _tour({
    window: '#settings-modal',
    open: () => _cmdSettings([], ctx),
    openFail: 'Could not open Settings. Try clicking the gear icon first.',
    steps: [
      { sel: '#settings-modal .modal-content',
        text: '<b>Welcome to Settings.</b> HOW EXCITING.',
        placement: 'center-above' },
      navStep('hosts', '<b>Hosts</b> — add the machine that serves your models first (LM Studio, Ollama, vLLM, llama.cpp). Cloud APIs are optional. Which models show in the picker, and their settings, live in the <b>Models</b> window.'),
      navStep('roles', '<b>Roles</b> — who does what: the main model for chats, a small <b>utility</b> model for chores (titles, summaries, compaction), plus vision, images, research and embeddings.'),
      navStep('integrations', '<b>Integrations</b> — wire up email, calendar, contacts here (per-account).'),
      navStep('search', '<b>Tools</b> — one page per tool: Research &amp; Web (your own search provider, or the bundled <b>SearXNG</b>), Library, Projects, Tasks, Email, Automations, Lookout, Entities, Memory, Voice, Wizards.'),
      navStep('appearance', '<b>Appearance</b> — too many tools you don\'t need? Adjust them here! Pick a layout, where windows open and which composer buttons show.'),
      navStep('email', '<b>Email</b> — sync schedule, drafts, snooze defaults — everything email-flow related.'),
      navStep('notifications', '<b>Notifications</b> — how ' + BRAND_NAME + ' delivers reminders (browser, Outis app, email, webhook).'),
    ],
    onFinish: () => nav('hosts'),
    doneText: 'See? Not so bad. Tweak away.',
  });
  return true;
}

export async function _cmdTourStudio(args, ctx) {
  const tab = (t) => _click('#gallery-modal .gallery-tab[data-tab="' + t + '"]');
  await _tour({
    window: '#gallery-modal',
    open: () => openWindow('studio'),
    openFail: 'Could not open Studio. Try clicking the Studio tool first.',
    steps: [
      { sel: '#gallery-modal .modal-content',
        text: '<b>Welcome to Studio.</b> Make pictures and animations here; your photos and albums are in Library &gt; Gallery.',
        placement: 'center-above',
        before: () => tab('create') },
      { sel: '#gallery-modal .gallery-tab[data-tab="create"]',
        text: '<b>Create</b> — a picture from a prompt, or a chart, card or animation from a form.',
        before: () => tab('create') },
      { sel: '#gallery-modal .gallery-tab[data-tab="editor"]',
        text: '<b>Edit</b> — the image editor. Honestly still WIP, so explore as you want.',
        before: () => tab('editor') },
      { sel: '#gallery-modal .gallery-tab[data-tab="library"]',
        text: '<b>Animation library</b> — rigs, motions, looks, storyboards and sounds, in folders, tags and collections.',
        before: () => tab('library') },
    ],
    onFinish: () => tab('create'),
    doneText: 'That\'s Studio. Editor is rough — feedback welcome.',
  });
  return true;
}

export async function _cmdTourBrain(args, ctx) {
  const tab = (name) => _click(`.memory-tab[data-memory-tab="${name}"]`);
  await _tour({
    window: '#memory-modal',
    open: () => openWindow('memory'),
    openFail: 'Could not open Memory. Try clicking the Memory tool first.',
    beforeDelay: 180,
    steps: [
      { sel: '#memory-modal .memory-modal-content',
        text: '<b>Memory</b> is where your memories are. You can edit them, or add new ones under <b>Add</b>. Wow.',
        before: () => tab('browse'),
        placement: 'center-above' },
      { sel: '#memory-tidy-btn',
        text: '<b>Tidy</b> merges duplicate memories and folds trusted ones into their wiki pages, as one run you can undo. The arrow beside it runs one step.',
        before: () => tab('browse') },
      { sel: '.memory-tab-panel[data-memory-panel="skills"]',
        text: '<b>Skills</b> are basically your AI’s memory for improving its abilities.',
        before: () => tab('skills') },
      { sel: '#memory-modal [data-open-settings-page="memory"]',
        text: '<b>Settings</b> opens Settings › Memory &amp; Skills: auto extraction, retrieval rules and how strong skills need to be before they are tagged.' },
    ],
    doneText: 'That’s Memory — memories, skills, tidy, and settings in one place.',
  });
  return true;
}

const _AUTOMATIONS_WINDOW = {
  window: '#automations-modal',
  open: () => openWindow('automations'),
  openFail: 'Could not open Automations. Try clicking the Automations tool first.',
};

export async function _cmdTourAutomation1(args, ctx) {
  const result = await _tour({
    ..._AUTOMATIONS_WINDOW,
    steps: [
      { sel: '#automations-modal .modal-content',
        text: '<b>Welcome to Automations.</b> Manage all your AI background work here.' },
      { sel: '#automations-filter-chips',
        text: 'Automations are <b>paused by default</b> — open one to resume it, or use <b>Select</b> to pause or resume several at once.' },
      { sel: '#automations-modal .modal-body',
        text: 'When enabled, Automations use the <b>utility model configured in Settings</b> for cleanup and organisation jobs.' },
    ],
    continuePrompt: {
      label: 'continue →',
      text: '<b>Part 1 done.</b> Want to keep going into <b>adding & managing automations</b>?',
    },
    doneText: 'Use Automations when you want ' + BRAND_NAME + ' to handle background housekeeping.',
  });
  if (result === 'continue') return _cmdTourAutomation2(args, ctx);
  return true;
}

export async function _cmdTourAutomation2(args, ctx) {
  const modal = () => document.getElementById('automations-modal');
  await _tour({
    ..._AUTOMATIONS_WINDOW,
    steps: [
      { sel: '#automations-new-btn',
        text: '<b>New automation</b> starts from a template, with the assistant, or from a blank form: scheduled prompts, research jobs, actions, event triggers, or webhooks.' },
      { sel: '#automation-ai-input',
        text: 'On a blank form you can just describe the automation in plain language. Example: “weekday mornings summarise unread email”.',
        before: () => { _click('#automations-new-btn'); _click('.automation-dropdown [data-new-kind="blank"]'); } },
      { sel: '#automation-form-save, #automations-modal .automations-tab[data-tab="list"]',
        text: 'Automations can be edited, paused, resumed, run now, or deleted from their cards.',
        before: () => _click('#automations-modal .automations-tab[data-tab="list"]') },
      { sel: '#message',
        text: 'You can also <b>just ask in chat</b> — say "every weekday at 9am check for urgent emails" and ' + BRAND_NAME + ' will create the automation for you.',
        before: () => modal()?.classList.add('hidden'),
        after: () => modal()?.classList.remove('hidden') },
    ],
    doneText: 'That\'s Automations. Have it run the background bits so you can stay in chat.',
  });
  return true;
}

export async function _cmdTourResearch(args, ctx) {
  const ensureSettingsOpen = () => {
    const body = document.getElementById('research-settings-body');
    const toggle = document.getElementById('research-settings-toggle');
    if (body && toggle && body.style.display === 'none') toggle.click();
  };
  await _tour({
    window: '#research-overlay',
    open: () => openWindow('research'),
    openFail: 'Could not open Research. Try clicking the Research tool first.',
    steps: [
      { sel: '#research-pane',
        text: '<b>Welcome to Research!</b> An LLM-in-the-loop agent that plans the search, queries the web, extracts findings, and writes you a full report.',
        placement: 'center-above' },
      { sel: '#research-query',
        text: 'Type what you want researched here. Be specific — <i>"compare X vs Y for Z"</i> beats <i>"tell me about X"</i>.' },
      { sel: '#research-settings-body',
        text: '<b>Rounds</b> is how long the model will keep searching for. You can set to <b>Auto</b>, or go deeper/quicker depending on preference.',
        before: ensureSettingsOpen },
      { sel: '#research-pane',
        text: 'When a report finishes you can <b>discuss the results with the LLM</b> in chat, or open the full <b>visual HTML report</b> — sources, images, the works.',
        placement: 'center-above' },
    ],
    doneText: 'That’s Research — hit Start or queue up many. Past research is listed here too.',
  });
  return true;
}

async function _openLatestDocForTour() {
  let firstDocId = null;
  try {
    const r = await fetch('/api/documents/library?limit=1&sort=recent', { credentials: 'same-origin' });
    if (r.ok) {
      const data = await r.json();
      if (data.documents && data.documents.length) firstDocId = data.documents[0].id;
    }
  } catch (_) {}
  if (!firstDocId || !window.documentModule || !window.documentModule.loadDocument) {
    return 'All yours — create or import a doc, then run /tour-library again to see the editor.';
  }
  _click('#doclib-close');
  await new Promise(r => setTimeout(r, 200));
  try { await window.documentModule.loadDocument(firstDocId); } catch (_) {}
  if (!(await waitForVisible('#doc-editor-pane'))) {
    return 'All yours — open a doc and run /tour-library again for the editor walkthrough.';
  }
  return true;
}

export async function _cmdTourLibrary(args, ctx) {
  await _tour({
    window: '#doclib-modal',
    open: () => openWindow('library'),
    openFail: 'Could not open Library. Try clicking the Library tool first.',
    steps: [
      { sel: '#doclib-modal .doclib-modal-content',
        text: '<b>Welcome to Library!</b> Your hub for <b>Chats</b>, <b>Documents</b>, <b>Research</b>, and <b>Archive</b> — search, sort and tidy!',
        placement: 'center-above',
        before: () => {
          const c = document.querySelector('#doclib-modal .doclib-modal-content');
          if (c) {
            c.style.height = '85vh';
            c.style.minHeight = '85vh';
          }
        } },
      { sel: '#doclib-create-btn',
        text: '<b>Create</b> a fresh blank document — click it to try it out! (Or hit <b>Import</b> next to it to bring in a file from disk.)',
        click: 'also' },
      { sel: '#doclib-grid .doclib-card',
        text: 'Each card is a saved document. It’s linked to the chat you created it in — so either <b>clone</b> it for a new chat, or <b>open</b> it in its original.',
        optional: true },
      { sel: '#doc-editor-pane',
        text: '<b>This is your document editor.</b> You can write here, but so can your model.',
        placement: 'center-above',
        prepare: _openLatestDocForTour,
        noBack: true },
      { sel: '#message',
        text: 'Just tell your model what to write or edit.',
        placement: 'center-above' },
      { sel: '#doc-tab-bar',
        text: 'Multiple docs as <b>tabs</b>. Drag to reorder, click <b>+</b> for a new one, click the dots for rename / clone / export / delete.' },
      { sel: '#doc-language-select',
        text: 'Switch the <b>document type</b> — markdown shows a preview, email shows To/Subject/Send, PDF lets you fill blanks with AI.' },
      { sel: '#doc-editor-wrap',
        text: 'Ask the LLM to <i>draft</i>, <i>rewrite</i>, <i>summarise</i>, <i>feedback</i> — edits stream live.' },
    ],
    doneText: 'All yours — write away!',
  });
  return true;
}


export async function _cmdPrompt(args, ctx) {
  const CHAT_CATS = ['chat', 'code', 'agent', 'html'];
  const all = [];
  for (const cat of CHAT_CATS) {
    const list = PROMPT_IDEAS[cat] || [];
    for (const p of list) all.push(p.prompt);
  }
  if (!all.length) { slashReply('No prompts available'); return true; }
  const firstUseKey = 'outis_prompt_command_used';
  const firstUse = !Storage.getBool(firstUseKey);
  const prompt = firstUse
    ? 'i have no imagination help me'
    : all[Math.floor(Math.random() * all.length)];
  if (firstUse) Storage.set(firstUseKey, '1');
  const ta = document.getElementById('message');
  if (ta) {
    setTimeout(() => {
      ta.value = prompt;
      ta.dispatchEvent(new Event('input', { bubbles: true }));
      ta.focus();
    }, 0);
  }
  return true;
}

export async function _cmdSetup(args) {
  const raw = String((args || [])[0] || '').trim().toLowerCase().replace(/-/g, '_');
  const mod = await import('../../settings/wizards/wizardRunner.js');
  if (!raw) { setTimeout(() => mod.openWizardPicker([], { title: 'Set up', kind: 'setup' }), 300); return true; }
  const { all, hit } = await _pickFlow('setup', raw);
  if (!hit) {
    slashReply('Usage: /setup [name]. Set up: ' + all.map((w) => w.id).join(', '));
    return true;
  }
  const opts = hit.id !== 'model_host' ? {}
    : (raw === 'cloud' || raw === 'api') ? { answers: { host_kind: 'Cloud API' }, startAt: 'provider' }
    : (raw === 'local' || raw === 'server') ? { answers: { host_kind: 'Model server' }, startAt: 'host' } : {};
  setTimeout(() => mod.openWizard(hit.id, opts), 300);
  return true;
}


export async function _cmdShortcuts(args, ctx) {
  return _cmdSettings(['shortcuts'], ctx);
}
