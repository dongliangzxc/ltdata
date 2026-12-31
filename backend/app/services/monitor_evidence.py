"""Monitor-only checks. Explicit contradictions block reuse; hints require verification."""
import re
from collections import defaultdict
from typing import NamedTuple

from app.services.match_evidence import accessory, attributes, compact, explicit_name, names, norm


class Check(NamedTuple):
    conflict: str = ""
    hint: str = ""
    agreement: int = 0


# Only documented display classes, not a tolerance for arbitrary neighbouring values.
_SIZE = {"21.45": "22", "21.5": "22", "23.8": "24", "24.5": "25", "26.5": "27", "31.5": "32"}
_PIXELS = {"1920x1080": "FHD", "2560x1440": "2K", "3840x2160": "4K", "7680x4320": "8K"}
_RANGE = re.compile(r"(?:[<>≤≥]=?\s*|(?<![A-Z0-9.])\d+(?:\.\d+)?\s*[-~至]\s*)\d+(?:\.\d+)?\s*(?:HZ|赫兹|英寸|寸)")
_GROUP = re.compile(r"(?<![\d.])(\d{2,3}(?:\.\d+)?(?:\s*[/、]\s*\d{2,3}(?:\.\d+)?)+)\s*(HZ|赫兹|英寸|寸)")
_WORD = re.compile(r"[A-Z0-9]+")
_VERSION = {"PRO", "PLUS", "ULTRA", "LITE", "SE", "MAX"}


def title_specs(text):
    text = _RANGE.sub(" ", norm(text))
    text = re.sub(r"准(?:2|4|8)K", " ", text)
    text = re.sub(r"(?<![A-Z0-9.])([248]K)(?=\d{2,3}(?:HZ|赫兹))", r"\1 ", text)
    result = attributes(text)
    for values, unit in _GROUP.findall(text):
        key = "刷新率" if unit in {"HZ", "赫兹"} else "尺寸"
        result.setdefault(key, set()).update(re.split(r"\s*[/、]\s*", values))
    for width, height in re.findall(r"(?<!\d)(\d{4})\s*[X×*]\s*(\d{3,4})(?!\d)", text):
        pixels = width + "x" + height
        result.setdefault("分辨率", set()).add(_PIXELS.get(pixels, pixels))
    if "尺寸" in result:
        result["尺寸"] = {v.rstrip("0").rstrip(".") if "." in v else v for v in result["尺寸"]}
    return result


def model_specs(model):
    # Buckets like >240 Hz and 24-27 inches are not individual model specifications.
    result = {}
    for name, value in model.get("specifications", {}).items():
        if any(x in name for x in ("大类", "区间", "范围")):
            continue
        key = next((k for k in ("刷新率", "尺寸", "分辨率") if k in name), None)
        if "屏幕大小" in name:
            key = "尺寸"
        if not key:
            continue
        value = norm(value)
        if re.fullmatch(r"\d+(?:\.\d+)?", value):
            value += {"尺寸": "英寸", "刷新率": "Hz"}.get(key, "")
        values = title_specs(value).get(key)
        if values:
            result.setdefault(key, set()).update(values)
    for k, vs in title_specs(model.get("model_code")).items():
        result.setdefault(k, vs)
    return result


def _size_matches(a, b):
    return a == b or _SIZE.get(a) == b or _SIZE.get(b) == a


def _code(value):
    key = compact(value)
    return key if (re.fullmatch(r"[A-Z0-9]{3,40}", key) and re.search("[A-Z]", key)
                   and re.search("[0-9]", key) and not re.fullmatch(r"\d+(?:K|HZ|P|INCH)", key)
                   and not key.startswith(("HDMI", "DP1", "DP2", "VESA", "HDR", "USB"))) else ""


def code_index(models):
    index = defaultdict(set)
    for model in models:
        index[compact(model.get("brand_code"))].update(c for n in names(model) if (c := _code(n)))
    return index


