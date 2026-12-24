"""Проверки PNG и безопасной векторной графики без изменения файлов."""

from functools import lru_cache
import hashlib
import io
from pathlib import Path
import struct
import xml.etree.ElementTree as ET
import zlib

from .validation import CLASS_KEYS, FleetValidationError, confined_path, fail


def validate_svg(svg):
    raw = svg.encode("utf-8") if isinstance(svg, str) else svg
    if len(raw) > 1024 * 1024 or b"<!" in raw:
        fail("SVG содержит запрещённую декларацию или слишком велик")
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        raise FleetValidationError("Некорректный SVG") from exc
    allowed_tags = {"svg", "g", "path", "rect", "circle", "ellipse", "line", "polyline", "polygon", "title", "desc", "defs", "use"}
    allowed_attributes = {"viewBox", "width", "height", "x", "y", "x1", "y1", "x2", "y2", "rx", "ry",
        "cx", "cy", "r", "d", "points", "fill", "fill-rule", "stroke", "stroke-width", "stroke-linecap",
        "stroke-linejoin", "transform", "id", "role", "aria-label", "aria-labelledby", "version", "preserveAspectRatio", "href", "{http://www.w3.org/1999/xlink}href"}
    if root.tag not in ("svg", "{http://www.w3.org/2000/svg}svg"):
        fail("Корень ресурса должен быть SVG")
    ids = {e.attrib["id"]: e for e in root.iter() if "id" in e.attrib}
    if len(ids) != sum("id" in e.attrib for e in root.iter()):
        fail("Повторяющийся идентификатор SVG")
    for element in root.iter():
        if element.tag.startswith("{") and not element.tag.startswith("{http://www.w3.org/2000/svg}"):
            fail("Запрещённое пространство имён SVG")
        if element.tag.rsplit("}", 1)[-1] not in allowed_tags:
            fail("SVG содержит запрещённый элемент")
        for key, value in element.attrib.items():
            if key not in allowed_attributes or any(s in value.lower() for s in ("url(", "javascript:", "data:", "http:", "https:")):
                fail("SVG содержит запрещённый атрибут или ссылку")
            if key in ("href", "{http://www.w3.org/1999/xlink}href"):
                target = ids.get(value[1:]) if value.startswith("#") else None
                if element.tag.rsplit("}", 1)[-1] != "use" or target is None:
                    fail("SVG допускает только существующие локальные ссылки")
                if any(e.tag.rsplit("}", 1)[-1] == "use" for e in target.iter()):
                    fail("Вложенные ссылки SVG запрещены")


def _text_chunk(kind, data):
    key, sep, payload = data.partition(b"\0")
    if not sep or not 1 <= len(key) <= 79:
        fail("Некорректные текстовые метаданные PNG")
    if kind == b"tEXt":
        value = payload.decode("latin1")
    elif kind == b"zTXt":
        if not payload or payload[0] != 0:
            fail("Некорректное сжатие метаданных PNG")
        value = _bounded_decompress(payload[1:], 1024 * 1024).decode("latin1")
    else:
        if len(payload) < 2 or payload[0] not in (0, 1) or payload[1] != 0:
            fail("Некорректные iTXt PNG")
        compressed = payload[0]
        pieces = payload[2:].split(b"\0", 2)
        if len(pieces) != 3:
            fail("Некорректные iTXt PNG")
        content = _bounded_decompress(pieces[2], 1024 * 1024) if compressed else pieces[2]
        value = content.decode("utf-8")
    return key.decode("latin1"), value


def _bounded_decompress(data, limit):
    decoder = zlib.decompressobj()
    result = decoder.decompress(data, limit + 1)
    if len(result) > limit or decoder.unconsumed_tail or not decoder.eof or decoder.unused_data:
        fail("Некорректный или слишком большой поток PNG")
    return result


