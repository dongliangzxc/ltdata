# backend/app/api/brands_api.py
"""品牌管理 API — /api/brands"""
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.auth_deps import get_current_user
from app.core.permissions import visible_category_codes
from app.models.database import get_db
from app.models.schemas import BrandRecord, ModelRecord, BrandAlias, BrandCategory, BrandIn, BrandOut, PaginatedResponse, Category, User

router = APIRouter(prefix="/api/brands", tags=["brands"])


class BrandAliasOut(BaseModel):
    id:         int
    alias_name: str
    brand_code: str
    is_active:  int = 1

    model_config = {"from_attributes": True}


class BrandAliasCreate(BaseModel):
    alias_name: str


class BrandAliasUpdate(BaseModel):
    alias_name: str


class BrandUpdate(BaseModel):
    brand_name: str | None = None
    alias_name: str | None = None


class BrandCategoriesIn(BaseModel):
    category_codes: list[str]


def _clean_brand_code(value: str | None) -> str:
    return (value or "").strip()


def _clean_optional_text(value: str | None) -> str | None:
    cleaned = (value or "").strip()
    return cleaned or None


def _first_text(*values: str | None) -> str | None:
    for value in values:
        cleaned = _clean_optional_text(value)
        if cleaned:
            return cleaned
    return None


def _sync_brand_form_alias(db: Session, brand: BrandRecord, alias_name: str | None) -> None:
    current_alias_name = _clean_optional_text(brand.brand_alias_name)
    cleaned_alias_name = _clean_optional_text(alias_name)
    alias = None
    if current_alias_name:
        alias = db.query(BrandAlias).filter(
            BrandAlias.brand_code == brand.brand_code,
            BrandAlias.alias_name == current_alias_name,
        ).first()

    if not cleaned_alias_name:
        if alias:
            db.delete(alias)
        brand.brand_alias_name = None
        return

    # 与品牌写法库保持一致：同一写法只能归属一个品牌，跨品牌重复直接拒绝
    other = db.query(BrandAlias).filter(
        BrandAlias.alias_name == cleaned_alias_name,
        BrandAlias.brand_code != brand.brand_code,
    ).first()
    if other:
        raise HTTPException(status_code=409, detail=f"写法「{cleaned_alias_name}」已属于品牌「{other.brand_code}」")

    existing_alias = db.query(BrandAlias).filter(
        BrandAlias.brand_code == brand.brand_code,
        BrandAlias.alias_name == cleaned_alias_name,
    ).first()
    if existing_alias and (not alias or existing_alias.id != alias.id):
        if alias:
            db.delete(alias)
    elif alias:
        alias.alias_name = cleaned_alias_name
    else:
        db.add(BrandAlias(alias_name=cleaned_alias_name, brand_code=brand.brand_code))
    brand.brand_alias_name = cleaned_alias_name


def _is_placeholder_brand_code(value: str) -> bool:
    return not value or set(value) == {"-"}


