import '../ui/widgets/fmtTime.js';
import '../ui/boot/storage.js';
import '../ui/theme/branding.js';
import './tail.js';
import '../vault/promptTemplates.js';
import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import sessionModule from './sessions.js';
import '../models/index.js';
import './renderer.js?v=20261027b9';
import '../ui/widgets/spinner.js';
import '../ui/theme/index.js?v=20261027b9';
import '../ui/boot/lazyModules.js';
import '../workspace/index.js';
import '../settings/index.js?v=20261027b9';
import './promptIdeas.js';
import './summaries.js';
import '../tasks/api.js';
import './quickAdd.js';
import '../ui/window/registry.js';
import '../ui/theme/presets.js';
import { cancelActiveTour } from '../ui/widgets/tour.js';

// Eager module so chat/index.js errors never load this file.
import { typewriterInto } from '../ui/widgets/typewriterInto.js';
import '../ui/widgets/closeIcon.js';
import '../ui/widgets/icons.js';
import '../ui/widgets/escape.js';
import '../ui/widgets/clipboard.js';
import '../ui/boot/http.js';
import { slashState } from './slash/state.js';
import { _addMessage, _invokeSkillByName, _isCmd, _loadSkillSlashCatalog, _persistMsg, slashReply, typewriterReply } from './slash/shared.js';
import { _cmdSessionArchive, _cmdSessionClear, _cmdSessionDelete, _cmdSessionExport, _cmdSessionFork, _cmdSessionImportant, _cmdSessionInfo, _cmdSessionNew, _cmdSessionRename, _cmdSessionSort, _cmdSessionSwitch, _cmdSessionUnimportant } from './slash/sessionCmds.js';
import { _cmdLayout, _cmdSettings, _cmdTheme, _cmdToggleBash, _cmdToggleDoc, _cmdToggleShow, _cmdToggleWeb, _cmdWorkspace, _openSubs } from './slash/uiCmds.js';
import { _cmdAttach, _cmdMcp, _cmdMemoryAdd, _cmdMemoryDelete, _cmdMemoryList, _cmdMemorySearch, _cmdModel, _cmdModels, _cmdNote, _cmdReloadSkills, _cmdSkills, _cmdTemplate, _cmdTodo, _cmdUsage, _cmdWebSearch } from './slash/dataCmds.js';
import { _cmdCompact, _cmdDaily, _cmdFileChat, _cmdGoal, _cmdLearn, _cmdLookout, _cmdPlan, _cmdAsk, _cmdResearch, _cmdRecap, _cmdRefine, _cmdRetry, _cmdTidy, _cmdMessages, _cmdUndo, _cmdWizard } from './slash/flowCmds.js';
import { _cmdDemo, _cmdPrompt, _cmdSetup, _cmdShortcuts, _cmdTourAutomation1, _cmdTourAutomation2, _cmdTourBrain, _cmdTourLibrary, _cmdTourResearch, _cmdTourSettings, _cmdTourStudio, _cmdTourTheme } from './slash/tourCmds.js';
import { _cmdProject } from './slash/projectCmd.js';
import { _cmd8Ball, _cmdAscii, _cmdColor, _cmdFlip, _cmdFortune, _cmdMatrix, _cmdOdyssey, _cmdPing, _cmdProbe, _cmdRoll, _cmdSay, _cmdUptime, _cmdWisdom } from './slash/funCmds.js';

window.cancelActiveTour = cancelActiveTour;
export { typewriterInto };


