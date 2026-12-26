/** Kind of viewer for a wiki file path ('canvas', 'pdf' or ''). */
export function viewerFor(path) {
  const p = String(path || '').toLowerCase().split('#')[0];
  if (p.endsWith('.canvas')) return 'canvas';
  if (p.endsWith('.pdf')) return 'pdf';
  return '';
}

/** Open ``path`` in its viewer when it has one; ``heading`` = link heading (``page=3`` for PDFs). */
export function openWithViewer(path, { heading = '', onOpenPage = null } = {}) {
  const kind = viewerFor(path);
  if (!kind) return false;
  const clean = String(path).split('#')[0];
  if (kind === 'canvas') {
    import('./canvas.js').then(m => m.openCanvas(clean, { onOpenPage }));
  } else {
    import('./pdfReader.js').then(m => m.openPdfReader(clean, {
      onOpenPage, page: m.pageFromRef(heading || String(path).split('#')[1] || ''),
    }));
  }
  return true;
}
