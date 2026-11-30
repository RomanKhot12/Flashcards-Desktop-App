from pathlib import Path

from PyQt6 import uic
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QPixmap
from PyQt6.QtWidgets import QDialog, QMessageBox

from app.exceptions import FlashcardsError

IMAGE_MAX_WIDTH = 360
IMAGE_MAX_HEIGHT = 220


class StudyDialog(QDialog):
    def __init__(self, session, repo, title="Обучение", parent=None):
        super().__init__(parent)
        self.session = session
        self.repo = repo
        self.answer_shown = False

        ui_path = Path(__file__).resolve().parent / "study_dialog.ui"
        uic.loadUi(str(ui_path), self)
        self.setWindowTitle(title)

        # иначе Пробел жмёт кнопку в фокусе, а не открывает ответ
        for button in (
            self.showAnswerButton,
            self.dontKnowButton,
            self.knowButton,
            self.finishButton,
        ):
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        self.progressBar.setMinimum(0)
        self.progressBar.setMaximum(max(1, self.session.initial_count))

        self.showAnswerButton.clicked.connect(self.on_show_answer)
        self.dontKnowButton.clicked.connect(self.on_dont_know)
        self.knowButton.clicked.connect(self.on_know)
        self.finishButton.clicked.connect(self.on_finish_early)

        self.show_current_card()

    def show_side_image(self, label, filename):
        label.setPixmap(QPixmap())
        label.setText("")

        if not filename:
            label.setVisible(False)
            return

        label.setVisible(True)
        image_path = self.repo.get_image_path(filename)
        if image_path is None or not Path(image_path).is_file():
            label.setText("Файл картинки не найден")
            return

        pixmap = QPixmap(str(image_path))
        if pixmap.isNull():
            label.setText("Не удалось открыть картинку")
            return

        scaled = pixmap.scaled(
            IMAGE_MAX_WIDTH,
            IMAGE_MAX_HEIGHT,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        label.setPixmap(scaled)

    def update_progress(self):
        remaining = self.session.remaining_count
        self.progressLabel.setText(f"Осталось {remaining} карточек")
        self.progressBar.setValue(len(self.session.completed_ids))

    def show_current_card(self):
        self.update_progress()
        card = self.session.current_card
        if card is None:
            self.finish_session()
            return

        self.answer_shown = False

        self.frontTextEdit.setPlainText(card.front_text)
        self.frontTextEdit.setVisible(bool(card.front_text))
        self.show_side_image(self.frontImageLabel, card.front_image)

        self.backTextEdit.setPlainText(card.back_text)
        self.backTextEdit.setVisible(bool(card.back_text))
        self.show_side_image(self.backImageLabel, card.back_image)

        self.backGroupBox.setVisible(False)
        self.showAnswerButton.setVisible(True)
        self.dontKnowButton.setVisible(False)
        self.knowButton.setVisible(False)

    def on_show_answer(self):
        if self.answer_shown or self.session.is_finished:
            return

        self.answer_shown = True
        self.backGroupBox.setVisible(True)
        self.showAnswerButton.setVisible(False)
        self.dontKnowButton.setVisible(True)
        self.knowButton.setVisible(True)

    def on_dont_know(self):
        if not self.answer_shown or self.session.is_finished:
            return
        try:
            self.session.answer_dont_know()
        except FlashcardsError as exc:
            QMessageBox.warning(self, "Ошибка", str(exc))
            return
        self.show_current_card()

    def on_know(self):
        if not self.answer_shown or self.session.is_finished:
            return
        try:
            self.session.answer_know()
        except FlashcardsError as exc:
            QMessageBox.warning(self, "Ошибка", str(exc))
            return
        self.show_current_card()

    def on_finish_early(self):
        self.close()

    def finish_session(self):
        summary = self.session.get_summary()
        message = (
            f"Пройдено карточек: {summary.completed_cards}\n"
            f"Ответов «Знаю»: {summary.know_count}\n"
            f"Ответов «Не знаю»: {summary.dont_know_count}"
        )
        QMessageBox.information(self, "Итоги сессии", message)
        self.accept()

    # Пробел — ответ, 1 — не знаю, 2 — знаю
    def keyPressEvent(self, event):
        key = event.key()
        if key == Qt.Key.Key_Space and not self.answer_shown:
            self.on_show_answer()
            return
        if key == Qt.Key.Key_1 and self.answer_shown:
            self.on_dont_know()
            return
        if key == Qt.Key.Key_2 and self.answer_shown:
            self.on_know()
            return
        super().keyPressEvent(event)
