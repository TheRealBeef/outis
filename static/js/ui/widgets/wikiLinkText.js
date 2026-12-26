const WIKI_RE = /(!?)\[\[([^[\]\n]{1,200})\]\]/g;

/** Shown text of one link body: alias, else "Target › Heading", else target. */
export function wikiLabel(raw) {
  const [left, alias] = String(raw || '').split('|');
  if (alias && alias.trim()) return alias.trim();
  // [[Target\|Alias]] (escaped pipe in tables) keeps the target
  const [target, heading] = left.replace(/\\$/, '').split('#');
  return heading && heading.trim() ? `${target.trim()} › ${heading.trim()}` : target.trim();
}

/** `text` with each [[link]] as its label; embeds (![[…]]) dropped. */
export function wikiLinkText(text) {
  return String(text ?? '').replace(WIKI_RE, (_m, bang, raw) => (bang ? '' : wikiLabel(raw))).replace(/\s{2,}/g, ' ').trim();
}

/** Markdown with each [[link]] as its label, line breaks kept (views that can't open pages). */
export function wikiLinksToLabels(md) {
  return String(md ?? '').replace(WIKI_RE, (whole, bang, raw) => (bang ? whole : wikiLabel(raw)));
}

export default { wikiLabel, wikiLinkText, wikiLinksToLabels };
