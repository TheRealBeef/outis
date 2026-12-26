"""Static reading matching what browser shows.

Best effort: layout-dependent hiding (covers, stacking, JS) unseen.
"""

from __future__ import annotations

import codecs
import re
import threading

from lxml import etree
from lxml import html as lh

# ── decoding ──────────────────────────────────────────────────────────────

_WHATWG = {
    "utf-8", "cp866", "iso8859-2", "iso8859-3", "iso8859-4", "iso8859-5", "iso8859-6",
    "iso8859-7", "iso8859-8", "iso8859-10", "iso8859-13", "iso8859-14", "iso8859-15",
    "iso8859-16", "koi8-r", "koi8-u", "mac-roman", "cp874", "cp1250", "cp1251", "cp1252",
    "cp1253", "cp1254", "cp1255", "cp1256", "cp1257", "cp1258", "mac-cyrillic", "gbk",
    "gb18030", "big5", "euc_jp", "iso2022_jp", "shift_jis", "euc_kr", "utf-16-le", "utf-16-be",
}
_REMAP = {"latin-1": "cp1252", "ascii": "cp1252", "iso8859-1": "cp1252", "iso8859-9": "cp1254",
          "iso8859-11": "cp874", "gb2312": "gbk", "utf-16": "utf-16-le", "cp932": "shift_jis",
          "euc_kr": "euc_kr", "cp949": "euc_kr", "big5hkscs": "big5"}


def whatwg_codec(label: str | None) -> str | None:
    """Python codec for charset label, or None if browser wouldn't use it."""
    if not label:
        return None
    label = label.strip().strip("\"'").lower()
    if label in ("x-user-defined",):
        return "cp1252"
    try:
        name = codecs.lookup(label).name
    except (LookupError, TypeError, ValueError):
        return None
    name = _REMAP.get(name, name)
    return name if name in _WHATWG else None


_META_CHARSET = re.compile(rb"""<meta[^>]+?charset\s*=\s*["']?\s*([A-Za-z0-9_.:-]{1,40})""", re.I)


def decode_html(raw: bytes, header_charset: str | None, is_html: bool = True) -> tuple[str, str]:
    """(text, codec). Browser order: BOM, HTTP header, <meta>, UTF-8, windows-1252."""
    for bom, enc in ((codecs.BOM_UTF8, "utf-8"), (codecs.BOM_UTF16_LE, "utf-16-le"),
                     (codecs.BOM_UTF16_BE, "utf-16-be")):
        if raw.startswith(bom):
            return raw[len(bom):].decode(enc, errors="replace"), enc
    enc = whatwg_codec(header_charset)
    if not enc and is_html:
        m = _META_CHARSET.search(raw[:4096])
        enc = whatwg_codec(m.group(1).decode("ascii", "replace")) if m else None
        if enc in ("utf-16-le", "utf-16-be"):
            enc = "utf-8"  # <meta> can't switch to UTF-16 (WHATWG)
    if not enc:
        try:
            return raw.decode("utf-8"), "utf-8"
        except UnicodeDecodeError:
            enc = "cp1252"
    return raw.decode(enc, errors="replace"), enc


# ── parsing ───────────────────────────────────────────────────────────────

class MalformedXHTML(ValueError):
    pass


def check_xhtml(raw: bytes) -> None:
    """XHTML: drop content after first XML error, as browser does."""
    parser = etree.XMLParser(resolve_entities=False, no_network=True, recover=False,
                             huge_tree=False, load_dtd=False)
    try:
        etree.fromstring(raw, parser)
    except etree.XMLSyntaxError as e:
        raise MalformedXHTML("malformed XHTML: a browser would show an error page") from e


def parse_html(text: str):
    """HTML5 parse (browser tree) as lxml.html document."""
    try:
        import html5lib
    except ImportError:
        return lh.document_fromstring(text or "<html></html>")
    tree = html5lib.parse(text, treebuilder="lxml", namespaceHTMLElements=False)
    out = etree.tostring(tree, method="html", encoding="unicode")
    del tree
    return lh.document_fromstring(out or "<html></html>")


# ── CSS values ────────────────────────────────────────────────────────────

def _num(tok) -> float | None:
    return getattr(tok, "value", None) if getattr(tok, "type", "") in ("number", "dimension", "percentage") else None


