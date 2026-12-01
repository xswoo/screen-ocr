"""OCR engines for Ukrainian / Russian / English + digits.

* Surya (default): transformer OCR on the GPU (PyTorch + CUDA), best quality on screen text.
* RapidOCR fallback: PP-OCRv5 detector + East-Slavic recognizer via ONNX/DirectML. Screen text is
  tiny (11-16 px), so captures are upscaled and lines rebuilt from detected fragments.
"""
from __future__ import annotations

import os
import threading

os.environ.setdefault("DISABLE_TQDM", "true")  # Surya progress bars: no console under pythonw

import numpy as np
from PIL import Image

_engine = None
_lock = threading.RLock()
USE_GPU = True  # DirectML (any DX12 GPU); falls back to CPU automatically
MAX_PIXELS = 8_000_000  # upper bound for the upscaled capture


def get_engine(use_gpu: bool = USE_GPU):
    global _engine
    with _lock:
        if _engine is None:
            _engine = _build(use_gpu)
    return _engine


def _build(use_gpu: bool):
    from rapidocr import RapidOCR, LangDet, LangRec, ModelType, OCRVersion

    params = {
        "Global.text_score": 0.3,
        "Global.use_cls": False,
        "Global.log_level": "warning",
        "Global.max_side_len": 10000,  # never shrink: small screen text would vanish
        "Det.ocr_version": OCRVersion.PPOCRV5,
        "Det.lang_type": LangDet.MULTI,
        "Det.model_type": ModelType.SERVER,
        "Det.box_thresh": 0.4,
        "Det.unclip_ratio": 1.8,
        "Rec.ocr_version": OCRVersion.PPOCRV5,
        "Rec.lang_type": LangRec.ESLAV,
        "Rec.model_type": ModelType.MOBILE,
    }
    if use_gpu:
        try:
            return RapidOCR(params={**params, "EngineConfig.onnxruntime.use_dml": True})
        except Exception:
            pass
    return RapidOCR(params=params)


def _prepare(img: Image.Image) -> np.ndarray:
    img = img.convert("RGB")
    w, h = img.size
    # Screen text is 11-16 px tall; the recognizer works best around 50+ px. Upscale up to 4x,
    # but keep the total size bounded so big captures stay fast.
    scale = min(4.0, (MAX_PIXELS / (w * h)) ** 0.5)
    if scale > 1.05:
        img = img.resize((round(w * scale), round(h * scale)), Image.LANCZOS)
    # Pad with edge colour so text touching the border is still detected.
    arr = np.asarray(img)
    pad = 24
    arr = np.pad(arr, ((pad, pad), (pad, pad), (0, 0)), mode="edge")
    return arr


def _to_lines(boxes, txts) -> list[tuple[float, str]]:
    """Group boxes into lines (top-to-bottom), words left-to-right -> [(y_center, text)]."""
    items = []
    for box, t in zip(boxes, txts):
        t = (t or "").strip()
        if not t:
            continue
        b = np.asarray(box)
        y0, y1 = b[:, 1].min(), b[:, 1].max()
        items.append((b[:, 0].min(), y0, y1, t))
    items.sort(key=lambda i: (i[1] + i[2]) / 2)

    lines: list[list] = []
    for it in items:
        cy, hgt = (it[1] + it[2]) / 2, it[2] - it[1]
        if lines:
            last = lines[-1]
            ly = sum((x[1] + x[2]) / 2 for x in last) / len(last)
            lh = sum(x[2] - x[1] for x in last) / len(last)
            if abs(cy - ly) < 0.5 * max(lh, hgt):
                last.append(it)
                continue
        lines.append([it])
    return [(float(sum((x[1] + x[2]) / 2 for x in l) / len(l)),
             " ".join(x[3] for x in sorted(l, key=lambda x: x[0]))) for l in lines]


def _to_text(boxes, txts) -> str:
    return chr(10).join(t for _, t in _to_lines(boxes, txts))


def _rect(b) -> list[float]:
    b = np.asarray(b)
    return [float(b[:, 0].min()), float(b[:, 1].min()), float(b[:, 0].max()), float(b[:, 1].max())]


def _group_lines(items: list[dict]) -> list[list[dict]]:
    """Group recognized fragments that sit on the same text line and are close horizontally."""
    items = sorted(items, key=lambda i: i["r"][0])
    groups: list[list[dict]] = []
    for it in items:
        x0, y0, x1, y1 = it["r"]
        h = y1 - y0
        for g in groups:
            gx0 = min(i["r"][0] for i in g); gx1 = max(i["r"][2] for i in g)
            gy0 = sum(i["r"][1] for i in g) / len(g); gy1 = sum(i["r"][3] for i in g) / len(g)
            gh = gy1 - gy0
            v_overlap = min(y1, gy1) - max(y0, gy0)
            gap = x0 - gx1 if x0 >= gx0 else gx0 - x1
            if (v_overlap > 0.6 * min(h, gh) and max(h, gh) < 2.6 * min(h, gh)
                    and gap < 1.5 * min(h, gh)):
                g.append(it)
                break
        else:
            groups.append([it])
    return groups


