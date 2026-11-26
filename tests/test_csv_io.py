# Автотесты для импорта и экспорта CSV.

import tempfile
import unittest
from pathlib import Path

from app.csv_io import export_to_csv, import_from_csv
from app.database import Database
from app.exceptions import ValidationError
from app.repositories import FlashcardRepository


class CsvIoTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp_dir.name)
        self.db = Database(self.root / "flashcards.db")
        self.db.initialize()
        self.repo = FlashcardRepository(self.db, self.root / "images")

    def tearDown(self):
        self.tmp_dir.cleanup()

    def test_import_by_deck_errors_duplicates_and_images(self):
        csv_dir = self.root / "import_src"
        img_dir = csv_dir / "images"
        img_dir.mkdir(parents=True)

        apple_png = img_dir / "apple.png"
        apple_png.write_bytes(b"fake-png")
        anim_gif = img_dir / "anim.gif"
        anim_gif.write_bytes(b"GIF89a")

        csv_file = csv_dir / "cards.csv"
        csv_text = (
            "deck;front;back;front_image;back_image\n"
            "Английский;apple;яблоко;;images/apple.png\n"
            "Английский;apple;дубликат;;\n"
            "Английский;;пустое лицо;;\n"
            "Английский;cat;кот;images/missing.png;images/anim.gif\n"
            "Математика;\"(a+b)^2\";\"a^2 + 2ab\n+ b^2\";;\n"
        )
        csv_file.write_text(csv_text, encoding="utf-8-sig")

        report = import_from_csv(self.repo, csv_file)
        self.assertEqual(report.imported_count, 3)
        self.assertEqual(report.skipped_count, 2)
        self.assertEqual(len(report.errors), 2)
        # Два предупреждения для строки cat: missing.png и anim.gif
        self.assertEqual(len(report.warnings), 2)

        decks = self.repo.list_decks()
        self.assertEqual(len(decks), 2)

        eng_deck = [d for d in decks if d.name == "Английский"][0]
        eng_cards = self.repo.get_cards_by_deck(eng_deck.id)
        self.assertEqual(len(eng_cards), 2)
        self.assertIsNotNone(eng_cards[0].back_image)
        self.assertTrue(self.repo.get_image_path(eng_cards[0].back_image).is_file())
        # Для cat картинки не импортировались, но сама карточка сохранилась
        self.assertIsNone(eng_cards[1].front_image)
        self.assertIsNone(eng_cards[1].back_image)

        math_deck = [d for d in decks if d.name == "Математика"][0]
        math_cards = self.repo.get_cards_by_deck(math_deck.id)
        self.assertEqual(math_cards[0].back_text, "a^2 + 2ab\n+ b^2")

    def test_import_comma_delimiter_into_single_deck(self):
        deck = self.repo.create_deck("Слова")
        csv_file = self.root / "words.csv"
        csv_file.write_text(
            "front,back\nhello,привет\nworld,мир\n",
            encoding="utf-8",
        )

        report = import_from_csv(self.repo, csv_file, target_deck_id=deck.id)
        self.assertEqual(report.imported_count, 2)
        self.assertEqual(report.skipped_count, 0)
        self.assertEqual(len(self.repo.get_cards_by_deck(deck.id)), 2)

    def test_export_and_reimport_without_loss(self):
        pic = self.root / "pic.jpg"
        pic.write_bytes(b"fake-jpg-content")

        d1 = self.repo.create_deck("Физика")
        d2 = self.repo.create_deck("История")
        self.repo.create_card(d1.id, "F = ma", "Второй закон; Ньютона", back_image_path=pic)
        self.repo.create_card(d2.id, "1961", "Полёт Гагарина\n12 апреля")

        export_file = self.root / "export_out" / "backup.csv"
        exp_report = export_to_csv(self.repo, export_file)
        self.assertEqual(exp_report.exported_decks, 2)
        self.assertEqual(exp_report.exported_cards, 2)
        self.assertTrue(export_file.is_file())

        # Импортируем выгруженный файл в совершенно новую пустую базу
        db2 = Database(self.root / "flashcards_copy.db")
        db2.initialize()
        repo2 = FlashcardRepository(db2, self.root / "images_copy")

        imp_report = import_from_csv(repo2, export_file)
        self.assertEqual(imp_report.imported_count, 2)
        self.assertEqual(imp_report.skipped_count, 0)
        self.assertEqual(len(imp_report.warnings), 0)

        decks2 = repo2.list_decks()
        self.assertEqual([d.name for d in decks2], ["История", "Физика"])

        phys = [d for d in decks2 if d.name == "Физика"][0]
        phys_cards = repo2.get_cards_by_deck(phys.id)
        self.assertEqual(phys_cards[0].back_text, "Второй закон; Ньютона")
        self.assertIsNotNone(phys_cards[0].back_image)
        self.assertEqual(
            repo2.get_image_path(phys_cards[0].back_image).read_bytes(),
            b"fake-jpg-content",
        )

        hist = [d for d in decks2 if d.name == "История"][0]
        hist_cards = repo2.get_cards_by_deck(hist.id)
        self.assertEqual(hist_cards[0].back_text, "Полёт Гагарина\n12 апреля")

    def test_broken_csv_raises_validation_error(self):
        bad_file = self.root / "bad.csv"
        bad_file.write_bytes(b"\xff\xfe\x00\x00not-utf8")
        with self.assertRaises(ValidationError):
            import_from_csv(self.repo, bad_file)

        no_cols = self.root / "nocols.csv"
        no_cols.write_text("col1;col2\n1;2\n", encoding="utf-8")
        with self.assertRaises(ValidationError):
            import_from_csv(self.repo, no_cols)


if __name__ == "__main__":
    unittest.main()
