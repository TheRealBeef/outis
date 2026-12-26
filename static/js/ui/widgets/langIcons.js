import { icon, hasIcon } from './icons.js';


const ALIASES = {
  'rich-text': 'richtext',
  md: 'markdown',
  py: 'python',
  htm: 'html',
  js: 'javascript',
  ts: 'typescript',
  yml: 'yaml',
  shell: 'bash',
  zsh: 'bash',
  'c++': 'cpp',
  'c#': 'csharp',
  rs: 'rust',
  rb: 'ruby',
  toml: 'yaml',
  ini: 'yaml',
};

/**
 * SVG markup for language / type, or '' if unknown.
 * @param {string} lang   language name (case-insensitive)
 * @param {number} [size] pixel width/height of the rendered SVG (default 14)
 * @param {object} [opts] { className, style } extra attrs on the <svg>
 */
export function langIcon(lang, size = 14, opts = {}) {
  if (!lang) return '';
  const key = String(lang).toLowerCase();
  const name = [key, ALIASES[key]].map(k => `lang-${k}`).find(hasIcon);
  if (!name) return '';
  return icon(name, { size, cls: opts?.className || '', attrs: opts?.style ? `style="${opts.style}"` : '' });
}

export default { langIcon };