def _drop_overlaps(g: list[dict]) -> list[dict]:
    """Detector sometimes returns a second box over the same glyphs: keep the better one."""
    keep: list[dict] = []
    for it in g:
        w = it["r"][2] - it["r"][0]
        dup = None
        for k in keep:
            ov = min(it["r"][2], k["r"][2]) - max(it["r"][0], k["r"][0])
            if ov > 0.6 * min(w, k["r"][2] - k["r"][0]):
                dup = k
                break
        if dup is None:
            keep.append(it)
        elif len(it["t"]) > len(dup["t"]) or (len(it["t"]) == len(dup["t"]) and it["s"] > dup["s"]):
            keep[keep.index(dup)] = it
    return keep


def _drop_contained(items: list[dict]) -> list[dict]:
    """Remove tiny boxes that lie inside a bigger recognized box (stray '.' etc.)."""
    def area(r):
        return max(0.0, r[2] - r[0]) * max(0.0, r[3] - r[1])
    out = []
    for it in items:
        r = it["r"]
        inside = False
        for o in items:
            if o is it or area(o["r"]) <= area(r):
                continue
            q = o["r"]
            inter = area([max(r[0], q[0]), max(r[1], q[1]), min(r[2], q[2]), min(r[3], q[3])])
            if area(r) and inter / area(r) > 0.7:
                inside = True
                break
        if not inside:
            out.append(it)
    return out


def _join_fragments(g: list[dict]) -> tuple[str, int]:
    """Join left-to-right fragments, cleaning duplicated characters where boxes overlap."""
    text = g[0]["t"]
    seams = 0
    for prev, cur in zip(g, g[1:]):
        t = cur["t"]
        ov = prev["r"][2] - cur["r"][0]
        if ov > 0:
            seams += 1
            cw = (prev["r"][2] - prev["r"][0]) / max(1, len(prev["t"]))
            n = max(1, round(ov / cw))
            # 1) same chars at end of prev and start of cur -> drop from cur
            for k in range(min(n + 1, len(t), len(text)), 0, -1):
                if text.rstrip().endswith(t[:k].strip()) and t[:k].strip():
                    t = t[k:]
                    break
            else:
                # 2) lone punctuation at the seam is a detector artefact
                tail = text.rstrip()
                if len(tail) >= 2 and tail[-2] == " " and tail[-1] in ".,·'`":
                    text = tail[:-2]
        text = text.rstrip() + " " + t.lstrip()
    return text.strip(), seams


def _rec_crop(eng, arr, r):
    H, W = arr.shape[:2]
    x0, y0, x1, y1 = r
    m = max(4, int(0.15 * (y1 - y0)))
    crop = arr[max(0, int(y0) - m):min(H, int(y1) + m), max(0, int(x0) - m):min(W, int(x1) + m)]
    rec = eng(np.ascontiguousarray(crop), use_det=False, use_cls=False, use_rec=True)
    if rec is None or not rec.txts:
        return "", 0.0
    return rec.txts[0], float(rec.scores[0])


ENGINE = "surya"  # "surya" (best quality, PyTorch+CUDA) or "rapid" (fast, ONNX)
_surya = None
_surya_failed = False


def _get_surya():
    global _surya, _surya_failed
    if _surya is None and not _surya_failed:
        try:
            import torch
            from surya.detection import DetectionPredictor
            from surya.foundation import FoundationPredictor
            from surya.recognition import RecognitionPredictor
            if not torch.cuda.is_available():
                raise RuntimeError("CUDA not available")
            fp = FoundationPredictor()
            _surya = (RecognitionPredictor(fp), DetectionPredictor())
        except Exception:
            import logging
            logging.exception("Surya unavailable, falling back to RapidOCR")
            _surya_failed = True
    return _surya


def _warm_image() -> Image.Image:
    from PIL import ImageDraw, ImageFont
    im = Image.new("RGB", (760, 140), (30, 31, 34))
    d = ImageDraw.Draw(im)
    try:
        f = ImageFont.truetype("segoeui.ttf", 15)
    except Exception:
        f = ImageFont.load_default()
    for i, t in enumerate(["Привіт! Це перевірка розпізнавання тексту 12:34",
                           "Проверка распознавания текста, 1 299,50 грн",
                           "Warm-up line: https://example.com/test #42",
                           "Відкрити в браузері — Settings / Налаштування"]):
        d.text((10, 8 + i * 32), t, font=f, fill=(220, 222, 225))
    return im


