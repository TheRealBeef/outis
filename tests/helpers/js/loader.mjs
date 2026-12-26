import { registerHooks } from 'node:module';
import { fileURLToPath } from 'node:url';

export const REPO_URL = new URL('../../../', import.meta.url);
export const REPO = fileURLToPath(REPO_URL);
const STUB_MARK = '?outis-stub';
const stubs = new Map();

const _rel = (p) => String(p).replace(/^\/+/, '');

/** Repo-relative path ('static/js/x.js' or '/static/js/x.js') -> file URL string. */
export function repoUrl(path) {
  return new URL(_rel(path), REPO_URL).href;
}

/** Replace the module at repo-relative ``path`` with ``source`` for later imports. */
export function stub(path, source) {
  stubs.set(_rel(path), String(source));
}

export const UI_STUB = `import { esc } from './escape.js';
export { esc };
export default { esc };`;

for (const [path, source] of Object.entries(JSON.parse(process.env.OUTIS_JS_STUBS || '{}'))) stub(path, source);

registerHooks({
  resolve(specifier, context, nextResolve) {
    const spec = specifier.startsWith('/static/') ? repoUrl(specifier) : specifier;
    const result = nextResolve(spec, context);
    if (!result.url.startsWith('file:')) return result;
    const url = new URL(result.url);
    url.search = '';
    if (url.href.startsWith(REPO_URL.href) && stubs.has(url.href.slice(REPO_URL.href.length))) url.search = STUB_MARK;
    return { ...result, url: url.href, shortCircuit: true };
  },
  load(url, context, nextLoad) {
    if (url.endsWith(STUB_MARK)) {
      const rel = url.slice(REPO_URL.href.length, -STUB_MARK.length);
      return { format: 'module', source: stubs.get(rel), shortCircuit: true };
    }
    return nextLoad(url, context);
  },
});
