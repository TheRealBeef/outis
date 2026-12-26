export function generatedImageResult(event) {
  if (!event || event.error || (event.exit_code != null && event.exit_code !== 0)) return null;
  if (event.image_url) return event;
  if (!['generate_image', 'edit_image', 'make_visual', 'make_graphic', 'draw_custom', 'animate_puppets'].includes(event.tool) || typeof event.output !== 'string') return null;
  try {
    const result = JSON.parse(event.output);
    if (result.error || !result.image_url || typeof result.image_url !== 'string') return null;
    return result;
  } catch {
    return null;
  }
}