def _title_codes(text, known, expected):
    """Keep digit-leading codes and suffixes. Match the longest known token at a position."""
    words = list(_WORD.finditer(text))
    found = set()
    end = 0
    for i, word in enumerate(words):
        if word.start() < end:
            continue
        token = word.group()
        match = token if token in known or token in expected else ""
        # A marketing code (e.g. OLED500HZ) alone is not evidence of another model.
        possible = _code(token) and re.fullmatch(r"[A-Z]{1,4}\d{2,4}[A-Z]{1,4}\d{0,2}", token)
        possible = possible and not token.endswith(("HZ", "NIT", "GB", "MS"))
        for j in range(i+1, min(i+4, len(words))):
            gap = text[words[j-1].end():words[j].start()]
            if not re.fullmatch(r"[\s_/‐‑–—-]+", gap):
                break
            part = words[j].group()
            token += part
            suffix = part in _VERSION or (gap in "-‐‑–—" and part.isalpha() and len(part) == 1)
            if token in known or token in expected or (j == i+1 and (match or possible) and suffix):
                match, end = token, words[j].end()
        if match:
            found.add(match)
        elif _code(word.group()) and re.match(r"[A-Z]+\d{2,}", word.group()):
            stem = re.split(r"\d", word.group())[0]
            if any(re.split(r"\d", c)[0] == stem for c in expected):
                found.add(word.group())
    return found


def check_monitor(title, brand, model, known=(), specs=None):
    if accessory(title):
        return Check("疑似显示器配件，请核对商品类型")
    if compact(brand) and compact(brand) not in {compact(model.get("brand")), compact(model.get("brand_code"))}:
        return Check("商品品牌与原型号品牌不一致，请核对品牌别名")
    text = norm(title)
    expected = {c for name in names(model) if (c := _code(name))}
    actual = _title_codes(text, known, expected)
    hint = "标题含规格范围，请核对成交规格" if _RANGE.search(text) else ""
    code = compact(model.get("model_code"))
    if actual - expected:
        # Some catalog names include Chinese editions after a shorter Latin family code.
        if not expected and code and code in compact(text):
            hint = hint or "标题含型号及系列别名，请核对成交规格"
        elif actual & expected:
            hint = "标题中有多个型号，请核对成交规格"
        elif code and all(code.startswith(token) and (not expected or
                re.fullmatch(r"\d{2,3}HZ", code[len(token):])) for token in actual):
            hint = "标题只命中系列，请核对具体版本"
        else:
            return Check(f"标题型号 {sorted(actual - expected)[0]} 与原型号 {model.get('model_code')} 不符")
    observed = title_specs(text) if specs is None else specs
    allowed = model_specs(model)
    dual = norm(model.get("specifications", {}).get("双模显示器")) in {"是", "1", "TRUE", "YES"}
    matches = 0
    for key, values in observed.items():
        if key not in allowed:
            if len(values) > 1:
                hint = hint or f"标题中有多种{key}，请核对成交规格"
            continue
        supported = allowed[key]
        common = {v for v in values if v in supported or
                  (key == "尺寸" and any(_size_matches(v, s) for s in supported))}
        if common:
            matches += 1
        if common == values:
            if len(values) > 1:
                hint = hint or f"标题中有多种{key}，请核对成交规格"
            continue
        reason = f"{key}不符，标题 {'/'.join(sorted(values))}，型号库 {'/'.join(sorted(supported))}"
        if common:
            hint = hint or f"标题中有多种{key}，含原规格，请核对成交规格"
        elif key == "分辨率" and any(
                label in values and any(p.startswith(width) for p in supported)
                for label, width in (("2K", "2560x"), ("4K", "3840x"), ("8K", "7680x"))):
            hint = hint or "标题仅匹配横向像素，请核对屏幕比例和完整分辨率"
        elif (dual and "双模" in text and key == "刷新率"
              and max(map(int, values)) < max(map(int, supported))):
            hint = hint or "双模显示器的标题可能只写了一档刷新率，请核对两档规格"
        elif key == "刷新率" and re.search(r"超频|OVERCLOCK", text) and min(map(int, values)) > max(map(int, supported)):
            hint = hint or "标题含超频刷新率，请核对原生刷新率"
        else:
            return Check(reason)
    return Check("", hint, matches)


def confirmation_problem(product, candidates, selected_id, evidence, index=None):
    """Do not allow either confirmation endpoint to bypass a mixed-variant hint."""
    title = product["title"]
    if index is None:
        index = code_index(candidates)
    selected = next(m for m in candidates if m["id"] == selected_id)

    def assess(m):
        return check_monitor(title, product.get("brand"), m, index[compact(m.get("brand_code"))])

    check = assess(selected)
    if check.conflict or check.hint:
        return check.conflict or check.hint
    if not explicit_name(selected, evidence) or not explicit_name(selected, title):
        return "证据未包含可辨别的具体型号，请人工核对"
    if any(m["id"] != selected_id and explicit_name(m, title) and not assess(m).conflict for m in candidates):
        return "同一证据支持多个型号，请人工核对"
    return ""
