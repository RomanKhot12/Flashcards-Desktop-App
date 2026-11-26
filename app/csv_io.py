# Импорт и экспорт колод и карточек в формате CSV.

import csv
import io
import shutil
from datetime import date, datetime
from pathlib import Path

from app.config import ALLOWED_IMAGE_EXTENSIONS, MIN_BOX
from app.exceptions import ImageError, NotFoundError, ValidationError

# Порядок столбцов при экспорте CSV (по ТЗ)
CSV_COLUMNS = ("deck", "front", "back", "front_image", "back_image")


# Итоговый отчёт об импорте CSV
class ImportReport:
    def __init__(self):
        self.imported_count = 0
        self.skipped_count = 0
        self.errors = []
        self.warnings = []

    def format_text(self):
        lines = [
            f"Импортировано карточек: {self.imported_count}",
            f"Пропущено строк: {self.skipped_count}",
        ]
        if self.errors:
            lines.append("")
            lines.append("Пропущенные строки:")
            for item in self.errors:
                lines.append(f"- {item}")
        if self.warnings:
            lines.append("")
            lines.append("Предупреждения:")
            for item in self.warnings:
                lines.append(f"- {item}")
        return "\n".join(lines)


# Итоговый отчёт об экспорте CSV
class ExportReport:
    def __init__(self):
        self.exported_decks = 0
        self.exported_cards = 0
        self.warnings = []


# Определяет разделитель (';' или ',') по строке заголовка CSV
def detect_delimiter(header_line):
    semicolons = header_line.count(";")
    commas = header_line.count(",")
    if commas > semicolons:
        return ","
    return ";"


# Читает CSV-файл в UTF-8 (с BOM или без) и возвращает заголовки и строки
def read_csv_rows(csv_path):
    path = Path(csv_path)
    if not path.is_file():
        raise ValidationError(f"Файл не найден: {path}")

    try:
        raw_text = path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValidationError("Файл должен быть в кодировке UTF-8.") from exc
    except OSError as exc:
        raise ValidationError(f"Не удалось прочитать файл: {exc}") from exc

    if not raw_text.strip():
        raise ValidationError("CSV-файл пустой.")

    first_line = raw_text.splitlines()[0]
    delimiter = detect_delimiter(first_line)

    try:
        reader = csv.reader(io.StringIO(raw_text, newline=""), delimiter=delimiter)
        all_rows = list(reader)
    except csv.Error as exc:
        raise ValidationError(f"Некорректный формат CSV: {exc}") from exc

    if not all_rows:
        raise ValidationError("CSV-файл пустой.")

    headers = []
    for col in all_rows[0]:
        headers.append(col.strip().casefold())
    return headers, all_rows[1:]


# Ищет столбец в строке CSV по словарю индексов и возвращает значение или пустую строку
def get_cell(row, col_index, col_name):
    idx = col_index.get(col_name)
    if idx is None or idx >= len(row):
        return ""
    return row[idx]


# Проверяет путь к картинке из CSV (относительно папки CSV-файла)
def resolve_import_image(csv_dir, raw_path, row_num, side_name, warnings):
    cleaned = raw_path.strip()
    if not cleaned:
        return None

    img_path = Path(cleaned)
    if not img_path.is_absolute():
        img_path = csv_dir / img_path

    if not img_path.is_file():
        warnings.append(
            f"Строка {row_num}: картинка {side_name} стороны не найдена ({cleaned}), "
            "импортировано без неё."
        )
        return None

    if img_path.suffix.lower() not in ALLOWED_IMAGE_EXTENSIONS:
        warnings.append(
            f"Строка {row_num}: неподдерживаемый формат картинки {side_name} стороны "
            f"({cleaned}), импортировано без неё."
        )
        return None

    return img_path