def _build_brand_outs(db: Session, brands: list[BrandRecord], visible_codes: set[str] | None = None) -> list[BrandOut]:
    if not brands:
        return []

    brand_codes = [brand.brand_code for brand in brands]
    normalized_brand_code = func.trim(ModelRecord.brand_code)
    model_count_query = db.query(normalized_brand_code, func.count(ModelRecord.id)).filter(
        ModelRecord.brand_code.isnot(None),
        normalized_brand_code.in_(brand_codes),
    )
    if visible_codes is not None:
        model_count_query = model_count_query.filter(ModelRecord.category_code.in_(visible_codes))
    model_counts: dict[str, int] = dict(
        model_count_query.group_by(normalized_brand_code).all()
    )
    alias_counts: dict[str, int] = dict(
        db.query(BrandAlias.brand_code, func.count(BrandAlias.id))
        .filter(BrandAlias.brand_code.in_(brand_codes))
        .group_by(BrandAlias.brand_code)
        .all()
    )
    model_brand_names: dict[str, str] = {}
    category_map: dict[str, set[str]] = {}
    model_detail_query = db.query(normalized_brand_code, ModelRecord.brand_name, ModelRecord.category_code).filter(
        ModelRecord.brand_code.isnot(None),
        normalized_brand_code.in_(brand_codes),
    )
    if visible_codes is not None:
        model_detail_query = model_detail_query.filter(ModelRecord.category_code.in_(visible_codes))
    for brand_code, brand_name, category_code in model_detail_query.all():
        if not brand_code:
            continue
        if brand_name and brand_code not in model_brand_names:
            model_brand_names[brand_code] = brand_name
        if category_code:
            category_map.setdefault(brand_code, set()).add(category_code)
    # 直接指派的品类（品牌可对应多个品类）与型号推导取并集
    assigned_category_query = db.query(BrandCategory.brand_code, BrandCategory.category_code).filter(
        BrandCategory.brand_code.in_(brand_codes)
    )
    if visible_codes is not None:
        assigned_category_query = assigned_category_query.filter(BrandCategory.category_code.in_(visible_codes))
    for brand_code, category_code in assigned_category_query.all():
        if category_code:
            category_map.setdefault(brand_code, set()).add(category_code)
    category_codes_by_brand = {
        brand_code: sorted(codes)
        for brand_code, codes in category_map.items()
    }

    return [
        BrandOut(
            brand_code=brand.brand_code,
            brand_name=_first_text(brand.brand_name, model_brand_names.get(brand.brand_code)),
            original_brand_name=_first_text(brand.original_brand_name, brand.brand_name, model_brand_names.get(brand.brand_code)),
            category_codes=category_codes_by_brand.get(brand.brand_code, []),
            model_count=model_counts.get(brand.brand_code, 0),
            alias_count=alias_counts.get(brand.brand_code, 0),
            brand_alias_name=brand.brand_alias_name,
        )
        for brand in brands
    ]