def _decode_rgba(idat, width, height):
    stride = width * 4
    data = _bounded_decompress(idat, (stride + 1) * height)
    if len(data) != (stride + 1) * height:
        fail("Размер распакованных пикселей PNG неверен")
    result = bytearray()
    previous = bytearray(stride)
    for y in range(height):
        start = y * (stride + 1)
        mode = data[start]
        row = bytearray(data[start + 1:start + 1 + stride])
        if mode not in range(5):
            fail("Некорректный фильтр PNG")
        if mode:
            for x in range(stride):
                left = row[x - 4] if x >= 4 else 0
                up = previous[x]
                upper_left = previous[x - 4] if x >= 4 else 0
                if mode == 1:
                    predictor = left
                elif mode == 2:
                    predictor = up
                elif mode == 3:
                    predictor = (left + up) // 2
                else:
                    p = left + up - upper_left
                    a, b, c = abs(p - left), abs(p - up), abs(p - upper_left)
                    predictor = left if a <= b and a <= c else up if b <= c else upper_left
                row[x] = (row[x] + predictor) & 255
        result.extend(row)
        previous = row
    return bytes(result)


def inspect_png_bytes(raw, *, public=False):
    if not isinstance(raw, bytes) or len(raw) > 64 * 1024 * 1024 or not raw.startswith(b"\x89PNG\r\n\x1a\n"):
        fail("Неверный формат или размер PNG")
    offset, kinds, texts, idat = 8, [], {}, bytearray()
    width = height = 0
    while offset < len(raw):
        if offset + 12 > len(raw):
            fail("Оборванный PNG")
        size = struct.unpack_from(">I", raw, offset)[0]
        kind = raw[offset + 4:offset + 8]
        end = offset + size + 12
        if end > len(raw):
            fail("Оборванный блок PNG")
        payload = raw[offset + 8:end - 4]
        if zlib.crc32(kind + payload) != struct.unpack_from(">I", raw, end - 4)[0]:
            fail("Ошибка CRC PNG")
        kinds.append(kind)
        if kind == b"IHDR":
            if len(kinds) != 1 or size != 13:
                fail("Некорректный заголовок PNG")
            width, height, depth, color, compression, filtering, interlace = struct.unpack(">IIBBBBB", payload)
            if not (0 < width <= 20000 and 0 < height <= 20000 and width * height <= 25000000):
                fail("Недопустимые размеры PNG")
            if (depth, color, compression, filtering, interlace) != (8, 6, 0, 0, 0):
                fail("Требуется нечересстрочный 8-битный PNG RGBA")
        elif kind == b"IDAT":
            if not width or b"IEND" in kinds:
                fail("Неверный порядок PNG")
            idat.extend(payload)
        elif kind in (b"tEXt", b"iTXt", b"zTXt"):
            try:
                key, value = _text_chunk(kind, payload)
            except (UnicodeError, zlib.error) as exc:
                raise FleetValidationError("Некорректные метаданные PNG") from exc
            if key in texts:
                fail("Повторяющийся ключ метаданных PNG")
            texts[key] = value
        elif kind == b"IEND":
            if size or end != len(raw):
                fail("Посторонние данные после PNG")
            break
        elif kind[0] & 32 == 0:
            fail("Неподдерживаемый обязательный блок PNG")
        offset = end
    if not kinds or kinds[-1] != b"IEND" or not idat:
        fail("Незавершённый PNG")
    if public:
        if any(k.casefold() in ("identifier", "inventorynumber") for k in texts):
            fail("В публичном PNG есть административные метаданные")
        if any(k in kinds for k in (b"caBX", b"eXIf")):
            fail("Публичный PNG содержит непроверенный контейнер метаданных")
        if any("identifier" in value.casefold() or "inventorynumber" in value.casefold() for value in texts.values()):
            fail("В публичных метаданных есть административные свойства")
    try:
        try:
            from PIL import Image
        except ImportError:
            pixels = _decode_rgba(bytes(idat), width, height)
        else:
            with Image.open(io.BytesIO(raw)) as image:
                image.load()
                if image.mode != "RGBA":
                    fail("Требуется RGBA")
                pixels = image.tobytes()
    except (zlib.error, OSError) as exc:
        raise FleetValidationError("Не удалось декодировать PNG") from exc
    alpha = pixels[3::4]
    extrema = (min(alpha), max(alpha))
    if extrema[0] != 0 or extrema[1] <= 0:
        fail("PNG должен содержать прозрачный фон и видимый автомобиль")
    return {"width": width, "height": height, "metadata": texts,
            "pixel_sha256": hashlib.sha256(pixels).hexdigest(),
            "alpha_sha256": hashlib.sha256(alpha).hexdigest(), "alpha_extrema": extrema}