async function _cmdHelp(args, ctx) {
  const categories = {};
  for (const [name, def] of Object.entries(COMMANDS)) {
    if (def.hidden) continue;
    const cat = def.category || 'Other';
    if (!categories[cat]) categories[cat] = [];
    if (def.subs) {
      for (const [sub, sDef] of Object.entries(def.subs)) {
        if (sub.startsWith('_')) continue;
        const usage = sDef.usage || `/${name} ${sub}`;
        const desc = sDef.help || '';
        categories[cat].push(`  ${usage.padEnd(21)}${desc}`);
      }
    } else {
      const usage = def.usage || `/${name}`;
      const desc = def.help || '';
      categories[cat].push(`  ${usage.padEnd(21)}${desc}`);
    }
  }
  const order = ['Getting started', 'Tours', 'Chats', 'Settings', 'Memory', 'Skills', 'Productivity', 'AI Tools'];
  let lines = [];
  for (const cat of order) {
    if (categories[cat] && categories[cat].length) {
      lines.push(`${cat}:`);
      lines = lines.concat(categories[cat]);
      lines.push('');
    }
  }
  for (const cat of Object.keys(categories)) {
    if (!order.includes(cat) && categories[cat].length) {
      lines.push(`${cat}:`);
      lines = lines.concat(categories[cat]);
      lines.push('');
    }
  }
  const skillCommands = await _loadSkillSlashCatalog(false);
  if (skillCommands.length) {
    lines.push('Skills:');
    for (const skill of skillCommands.slice(0, 20)) {
      const token = String(skill.token || '').padEnd(21);
      lines.push(`  ${ctx.esc(token)}${ctx.esc(skill.help || '')}`);
    }
    if (skillCommands.length > 20) {
      lines.push(`  ... ${skillCommands.length - 20} more. Use /skills list`);
    }
    lines.push('');
  }
  lines.push('Tip: /<command> --help for details');
  slashReply(`<pre style="line-height:1.7">${lines.join('\n')}</pre>`);
  return true;
}

// ── Command registry ────────────────────────────────────────────