def _length(tok, fs: float, pct_of: float | None = None) -> float | None:
    """Length token in px (fs = font size); None if unknown."""
    import tinycss2.ast as A
    if isinstance(tok, A.NumberToken):
        return float(tok.value)
    if isinstance(tok, A.PercentageToken):
        return None if pct_of is None else tok.value / 100 * pct_of
    if isinstance(tok, A.DimensionToken):
        u, v = tok.lower_unit, float(tok.value)
        return {"px": v, "pt": v * 4 / 3, "pc": v * 16, "in": v * 96, "cm": v * 37.8, "mm": v * 3.78,
                "q": v * 0.945, "em": v * fs, "rem": v * 16, "ex": v * fs / 2, "ch": v * fs / 2,
                "vw": v * 13.66, "vh": v * 9, "vmin": v * 9, "vmax": v * 13.66, "lh": v * fs * 1.2,
                "svh": v * 9, "dvh": v * 9, "lvh": v * 9, "svw": v * 13.66, "dvw": v * 13.66}.get(u)
    if isinstance(tok, A.FunctionBlock) and tok.lower_name in ("calc", "min", "max", "clamp"):
        vals = [_length(t, fs, pct_of) for t in tok.arguments
                if getattr(t, "type", "") in ("number", "dimension", "percentage")]
        vals = [v for v in vals if v is not None]
        if not vals:
            return None
        if tok.lower_name == "min":
            return min(vals)
        if tok.lower_name == "max":
            return max(vals)
        if tok.lower_name == "clamp" and len(vals) == 3:
            return max(vals[0], min(vals[1], vals[2]))
        total, sign, factor = 0.0, 1.0, 1.0
        for t in tok.arguments:
            if getattr(t, "type", "") == "literal" and t.value in "+-":
                sign = -1.0 if t.value == "-" else 1.0
            elif getattr(t, "type", "") == "literal" and t.value == "*":
                continue
            elif getattr(t, "type", "") in ("number", "dimension", "percentage"):
                v = _length(t, fs, pct_of)
                if v is None:
                    return None
                if t.type == "number":
                    factor *= v
                else:
                    total += sign * v
                    sign = 1.0
        return total * factor
    return None


def _toks(value):
    return [t for t in value if getattr(t, "type", "") not in ("whitespace", "comment")]


def _lum(c) -> tuple[float, float] | None:
    """(relative luminance, alpha) of tinycss2 Color."""
    if c is None or isinstance(c, str):
        return None
    a = float(c.alpha if c.alpha is not None else 1)

    def srgb_y(r, g, b):
        f = lambda v: v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4  # noqa: E731
        return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)
    for sp in ("srgb", "xyz-d65", "xyz-d50"):
        try:
            co = c.to(sp).coordinates
        except Exception:  # noqa: BLE001
            continue
        if sp == "srgb":
            return srgb_y(*[max(0.0, min(1.0, float(x or 0))) for x in co]), a
        return max(0.0, min(1.0, float(co[1] or 0))), a
    co = [float(x or 0) for x in c.coordinates]
    return srgb_y(*[max(0.0, min(1.0, x)) for x in co[:3]]), a


def parse_color(value) -> tuple[float, float] | str | None:
    """(Y, alpha), "currentcolor", or None."""
    import tinycss2.color4 as c4
    t = _toks(value)
    if not t:
        return None
    if getattr(t[0], "type", "") == "ident" and t[0].lower_value == "currentcolor":
        return "currentcolor"
    try:
        return _lum(c4.parse_color(t[0]))
    except Exception:  # noqa: BLE001
        return None


def colors_in(value) -> list[tuple[float, float]]:
    """Every colour in value (gradients, shorthands)."""
    import tinycss2.color4 as c4
    out = []

    def walk(tokens):
        for t in tokens:
            try:
                c = _lum(c4.parse_color(t))
            except Exception:  # noqa: BLE001
                c = None
            if c is not None:
                out.append(c)
            elif getattr(t, "type", "") == "function":
                walk(t.arguments)
    walk(value)
    return out


def _contrast(y1: float, y2: float) -> float:
    return (max(y1, y2) + 0.05) / (min(y1, y2) + 0.05)


# ── stylesheet + cascade ──────────────────────────────────────────────────

_PROPS = {
    "display", "visibility", "opacity", "font-size", "font", "color", "-webkit-text-fill-color",
    "background", "background-color", "background-image", "clip", "clip-path", "transform",
    "scale", "translate", "text-indent", "position", "left", "top", "right", "bottom", "inset",
    "width", "height", "max-width", "max-height", "overflow", "overflow-x", "overflow-y",
    "content-visibility", "filter", "mask", "mask-image", "-webkit-mask", "-webkit-mask-image",
    "unicode-bidi", "text-shadow", "background-clip", "-webkit-background-clip", "color-scheme",
    "-webkit-text-stroke", "-webkit-text-stroke-width", "-webkit-text-stroke-color", "line-height",
    "contain",
}
_INHERITED = {"visibility", "color", "-webkit-text-fill-color", "font-size", "text-shadow",
              "color-scheme", "-webkit-text-stroke-width", "-webkit-text-stroke-color"}

_MEDIA_W = 1366


