export const VISUAL_LABELS = Object.freeze({
  figure: 'Key figure', figures: 'Figure set', compare: 'Comparison', ranking: 'Ranking', steps: 'Steps',
  timeline: 'Timeline', breakdown: 'Breakdown', trend: 'Trend', change: 'Before and after', tradeoff: 'Trade-off',
  definition: 'Definition', quote: 'Quote', callout: 'Callout', profile: 'Profile', matrix: '2x2 matrix', outline:
  'Outline', relations: 'Relations', checklist: 'Checklist', digest: 'Table digest', cover: 'Cover',
  flowchart: 'Flowchart', sequence: 'Sequence diagram', mindmap: 'Mind map', tree: 'Org chart / tree',
  network: 'Network graph', bar: 'Bar chart', line: 'Line chart', pie: 'Pie / donut', scatter: 'Scatter plot',
  table: 'Table', code: 'QR / barcode', scene: 'Drawing', svg: 'SVG drawing', frames: 'Workspace image',
  mermaid: 'Mermaid diagram', recipe: 'Animation', transfer: 'Animation', cycle: 'Animation',
  before_after: 'Animation', counter: 'Animation', progress: 'Animation', field: 'Animation', particles: 'Animation',
  annotate: 'Animation', title_card: 'Title card', lower_third: 'Name strap', end_card: 'End card', bumper: 'Bumper', cutout: 'Cutout animation',
});
export const EDIT_LABELS = Object.freeze({ upscale: 'Upscaled', rembg: 'Background removed' });
export const SOURCE_LABELS = Object.freeze({ imported: 'Imported', 'chat-upload': 'Chat upload' });

/** make_visual:bar -> Bar chart; scene / svg -> Drawing, or Animation when `animated`; edit_image:x -> Edited
 *  wording; an image model id -> its last path part; '' when none. */
export function imageSourceLabel(model, { animated = false } = {}) {
  const m = String(model || '').trim();
  if (!m) return '';
  if (Object.prototype.hasOwnProperty.call(SOURCE_LABELS, m)) return SOURCE_LABELS[m];
  const i = m.indexOf(':');
  const head = i < 0 ? m : m.slice(0, i);
  const kind = i < 0 ? '' : m.slice(i + 1);
  if (head === 'make_visual' && kind) {
    if ((kind === 'scene' || kind === 'svg' || kind === 'frames') && animated) return 'Animation';
    return VISUAL_LABELS[kind] || (kind.charAt(0).toUpperCase() + kind.slice(1)).replace(/_/g, ' ');
  }
  if (head === 'edit_image' && kind) return EDIT_LABELS[kind] || 'Edited';
  return m.split('/').pop();
}

/** True when the first bytes of an Outis SVG visual mark it animated (root attribute). */
export function svgIsAnimated(bytes) {
  const b = bytes instanceof Uint8Array ? bytes : new Uint8Array(bytes || []);
  const head = String.fromCharCode(...b.slice(0, 256));
  return /^<svg\b[^>]*\sdata-outis-animated="1"/.test(head);
}

/** True when WebP bytes (first 32 are enough) carry the VP8X animation flag. */
export function webpIsAnimated(bytes) {
  const b = bytes instanceof Uint8Array ? bytes : new Uint8Array(bytes || []);
  const tag = (o) => String.fromCharCode(b[o], b[o + 1], b[o + 2], b[o + 3]);
  return b.length >= 21 && tag(0) === 'RIFF' && tag(8) === 'WEBP' && tag(12) === 'VP8X' && (b[20] & 0x02) !== 0;
}