const COMMANDS = {
  chats: {
    alias: ['s'],
    category: 'Chats',
    help: 'Manage chat sessions',
    default: 'info',
    subs: {
      'new':         { handler: _cmdSessionNew,         alias: [], help: 'Create new chat',             usage: '/chats new [name]' },
      'delete':      { handler: _cmdSessionDelete,      alias: ['rm'],             help: 'Move a chat (or all) to the Trash', usage: '/chats delete [id|all]' },
      'archive':     { handler: _cmdSessionArchive,     alias: [],                 help: 'Archive chat',                usage: '/chats archive [id]' },
      'rename':      { handler: _cmdSessionRename,      alias: [],                 help: 'Rename current chat',         usage: '/chats rename Name' },
      'favorite':    { handler: _cmdSessionImportant,   alias: ['fav'], help: 'Mark as favourite',          usage: '/chats favorite' },
      'unfavorite':  { handler: _cmdSessionUnimportant, alias: ['unfav'], help: 'Unmark favourite',       usage: '/chats unfavorite' },
      'fork':        { handler: _cmdSessionFork,        alias: [],                 help: 'Fork chat (keep first N msgs)', usage: '/chats fork [N]' },
      'switch':      { handler: _cmdSessionSwitch,      alias: ['cd'],             help: 'Switch to chat by name/id',    usage: '/chats switch name' },
      'sort':        { handler: _cmdSessionSort,        alias: [],                 help: 'Auto-sort into folders',      usage: '/chats sort' },
      'info':        { handler: _cmdSessionInfo,        alias: [],                 help: 'Show chat details',           usage: '/chats info' },
      'clear':       { handler: _cmdSessionClear,       alias: [],                 help: 'Clear chat display',          usage: '/chats clear' },
      'export':      { handler: _cmdSessionExport,      alias: [],                 help: 'Download this chat (md, json, txt or html)', usage: '/chats export [md|json|txt|html] or /chats export > name.json' }
    }
  },
  toggle: {
    alias: [],
    category: 'Quick toggles',
    hidden: true,
    help: 'Toggle features on/off',
    default: '_show',
    subs: {
      'web':       { handler: _cmdToggleWeb,       alias: ['w'],              help: 'Toggle web search',       usage: '/toggle web' },
      'bash':      { handler: _cmdToggleBash,      alias: ['b'],             help: 'Toggle bash/shell',       usage: '/toggle bash' },
      'doc':       { handler: _cmdToggleDoc,       alias: [],     help: 'Toggle document editor',  usage: '/toggle doc' },
      '_show':     { handler: _cmdToggleShow,      alias: [],     help: 'Show all toggle states',  usage: '/toggle' }
    }
  },
  workspace: {
    alias: ['ws'],
    category: 'Agent',
    help: 'Set the folder the agent works in',
    handler: _cmdWorkspace,
    noUserBubble: true,
    usage: '/workspace [set <path> | clear | pick]',
  },
  memory: {
    alias: ['m'],
    category: 'Memory',
    help: 'Manage persistent memories',
    default: 'list',
    subs: {
      'list':   { handler: _cmdMemoryList,   alias: ['ls'],          help: 'List all memories',   usage: '/memory list' },
      'add':    { handler: _cmdMemoryAdd,    alias: [],              help: 'Save a memory',       usage: '/memory add text' },
      'delete': { handler: _cmdMemoryDelete, alias: ['rm'],         help: 'Move to Trash by id or unique id start', usage: '/memory delete id' },
      'search': { handler: _cmdMemorySearch, alias: [],              help: 'Search memories',     usage: '/memory search q' }
    }
  },
  skills: {
    alias: ['skill'],
    category: 'Skills',
    help: 'List, search, inspect, or run skills',
    handler: _cmdSkills,
    usage: '/skills list | search query | view name | use name request',
  },
  learn: {
    alias: [],
    category: 'Skills',
    noUserBubble: true,
    help: 'Save the last exchange as a skill: a draft card to Save, Edit or Discard (optional: what it should cover)',
    handler: _cmdLearn,
    usage: '/learn [focus]',
  },
  refine: {
    alias: [],
    category: 'Skills',
    noUserBubble: true,
    help: 'Review one of your skills against the last exchange now; changes come back as a card with the diff (no name: pick one)',
    handler: _cmdRefine,
    usage: '/refine [skill] [focus]',
  },
  'reload-skills': {
    alias: ['reload_skills'],
    category: 'Skills',
    help: 'Refresh the slash skill catalogue',
    handler: _cmdReloadSkills,
    usage: '/reload-skills',
  },
  todo: {
    alias: ['td'],
    category: 'Productivity',
    help: 'Add or list tasks (Tasks panel)',
    handler: _cmdTodo,
    noUserBubble: true,
    usage: '/todo [when] Your task  ·  /todo tomorrow 14:00 Team call  ·  /todo 2026-10-20 Title  ·  /todo list  ·  /todo open',
  },
  setup: {
    alias: [],
    category: 'Getting started',
    noUserBubble: true,
    help: 'Set something up once: a model host, an email account, a tool server, TickTick',
    handler: _cmdSetup,
    usage: '/setup [host|local|cloud|email|mcp|ticktick]',
  },
  demo: {
    alias: ['tour'],
    category: 'Tours',
    help: 'Full guided product tour',
    handler: _cmdDemo,
    usage: '/demo'
  },
  'tour-research': {
    alias: ['research-tour'],
    category: 'Tours',
    help: 'Research tour',
    handler: _cmdTourResearch,
    usage: '/tour-research'
  },
  'tour-library': {
    alias: ['library-tour'],
    category: 'Tours',
    help: 'Library and document editor tour',
    handler: _cmdTourLibrary,
    usage: '/tour-library'
  },
  'tour-theme': {
    alias: ['theme-tour'],
    category: 'Tours',
    help: 'Theme editor tour',
    handler: _cmdTourTheme,
    usage: '/tour-theme'
  },
  'tour-settings': {
    alias: ['settings-tour'],
    category: 'Tours',
    help: 'Settings tour: models, integrations, appearance',
    handler: _cmdTourSettings,
    usage: '/tour-settings'
  },
  'tour-studio': {
    alias: ['studio-tour'],
    category: 'Tours',
    help: 'Studio tour: Create, Edit, Animation library',
    handler: _cmdTourStudio,
    usage: '/tour-studio'
  },
  'tour-brain': {
    alias: ['memory-tour'],
    category: 'Tours',
    help: 'Memory tour: memories, tidy, skills, settings',
    handler: _cmdTourBrain,
    usage: '/tour-brain'
  },
  'tour-automations-1': {
    alias: ['tour-automations'],
    category: 'Tours',
    help: 'Automations tour: built-ins, runs, pause controls',
    handler: _cmdTourAutomation1,
    usage: '/tour-automations-1'
  },
  'tour-automations-2': {
    alias: [],
    category: 'Tours',
    help: 'Automations tour: adding and managing automations',
    handler: _cmdTourAutomation2,
    usage: '/tour-automations-2'
  },
  prompt: {
    alias: [],
    category: 'Getting started',
    help: 'Send a random starter prompt',
    handler: _cmdPrompt,
    usage: '/prompt'
  },
  theme: {
    alias: [],
    category: 'Settings',
    help: 'Open the Theme window, or apply a theme by name',
    handler: _cmdTheme,
    usage: '/theme [name | save name | delete name]'
  },
  layout: {
    alias: [],
    category: 'Settings',
    help: 'Open Settings > Appearance > Layout, or apply a layout preset or saved layout by name',
    handler: _cmdLayout,
    usage: '/layout [name]'
  },
  settings: {
    alias: ['cfg'],
    category: 'Settings',
    help: 'Open the Settings panel',
    handler: _cmdSettings,
    usage: '/settings [tab]'
  },
  project: {
    alias: [],
    category: 'Tools',
    noUserBubble: true,
    help: 'Open a project by name; no name: the Projects panel to pick one (also Ctrl+Alt+P)',
    handler: _cmdProject,
    usage: '/project [name]'
  },
  open: {
    alias: [],
    category: 'Tools',
    help: 'Open a window',
    default: '_unknown',
    subs: _openSubs(),
    usage: '/open <window>'
  },
  file: {
    alias: [],
    category: 'Tools',
    noUserBubble: true,
    help: 'File this chat (and any chats attached with ~) into the wiki: new articles, hub links, project and reference updates; a run of the Wiki: File chats automation, with a report and Undo',
    handler: _cmdFileChat,
    usage: '/file [focus]'
  },
  tidy: {
    alias: [],
    category: 'Tools',
    noUserBubble: true,
    help: 'Tidy the wiki (or one folder): Organise run with persona lenses; moves, merges, links, rewrites, folder indexes; in a chat a progress card shows below, each change with its own Undo',
    handler: (args, ctx) => _cmdTidy(args, ctx),
    usage: '/tidy [folder]'
  },
  template: {
    alias: ['t'],
    category: 'Tools',
    noUserBubble: true,
    help: 'Fill a prompt template (a page in Templates/Prompts/ of the wiki) into the message box for review; /t alone lists them',
    handler: _cmdTemplate,
    usage: '/t [name] [args]'
  },
  daily: {
    alias: ['today'],
    category: 'Tools',
    noUserBubble: true,
    help: "Open today's daily note (Daily/YYYY-MM-DD.md in the wiki), made from Templates/Daily.md",
    handler: _cmdDaily,
    usage: '/daily [YYYY-MM-DD]'
  },
  ask: {
    alias: [],
    category: 'Chats',
    noUserBubble: true,
    help: 'The chat only looks and answers, and changes nothing; words after it are sent as the question',
    handler: _cmdAsk,
    usage: '/ask [question]'
  },
  plan: {
    alias: [],
    category: 'Chats',
    noUserBubble: true,
    help: 'What the chat does with your messages: plan (makes a plan before it changes anything; the default), auto / off (the agent picks), ask, goal, research; words after it are sent as the request',
    handler: _cmdPlan,
    usage: '/plan [plan|auto|off|ask|goal|research] [request]'
  },
  goal: {
    alias: [],
    category: 'Chats',
    noUserBubble: true,
    help: 'Set a goal: the chat keeps working turn after turn until a checker confirms it is met (Stop ends it)',
    handler: _cmdGoal,
    usage: '/goal <text>'
  },
  research: {
    alias: [],
    category: 'Chats',
    noUserBubble: true,
    help: 'Start research: many sources are read and a report is written; the words after it are the question',
    handler: _cmdResearch,
    usage: '/research <question>'
  },
  wizard: {
    alias: ['wizards'],
    category: 'Tools',
    noUserBubble: true,
    help: 'Start a wizard: automation, persona, skill, project, research, rule (set-up steps are /setup)',
    handler: _cmdWizard,
    usage: '/wizard [name] [what it should do]'
  },
  mcp: {
    alias: [],
    category: 'Tools',
    help: 'Show MCP server status',
    handler: _cmdMcp,
    usage: '/mcp'
  },
  model: {
    alias: [],
    category: 'Settings',
    help: 'Show current chat model',
    handler: _cmdModel,
    usage: '/model  ·  /model list'
  },
  models: {
    alias: [],
    category: 'Settings',
    help: 'List available models',
    handler: _cmdModels,
    usage: '/models'
  },
  search: {
    alias: [],
    category: 'Utility',
    hidden: true,
    help: 'Web search (sends query with web enabled)',
    handler: _cmdWebSearch,
    noUserBubble: true,
    usage: '/search query'
  },
  usage: {
    alias: ['cost'],
    category: 'Utility',
    help: 'Show local usage for the current chat',
    handler: _cmdUsage,
    usage: '/usage'
  },
  attach: {
    alias: ['ref'],
    category: 'Chats',
    noUserBubble: true,
    help: 'Attach a note, task, document, chat, workspace file or web page to your next message (or type #name for notes / tasks / docs, +path for files, ~name for chats)',
    handler: _cmdAttach,
    usage: '/attach [note|todo|doc|chat|memory|file|url] [search]'
  },
  retry: {
    alias: [],
    category: 'Chats',
    noUserBubble: true,
    help: 'Send your last message again (replaces the answer after it)',
    handler: _cmdRetry,
    usage: '/retry'
  },
  undo: {
    alias: [],
    category: 'Chats',
    noUserBubble: true,
    help: 'Remove your last message and its answer; the text goes back into the box',
    handler: _cmdUndo,
    usage: '/undo'
  },
  messages: {
    category: 'Chats',
    noUserBubble: true,
    help: 'List the messages you sent in this chat: jump to one, rewind to it, or send it again',
    handler: _cmdMessages,
    usage: '/messages'
  },
  recap: {
    alias: ['catchup'],
    category: 'Chats',
    noUserBubble: true,
    help: 'Write a recap card of this chat (optionally: what to focus on); you can edit it and use it in place of the earlier messages',
    handler: _cmdRecap,
    usage: '/recap [focus]'
  },
  lookout: {
    alias: [],
    category: 'Chats',
    noUserBubble: true,
    help: 'Have the Lookout review this chat now, or ask it a question (its answer shows in the Lookout tray)',
    handler: _cmdLookout,
    usage: '/lookout [question]'
  },
  compact: {
    alias: [],
    category: 'Utility',
    help: 'Compact older chat messages',
    handler: _cmdCompact,
    usage: '/compact'
  },
  shortcuts: {
    alias: ['keys'],
    category: 'Utility',
    hidden: true,
    help: 'Open Settings > Shortcuts',
    handler: _cmdShortcuts,
    usage: '/shortcuts'
  },
  help: {
    alias: ['?'],
    category: 'Utility',
    hidden: true,
    help: 'This help',
    handler: _cmdHelp,
    usage: '/help'
  },
  note: {
    alias: ['n'],
    category: 'Productivity',
    help: 'Save a quick note to the wiki Inbox',
    handler: _cmdNote,
    usage: '/note text'
  },
  flip:    { alias: ['coin'],       hidden: true, handler: _cmdFlip,    usage: '/flip' },
  roll:    { alias: ['dice'],       hidden: true, handler: _cmdRoll,    usage: '/roll [NdN|sides]' },
  '8ball': { alias: ['8-ball'],     hidden: true, handler: _cmd8Ball,   usage: '/8ball question' },
  fortune: { alias: ['cookie'],     hidden: true, handler: _cmdFortune, usage: '/fortune' },
  odyssey: { alias: ['homer'],hidden: true, handler: _cmdOdyssey,usage: '/odyssey' },
  ascii:   { alias: ['banner'],     hidden: true, handler: _cmdAscii,   usage: '/ascii [text]' },
  matrix:  { alias: [],             hidden: true, handler: _cmdMatrix,  usage: '/matrix' },
  cowsay:  { alias: ['moo'], hidden: true, handler: _cmdSay,     usage: '/cowsay [text]' },
  wisdom:  { alias: ['inspire'],    hidden: true, handler: _cmdWisdom,  usage: '/wisdom' },
  uptime:  { alias: [],             hidden: true, handler: _cmdUptime,  usage: '/uptime' },
  ping:    { alias: ['pong'], category: 'Utility', hidden: true, help: 'Check if model endpoints are alive', handler: _cmdPing, usage: '/ping' },
  probe:   { alias: ['test-models'], category: 'Utility', hidden: true, help: 'Test which models actually respond', handler: _cmdProbe, usage: '/probe [endpoint]' },
  color:   { alias: ['colour'],     hidden: true, handler: _cmdColor,   usage: '/color [hex]' },
};