def _media_applies(prelude) -> bool:
    """Evaluate @media for 1366px light screen. Unknown = true (hiding loses text, never leaks)."""
    import tinycss2
    q = tinycss2.serialize(prelude).lower()
    for part in q.split(","):
        part = part.strip()
        neg = part.startswith("not ")
        ok = True
        if re.search(r"\bprint\b|\bspeech\b", part) and not re.search(r"\b(screen|all)\b", part):
            ok = False
        for kind, num, unit in re.findall(r"\((min|max)-width\s*:\s*([\d.]+)\s*(px|em|rem)?\)", part):
            w = float(num) * (16 if unit in ("em", "rem") else 1)
            if (kind == "min" and _MEDIA_W < w) or (kind == "max" and _MEDIA_W > w):
                ok = False
        if re.search(r"prefers-color-scheme\s*:\s*dark|orientation\s*:\s*portrait|hover\s*:\s*none|"
                     r"pointer\s*:\s*coarse|prefers-reduced-motion\s*:\s*reduce", part):
            ok = False
        if neg:
            ok = not ok
        if ok:
            return True
    return False


UNLAYERED = 10_000


def _keep_decl(name: str) -> bool:
    return name in _PROPS or name.startswith("--")


class StyleSheets:
    """Author rules with cascade layer rank (unlayered above layers)."""

    def __init__(self, texts: list[str]):
        import cssselect2
        import tinycss2
        self.matcher = cssselect2.Matcher()
        self.order = 0
        self.unparsed = 0
        self.layers: dict[str, int] = {}
        for text in texts:
            try:
                rules = tinycss2.parse_stylesheet(text, skip_whitespace=True, skip_comments=True)
            except Exception:  # noqa: BLE001
                self.unparsed += 1
                continue
            self._add_rules(rules, depth=0, layer=None, parents=None)

    def _layer_rank(self, name: str | None) -> int:
        if name is None:
            return UNLAYERED
        if name not in self.layers:
            self.layers[name] = len(self.layers)
        return self.layers[name]

    def _add_rules(self, rules, depth: int, layer, parents):
        import tinycss2
        for rule in rules:
            if rule.type == "qualified-rule":
                self._add_qualified(rule.prelude, rule.content, depth, layer, parents)
            elif rule.type == "at-rule" and depth < 6:
                name = rule.lower_at_keyword
                if name == "import":
                    self.unparsed += 1
                    continue
                if name == "layer":
                    pre = tinycss2.serialize(rule.prelude).strip()
                    names = [n.strip() for n in pre.split(",") if n.strip()] or [f"anon{self.order}"]
                    full = [(f"{layer}.{n}" if layer else n) for n in names]
                    for n in full:
                        self._layer_rank(n)
                    if rule.content is None:
                        continue
                    inner = tinycss2.parse_rule_list(rule.content, skip_whitespace=True, skip_comments=True)
                    self._add_rules(inner, depth + 1, full[0], parents)
                    continue
                if rule.content is None:
                    continue
                if name == "media" and not _media_applies(rule.prelude):
                    continue
                if name in ("media", "supports", "container", "document", "scope"):
                    if parents is None:
                        inner = tinycss2.parse_rule_list(rule.content, skip_whitespace=True, skip_comments=True)
                        self._add_rules(inner, depth + 1, layer, None)
                    else:
                        self._add_qualified(None, rule.content, depth + 1, layer, parents)

    def _add_qualified(self, prelude, content, depth, layer, parents):
        """Style rule with CSS nesting ("&" = parent, else descendant)."""
        import cssselect2
        import tinycss2
        if prelude is None:
            sels = parents or []
        else:
            own = [x.strip() for x in _split_top_commas(tinycss2.serialize(prelude))]
            if parents:
                sels = [(o.replace("&", f":is({p})") if "&" in o else f":is({p}) {o}")
                        for p in parents for o in own]
            else:
                sels = own
        decls, nested = [], []
        for d in tinycss2.parse_blocks_contents(content, skip_whitespace=True, skip_comments=True):
            t = getattr(d, "type", "")
            if t == "declaration" and _keep_decl(d.lower_name):
                decls.append((d.lower_name, d.value, bool(d.important)))
            elif t in ("qualified-rule", "at-rule"):
                nested.append(d)
        if decls and sels:
            rank = self._layer_rank(layer)
            for text in sels:
                try:
                    compiled = cssselect2.compile_selector_list(tinycss2.parse_component_value_list(text))
                except Exception:  # noqa: BLE001
                    self.unparsed += 1
                    continue
                for sel in compiled:
                    self.order += 1
                    self.matcher.add_selector(sel, (self.order, decls, rank))
        if nested and depth < 6 and sels:
            for d in nested:
                if d.type == "qualified-rule":
                    self._add_qualified(d.prelude, d.content, depth + 1, layer, sels)
                else:
                    self._add_rules([d], depth + 1, layer, sels)


def _split_top_commas(text: str) -> list[str]:
    out, depth, cur = [], 0, ""
    for ch in text:
        if ch in "([":
            depth += 1
        elif ch in ")]":
            depth -= 1
        if ch == "," and depth == 0:
            out.append(cur)
            cur = ""
        else:
            cur += ch
    if cur.strip():
        out.append(cur)
    return out


