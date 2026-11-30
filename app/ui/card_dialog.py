from pathlib import Path

from PyQt6 import uic
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QPixmap
from PyQt6.QtWidgets import QDialog, QFileDialog, QMessageBox

from app.config import ALLOWED_IMAGE_EXTENSIONS, MAX_CARD_TEXT_LENGTH

PREVIEW_WIDTH = 200  # как в card_dialog.ui
PREVIEW_HEIGHT = 150

IMAGE_FILTER = "Изображения (*.png *.jpg *.jpeg)"


class CardDialog(QDialog):
    def __init__(self, card=None, front_image_path=None, back_image_path=None, parent=None):
        super().__init__(parent)
        ui_path = Path(__file__).resolve().parent / "card_dialog.ui"
        uic.loadUi(str(ui_path), self)

        self.new_front_image = None
        self.new_back_image = None
        self.front_image_removed = False
        self.back_image_removed = False
        self.had_front_image = front_image_path is not None
        self.had_back_image = back_image_path is not None

        if card is None:
            self.setWindowTitle("Новая карточка")
        else:
            self.setWindowTitle("Редактирование карточки")
            self.frontTextEdit.setPlainText(card.front_text)
            self.backTextEdit.setPlainText(card.back_text)

        self.show_preview(self.frontImageLabel, front_image_path)
        self.show_preview(self.backImageLabel, back_image_path)
        self.frontRemoveButton.setEnabled(front_image_path is not None)
        self.backRemoveButton.setEnabled(back_image_path is not None)

        self.frontChooseButton.clicked.connect(self.on_choose_front_image)
        self.frontRemoveButton.clicked.connect(self.on_remove_front_image)
        self.backChooseButton.clicked.connect(self.on_choose_back_image)
        self.backRemoveButton.clicked.connect(self.on_remove_back_image)

        self.saveButton.clicked.connect(self.on_save)
        self.cancelButton.clicked.connect(self.reject)

    # если закрыть окно до проверки, набранный текст пропадёт
    def on_save(self):
        if not self.check_side(self.get_front_text(), self.front_has_image(), "лицевой"):
            return
        if not self.check_side(self.get_back_text(), self.back_has_image(), "оборотной"):
            return
        if not self.check_new_image(self.new_front_image):
            return
        if not self.check_new_image(self.new_back_image):
            return
        self.accept()

    def check_side(self, text, has_image, side_label):
        cleaned = text.strip()
        if len(cleaned) > MAX_CARD_TEXT_LENGTH:
            QMessageBox.warning(
                self,
                "Ошибка",
                f"Текст {side_label} стороны не должен превышать {MAX_CARD_TEXT_LENGTH} символов.",
            )
            return False
        if not cleaned and not has_image:
            QMessageBox.warning(
                self,
                "Ошибка",
                f"{side_label.capitalize()} сторона не может быть пустой: нужен текст или картинка.",
            )
            return False
        return True

    def check_new_image(self, path):
        if path is None:
            return True
        image_path = Path(path)
        if not image_path.is_file():
            QMessageBox.warning(self, "Ошибка", f"Файл изображения не найден: {image_path}")
            return False
        if image_path.suffix.lower() not in ALLOWED_IMAGE_EXTENSIONS:
            QMessageBox.warning(self, "Ошибка", "Поддерживаются только изображения PNG и JPG/JPEG.")
            return False
        return True

    def front_has_image(self):
        if self.new_front_image is not None:
            return True
        if self.front_image_removed:
            return False
        return self.had_front_image

    def back_has_image(self):
        if self.new_back_image is not None:
            return True
        if self.back_image_removed:
            return False
        return self.had_back_image

    def ask_image_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Выберите изображение", "", IMAGE_FILTER)
        if not path:
            return None
        return path

    def show_preview(self, label, image_path):
        label.setPixmap(QPixmap())

        if image_path is None:
            label.setText("Нет картинки")
            return

        if not Path(image_path).is_file():
            label.setText("Файл картинки не найден")
            return

        pixmap = QPixmap(str(image_path))
        if pixmap.isNull():
            label.setText("Не удалось открыть картинку")
            return

        scaled = pixmap.scaled(
            PREVIEW_WIDTH,
            PREVIEW_HEIGHT,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        label.setPixmap(scaled)

    def on_choose_front_image(self):
        path = self.ask_image_file()
        if path is None:
            return
        self.new_front_image = path
        self.front_image_removed = False
        self.show_preview(self.frontImageLabel, path)
        self.frontRemoveButton.setEnabled(True)

    def on_remove_front_image(self):
        self.new_front_image = None
        self.front_image_removed = True
        self.show_preview(self.frontImageLabel, None)
        self.frontRemoveButton.setEnabled(False)

    def on_choose_back_image(self):
        path = self.ask_image_file()
        if path is None:
            return
        self.new_back_image = path
        self.back_image_removed = False
        self.show_preview(self.backImageLabel, path)
        self.backRemoveButton.setEnabled(True)

    def on_remove_back_image(self):
        self.new_back_image = None
        self.back_image_removed = True
        self.show_preview(self.backImageLabel, None)
        self.backRemoveButton.setEnabled(False)

    def get_front_text(self):
        return self.frontTextEdit.toPlainText()

    def get_back_text(self):
        return self.backTextEdit.toPlainText()

    def get_new_front_image(self):
        return self.new_front_image

    def get_new_back_image(self):
        return self.new_back_image

    def is_front_image_removed(self):
        return self.front_image_removed

    def is_back_image_removed(self):
        return self.back_image_removed
