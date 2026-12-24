"""Проверка точного внутреннего контракта без обращения к базе данных."""

from copy import deepcopy
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, localcontext
import json
import math
from pathlib import Path, PurePosixPath
import re

FLEET_ROOT = Path(__file__).resolve().parents[1]
PUBLIC_ROOT = FLEET_ROOT.parent / "public"
ASSET_PREFIX = "/assets/rental_welcome/"
CLASS_KEYS = {"Эконом": "economy", "Комфорт": "comfort", "Бизнес": "business", "Премиум": "premium"}
VEHICLE_KEYS = frozenset(("inventory_number", "brand", "model", "modification", "generation",
    "rental_class", "color", "year", "transmission", "power_hp", "body_type", "mileage_km",
    "registration_plate", "daily_rate", "asset_value", "public_slug", "photos"))
PHOTO_KEYS = frozenset(("view", "caption", "alt", "working_source_path", "public_asset_path",
    "source_width", "source_height", "plate_visible", "plate_asset_path", "plate_corners"))
PLATE = re.compile(r"[АВЕКМНОРСТУХ][0-9]{3}[АВЕКМНОРСТУХ]{2} 18\Z")
SLUG = re.compile(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)*\Z")
MONEY = re.compile(r"(?:0|[1-9][0-9]*)\.[0-9]{2}\Z")


class FleetValidationError(ValueError):
    """Набор не соответствует принятому контракту."""


def fail(message):
    raise FleetValidationError(message)


def text(value, field, *, optional=False):
    if optional and value is None:
        return value
    if not isinstance(value, str) or not value or value != value.strip() or len(value) > 140:
        fail(f"Некорректное поле {field}")
    if any(ord(c) < 32 for c in value) or any(c in value for c in "<>\x7f"):
        fail(f"Недопустимый текст {field}")
    return value


def integer(value, field, minimum=0, maximum=None):
    if type(value) is not int or value < minimum or (maximum is not None and value > maximum):
        fail(f"Некорректное целое поле {field}")
    return value


def money(value, field):
    if (not isinstance(value, str) or not MONEY.fullmatch(value) or Decimal(value) <= 0
            or Decimal(value) != Decimal(value).to_integral_value()):
        fail(f"{field}: нужна положительная сумма в целых рублях")
    return value


def database_money(value, field):
    if isinstance(value, bool) or not isinstance(value, (str, int, float, Decimal)):
        fail(f"Некорректная сумма {field}")
    try:
        number = Decimal(str(value))
        if not number.is_finite() or number <= 0:
            fail(f"Некорректная сумма {field}")
        with localcontext() as context:
            context.prec = 38
            number = number.quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    except InvalidOperation:
        fail(f"Некорректная сумма {field}")
    return money(format(number, ".2f"), field)


def relative_path(value, field):
    if not isinstance(value, str) or not value or any(c in value for c in "\\%?#:\x00"):
        fail(f"Небезопасный путь {field}")
    path = PurePosixPath(value)
    if path.is_absolute() or value != path.as_posix() or any(p in ("", ".", "..") for p in path.parts):
        fail(f"Небезопасный путь {field}")
    return value


def confined_path(root, relative):
    relative_path(relative, "ресурс")
    root = Path(root).resolve(strict=True)
    target = (root / relative).resolve(strict=True)
    if not target.is_relative_to(root) or not target.is_file():
        fail("Ресурс находится вне разрешённого каталога")
    return target


def source_relative_path(inventory, view):
    if not isinstance(inventory, str) or not re.fullmatch(r"[0-9]{3}", inventory) or not 1 <= int(inventory) <= 92:
        fail("Некорректный инвентарный номер источника")
    integer(view, "view", 1, 2)
    suffix = ("_front" if view == 1 else "_rear") if int(inventory) >= 81 else ""
    return f"фото для карточки измененные/{inventory}/{inventory}-{view:02d}{suffix}.png"