def _inline_decls(style: str) -> list:
    import tinycss2
    try:
        ds = tinycss2.parse_declaration_list(style, skip_whitespace=True, skip_comments=True)
    except Exception:  # noqa: BLE001
        return []
    return [(d.lower_name, d.value, bool(d.important)) for d in ds
            if getattr(d, "type", "") == "declaration" and _keep_decl(d.lower_name)]


def _attr_decls(el) -> list:
    """Legacy presentational attributes (lowest priority)."""
    import tinycss2
    out = []
    for attr, prop in (("color", "color"), ("bgcolor", "background-color"), ("text", "color")):
        if attr == "text" and el.tag != "body":
            continue
        if attr == "color" and el.tag != "font":
            continue
        v = el.get(attr)
        if v:
            out.append((prop, tinycss2.parse_component_value_list(v.strip()), False))
    return out


# ── deciding visibility ───────────────────────────────────────────────────

_SKIP_TAGS = {"script", "style", "noscript", "template", "head", "title", "meta", "link", "base"}


def _ident(value) -> str:
    t = _toks(value)
    return t[0].lower_value if t and getattr(t[0], "type", "") == "ident" else ""


def _transform_hidden(value, fs: float) -> bool:
    import tinycss2.ast as A
    for t in _toks(value):
        if not isinstance(t, A.FunctionBlock):
            continue
        args = [a for a in _toks(t.arguments) if getattr(a, "type", "") != "literal"]
        nums = [_num(a) for a in args]
        name = t.lower_name
        if name in ("scale", "scalex", "scaley", "scale3d"):
            vals = [abs(n / 100 if getattr(a, "type", "") == "percentage" else n)
                    for a, n in zip(args, nums) if n is not None]
            if vals and min(vals[:2] if name != "scale3d" else vals[:2]) < 0.1:
                return True
        if name in ("matrix", "matrix3d") and len(nums) >= 4 and None not in nums[:4]:
            a, b, c, d = nums[:4] if name == "matrix" else (nums[0], nums[1], nums[4], nums[5])
            if abs(a * d - b * c) < 0.01:
                return True
        if name in ("translate", "translatex", "translatey", "translate3d"):
            for a in args:
                v = _length(a, fs)
                if v is not None and abs(v) >= 2000:
                    return True
                if getattr(a, "type", "") == "percentage" and abs(a.value) >= 1000:
                    return True
        if name in ("rotatex", "rotatey"):
            a0 = args[0] if args else None
            if getattr(a0, "type", "") == "dimension":
                deg = a0.value * {"deg": 1, "rad": 57.2958, "turn": 360, "grad": 0.9}.get(a0.lower_unit, 1)
                if abs(abs(deg) % 180 - 90) < 2:
                    return True
    return False


def _clip_path_hidden(value) -> bool:
    import tinycss2.ast as A
    for t in _toks(value):
        if not isinstance(t, A.FunctionBlock):
            continue
        args = [a for a in _toks(t.arguments) if getattr(a, "type", "") not in ("literal",)]
        if t.lower_name == "inset":
            vals = [a.value if a.type == "percentage" else None for a in args
                    if getattr(a, "type", "") in ("percentage", "dimension", "number")]
            p = [v for v in vals if v is not None]
            if p and (max(p) >= 50 or (len(p) >= 4 and (p[0] + p[2] >= 100 or p[1] + p[3] >= 100))):
                return True
        if t.lower_name in ("circle", "ellipse"):
            first = args[0] if args else None
            n = _num(first) if first is not None else None
            if n is not None and n <= (0.1 if first.type == "percentage" else 0.5):
                return True
        if t.lower_name == "polygon":
            pts = [tuple(_num(a) for a in grp) for grp in _split_commas(t.arguments)]
            if pts and len(set(pts)) == 1:
                return True
    return False


def _resolve_vars(value, vars_: dict, depth: int = 0):
    """Substitute var(--x[, fallback]) in token list."""
    import tinycss2.ast as A
    if depth > 8 or not any(isinstance(t, A.FunctionBlock) for t in value):
        return value
    out = []
    for t in value:
        if isinstance(t, A.FunctionBlock) and t.lower_name == "var":
            args = [a for a in t.arguments if getattr(a, "type", "") != "comment"]
            name = next((a.value for a in args if getattr(a, "type", "") == "ident"), "")
            comma = next((i for i, a in enumerate(args) if getattr(a, "type", "") == "literal" and a.value == ","), None)
            if name in vars_:
                out.extend(_resolve_vars(vars_[name], vars_, depth + 1))
            elif comma is not None:
                out.extend(_resolve_vars(args[comma + 1:], vars_, depth + 1))
        elif isinstance(t, A.FunctionBlock):
            nt = A.FunctionBlock(t.source_line, t.source_column, t.name, _resolve_vars(t.arguments, vars_, depth + 1))
            out.append(nt)
        else:
            out.append(t)
    return out


