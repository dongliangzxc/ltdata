"""Deterministic checks shared by reuse, the model confirmation gate and the review UI."""
import re
import unicodedata


def norm(value):
    return unicodedata.normalize("NFKC", str(value or "")).strip().upper()


def compact(value):
    return re.sub(r"[\s_/‐‑–—-]+", "", norm(value))


# Require a real model-like token. Avoid interpreting generic resolution/port labels as SKUs.
_CODE = re.compile(r"(?<![A-Z0-9])([A-Z]{1,10}(?:-[A-Z]+)?-?\d{2,6}[A-Z0-9]*)(?![A-Z0-9])")
_SUFFIX = re.compile(r"(?<![A-Z])(?:PRO|PLUS|MAX|ULTRA|LITE|SE)(?![A-Z])")
_ATTRS = {
    "尺寸": r"(?<![\d.])(\d{2}(?:\.\d+)?)\s*(?:英寸|寸|INCH|[″\"])",
    "刷新率": r"(?<![\d.])(\d{2,3})\s*(?:HZ|赫兹)",
    "分辨率": r"(?<![A-Z0-9.])(1080P|1440P|2160P|2K|4K|8K|FHD|UHD|QHD)(?![A-Z0-9])",
    "容量": r"(?<!\d)(\d{1,2}\s*(?:GB?)?\s*\+\s*\d{2,4})",
}
_RES = {"1080P": "FHD", "1440P": "2K", "QHD": "2K", "2160P": "4K", "UHD": "4K"}


def codes(text):
    return {compact(c) for c in _CODE.findall(norm(text)) if not c.startswith(("HDMI", "DP", "USB", "HDR", "VESA"))}


def attributes(text):
    result = {}
    for label, pattern in _ATTRS.items():
        for x in re.findall(pattern, norm(text)):
            value = compact(x).replace("GB+", "+").replace("G+", "+")
            result.setdefault(label, set()).add(_RES.get(value, value))
    return result


def names(m):
    return [v for v in [m.get("model_code"), m.get("model_name"), *m.get("aliases", [])] if v]


def model_attrs(m):
    parts = [str(v) for v in names(m)]
    for k, val in m.get("specifications", {}).items():
        v = norm(val)
        if not v:
            continue
        if re.fullmatch(r"\d+(?:\.\d+)?", v):
            if "刷新" in k:
                v += "Hz"
            elif "尺寸" in k or "屏幕大小" in k:
                v += "英寸"
        if any(t in k for t in ("刷新", "尺寸", "分辨率", "屏幕大小", "容量")):
            parts.append(v)
    return attributes(" ".join(parts))


def conflict(title, m, known=()):
    """Reject explicit contradictory evidence. Lack of a model token is not a conflict."""
    full = norm(title)
    expected = set().union(*(codes(n) for n in names(m)))
    actual = codes(full)
    if expected and actual:
        stems = {re.split(r"\d", c)[0] for c in expected}
        other = sorted(c for c in actual - expected if c in known or re.split(r"\d", c)[0] in stems)
        if other:
            return f"标题型号 {other[0]} 与原型号 {m.get('model_code')} 不符"
        if actual & expected:
            variants = set(_SUFFIX.findall(full))
            model_variants = set(_SUFFIX.findall(norm(" ".join(names(m)))))
            if variants and not variants <= model_variants:
                return "标题含不同版本 " + "、".join(sorted(variants))
    actual_attrs = attributes(full)
    for label, allowed in model_attrs(m).items():
        values = actual_attrs.get(label)
        if values and not values <= allowed:
            return f"{label}不符，标题 {'/'.join(sorted(values))}，型号库 {'/'.join(sorted(allowed))}"
    return ""


def explicit_name(m, text):
    """Match a complete model reference, allowing separators but not token prefixes."""
    for name in names(m):
        key = compact(name)
        if (len(key) < 3 or key not in compact(text) or not re.search(r"[A-Z]", key) or not re.search(r"\d", key)
                or key in {compact(m.get("brand")), compact(m.get("brand_code"))}
                or re.fullmatch(r"\d+(?:HZ|INCH|K|P|GB|TB)", key)):
            continue
        pattern = r"[\s_/‐‑–—-]*".join(map(re.escape, key))
        if re.search(r"(?<![A-Z0-9])" + pattern + r"(?![A-Z0-9])", norm(text)):
            return name
    return ""


def evidence_problem(product, candidates, selected_id, evidence):
    selected = next(m for m in candidates if m["id"] == selected_id)
    title = product["title"]
    if accessory(title):
        return "标题可能为适配件，请人工核对"
    brand = compact(product.get("brand"))
    if brand and brand not in {compact(selected.get("brand")), compact(selected.get("brand_code"))}:
        return "品牌证据不一致，请人工核对"
    reason = conflict(title, selected, set().union(*(codes(n) for m in candidates for n in names(m))))
    if reason:
        return reason
    if not explicit_name(selected, evidence) or not explicit_name(selected, title):
        return "证据未包含可辨别的具体型号，请人工核对"
    if any(m["id"] != selected_id and explicit_name(m, title) and not conflict(title, m) for m in candidates):
        return "同一证据支持多个型号，请人工核对"
    return ""


def accessory(title):
    return bool(re.search(r"适用[于]?|保护膜|保护套|替换屏|仅支架|仅底座|维修配件|屏幕贴膜|显示器支架|显示器挂架", title or ""))