def validate_corners(corners, width, height):
    if not isinstance(corners, list) or len(corners) != 4:
        fail("Проекция требует четырёх углов")
    for pair in corners:
        if not isinstance(pair, list) or len(pair) != 2:
            fail("Угол должен содержать две координаты")
        if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) for v in pair):
            fail("Координаты должны быть конечными числами")
        if not (0 <= pair[0] <= width and 0 <= pair[1] <= height):
            fail("Проекция выходит за изображение")
    crosses = []
    for i in range(4):
        a, b, c = corners[i], corners[(i + 1) % 4], corners[(i + 2) % 4]
        crosses.append((b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0]))
    if not all(c > 0 for c in crosses):
        fail("Углы должны образовывать выпуклый четырёхугольник в установленном порядке")
    # Для однозначной разметки в координатах снимка левая пара должна
    # отделяться от правой по x, а верх каждой пары определяться по y.
    tl, tr, br, bl = corners
    if max(tl[0], bl[0]) >= min(tr[0], br[0]) or tl[1] >= bl[1] or tr[1] >= br[1]:
        fail("Неверная или неоднозначная ориентация углов проекции")
    # Перспектива не сохраняет пропорцию 520:112. Если обе длинные
    # кромки однострочного знака неразличимы, требуется сверка по фото.
    shortest_width = min(math.dist(tl, tr), math.dist(bl, br))
    longest_height = max(math.dist(tl, bl), math.dist(tr, br))
    if shortest_width <= longest_height or math.isclose(shortest_width, longest_height, rel_tol=1e-12):
        fail("По углам нельзя подтвердить длинные кромки однострочного знака")


def validate_photo(photo, vehicle):
    if not isinstance(photo, dict) or set(photo) != PHOTO_KEYS:
        fail("Состав полей фотографии не соответствует схеме")
    view = integer(photo["view"], "view", 1, 2)
    width = integer(photo["source_width"], "source_width", 1, 20000)
    height = integer(photo["source_height"], "source_height", 1, 20000)
    for key in ("caption", "alt"):
        text(photo[key], key)
        caption = photo[key]
        for plate in (vehicle["registration_plate"], vehicle["registration_plate"].replace(" ", "")):
            caption = re.sub(re.escape(plate), "", caption, flags=re.IGNORECASE)
        if re.search(r"(?i)(inventory|identifier|инвентар|системный\s+id|working_source_path|/private/|фото для карточки|rental_fleet/data)", caption):
            fail("В публичной подписи найдены административные сведения")
        if re.search(r"(?<![0-9])0(?:0[1-9]|[1-8][0-9]|9[0-2])(?![0-9])", caption):
            fail("В публичной подписи найден внутренний номер или имя файла")
    if type(photo["plate_visible"]) is not bool:
        fail("plate_visible должен быть boolean")
    inventory = vehicle["inventory_number"]
    work = source_relative_path(inventory, view)
    base = f"rental_fleet/vehicles/{CLASS_KEYS[vehicle['rental_class']]}/{vehicle['public_slug']}"
    if relative_path(photo["working_source_path"], "working_source_path") != work:
        fail("Рабочий снимок не соответствует автомобилю и ракурсу")
    if relative_path(photo["public_asset_path"], "public_asset_path") != f"{base}/view-{view}.png":
        fail("Публичный снимок находится вне каталога автомобиля")
    text(ASSET_PREFIX + photo["public_asset_path"], "public_url")
    plate, corners = photo["plate_asset_path"], photo["plate_corners"]
    if (plate is None) != (corners is None):
        fail("SVG и углы должны присутствовать вместе")
    if not photo["plate_visible"] and (plate is not None or corners is not None):
        fail("Проекция на скрытую площадку запрещена")
    if plate is not None:
        if relative_path(plate, "plate_asset_path") != f"{base}/registration.svg":
            fail("SVG находится вне каталога автомобиля")
        text(ASSET_PREFIX + plate, "plate_url")
        validate_corners(corners, width, height)