# Импортирует карточки из CSV одной транзакцией.
# Если target_deck_id=None, колоды берутся из столбца deck (при отсутствии создаются).
def import_from_csv(repo, csv_path, target_deck_id=None, today=None):
    path = Path(csv_path)
    headers, data_rows = read_csv_rows(path)

    col_index = {}
    for idx, name in enumerate(headers):
        if name and name not in col_index:
            col_index[name] = idx

    if "front" not in col_index or "back" not in col_index:
        raise ValidationError("В CSV-файле отсутствуют обязательные столбцы front и back.")
    if target_deck_id is None and "deck" not in col_index:
        raise ValidationError("Для импорта по колодам в CSV должен быть столбец deck.")

    if today is not None:
        review_date = today.isoformat()
    else:
        review_date = date.today().isoformat()
    now = datetime.now().isoformat(timespec="seconds")

    report = ImportReport()
    copied_files = []
    csv_dir = path.parent

    conn = repo.db.connect()
    try:
        with conn:
            # Загружаем уже существующие колоды (name_normalized -> id)
            decks_by_norm = {}
            for row in conn.execute("SELECT id, name_normalized FROM decks").fetchall():
                decks_by_norm[row["name_normalized"]] = row["id"]

            if target_deck_id is not None:
                exists = conn.execute(
                    "SELECT 1 FROM decks WHERE id = ?", (target_deck_id,)
                ).fetchone()
                if exists is None:
                    raise NotFoundError(f"Колода с id={target_deck_id} не найдена.")

            # Множество пар (deck_id, front_text.casefold()) для проверки дубликатов
            existing_fronts = set()
            for row in conn.execute("SELECT deck_id, front_text FROM cards").fetchall():
                front_norm = row["front_text"].strip().casefold()
                if front_norm:
                    existing_fronts.add((row["deck_id"], front_norm))

            for offset, row in enumerate(data_rows):
                # Строка 1 — заголовок, поэтому данные начинаются со строки 2
                row_num = offset + 2

                # Пропускаем полностью пустые строки в конце файла
                is_blank = True
                for cell in row:
                    if cell.strip():
                        is_blank = False
                        break
                if is_blank:
                    continue

                # Определяем колоду для строки
                if target_deck_id is not None:
                    deck_id = target_deck_id
                    need_create_deck = False
                    deck_clean = ""
                    deck_norm = ""
                else:
                    raw_deck = get_cell(row, col_index, "deck")
                    try:
                        deck_clean, deck_norm = repo.check_deck_name(raw_deck)
                    except ValidationError as exc:
                        report.skipped_count += 1
                        report.errors.append(f"Строка {row_num}: {exc}")
                        continue

                    if deck_norm in decks_by_norm:
                        deck_id = decks_by_norm[deck_norm]
                        need_create_deck = False
                    else:
                        deck_id = None
                        need_create_deck = True

                raw_front = get_cell(row, col_index, "front")
                raw_back = get_cell(row, col_index, "back")
                raw_front_img = get_cell(row, col_index, "front_image")
                raw_back_img = get_cell(row, col_index, "back_image")

                row_warnings = []
                front_img_src = resolve_import_image(
                    csv_dir, raw_front_img, row_num, "лицевой", row_warnings
                )
                back_img_src = resolve_import_image(
                    csv_dir, raw_back_img, row_num, "оборотной", row_warnings
                )

                # Проверяем текст и наличие картинок для обеих сторон
                try:
                    clean_front = repo.check_card_side(
                        raw_front, front_img_src is not None, "лицевой"
                    )
                    clean_back = repo.check_card_side(
                        raw_back, back_img_src is not None, "оборотной"
                    )
                except ValidationError as exc:
                    report.skipped_count += 1
                    report.errors.append(f"Строка {row_num}: {exc}")
                    continue

                # Проверяем дубликат: та же колода и тот же текст лицевой стороны
                front_norm = clean_front.casefold()
                if deck_id is not None and front_norm and (deck_id, front_norm) in existing_fronts:
                    report.skipped_count += 1
                    report.errors.append(
                        f"Строка {row_num}: дубликат карточки «{clean_front[:40]}»."
                    )
                    continue

                # Копируем картинки только после того, как строка прошла все проверки
                front_img_name = None
                if front_img_src is not None:
                    try:
                        front_img_name = repo.copy_image(front_img_src)
                        copied_files.append(front_img_name)
                    except ImageError as exc:
                        row_warnings.append(f"Строка {row_num}: {exc}")

                back_img_name = None
                if back_img_src is not None:
                    try:
                        back_img_name = repo.copy_image(back_img_src)
                        copied_files.append(back_img_name)
                    except ImageError as exc:
                        row_warnings.append(f"Строка {row_num}: {exc}")

                # Если картинка не скопировалась и текста нет — пропускаем строку
                if (not clean_front and front_img_name is None) or (
                    not clean_back and back_img_name is None
                ):
                    if front_img_name is not None:
                        repo.delete_image_file(front_img_name)
                    if back_img_name is not None:
                        repo.delete_image_file(back_img_name)
                    report.skipped_count += 1
                    report.errors.append(
                        f"Строка {row_num}: сторона осталась пустой из-за ошибки копирования картинки."
                    )
                    continue

                # Создаём новую колоду только если в ней действительно появилась валидная карточка
                if need_create_deck:
                    cursor = conn.execute(
                        "INSERT INTO decks (name, name_normalized, created_at) VALUES (?, ?, ?)",
                        (deck_clean, deck_norm, now),
                    )
                    deck_id = cursor.lastrowid
                    decks_by_norm[deck_norm] = deck_id

                conn.execute(
                    "INSERT INTO cards ("
                    "    deck_id, front_text, back_text, front_image, back_image, "
                    "    box, next_review_date, created_at"
                    ") VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        deck_id,
                        clean_front,
                        clean_back,
                        front_img_name,
                        back_img_name,
                        MIN_BOX,
                        review_date,
                        now,
                    ),
                )

                if front_norm:
                    existing_fronts.add((deck_id, front_norm))
                report.warnings.extend(row_warnings)
                report.imported_count += 1
    except Exception:
        # При критической ошибке БД откатывается сама, а скопированные картинки убираем вручную
        repo.cleanup_copied_files(copied_files)
        raise
    finally:
        conn.close()

    return report