def warm_up():
    with _lock:
        for _ in range(2):  # 2 passes: CUDA kernels for realistic shapes get compiled/cached
            if ENGINE == "surya" and _get_surya():
                _surya_lines(_warm_image())
            _rapid_lines(_warm_image())


def engine_name() -> str:
    return "Surya+RapidOCR" if ENGINE == "surya" and _surya is not None else "RapidOCR"


def recognize(img: Image.Image) -> str:
    with _lock:
        if ENGINE == "surya" and _get_surya():
            lines = _surya_lines(img)
            try:
                lines = _merge_second_opinion(lines, _rapid_lines(img))
            except Exception:
                import logging
                logging.exception("RapidOCR second opinion failed")
            text = chr(10).join(t for _, t in lines)
        else:
            text = chr(10).join(t for _, t in _rapid_lines(img))
        return split_glued_words(text)


# --- choosing between engines per line ----------------------------------------------------------
_JUNK_BETWEEN = "@()[]{}|\\/<>~^_"


def junk_score(t: str) -> int:
    """How 'broken' a recognized line looks: symbols wedged inside words, letters from scripts we
    never expect (Devanagari, Icelandic ð...), triple letters."""
    import re
    score = 2 * len(re.findall(r"(?<=[^\W\d_])[" + re.escape(_JUNK_BETWEEN) + r"](?=[^\W\d_])", t))
    score += sum(3 for ch in t if ch.isalpha() and not (ch.isascii() or "Ѐ" <= ch <= "ӿ"))
    score += len(re.findall(r"([^\W\d_])\1\1", t))
    score += t.count("(") != t.count(")")
    return score


def _merge_second_opinion(primary, second):
    """Keep Surya's line unless RapidOCR read the same line visibly cleaner."""
    out = []
    for y, t in primary:
        best = min(second, key=lambda l: abs(l[0] - y), default=None)
        if best is not None and abs(best[0] - y) < 0.5 / max(1, len(primary)):
            if junk_score(best[1]) < junk_score(t):
                t = best[1]
        out.append((y, t))
    return out


def split_glued_words(text: str) -> str:
    """Display fonts (thick outlines, italics) make OCR drop spaces: 'PostOfficeClerkSteals'.
    Only when the text clearly shows that pattern (a word of 3+ capitalised parts), split
    lower->Upper joins back into words. Normal camelCase like 'YouTube' alone is left alone."""
    import re
    up, lo = "A-ZА-ЯЁІЇЄҐ", "a-zа-яёіїєґ'"
    if not re.search(rf"(?:[{up}][{lo}]+){{3,}}", text):
        return text
    return re.sub(rf"\b(?:[{up}][{lo}]+){{2,}}\b",
                  lambda m: re.sub(rf"(?<=[{lo}])(?=[{up}])", " ", m.group(0)), text)


def _clean_surya(t: str) -> str:
    import html
    import re
    t = re.sub(r"</?(?:u|b|i|s|em|strong|sup|sub|br|math|span|small|mark)\b[^>]*>", "", t)
    t = html.unescape(t).replace(" ", " ").replace(" ", " ")
    t = re.sub(r"\s+([,.])$", "", t.strip()) if re.search(r"\s[,.]$", t.strip()) else t.strip()
    return t


def _surya_lines(img: Image.Image) -> list[tuple[float, str]]:
    rec, det = _surya
    img = img.convert("RGB")
    w, h = img.size
    if h < 40 or w < 40:  # tiny crops: give the detector something to work with
        s = max(2, round(40 / max(1, min(w, h))))
        img = img.resize((w * s, h * s), Image.LANCZOS)
    page = rec([img], det_predictor=det)[0]
    boxes, txts = [], []
    for ln in page.text_lines:
        t = _clean_surya(ln.text or "")
        if t and any(ch.isalnum() for ch in t):  # skip stray punctuation-only lines
            boxes.append(ln.polygon)
            txts.append(t)
    return [(y / img.height, t) for y, t in _to_lines(boxes, txts)]