def validate_record(record, *, approved=None):
    if not isinstance(record, dict) or set(record) != VEHICLE_KEYS:
        fail("Состав полей автомобиля не соответствует схеме")
    r = deepcopy(record)
    number = r["inventory_number"]
    if not isinstance(number, str) or not re.fullmatch(r"[0-9]{3}", number) or not 1 <= int(number) <= 92:
        fail("Инвентарный номер должен быть строкой 001–092")
    for key in ("brand", "model", "transmission", "body_type"):
        text(r[key], key)
    for key in ("modification", "generation"):
        text(r[key], key, optional=True)
    if not isinstance(r["rental_class"], str) or r["rental_class"] not in CLASS_KEYS or r["color"] not in ("Белый", "Чёрный"):
        fail("Неверный класс или цвет")
    expected_class = "Эконом" if int(number) <= 30 else "Комфорт" if int(number) <= 60 else "Бизнес" if int(number) <= 80 else "Премиум"
    if r["rental_class"] != expected_class:
        fail("Класс не соответствует назначенной группе")
    year = integer(r["year"], "year", 2024, 2025)
    integer(r["power_hp"], "power_hp", 1)
    mileage = integer(r["mileage_km"], "mileage_km", 0, 39999)
    if mileage > (30000 if year == 2024 else 15000):
        exception = load_approved().get(number)
        if exception is None or any(r[k] != exception[k] for k in (
                "year", "brand", "model", "modification", "generation", "mileage_km")):
            fail("Пробег выше общего предела допустим только в точности по утверждённому реестру")
    if not isinstance(r["registration_plate"], str) or not PLATE.fullmatch(r["registration_plate"]):
        fail("Номер должен использовать кириллицу и регион 18")
    for key in ("daily_rate", "asset_value"):
        money(r[key], key)
    slug = r["public_slug"]
    if not isinstance(slug, str) or len(slug) > 140 or not SLUG.fullmatch(slug):
        fail("Небезопасное публичное обозначение")
    if re.fullmatch(r"(?:car|vehicle|auto)?-?0*" + str(int(number)), slug):
        fail("Публичное обозначение образовано из внутреннего номера")
    photos = r["photos"]
    if not isinstance(photos, list) or len(photos) != 2:
        fail("Требуются ровно две фотографии")
    for photo in photos:
        validate_photo(photo, r)
    if {p["view"] for p in photos} != {1, 2}:
        fail("Ракурсы должны быть 1 и 2 без повторов")
    r["photos"].sort(key=lambda p: p["view"])
    if approved is not None:
        expected = approved.get(number)
        if expected is None:
            fail("Автомобиль отсутствует в утверждённом реестре")
        for key in VEHICLE_KEYS - {"photos"}:
            if r[key] != expected[key]:
                fail(f"{number}: поле {key} отличается от утверждённого реестра")
    return r


def unique_json(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            fail("Повторяющийся ключ JSON")
        result[key] = value
    return result


def read_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8-sig"), object_pairs_hook=unique_json,
                          parse_constant=lambda value: fail("Недопустимое число JSON"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise FleetValidationError("Не удалось прочитать внутренний JSON") from exc


def load_approved():
    rows = read_json(FLEET_ROOT / "data" / "source" / "approved_fleet.json")
    if not isinstance(rows, list) or len(rows) != 92:
        fail("Утверждённый реестр должен содержать 92 записи")
    result = {}
    for row in rows:
        r = {"inventory_number": row["inventory"], "brand": row["brand"], "model": row["model"],
             "modification": row["modification"], "generation": row["generation"],
             "rental_class": row["class"], "color": row["color"], "year": row["year"],
             "transmission": row["gearbox"], "power_hp": row["power_hp"], "body_type": row["body"],
             "mileage_km": row["mileage_km"], "registration_plate": row["plate"],
             "daily_rate": format(Decimal(str(row["daily_rate"])), ".2f"),
             "asset_value": row["asset_value"], "public_slug": row["public_slug"]}
        if r["inventory_number"] in result:
            fail("Повтор номера в утверждённом реестре")
        result[r["inventory_number"]] = r
    for key in ("registration_plate", "public_slug"):
        if len({r[key] for r in result.values()}) != 92:
            fail("Повтор публичного обозначения или номера в реестре")
    return result


def validate_package(records, *, approved):
    checked = [validate_record(r, approved=approved) for r in records]
    for key in ("inventory_number", "registration_plate", "public_slug"):
        if len({r[key] for r in checked}) != len(checked):
            fail(f"В наборе повторяется {key}")
    paths = [p["working_source_path"] for r in checked for p in r["photos"]]
    if len(set(paths)) != len(paths):
        fail("Рабочее изображение используется повторно")
    return checked