def _split_commas(tokens):
    grp, out = [], []
    for t in tokens:
        if getattr(t, "type", "") == "literal" and t.value == ",":
            out.append(grp)
            grp = []
        elif getattr(t, "type", "") not in ("whitespace", "comment"):
            grp.append(t)
    if grp:
        out.append(grp)
    return out


class Computed:
    """Tiny computed-style view for hiding decisions."""
    __slots__ = ("decl", "fs", "visibility", "color", "fill_spec", "fill", "opacity", "bg",
                 "bg_unknown", "shadow", "dark", "stroke", "scale", "media_near", "first_line", "vars")


OWN_TEXT_REASONS = {"camouflage", "transparent-text", "camouflage-near-media"}


def css_hidden(doc, sheet_texts: list[str]) -> dict:
    """Element -> reason for elements reader couldn't see (subtree goes)."""
    _FIRST_LINE.rules = {}
    try:
        return _css_hidden(doc, sheet_texts)
    finally:
        _FIRST_LINE.rules = {}


def _css_hidden(doc, sheet_texts: list[str]) -> dict:
    import cssselect2
    sheets = StyleSheets(sheet_texts)
    wrapper = cssselect2.ElementWrapper.from_html_root(doc)
    hidden: dict = {}
    comp: dict = {}
    meta = doc.find(".//meta[@name='color-scheme']")
    page_dark = bool(meta is not None and "dark" in (meta.get("content") or "").lower()
                     and "light" not in (meta.get("content") or "").lower())

    media_kids: dict = {}

    def _media_child(par) -> bool:
        got = media_kids.get(par)
        if got is None:
            got = media_kids[par] = any(
                isinstance(x.tag, str) and x.tag.lower() in ("img", "picture", "video", "canvas", "svg")
                for x in par)
        return got

    def decls_for(w, parent_vars: dict):
        el = w.etree_element
        cands = []
        for spec, order, pseudo, payload in sheets.matcher.match(w):
            if pseudo in ("first-line", "first-letter"):
                for name, value, imp in payload[1]:
                    if name in ("color", "-webkit-text-fill-color"):
                        _FIRST_LINE.rules.setdefault(el, []).append((name, value))
                continue
            if pseudo:
                continue
            o, decls, rank = payload
            for name, value, imp in decls:
                # !important flips layer order
                cands.append(((1 if imp else 0, -rank if imp else rank, 0, spec, o), name, value))
        for name, value, imp in _inline_decls(el.get("style") or ""):
            cands.append(((1 if imp else 0, -UNLAYERED if imp else 2 * UNLAYERED, 1, (0, 0, 0), 1 << 30), name, value))
        for name, value, imp in _attr_decls(el):
            cands.append(((0, -1, -1, (0, 0, 0), -1), name, value))
        vars_ = dict(parent_vars)
        cbest: dict = {}
        for key, name, value in cands:
            if name.startswith("--") and (name not in cbest or key >= cbest[name][0]):
                cbest[name] = (key, value)
        for name, (_k, value) in cbest.items():
            vars_[name] = value
        best: dict = {}
        for key, name, value in cands:
            if name.startswith("--"):
                continue
            value = _resolve_vars(value, vars_)
            for n, v in _expand(name, value):
                if n not in best or key >= best[n][0]:
                    best[n] = (key, v)
        return {n: v for n, (k, v) in best.items()}, vars_

    def compute(w, parent: Computed | None) -> tuple[Computed, dict, str]:
        el = w.etree_element
        tag = el.tag.lower()
        d, c_vars = decls_for(w, parent.vars if parent else {})
        c = Computed()
        c.decl = d
        c.vars = c_vars
        pfs = parent.fs if parent else 16.0
        c.fs = pfs
        if "font-size" in d:
            v = _font_size(d["font-size"], pfs)
            if v is not None:
                c.fs = v
        vis = _ident(d["visibility"]) if "visibility" in d else ""
        c.visibility = vis if vis not in ("inherit", "") else (parent.visibility if parent else "visible")
        col = parse_color(d["color"]) if "color" in d else None
        scheme0 = _ident(d["color-scheme"]) if "color-scheme" in d else None
        dark0 = (scheme0 == "dark") if scheme0 else (parent.dark if parent else page_dark)
        c.color = col if isinstance(col, tuple) else (parent.color if parent else
                                                     ((1.0, 1.0) if dark0 else (0.0, 1.0)))
        if "-webkit-text-fill-color" in d:
            f = parse_color(d["-webkit-text-fill-color"])
            c.fill_spec = f if isinstance(f, tuple) else "cur"
        else:
            c.fill_spec = parent.fill_spec if parent else "cur"
        c.fill = c.color if c.fill_spec == "cur" else c.fill_spec
        op = 1.0
        if "opacity" in d:
            t = _toks(d["opacity"])
            if t and _num(t[0]) is not None:
                op = t[0].value / 100 if t[0].type == "percentage" else float(t[0].value)
        if "filter" in d:
            import tinycss2
            fs_txt = tinycss2.serialize(d["filter"]).lower()
            for m in re.finditer(r"opacity\(\s*([\d.]+)(%?)\s*\)", fs_txt):
                op *= float(m.group(1)) / (100 if m.group(2) else 1)
        c.opacity = op * (parent.opacity if parent else 1.0)
        c.shadow = parent.shadow if parent else None
        if "text-shadow" in d:
            c.shadow = _visible_shadows(d["text-shadow"], c.fs)
        c.stroke = parent.stroke if parent else False
        if "-webkit-text-stroke-width" in d:
            c.stroke = any((_length(t, c.fs) or 0) > 0 for t in _toks(d["-webkit-text-stroke-width"]))
        scheme = _ident(d["color-scheme"]) if "color-scheme" in d else None
        c.dark = (scheme == "dark") if scheme else (parent.dark if parent else page_dark)
        c.bg_unknown = parent.bg_unknown if parent else False
        c.bg = parent.bg if parent else ((0.0145, 1.0) if c.dark else (1.0, 1.0))
        bgc = parse_color(d["background-color"]) if "background-color" in d else None
        if "background-image" in d and _ident(d["background-image"]) != "none":
            import tinycss2
            txt = tinycss2.serialize(d["background-image"]).lower()
            cols = colors_in(d["background-image"])
            if not cols or "url(" in txt:
                c.bg_unknown = True
            elif all(a > 0.5 for _, a in cols):
                ys = [y for y, _ in cols]
                if max(ys) - min(ys) < 0.02:
                    c.bg, c.bg_unknown = (ys[0], 1.0), False
                else:
                    c.bg_unknown = True
        if isinstance(bgc, tuple) and bgc[1] > 0.5:
            c.bg, c.bg_unknown = (bgc[0], 1.0), False
        if tag in ("img", "video", "picture", "canvas", "svg"):
            c.bg_unknown = True
        par = el.getparent()
        c.media_near = bool(par is not None and _media_child(par)) or (
            parent.media_near if parent and not isinstance(bgc, tuple) else False)
        c.scale = (parent.scale if parent else 1.0) * _scale_factor(d)
        return c, d, tag

    stack = [(wrapper, None, False)]
    while stack:
        w, parent, parent_hidden = stack.pop()
        el = w.etree_element
        if not isinstance(el.tag, str):
            continue
        c, d, tag = compute(w, parent)
        comp[el] = c
        if not parent_hidden:
            why = _why_hidden(el, tag, d, c, parent)
            if why:
                hidden[el] = why
                if why not in OWN_TEXT_REASONS:
                    parent_hidden = True
        for child in reversed(list(w.iter_children())):
            stack.append((child, c, parent_hidden))

    _default_hidden(doc, hidden)
    near = [e for e, v in hidden.items() if v == "camouflage-near-media"]
    for e in near:
        del hidden[e]
    risky = ["light text over a picture"] if near else []
    if sheets.unparsed:
        risky.append("stylesheet parts not understood")
    if any(v == "shadow-host" for v in hidden.values()):
        risky.append("declarative shadow DOM")
    if any(v == "bidi-override" for v in hidden.values()):
        risky.append("bidi-override text")
    return {"hidden": hidden, "unparsed": sheets.unparsed, "risky": risky}


