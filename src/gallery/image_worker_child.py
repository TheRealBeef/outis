"""Image worker process, own memory limit.

Replies JSON, never pickle: hijacked worker can't run code in app.
"""
import io
import json
import os
import sys
import warnings
from datetime import datetime


def _limit_memory(mem_mb: int) -> None:
    try:
        import resource
    except ImportError:
        return
    limit = mem_mb * 1024 * 1024
    resource.setrlimit(resource.RLIMIT_AS, (limit, limit))


def _exif_fields(exif) -> dict:
    out = {}
    if not exif:
        return out
    out["camera_make"] = str(exif.get(271, "")).strip() or None
    out["camera_model"] = str(exif.get(272, "")).strip() or None
    for tag_id in (36867, 36868, 306):
        raw = exif.get(tag_id)
        if raw:
            try:
                out["taken_at"] = datetime.strptime(str(raw).strip(), "%Y:%m:%d %H:%M:%S").isoformat()
                break
            except (ValueError, TypeError):
                pass
    gps = exif.get(34853)
    if gps and isinstance(gps, dict):
        try:
            def _deg(vals):
                d, m, s = [float(v) for v in vals]
                return d + m / 60 + s / 3600
            if 2 in gps and 4 in gps:
                lat, lng = _deg(gps[2]), _deg(gps[4])
                if gps.get(1) == "S":
                    lat = -lat
                if gps.get(3) == "W":
                    lng = -lng
                out["gps_lat"] = f"{lat:.6f}"
                out["gps_lng"] = f"{lng:.6f}"
        except Exception:
            pass
    return out


def _open(args, blob):
    from PIL import Image
    return Image.open(args["path"] if args.get("path") else io.BytesIO(blob))


def _info(args, blob):
    with _open(args, blob) as im:
        out = {"width": im.width, "height": im.height, "format": im.format, "mode": im.mode,
               "frames": int(getattr(im, "n_frames", 1) or 1), "animated": bool(getattr(im, "is_animated", False))}
        exif = None
        if args.get("exif"):
            try:
                exif = im._getexif() if hasattr(im, "_getexif") else None
            except Exception:
                exif = None
        orientation = 0
        try:
            orientation = int(im.getexif().get(0x0112) or 0)
        except Exception:
            pass
        out["orientation"] = orientation
        rotated = orientation in (5, 6, 7, 8)
        out["display_width"], out["display_height"] = (im.height, im.width) if rotated else (im.width, im.height)
        if args.get("decode"):
            im.load()
        out.update(_exif_fields(exif))
    return out, b""


def _thumbnail(args, blob):
    """``short`` = ``size`` bounds the short side (cover tiles); ``still`` refuses animations
    ``first_frame`` = an animation's first frame as a still (``only_animated``: refuse stills);
    ``keep_alpha`` saves transparent images as WebP (JPEG would paint them black)."""
    from PIL import ImageOps
    size = int(args.get("size") or 320)
    with _open(args, blob) as im:
        animated = bool(getattr(im, "is_animated", False))
        if args.get("only_animated") and not animated:
            raise ValueError("still image")
        if animated and args.get("first_frame"):
            im.seek(0)
            want, at = int(args.get("poster_ms") or 0), 0
            if want > 0:
                for i in range(int(getattr(im, "n_frames", 1) or 1)):
                    im.seek(i)
                    im.load()
                    at += int(im.info.get("duration") or 0)
                    if at > want:
                        break
            im = im.convert("RGBA")
        elif args.get("still") and animated:
            raise ValueError("animated image")
        im = ImageOps.exif_transpose(im) or im
        if args.get("short"):
            scale = min(1.0, size / max(1, min(im.width, im.height)))
            im.thumbnail((max(1, round(im.width * scale)), max(1, round(im.height * scale))))
        else:
            im.thumbnail((size, size))
        alpha = im.mode in ("RGBA", "LA", "PA") or (im.mode == "P" and "transparency" in im.info)
        fmt = "WEBP" if alpha and args.get("keep_alpha") else "JPEG"
        if fmt == "WEBP":
            im = im.convert("RGBA")
        elif im.mode not in ("RGB", "L"):
            im = im.convert("RGB")
        tmp = args["out"] + ".part"
        im.save(tmp, fmt, quality=int(args.get("quality") or 80))
        os.replace(tmp, args["out"])
        return {"width": im.width, "height": im.height, "format": fmt, "animated": animated}, b""


def _rotate(args, blob):
    with _open(args, blob) as im:
        rotated = im.rotate(-int(args["angle"]), expand=True)
        buf = io.BytesIO()
        fmt = args.get("format") or "PNG"
        kwargs = {"quality": int(args["quality"])} if args.get("quality") else {}
        rotated.save(buf, format=fmt, **kwargs)
        return {"width": rotated.width, "height": rotated.height}, buf.getvalue()


def _webp(args, blob):
    """Still -> lossy WebP (image model results); alpha kept, EXIF orientation applied."""
    from PIL import ImageOps
    with _open(args, blob) as im:
        if getattr(im, "is_animated", False):
            raise ValueError("animated image")
        im = ImageOps.exif_transpose(im) or im
        alpha = im.mode in ("RGBA", "LA", "PA") or (im.mode == "P" and "transparency" in im.info)
        im = im.convert("RGBA" if alpha else "RGB")
        buf = io.BytesIO()
        im.save(buf, "WEBP", quality=int(args.get("quality") or 90), method=4)
        return {"width": im.width, "height": im.height}, buf.getvalue()


