export const VISUAL_ROWS = [
  { heading: 'Visuals' },
  { custom: (ctx) => import('../gallery/visualLibrary.js').then(m => m.renderDefaultLookRow(ctx)) },
  { key: 'image_visual_font', label: 'Font', hint: 'Text in charts, diagrams, cards, animations and video titles. Theme font follows your app theme (Work Sans with Figtree headings by default). The agent can still pick a font for one visual.' },
  { key: 'image_visual_theme', label: 'Colours', hint: 'Light or dark visuals. Match app theme follows your current theme. The agent can still ask for dark or light.' },
  { key: 'image_visual_fps', label: 'Animation frame rate', hint: 'Frames per second for animations that do not set their own (up to 60). Higher is smoother and bigger.' },
  { key: 'image_visual_format', label: 'File format', hint: 'Auto saves animations drawn only from shapes and text as animated SVG (sharp at any size, plays in browsers, the Gallery, chat and the wiki), still cards as SVG too, and everything else as WebP. WebP is about a third of the size of PNG at the same quality; PNG for tools that cannot open WebP.' },
  { key: 'image_visual_anim_quality', label: 'Animation render quality', hint: 'Animations the agent makes (drawings and Manim): Draft (drawings 480p, up to 12 fps; Manim 640x360, 8 fps) renders fast while it tries ideas; Final (drawings full size and frame rate; Manim 1920x1080, 60 fps) is for the version you keep. The agent renders one final at the end and can ask for either quality. Animations saved as SVG are always full size and frame rate (no draft).' },
  { key: 'image_visual_max_mb', label: 'Max visual size (MB)', hint: 'Largest picture or animation the visual tools save. Animations past 8 MB lossless are re-encoded as lossy WebP first; still too big is an error asking for fewer frames or a smaller size.', advanced: true },
  { key: 'visual_canvas', label: 'Diagram canvas', hint: 'Flowcharts, sequence diagrams, mind maps, org charts and network graphs: fit the picture to the drawing (default) or keep the template width. A visual can still ask for its own (canvas field).', advanced: true },
  { key: 'visual_art_style', label: 'Default art style', hint: 'Art style of animation characters, props and scenery plants when a request names none: Rounded (chunky picture-book, default), Simple (crisp cut-card shapes) or Professional (clean clipart). Only the packs turned on for you are offered (Manage packs below); if yours gets turned off, the first one on is used and the result says so. A request can still pick one (style field, or a name like simple/fox).' },
  { custom: (ctx) => import('../gallery/packManager.js').then(m => m.renderPacksRow(ctx)) },
  { key: 'visual_shadow', label: 'Ground shadow', hint: 'Shadow under characters and library items in animations. Each style\'s own (default) follows the asset style; pick one kind for everything or None. Floating things (sun, clouds, boats) cast none by themselves, and a scene, a character or the Studio form can still ask for its own (shadow field: on / off, kind, opacity, size, softness).', advanced: true },
];

export const VISUAL_KEYS = VISUAL_ROWS.filter(r => r.key).map(r => r.key);

export const VISUAL_LABELS = {
  image_visual_font: 'Visuals font', image_visual_theme: 'Visuals colours', image_visual_fps: 'Animation frame rate',
  image_visual_format: 'Visuals file format', image_visual_anim_quality: 'Animation render quality', image_visual_max_mb: 'Max visual size', visual_canvas: 'Diagram canvas',
  visual_shadow: 'Ground shadow', visual_art_style: 'Default art style',
};