@router.get("", response_model=PaginatedResponse)
def list_brands(
    keyword: str | None = Query(None),
    category_code: str | None = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=2000),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """返回分页品牌主数据列表，附带型号数、别名数、覆盖品类。"""
    normalized_model_brand_code = func.trim(ModelRecord.brand_code)
    query = db.query(BrandRecord)

    cleaned_keyword = (keyword or "").strip()
    if cleaned_keyword:
        pattern = f"%{cleaned_keyword}%"
        keyword_brand_codes = (
            db.query(normalized_model_brand_code)
            .filter(
                ModelRecord.brand_code.isnot(None),
                ModelRecord.brand_name.ilike(pattern),
            )
            .distinct()
        )
        query = query.filter(
            BrandRecord.brand_code.ilike(pattern) |
            BrandRecord.brand_name.ilike(pattern) |
            BrandRecord.original_brand_name.ilike(pattern) |
            BrandRecord.brand_code.in_(keyword_brand_codes)
        )

    cleaned_category_code = (category_code or "").strip()
    if cleaned_category_code:
        category_brand_codes = (
            db.query(normalized_model_brand_code)
            .filter(
                ModelRecord.brand_code.isnot(None),
                ModelRecord.category_code == cleaned_category_code,
            )
            .distinct()
        )
        assigned_category_brand_codes = (
            db.query(BrandCategory.brand_code)
            .filter(BrandCategory.category_code == cleaned_category_code)
            .distinct()
        )
        query = query.filter(
            BrandRecord.brand_code.in_(category_brand_codes)
            | BrandRecord.brand_code.in_(assigned_category_brand_codes)
        )

    total = query.count()
    brands = (
        query.order_by(BrandRecord.brand_code)
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    return PaginatedResponse(
        total=total,
        page=page,
        page_size=page_size,
        items=_build_brand_outs(db, brands),
    )


class BrandBulkDeleteIn(BaseModel):
    category_code: str


def _ensure_brand_category_visible(db: Session, current_user: User, category_code: str) -> None:
    all_codes = [code for code, in db.query(Category.code).order_by(Category.sort_order, Category.name).all()]
    visible = set(visible_category_codes(current_user, all_codes))
    if visible and category_code not in visible:
        raise HTTPException(status_code=403, detail="无权限访问该品类")


def _brand_codes_in_category(db: Session, category_code: str) -> set[str]:
    """与列表页品类筛选口径一致：型号归属该品类，或品牌直接指派了该品类。"""
    normalized = func.trim(ModelRecord.brand_code)
    codes = {
        code for (code,) in db.query(normalized)
        .filter(ModelRecord.brand_code.isnot(None), ModelRecord.category_code == category_code)
        .distinct().all() if code
    }
    codes |= {
        code for (code,) in db.query(BrandCategory.brand_code)
        .filter(BrandCategory.category_code == category_code)
        .distinct().all() if code
    }
    return codes


@router.get("/category-count")
def brand_category_count(
    category_code: str = Query(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _ensure_brand_category_visible(db, current_user, category_code)
    codes = _brand_codes_in_category(db, category_code)
    if not codes:
        return {"category_code": category_code, "count": 0}
    count = db.query(BrandRecord).filter(BrandRecord.brand_code.in_(codes)).count()
    return {"category_code": category_code, "count": count}


@router.post("/bulk-delete")
def bulk_delete_brands(
    payload: BrandBulkDeleteIn,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """按品类删除该品类下的品牌主数据及写法别名（保留型号记录，型号品牌码不变）。"""
    _ensure_brand_category_visible(db, current_user, payload.category_code)
    codes = _brand_codes_in_category(db, payload.category_code)
    if not codes:
        return {"category_code": payload.category_code, "deleted": 0, "aliases_deleted": 0}
    code_list = list(codes)
    aliases_deleted = db.query(BrandAlias).filter(BrandAlias.brand_code.in_(code_list)).delete(
        synchronize_session=False,
    )
    db.query(BrandCategory).filter(BrandCategory.brand_code.in_(code_list)).delete(
        synchronize_session=False,
    )
    deleted = db.query(BrandRecord).filter(BrandRecord.brand_code.in_(code_list)).delete(
        synchronize_session=False,
    )
    db.commit()
    return {"category_code": payload.category_code, "deleted": deleted, "aliases_deleted": aliases_deleted}


@router.post("", response_model=BrandOut, status_code=201)
def create_brand(payload: BrandIn, db: Session = Depends(get_db)):
    brand_code = _clean_brand_code(payload.brand_code)
    if _is_placeholder_brand_code(brand_code):
        raise HTTPException(status_code=400, detail="品牌码不能为空或占位符")

    if db.query(BrandRecord).filter(BrandRecord.brand_code == brand_code).first():
        raise HTTPException(status_code=409, detail="品牌已存在，可直接选择")

    brand_name = _clean_optional_text(payload.brand_name)
    brand = BrandRecord(
        brand_code=brand_code,
        brand_name=brand_name,
        # 首次创建时锁定为原始上传名，后续修改 brand_name 不会覆盖它。
        original_brand_name=brand_name,
        status="active",
    )
    db.add(brand)
    _sync_brand_form_alias(db, brand, payload.alias_name)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="品牌已存在，可直接选择")
    db.refresh(brand)
    return _build_brand_outs(db, [brand])[0]


class ModelBrandIn(BrandIn):
    category_code: str
    confirm_brand_id: int | None = None


class ModelBrandChoice(BaseModel):
    action: str
    brand_id: int
    brand_code: str
    brand_name: str | None
    category_name: str


@router.post("/for-model", response_model=ModelBrandChoice)
def choose_model_brand(
    payload: ModelBrandIn,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """精确按码复用。首次请求只预览已有品牌，确认时仅追加目标品类。"""
    code = _clean_brand_code(payload.brand_code)
    if _is_placeholder_brand_code(code):
        raise HTTPException(status_code=400, detail="品牌码不能为空或占位符")
    category = db.query(Category).filter(Category.code == payload.category_code.strip()).first()
    if not category:
        raise HTTPException(status_code=400, detail="品类不存在")
    target = category.code
    if target not in visible_category_codes(current_user, [target]):
        raise HTTPException(status_code=403, detail="无权限访问该品类")

    confirming = payload.confirm_brand_id is not None
    query = db.query(BrandRecord).filter(BrandRecord.brand_code == code)
    brand = (query.with_for_update() if confirming else query).first()
    if confirming and (not brand or payload.confirm_brand_id != brand.id or
                       payload.brand_name != _clean_optional_text(brand.brand_name)):
        raise HTTPException(status_code=409, detail="品牌信息已变化，请重新核对品牌码")
    created = False
    if not brand:
        try:
            create_brand(payload, db)
            created = True
        except HTTPException as exc:
            # 并发创建同码时，回到已有品牌流程。写法冲突等错误仍由原接口处理。
            if exc.status_code != 409:
                raise
            db.rollback()
            if not query.first():
                raise
        brand = query.one()

    def choice(action: str) -> ModelBrandChoice:
        return ModelBrandChoice(
            action=action, brand_id=brand.id, brand_code=brand.brand_code,
            brand_name=_clean_optional_text(brand.brand_name), category_name=category.name,
        )

    if created:
        return choice("created")
    assigned = db.query(BrandCategory).filter_by(brand_code=brand.brand_code, category_code=target)
    if assigned.first() or db.query(ModelRecord.id).filter(
        ModelRecord.category_code == target, func.trim(ModelRecord.brand_code) == brand.brand_code,
    ).first():
        return choice("selected")
    if not confirming:
        return choice("confirm")

    db.add(BrandCategory(brand_code=brand.brand_code, category_code=target))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        if not assigned.first():
            raise
    return choice("linked")


@router.patch("/{brand_code}", response_model=BrandOut)
def update_brand(brand_code: str, payload: BrandUpdate, db: Session = Depends(get_db)):
    brand = db.query(BrandRecord).filter(BrandRecord.brand_code == brand_code).first()
    if not brand:
        raise HTTPException(status_code=404, detail="品牌不存在")

    cleaned_name = payload.brand_name.strip() if payload.brand_name is not None else None
    cleaned_alias_name = payload.alias_name.strip() if payload.alias_name is not None else None

    brand.brand_name = cleaned_name or None
    if payload.alias_name is not None:
        _sync_brand_form_alias(db, brand, cleaned_alias_name)
    db.commit()
    db.refresh(brand)
    # 编辑响应必须精确反映 brands.brand_name（清空后为 None），
    # 不复用列表 API 的“回退到型号品牌名”行为。
    out = _build_brand_outs(db, [brand])[0]
    out.brand_name = brand.brand_name
    return out


@router.put("/{brand_code}/categories", response_model=BrandOut)
def set_brand_categories(
    brand_code: str,
    payload: BrandCategoriesIn,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """设置品牌直接指派的品类（一个品牌可对应多个品类），与型号推导取并集展示。"""
    brand = db.query(BrandRecord).filter(BrandRecord.brand_code == brand_code).first()
    if not brand:
        raise HTTPException(status_code=404, detail="品牌不存在")

    cleaned_codes = []
    for code in payload.category_codes or []:
        cleaned = (code or "").strip()
        if cleaned and cleaned not in cleaned_codes:
            cleaned_codes.append(cleaned)

    valid_codes = {code for code, in db.query(Category.code).all()}
    for code in cleaned_codes:
        if code not in valid_codes:
            raise HTTPException(status_code=400, detail=f"品类「{code}」不存在")

    db.query(BrandCategory).filter(BrandCategory.brand_code == brand_code).delete(synchronize_session=False)
    for code in cleaned_codes:
        db.add(BrandCategory(brand_code=brand_code, category_code=code))
    db.commit()
    return _build_brand_outs(db, [brand])[0]


@router.get("/{brand_code}/aliases", response_model=list[BrandAliasOut])
def list_brand_aliases(brand_code: str, db: Session = Depends(get_db)):
    return (
        db.query(BrandAlias)
        .filter(BrandAlias.brand_code == brand_code)
        .order_by(BrandAlias.alias_name)
        .all()
    )


@router.post("/{brand_code}/aliases", response_model=BrandAliasOut, status_code=201)
def create_brand_alias(brand_code: str, payload: BrandAliasCreate, db: Session = Depends(get_db)):
    cleaned_alias_name = payload.alias_name.strip()
    if not cleaned_alias_name:
        raise HTTPException(status_code=400, detail="别名不能为空")
    other = db.query(BrandAlias).filter(
        BrandAlias.alias_name == cleaned_alias_name,
        BrandAlias.brand_code != brand_code,
    ).first()
    if other:
        raise HTTPException(status_code=409, detail=f"写法「{cleaned_alias_name}」已属于品牌「{other.brand_code}」")
    if db.query(BrandAlias).filter(
        BrandAlias.brand_code == brand_code,
        BrandAlias.alias_name == cleaned_alias_name,
    ).first():
        raise HTTPException(status_code=409, detail=f"别名 '{cleaned_alias_name}' 已存在")
    alias = BrandAlias(alias_name=cleaned_alias_name, brand_code=brand_code)
    db.add(alias)
    db.commit()
    db.refresh(alias)
    return alias


@router.patch("/{brand_code}/aliases/{alias_id}", response_model=BrandAliasOut)
def update_brand_alias(brand_code: str, alias_id: int, payload: BrandAliasUpdate, db: Session = Depends(get_db)):
    cleaned_alias_name = payload.alias_name.strip()
    if not cleaned_alias_name:
        raise HTTPException(status_code=400, detail="别名不能为空")

    alias = db.query(BrandAlias).filter(BrandAlias.id == alias_id).first()
    if not alias or alias.brand_code != brand_code:
        raise HTTPException(status_code=404, detail="别名不存在")

    if cleaned_alias_name != alias.alias_name:
        other = db.query(BrandAlias).filter(
            BrandAlias.alias_name == cleaned_alias_name,
            BrandAlias.brand_code != brand_code,
        ).first()
        if other:
            raise HTTPException(status_code=409, detail=f"写法「{cleaned_alias_name}」已属于品牌「{other.brand_code}」")
        if db.query(BrandAlias).filter(
            BrandAlias.brand_code == brand_code,
            BrandAlias.alias_name == cleaned_alias_name,
        ).first():
            raise HTTPException(status_code=409, detail=f"别名 '{cleaned_alias_name}' 已存在")

    old_alias_name = alias.alias_name
    alias.alias_name = cleaned_alias_name
    brand = db.query(BrandRecord).filter(BrandRecord.brand_code == brand_code).first()
    if brand and _clean_optional_text(brand.brand_alias_name) == old_alias_name:
        brand.brand_alias_name = cleaned_alias_name
    db.commit()
    db.refresh(alias)
    return alias


@router.delete("/{brand_code}/aliases/{alias_id}", status_code=204)
def delete_brand_alias(brand_code: str, alias_id: int, db: Session = Depends(get_db)):
    alias = db.query(BrandAlias).filter(
        BrandAlias.id == alias_id,
        BrandAlias.brand_code == brand_code,
    ).first()
    if not alias:
        raise HTTPException(status_code=404, detail="别名不存在")
    brand = db.query(BrandRecord).filter(BrandRecord.brand_code == brand_code).first()
    if brand and _clean_optional_text(brand.brand_alias_name) == alias.alias_name:
        brand.brand_alias_name = None
    db.delete(alias)
    db.commit()
