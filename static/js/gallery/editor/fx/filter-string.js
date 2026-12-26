/** Adjustment sliders <-> CSS filter strings / multipliers. */

/**
 * CSS `filter` string from adjustments; '' at identity.
 * @param {{
 *   brightness?: number, contrast?: number,
 *   saturation?: number, hue?: number,
 * }|null|undefined} adj
 */
export function layerFilterString(adj) {
  if (!adj) return '';
  const parts = [];
  if (adj.brightness !== undefined && adj.brightness !== 1) parts.push(`brightness(${adj.brightness})`);
  if (adj.contrast !== undefined && adj.contrast !== 1) parts.push(`contrast(${adj.contrast})`);
  if (adj.saturation !== undefined && adj.saturation !== 1) parts.push(`saturate(${adj.saturation})`);
  if (adj.hue !== undefined && adj.hue !== 0) parts.push(`hue-rotate(${adj.hue}deg)`);
  return parts.join(' ');
}


/** Stored multiplier (0..2, hue degrees) to slider range. */
export function fxFilterToSlider(key, value) {
  if (key === 'brightness' || key === 'contrast' || key === 'saturation') {
    return Math.round(((value ?? 1) - 1) * 100);
  }
  if (key === 'hue') return Math.round(value ?? 0);
  return 0;
}