// ── Dispatch helpers ────────────────────────────────────────────

/** Handler context. */
function _makeCtx() {
  return {
    sid: sessionModule.getCurrentSessionId(),
    esc: uiModule.esc
  };
}

/** Alias -> canonical name map. */
function _buildAliasMap() {
  const map = {};
  for (const name of Object.keys(COMMANDS)) map[name] = name;
  for (const [name, def] of Object.entries(COMMANDS)) {
    for (const a of def.alias || []) {
      if (map[a] && map[a] !== name) { console.error(`slash alias /${a} claimed by /${map[a]} and /${name}`); continue; }
      map[a] = name;
    }
  }
  return map;
}
const _ALIAS_MAP = _buildAliasMap();

/** Resolve a typed command to its canonical COMMANDS key */
function _resolveCommand(cmd) {
  return _ALIAS_MAP[cmd] || null;
}

/** Resolve a subcommand within a command definition, checking sub aliases */
function _resolveSubcommand(def, sub) {
  if (!def.subs) return null;
  if (def.subs[sub]) return sub;
  for (const [name, sDef] of Object.entries(def.subs)) {
    if (sDef.alias && sDef.alias.includes(sub)) return name;
  }
  return null;
}

/** Levenshtein distance for fuzzy matching */
function _levenshtein(a, b) {
  const m = a.length, n = b.length;
  const dp = Array.from({ length: m + 1 }, () => new Array(n + 1).fill(0));
  for (let i = 0; i <= m; i++) dp[i][0] = i;
  for (let j = 0; j <= n; j++) dp[0][j] = j;
  for (let i = 1; i <= m; i++) {
    for (let j = 1; j <= n; j++) {
      dp[i][j] = a[i-1] === b[j-1]
        ? dp[i-1][j-1]
        : 1 + Math.min(dp[i-1][j], dp[i][j-1], dp[i-1][j-1]);
    }
  }
  return dp[m][n];
}