# Копирует картинку карточки в папку images/ рядом с экспортируемым CSV и возвращает относительный путь
def copy_image_for_export(repo, filename, export_images_dir, warnings):
    if not filename:
        return ""

    src_path = repo.get_image_path(filename)
    if src_path is None or not Path(src_path).is_file():
        warnings.append(f"Файл картинки не найден на диске и пропущен при экспорте: {filename}")
        return ""

    export_images_dir.mkdir(parents=True, exist_ok=True)
    dest_path = export_images_dir / filename
    try:
        shutil.copy2(src_path, dest_path)
    except OSError as exc:
        warnings.append(f"Не удалось скопировать картинку {filename}: {exc}")
        return ""

    return f"images/{filename}"


# Экспортирует выбранные колоды (или все, если deck_ids=None) в CSV-файл в UTF-8 с BOM
def export_to_csv(repo, csv_path, deck_ids=None):
    all_decks = repo.list_decks()
    if deck_ids is None:
        decks = all_decks
    else:
        wanted = set(deck_ids)
        decks = []
        for deck in all_decks:
            if deck.id in wanted:
                decks.append(deck)

    if not decks:
        raise ValidationError("Нет колод для экспорта.")

    out_path = Path(csv_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    export_images_dir = out_path.parent / "images"

    report = ExportReport()
    rows_to_write = []

    for deck in decks:
        cards = repo.get_cards_by_deck(deck.id)
        report.exported_decks += 1
        for card in cards:
            front_rel = copy_image_for_export(
                repo, card.front_image, export_images_dir, report.warnings
            )
            back_rel = copy_image_for_export(
                repo, card.back_image, export_images_dir, report.warnings
            )
            rows_to_write.append(
                [deck.name, card.front_text, card.back_text, front_rel, back_rel]
            )
            report.exported_cards += 1

    try:
        with out_path.open("w", encoding="utf-8-sig", newline="") as file_obj:
            writer = csv.writer(file_obj, delimiter=";")
            writer.writerow(CSV_COLUMNS)
            for row in rows_to_write:
                writer.writerow(row)
    except OSError as exc:
        raise ValidationError(f"Не удалось сохранить CSV-файл: {exc}") from exc

    return report
