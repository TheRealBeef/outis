"""Browser tests first in each xdist worksteal slice; modules kept together."""
from __future__ import annotations


def _slice_sizes(total: int, workers: int) -> list[int]:
    sizes, left = [], total
    for i in range(workers):
        size = left // (workers - i)
        sizes.append(size)
        left -= size
    return sizes


def front_load(items: list, workers: int, is_heavy) -> list:
    """``items`` reordered so heavy items start the worksteal slices."""
    if workers < 2 or not items:
        return items
    groups: dict[str, list] = {}
    light = []
    for item in items:
        if is_heavy(item):
            groups.setdefault(str(getattr(item, "path", "")), []).append(item)
        else:
            light.append(item)
    if not groups:
        return items
    sizes = _slice_sizes(len(items), workers)
    heads: list[list] = [[] for _ in range(workers)]
    for _name, group in sorted(groups.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        fits = [i for i in range(workers) if len(heads[i]) + len(group) <= sizes[i]] or list(range(workers))
        target = min(fits, key=lambda i: (len(heads[i]), i))
        heads[target].extend(group)
    ordered, light_iter = [], iter(light)
    for i in range(workers):
        ordered.extend(heads[i])
        for _ in range(max(0, sizes[i] - len(heads[i]))):
            item = next(light_iter, None)
            if item is None:
                break
            ordered.append(item)
    ordered.extend(light_iter)
    assert len(ordered) == len(items)
    return ordered