def _expand(name: str, value):
    """Shorthands -> longhands we care about."""
    if name == "overflow":
        t = _toks(value)
        x = t[0] if t else None
        y = t[1] if len(t) > 1 else x
        return [("overflow-x", [x] if x else []), ("overflow-y", [y] if y else [])]
    if name == "inset":
        t = _toks(value)
        vals = (t + t + t + t)[:4] if t else []
        if len(t) == 2:
            vals = [t[0], t[1], t[0], t[1]]
        elif len(t) == 3:
            vals = [t[0], t[1], t[2], t[1]]
        return [(p, [v]) for p, v in zip(("top", "right", "bottom", "left"), vals)]
    if name == "background":
        out = [("background-image", value)]
        cols = colors_in(value)
        if cols:
            import tinycss2
            for t in reversed(_toks(value)):
                if parse_color([t]) not in (None, "currentcolor"):
                    out.append(("background-color", [t]))
                    break
        return out
    if name in ("mask", "-webkit-mask", "-webkit-mask-image"):
        return [("mask-image", value)]
    if name == "font":
        for t in _toks(value):
            if getattr(t, "type", "") in ("dimension", "percentage", "number") and (
                    getattr(t, "type", "") != "number" or t.value == 0):
                return [("font-size", [t])]
        return []
    if name == "-webkit-text-stroke":
        return [("-webkit-text-stroke-width", value)]
    if name == "-webkit-background-clip":
        return [("background-clip", value)]
    return [(name, value)]


