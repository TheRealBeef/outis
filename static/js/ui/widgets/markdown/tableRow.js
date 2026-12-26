export function splitTableRow(row) {
  const text = typeof row === 'string' ? row : '';
  return text
    .replace(/^\s*\|/, '')
    .replace(/\|\s*$/, '')
    .split(/(?<!\\)\|/)
    .map((cell) => cell.replace(/\\\|/g, '|').trim());
}