def _frames(args, blob):
    """Frames -> normalised PNGs ``out_dir/f_<n>.png`` (visual-tool from_workspace).
    ``paths``: one frame per file (first frame of each), decoded on ``threads`` threads (Pillow drops the GIL);
    ``path``: every frame of an animated file. Longest side scaled to ``max_side`` before anything else; RGB when
    the source has no alpha (``alpha`` in the result: any frame not fully opaque); at most ``max_frames``;
    ``start`` numbers the output."""
    from PIL import Image, ImageOps
    max_side, max_frames = int(args.get("max_side") or 1280), int(args.get("max_frames") or 300)
    out_dir, start = args["out_dir"], int(args.get("start") or 0)
    fixed = tuple(args["size"]) if args.get("size") else None
    raw = bool(args.get("raw"))
    import struct
    durations, loop, total = [], 0, 0

    def target(im):
        if fixed:
            return fixed
        if max(im.size) > max_side:
            k = max_side / max(im.size)
            return max(1, round(im.width * k)), max(1, round(im.height * k))
        return im.size

    def put(im, n, size):
        """-> (size, has alpha)."""
        alpha = "A" in im.getbands() or "transparency" in im.info
        im = im.convert("RGBA" if alpha else "RGB")
        size = size or target(im)
        if im.size != size:
            small = size[0] < im.width * 0.5
            im = im.resize(size, Image.LANCZOS, reducing_gap=3.0) if small else im.resize(size, Image.BILINEAR)
        if alpha and im.getchannel("A").getextrema()[0] == 255:
            im, alpha = im.convert("RGB"), False
        if raw:
            tmp = os.path.join(out_dir, f"f_{n:05d}.{'rgba' if alpha else 'rgb'}.part")
            with open(tmp, "wb") as fh:
                fh.write(struct.pack("<II", im.width, im.height))
                fh.write(im.tobytes())
        else:
            tmp = os.path.join(out_dir, f"f_{n:05d}.png.part")
            im.save(tmp, "PNG", compress_level=1)
        os.replace(tmp, tmp[:-5])
        return size, alpha

    def one(job):
        n, path, size = job
        with Image.open(path) as im:
            im.seek(0)
            return put(ImageOps.exif_transpose(im) or im, n, size)

    size, any_alpha, count = fixed, False, 0
    if args.get("paths"):
        paths = args["paths"][:max_frames]
        if paths and size is None:
            size, any_alpha = one((start, paths[0], None))
            paths, first = paths[1:], start + 1
        else:
            first = start
        threads = max(1, min(int(args.get("threads") or 1), 8))
        jobs = [(first + i, p, size) for i, p in enumerate(paths)]
        if threads > 1 and len(jobs) > 1:
            from concurrent.futures import ThreadPoolExecutor
            with ThreadPoolExecutor(threads) as ex:
                results = list(ex.map(one, jobs))
        else:
            results = [one(j) for j in jobs]
        any_alpha = any_alpha or any(a for _s, a in results)
        count = len(args["paths"][:max_frames])
    else:
        with _open(args, blob) as im:
            total = int(getattr(im, "n_frames", 1) or 1)
            loop = int(im.info.get("loop", 0) or 0)
            for i in range(min(total, max_frames)):
                im.seek(i)
                im.load()
                durations.append(int(im.info.get("duration") or 0))
                size, a = put(im, start + i, size)
                any_alpha = any_alpha or a
                count += 1
    return {"count": count, "width": size[0] if size else 0, "height": size[1] if size else 0,
            "durations": durations, "loop": loop, "total": total, "alpha": any_alpha}, b""


_JOBS = {"info": _info, "thumbnail": _thumbnail, "rotate": _rotate, "webp": _webp,
         "frames": _frames}


def _read_exact(stream, n: int) -> bytes:
    data = b""
    while len(data) < n:
        chunk = stream.read(n - len(data))
        if not chunk:
            raise EOFError
        data += chunk
    return data


def _reply(out, head: dict, blob: bytes = b"") -> None:
    head["blob_len"] = len(blob)
    out.write(json.dumps(head).encode() + b"\n")
    if blob:
        out.write(blob)
    out.flush()


def main() -> None:
    mem_mb, max_pixels = int(sys.argv[1]), int(sys.argv[2])
    out = os.fdopen(os.dup(1), "wb")
    os.dup2(2, 1)
    sys.stdout = sys.stderr
    inp = sys.stdin.buffer
    _limit_memory(mem_mb)
    from PIL import Image
    Image.MAX_IMAGE_PIXELS = max_pixels
    warnings.simplefilter("error", Image.DecompressionBombWarning)
    while True:
        line = inp.readline()
        if not line:
            return
        try:
            head = json.loads(line)
            blob = _read_exact(inp, int(head.get("blob_len") or 0))
        except (EOFError, ValueError):
            return
        try:
            result, data = _JOBS[head["op"]](head.get("args") or {}, blob)
            _reply(out, {"ok": True, "result": result}, data)
        except MemoryError:
            _reply(out, {"ok": False, "kind": "memory", "message": "out of memory"})
            return
        except (Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
            _reply(out, {"ok": False, "kind": "too_large", "message": str(exc)[:300]})
        except Exception as exc:
            _reply(out, {"ok": False, "kind": "invalid", "message": f"{type(exc).__name__}: {exc}"[:300]})


if __name__ == "__main__":
    main()