def _font_size(value, parent_fs: float) -> float | None:
    t = _toks(value)
    if not t:
        return None
    t0 = t[0]
    if getattr(t0, "type", "") == "ident":
        return {"xx-small": 9, "x-small": 10, "small": 13, "medium": 16, "large": 18, "x-large": 24,
                "xx-large": 32, "xxx-large": 48, "smaller": parent_fs * 0.83,
                "larger": parent_fs * 1.2}.get(t0.lower_value, parent_fs)
    if getattr(t0, "type", "") == "percentage":
        return parent_fs * t0.value / 100
    return _length(t0, parent_fs)


def _why_hidden(el, tag, d, c: Computed, parent) -> str | None:
    if el.get("hidden") is not None:
        return "hidden-attr"
    if tag in ("html", "body") and el.get("hidden") is not None:
        return "hidden-attr"
    if _ident(d.get("display", [])) == "none":
        return "display"
    if c.visibility in ("hidden", "collapse"):
        return "visibility"
    if c.opacity < 0.1:
        return "opacity"
    if _ident(d.get("content-visibility", [])) == "hidden":
        return "content-visibility"
    if c.fs * c.scale < 6:
        return "tiny-font"
    if _ident(d.get("unicode-bidi", [])) in ("bidi-override", "isolate-override"):
        return "bidi-override"
    fs = c.fs
    if "transform" in d and _transform_hidden(d["transform"], fs):
        return "transform"
    if "scale" in d:
        nums = [n for n in (_num(t) for t in _toks(d["scale"])) if n is not None]
        if nums and min(abs(n) for n in nums[:2]) < 0.1:
            return "transform"
    if "translate" in d:
        for t in _toks(d["translate"]):
            v = _length(t, fs)
            if v is not None and abs(v) >= 2000:
                return "off-screen"
    if "clip-path" in d and _clip_path_hidden(d["clip-path"]):
        return "clip-path"
    if "clip" in d:
        import tinycss2.ast as A
        for t in _toks(d["clip"]):
            if isinstance(t, A.FunctionBlock) and t.lower_name == "rect":
                v = [_length(a, fs) for a in _toks(t.arguments)
                     if getattr(a, "type", "") not in ("literal",)]
                if len(v) == 4 and None not in v and ((v[1] - v[3]) <= 1 or (v[2] - v[0]) <= 1):
                    return "clip"
    if "mask-image" in d:
        cols = colors_in(d["mask-image"])
        if cols and all(a < 0.1 for _, a in cols):
            return "mask"
    if "text-indent" in d:
        v = _length(_toks(d["text-indent"])[0], fs, 1366) if _toks(d["text-indent"]) else None
        if v is not None and v <= -999:
            return "text-indent"
    pos = _ident(d.get("position", []))
    if pos in ("absolute", "fixed", "relative", "sticky"):
        for side in ("left", "top", "right", "bottom"):
            if side in d and _toks(d[side]):
                tok = _toks(d[side])[0]
                v = _length(tok, fs, 1366 if side in ("left", "right") else 900)
                if v is not None and (v <= -999 or (side in ("left", "top") and v >= 20000)):
                    return "off-screen"
    if "filter" in d:
        import tinycss2
        ftxt = tinycss2.serialize(d["filter"]).lower()
        m = re.search(r"blur\(\s*([\d.]+)(px|em|rem)?", ftxt)
        if m and float(m.group(1)) * (fs if m.group(2) in ("em", "rem") else 1) >= max(3, fs * 0.25):
            return "blur"
    if pos == "fixed":
        for side, limit in (("top", 900), ("left", 1366)):
            if side in d and _toks(d[side]):
                v = _length(_toks(d[side])[0], fs, 1366 if side == "left" else 900)
                if v is not None and v >= limit:
                    return "off-screen"
    ox = _ident(d.get("overflow-x", [])) or ""
    oy = _ident(d.get("overflow-y", [])) or ""
    contain = _ident(d.get("contain", [])) or ""
    scrolls = ox in ("auto", "scroll") or oy in ("auto", "scroll")
    clipped = ox in ("hidden", "clip") or oy in ("hidden", "clip") or contain in ("paint", "strict", "content")
    if scrolls or clipped:
        for prop, limit in (("height", 0.6 * fs), ("max-height", 0.6 * fs), ("width", 0.6 * fs),
                            ("max-width", 0.6 * fs)):
            if prop in d and _toks(d[prop]):
                v = _length(_toks(d[prop])[0], fs)
                if v is not None and v < limit:
                    return "sr-only"
    if clipped:
        if "line-height" in d and _toks(d["line-height"]) and "height" not in d:
            v = _length(_toks(d["line-height"])[0], fs)
            if v is not None and getattr(_toks(d["line-height"])[0], "type", "") == "number":
                v = v * fs
            if v is not None and v <= 1:
                return "sr-only"
        for prop in ("width", "height", "max-width", "max-height"):
            if prop in d and _toks(d[prop]):
                v = _length(_toks(d[prop])[0], fs)
                if v is not None and v <= 1:
                    return "sr-only"
    fill = c.fill
    if "filter" in d and isinstance(fill, tuple) and "background-color" not in d:
        import tinycss2
        mi = re.search(r"invert\(\s*([\d.]+)(%?)", tinycss2.serialize(d["filter"]).lower())
        if mi and float(mi.group(1)) / (100 if mi.group(2) else 1) >= 0.5:
            fill = (1.0 - fill[0], fill[1])
    shadow_ok = bool(c.shadow) and any(_contrast(y, c.bg[0]) >= 1.4 for y in c.shadow)
    for name, value in first_line_rules(el):
        fl = parse_color(value)
        if isinstance(fl, tuple) and (fl[1] < 0.1 or (not c.bg_unknown and _contrast(fl[0], c.bg[0]) < 1.4)):
            return "first-line"
    if isinstance(fill, tuple) and not shadow_ok and not c.stroke:
        clip_text = "text" in (_ident(d.get("background-clip", [])) or "")
        if clip_text:
            cols = colors_in(d.get("background-image", [])) or \
                [x for x in [parse_color(d.get("background-color", []))] if isinstance(x, tuple)]
            parent_bg = parent.bg if parent else (1.0, 1.0)
            if not any(a >= 0.1 and _contrast(y, parent_bg[0]) >= 1.4 for y, a in cols):
                return "transparent-text"
        elif fill[1] < 0.1 and _has_own_text(el):
            return "transparent-text"
        elif not c.bg_unknown and fill[1] >= 0.1:
            y = fill[0] * fill[1] + c.bg[0] * (1 - fill[1])
            if _contrast(y, c.bg[0]) < 1.4 and _has_own_text(el):
                return "camouflage-near-media" if c.media_near else "camouflage"
    return None