def _rapid_lines(img: Image.Image) -> list[tuple[float, str]]:
    eng = get_engine()
    arr = _prepare(img)
    res = eng(arr, use_det=True, use_cls=False, use_rec=True)  # det + rec per fragment; low-confidence junk is filtered here
    if res is None or res.boxes is None or res.txts is None:
        return []
    items = [{"r": _rect(b), "t": t.strip(), "s": float(s)}
             for b, t, s in zip(res.boxes, res.txts, res.scores) if t and t.strip()]

    items = _drop_contained(items)
    boxes, txts = [], []
    for g in _group_lines(items):
        g.sort(key=lambda i: i["r"][0])
        g = _drop_overlaps(g)
        r = [min(i["r"][0] for i in g), min(i["r"][1] for i in g),
             max(i["r"][2] for i in g), max(i["r"][3] for i in g)]
        text, seams = _join_fragments(g)
        if len(g) > 1:
            line_text, line_score = _rec_crop(eng, arr, r)
            line_text = line_text.strip()
            alnum = lambda x: "".join(ch for ch in fix_mixed_scripts(x).lower() if ch.isalnum())
            nonspace = lambda x: len("".join(x.split()))
            if line_text and alnum(line_text) == alnum(text) and nonspace(line_text) > nonspace(text):
                # Same letters, but the whole-line read caught punctuation the detector missed.
                text = line_text
            elif seams and line_text and line_score >= min(i["s"] for i in g) + 0.02                     and line_score >= 0.93:
                # Overlapping fragments may duplicate glyphs at the seam; trust a confident re-read.
                text = line_text
        boxes.append([[r[0], r[1]], [r[2], r[1]], [r[2], r[3]], [r[0], r[3]]])
        txts.append(text)
    pad, inner_h = 24, max(1, arr.shape[0] - 48)  # undo _prepare's padding/upscaling
    return [((y - pad) / inner_h, fix_mixed_scripts(t)) for y, t in _to_lines(boxes, txts)]


# --- Fix words where the recognizer mixed Latin and Cyrillic look-alike letters ---------------
_LAT = "aceiopxykABCEHIKMOPTX"
_CYR = "асеіорхукАВСЕНІКМОРТХ"
_L2C = str.maketrans(_LAT, _CYR)
_C2L = str.maketrans(_CYR, _LAT)
_AMBIG = set(_LAT) | set(_CYR)


def _script_of(ch: str) -> str | None:
    if ch in _AMBIG or not ch.isalpha():
        return None
    return "cyr" if "Ѐ" <= ch <= "ӿ" else "lat"


# Extra Cyrillic->Latin shapes seen inside e-mails / URLs (lower-case italic look-alikes).
_URL_C2L = str.maketrans({**{c: l for c, l in zip(_CYR, _LAT)},
                          "г": "r", "п": "n", "т": "m", "и": "u", "м": "m", "ь": "b", "в": "b", "з": "3"})
_URL_RE = None


def fix_mixed_scripts(text: str) -> str:
    import re
    global _URL_RE
    if _URL_RE is None:
        _URL_RE = re.compile(r"\S*(?:@|://|www\.)\S*|\S+\.(?:com|net|org|ua|ru|io|dev|app|gov|edu)\b\S*",
                             re.IGNORECASE)

    def line_bias(line: str) -> str | None:
        c = sum(1 for ch in line if _script_of(ch) == "cyr")
        l = sum(1 for ch in line if _script_of(ch) == "lat")
        return "cyr" if c > l else "lat" if l > c else None

    def fix_word(w: str, bias: str | None) -> str:
        if any(_script_of(ch) == "cyr" for ch in w) and not any(_script_of(ch) == "lat" for ch in w):
            w = w.replace("3", "З") if not w.isdigit() and w[0] == "3" and len(w) > 2 else w
            w = re.sub(r"(?<=[^\W\d_])0|0(?=[^\W\d_])", "О" if w[:1].isupper() else "о", w)
        c = sum(1 for ch in w if _script_of(ch) == "cyr")
        l = sum(1 for ch in w if _script_of(ch) == "lat")
        if c and not l:
            return w.translate(_L2C)
        if l and not c:
            return w.translate(_C2L)
        if c and l:  # genuinely mixed: majority of unambiguous letters wins
            return w.translate(_L2C) if c > l else w.translate(_URL_C2L)
        if any(ch in _AMBIG for ch in w):
            # Only look-alike letters: codes with digits are usually Latin, words follow the line.
            if any(ch.isdigit() for ch in w):
                return w.translate(_C2L)
            if bias == "cyr":
                return w.translate(_L2C)
            if bias == "lat":
                return w.translate(_C2L)
        return w

    out = []
    for line in text.split(chr(10)):
        bias = line_bias(_URL_RE.sub(" ", line))
        if bias == "cyr":
            line = re.sub("\\bN\\s?[\u00b0\u00bao\u1d52\u02da]?\\s?(?=\\d)", "\u2116", line)
        parts, last = [], 0
        for m in _URL_RE.finditer(line):
            parts.append(re.sub(r"[^\W_]+", lambda x: fix_word(x.group(0), bias), line[last:m.start()]))
            parts.append(m.group(0).translate(_URL_C2L))
            last = m.end()
        parts.append(re.sub(r"[^\W_]+", lambda x: fix_word(x.group(0), bias), line[last:]))
        out.append("".join(parts))
    return chr(10).join(out)
