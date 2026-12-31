import pytest

from app.services.monitor_evidence import check_monitor, title_specs, model_specs, code_index


def screen(code="X27Q", **extra):
    specs = {"屏幕尺寸细分":"27", "刷新率细分":"165Hz", "分辨率细分":"2560*1440", **extra}
    return dict(brand_code="A", model_code=code, specifications=specs)


@pytest.mark.parametrize("text,size", [("31.5", "32"), ("32", "31.5"), ("26.5", "27"), ("23.8","24"),
                                       ("21.5","22"), ("24.5","25"), ("27.0","27")])
def test_marketed_size_class(text, size):
    assert check_monitor(text+"英寸", None, screen(屏幕尺寸细分=size)) == ("", "", 1)


@pytest.mark.parametrize("text", ["24.5英寸", "27.5寸", "32寸", "4K", "1920×1080", "3840X2160", "260Hz"])
def test_single_contradiction(text):
    assert check_monitor(text, None, screen()).conflict


def test_spec_buckets_are_not_values():
    m = screen(刷新率细分="320Hz", 刷新率大类="＞240Hz", 屏幕尺寸大类="24-27", 分辨率大类="1920*1080")
    assert model_specs(m) == {"刷新率":{"320"}, "尺寸":{"27"}, "分辨率":{"2K"}}
    assert check_monitor("240Hz", None, m).conflict
    assert check_monitor("QHD", None, m).agreement == 1
    assert title_specs("＞240Hz 24-27寸") == {}


@pytest.mark.parametrize("text", ["24/27英寸", "24寸 27寸", "120/165Hz", "165Hz 超频180Hz", "超频180Hz", "2K 4K"])
def test_overlapping_variants_are_hints(text):
    check = check_monitor(text, None, screen())
    assert check.hint and not check.conflict


def test_disjoint_values_override_any_hint():
    assert check_monitor("24/27寸 240Hz", None, screen()).conflict
    assert check_monitor("24/32寸", None, screen()).conflict


def test_dual_mode_has_to_be_supported_by_catalog():
    m = screen(双模显示器="是", 刷新率细分="320Hz", 分辨率细分="3840x2160")
    assert check_monitor("双模 4K 160Hz", None, m).hint
    assert check_monitor("双模 4K 160Hz / FHD 320Hz", None, m).hint
    for text in ["双模 4K 480Hz", "4K 160Hz", "双模 2K 160Hz"]:
        assert check_monitor(text, None, m).conflict
    assert check_monitor("双模 4K 160Hz", None, dict(m, specifications={**m["specifications"], "双模显示器":"否"})).conflict


@pytest.mark.parametrize("before,now", [("24N3X","24B77H"), ("XG28VX-R","XG28VX-W"),
                                       ("M27Q","M27Q Pro"), ("G270A","G270AD"), ("M27Q Pro","M27Q")])
def test_distinguishes_models(before,now):
    old = screen(before)
    index = code_index([old,screen(now)])
    assert check_monitor(now, None, old, index["A"]).conflict


def test_ignore_marketing_version_and_spelling():
    old = screen("G27H4 Plus")
    assert not check_monitor("G27H4Plus 电竞屏", None, old).conflict
    assert not check_monitor("极速Pro系列 X27Q", None, screen()).conflict
    assert check_monitor("X27Q / X32Q", None, screen()).hint


def test_unknown_family_with_suffix_precedes_multi_rate_hint():
    check = check_monitor("星川 UD265S PLUS 165Hz 180Hz", None, screen())
    assert "UD265S" in check.conflict


def test_range_or_ambiguous_resolution_does_not_count_as_a_match():
    assert title_specs("准4K 34英寸") == {"尺寸":{"34"}}
    assert title_specs("2K240Hz") == {"分辨率":{"2K"}, "刷新率":{"240"}}
    assert check_monitor("21-32英寸 27寸", None, screen()).hint
    assert check_monitor("2K", None, screen(分辨率细分="2560×1600")).hint
    assert check_monitor("4K", None, screen(分辨率细分="2560×1600")).conflict


def test_edition_prefix_does_not_falsely_imply_another_model():
    known = {"STARVIEW27"}
    m = screen("StarView 27 轻享款")
    assert check_monitor("StarView 27 轻享款 IPS HDR400", None, m, known).hint
    assert check_monitor("StarView 27 27寸", None, m, known).hint
    assert check_monitor("27寸 IPS HDMI2.1 USB-C DP1.4 HDR400 VESA100", None, screen()) == ("", "", 1)


def test_marketing_terms_and_hz_suffix_are_not_new_models():
    assert not check_monitor("X27Q OLED500Hz", None, screen(刷新率细分="500Hz")).hint
    assert not check_monitor("G71B X27Q", None, screen()).hint
    assert check_monitor("X27Q-Z", None, screen("X27Q-R")).conflict
    assert check_monitor("Star A27 屏幕100Hz", None, screen("Star A27 100Hz", 刷新率细分="100Hz"), {"STARA27"}).hint