/** Suggest close matches for a mistyped command */
function _fuzzyMatch(typed, maxDist) {
  maxDist = maxDist || 2;
  const candidates = Object.keys(_ALIAS_MAP);
  const matches = [];
  for (const c of candidates) {
    const d = _levenshtein(typed, c);
    if (d > 0 && d <= maxDist) matches.push(c);
  }
  return matches;
}

// ── Main dispatcher ─────────────────────────────────────────────

async function handleSlashCommand(input) {
  const parts = input.slice(1).split(/\s+/);
  const rawCmd = parts[0].toLowerCase();
  let args = parts.slice(1);
  const ctx = _makeCtx();
  let _userShown = false;
  function _showUser() { if (!_userShown) { _userShown = true; _addMessage('user', input); _persistMsg('user', input, { source: 'slash' }); } }

  try {
    const wantsHelp = args.includes('--help') || args.includes('-h');

    let cmdKey = _resolveCommand(rawCmd);
    let cmdDef = cmdKey ? COMMANDS[cmdKey] : null;

    if (cmdDef) {
      if (!cmdDef.noUserBubble) _showUser();
      if (cmdDef.subs) {
        if (wantsHelp && !args.filter(a => a !== '--help' && a !== '-h').length) {
          let lines = [`${cmdDef.help || cmdKey}`];
          if (cmdDef.alias && cmdDef.alias.length) lines[0] += ` (aliases: ${cmdDef.alias.map(a => '/'+a).join(', ')})`;
          lines.push('');
          for (const [sub, sDef] of Object.entries(cmdDef.subs)) {
            if (sub.startsWith('_')) continue;
            const usage = sDef.usage || `/${cmdKey} ${sub}`;
            lines.push(`  ${usage.padEnd(25)}${sDef.help || ''}`);
          }
          slashReply(`<pre>${lines.join('\n')}</pre>`);
          return true;
        }

        const subArg = (args[0] || '').toLowerCase();
        const subKey = subArg ? _resolveSubcommand(cmdDef, subArg) : null;

        if (subKey) {
          const subDef = cmdDef.subs[subKey];
          const subArgs = args.slice(1);
          if (wantsHelp || subArgs.includes('--help') || subArgs.includes('-h')) {
            const usage = subDef.usage || `/${cmdKey} ${subKey}`;
            slashReply(`<pre>${usage}\n${subDef.help || 'No help available.'}</pre>`);
            return true;
          }
          return await subDef.handler(subArgs, ctx);
        }

        if (cmdDef.default) {
          const defKey = cmdDef.default;
          const defSub = cmdDef.subs[defKey];
          if (defSub) {
            return await defSub.handler(args, ctx);
          }
        }

        slashReply(`Unknown subcommand. Try /${cmdKey} --help`);
        return true;
      }

      if (wantsHelp) {
        const usage = cmdDef.usage || `/${cmdKey}`;
        slashReply(`<pre>${usage}\n${cmdDef.help || 'No help available.'}</pre>`);
        return true;
      }
      return await cmdDef.handler(args, ctx);
    }

    try {
      const catalog = await _loadSkillSlashCatalog(false);
      if (catalog.some(s => s.name === rawCmd)) {
        _showUser();
        return await _invokeSkillByName(rawCmd, args.join(' ').trim(), ctx);
      }
    } catch (_) { /* fall through to fuzzy match */ }

    const suggestions = _fuzzyMatch(rawCmd);
    if (suggestions.length) {
      _showUser();
      slashReply(`Unknown command "/${ctx.esc(rawCmd)}". Did you mean: ${suggestions.map(s => '<b>/'+s+'</b>').join(', ')}?`);
      return true;
    }

  } catch (err) {
    _showUser();
    slashReply(`Error: ${ctx.esc(err.message)}`);
    return true;
  }

  return false;
}

// ── Public API ──────────────────────────────────────────────────

/**
* Init slash commands module.
* @param {object} deps - from chat/index.js
* @param {string} deps.apiBase - API base URL
* @param {function} deps.isStreaming - returns streaming state
*/
export function initSlashCommands(deps) {
  slashState.API_BASE = deps.apiBase || '';
  if (deps.isStreaming) slashState._isStreamingFn = deps.isStreaming;
}

/** True if input looks like slash command. */
export function isCommand(str) {
  return _isCmd(str);
}

export { handleSlashCommand, slashReply, typewriterReply, COMMANDS };

const slashCommands = {
  initSlashCommands,
  isCommand,
  handleSlashCommand,
  slashReply,
  typewriterReply,
  typewriterInto,
};

export default slashCommands;