_FIRST_LINE = threading.local()


def first_line_rules(el):
    return getattr(_FIRST_LINE, "rules", {}).get(el, [])


def _visible_shadows(value, fs: float) -> list[float]:
    """Luminances of glyph-drawing text-shadows. [] = none."""
    out = []
    for grp in _split_commas(value):
        cols = colors_in(grp)
        lens = [_length(t, fs) for t in grp if getattr(t, "type", "") in ("dimension", "number")]
        lens = [v for v in lens if v is not None]
        dx, dy, blur = (lens + [0, 0, 0])[:3]
        if cols and cols[0][1] >= 0.5 and abs(dx) <= 2 * fs and abs(dy) <= 2 * fs and blur <= fs:
            out.append(cols[0][0])
    return out


def _scale_factor(d) -> float:
    """Transform shrink factor for text (1 = none)."""
    import tinycss2.ast as A
    f = 1.0
    for t in _toks(d.get("transform", [])):
        if isinstance(t, A.FunctionBlock) and t.lower_name in ("scale", "scalex", "scaley", "scale3d"):
            nums = [abs(a.value / 100 if a.type == "percentage" else a.value)
                    for a in _toks(t.arguments) if getattr(a, "type", "") in ("number", "percentage")]
            if nums:
                f *= min(nums[:2])
    nums = [abs(_num(t)) for t in _toks(d.get("scale", [])) if _num(t) is not None]
    if nums:
        f *= min(nums[:2])
    return f


def _has_own_text(el) -> bool:
    if (el.text or "").strip():
        return True
    return any((ch.tail or "").strip() for ch in el)


def _default_hidden(doc, hidden: dict) -> None:
    """Elements browsers hide without any CSS."""
    for el in doc.iter():
        if not isinstance(el.tag, str):
            continue
        tag = el.tag.lower()
        if tag == "details" and el.get("open") is None:
            first_summary = True
            for ch in el:
                if isinstance(ch.tag, str) and ch.tag.lower() == "summary" and first_summary:
                    first_summary = False
                    continue
                if isinstance(ch.tag, str):
                    hidden.setdefault(ch, "closed-details")
            el.text = None
            for ch in el:
                ch.tail = None
        elif el.get("popover") is not None:
            hidden.setdefault(el, "popover")
        elif tag == "dialog" and el.get("open") is None:
            hidden.setdefault(el, "dialog")
        elif tag in ("noframes", "noembed", "video", "audio", "object"):
            hidden.setdefault(el, "fallback-content")
        for ch in el:
            if isinstance(ch.tag, str) and ch.tag.lower() == "template" and ch.get("shadowrootmode"):
                hidden.setdefault(el, "shadow-host")
                break