@lru_cache(maxsize=256)
def _inspect_file(path, size, mtime_ns, public):
    return inspect_png_bytes(Path(path).read_bytes(), public=public)


def inspect_png(path, *, public=False):
    path = Path(path).resolve(strict=True)
    stat = path.stat()
    return _inspect_file(str(path), stat.st_size, stat.st_mtime_ns, public)


def validate_working_image(record, photo, content):
    info = inspect_png_bytes(content)
    expected = {"Project": "Auto-YUTA", "Identifier": record["inventory_number"],
                "InventoryNumber": record["inventory_number"],
                "VehicleModel": f"{record['brand']} {record['model']}",
                "RegistrationPlate": record["registration_plate"]}
    if any(info["metadata"].get(key) != value for key, value in expected.items()):
        fail("Метаданные приватного File не соответствуют автомобилю")
    if (info["width"], info["height"]) != (photo["source_width"], photo["source_height"]):
        fail("Размеры приватного File не соответствуют ракурсу")
    return info


def validate_registration_graphic(record, *, public_root, required):
    relative = f"rental_fleet/vehicles/{CLASS_KEYS[record['rental_class']]}/{record['public_slug']}/registration.svg"
    if not (Path(public_root) / relative).exists():
        if required:
            fail("Для публикации нужен SVG государственного номера")
        return
    raw = confined_path(public_root, relative).read_bytes()
    validate_svg(raw)
    from .plate_graphics import build_registration_plate

    try:
        actual = ET.canonicalize(raw.decode("utf-8-sig"), strip_text=True)
    except UnicodeError as exc:
        raise FleetValidationError("SVG номера должен иметь кодировку UTF-8") from exc
    expected = ET.canonicalize(build_registration_plate(record["registration_plate"]), strip_text=True)
    if actual != expected:
        fail("Графика государственного номера не соответствует утверждённому номеру")


def validate_asset_files(record, *, public_root, source_root=None, require_registration=False):
    validate_registration_graphic(record, public_root=public_root,
        required=require_registration or any(photo["plate_asset_path"] is not None for photo in record["photos"]))
    sources, hashes = [], []
    for photo in record["photos"]:
        public_path = confined_path(public_root, photo["public_asset_path"])
        info = inspect_png(public_path, public=True)
        if (info["width"], info["height"]) != (photo["source_width"], photo["source_height"]):
            fail("Размеры PNG отличаются от записи")
        expected = {"Project": "Auto-YUTA", "VehicleModel": f"{record['brand']} {record['model']}",
                    "RegistrationPlate": record["registration_plate"]}
        if any(info["metadata"].get(k) != v for k, v in expected.items()):
            fail("Публичные метаданные не соответствуют автомобилю")
        hashes.append(info["pixel_sha256"])
        if source_root is not None:
            source = confined_path(source_root, photo["working_source_path"])
            original = inspect_png(source)
            expected.update(Identifier=record["inventory_number"], InventoryNumber=record["inventory_number"])
            if any(original["metadata"].get(k) != v for k, v in expected.items()):
                fail("Рабочие метаданные не соответствуют автомобилю")
            if any(info[k] != original[k] for k in ("width", "height", "pixel_sha256", "alpha_sha256")):
                fail("Публичная копия изменила пиксели или альфа-канал")
            sources.append(source)
    if hashes[0] == hashes[1]:
        fail("Два ракурса не могут быть одним изображением")
    return sources, hashes
