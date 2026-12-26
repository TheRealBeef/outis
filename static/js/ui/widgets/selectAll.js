/** Bulk-bar "All" checkbox shared by list windows (memory, skills). */

/** Checked: add every visible id. Unchecked: clear the whole selection (hidden picks too). */
export function applySelectAll(selected, visibleIds, checked) {
  if (checked) for (const id of visibleIds) selected.add(id);
  else selected.clear();
  return selected;
}

/** Header state after one row changed: on only when every visible row is picked. */
export function allVisibleSelected(selected, visibleIds) {
  const ids = [...visibleIds];
  return ids.length > 0 && ids.every(id => selected.has(id));
}

/** A click on the bar's empty space flips "All" (buttons and the checkbox keep their own click). */
export function wireBarToggle(bar, checkbox) {
  if (!bar || !checkbox || bar._selectAllWired) return;
  bar._selectAllWired = true;
  bar.addEventListener('click', (e) => {
    if (e.target.closest('button, label, input') || e.target === checkbox) return;
    checkbox.checked = !checkbox.checked;
    checkbox.dispatchEvent(new Event('change'));
  });
}
