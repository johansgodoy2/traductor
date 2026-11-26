import sys
from pathlib import Path
from PySide6.QtCore import Qt, QTimer, QThread, Signal, QRect
from PySide6.QtGui import QAction, QGuiApplication
from PySide6.QtWidgets import (
    QApplication, QWidget, QLabel, QTextEdit, QPushButton, QVBoxLayout,
    QHBoxLayout, QComboBox, QCheckBox, QFrame, QMessageBox, QRubberBand
)
import mss
import pytesseract

# When packaged by GitHub Actions, Tesseract is shipped beside the application.
if getattr(sys, "frozen", False):
    bundled_tesseract = Path(sys.executable).resolve().parent / "Tesseract-OCR" / "tesseract.exe"
    if bundled_tesseract.exists():
        pytesseract.pytesseract.tesseract_cmd = str(bundled_tesseract)
from PIL import Image
from translator import TranslationEngine

APP_NAME = "JHZ Screen Translator"

class CaptureWorker(QThread):
    result = Signal(str, str)
    failed = Signal(str)

    def __init__(self, region, source_lang, mode):
        super().__init__()
        self.region = region
        self.source_lang = source_lang
        self.mode = mode

    def run(self):
        try:
            with mss.mss() as sct:
                shot = sct.grab(self.region)
                image = Image.frombytes("RGB", shot.size, shot.rgb)
            # OCR configuration: preserve paragraph layout where possible.
            config = "--oem 3 --psm 6"
            lang = "eng" if self.source_lang == "English" else "eng"
            raw = pytesseract.image_to_string(image, lang=lang, config=config)
            raw = "\n".join(line.strip() for line in raw.splitlines() if line.strip())
            if not raw:
                self.result.emit("", "")
                return
            translated = TranslationEngine.translate(raw, self.mode)
            self.result.emit(raw, translated)
        except Exception as exc:
            self.failed.emit(str(exc))


class RegionSelector(QWidget):
    selected = Signal(dict)

    def __init__(self):
        super().__init__()
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool)
        self.setWindowState(Qt.WindowState.WindowFullScreen)
        self.setWindowOpacity(0.25)
        self.setStyleSheet("background: #111;")
        self.origin = None
        self.rubber = QRubberBand(QRubberBand.Shape.Rectangle, self)
        self.setCursor(Qt.CursorShape.CrossCursor)

    def mousePressEvent(self, event):
        self.origin = event.position().toPoint()
        self.rubber.setGeometry(QRect(self.origin, self.origin))
        self.rubber.show()

    def mouseMoveEvent(self, event):
        if self.origin:
            self.rubber.setGeometry(QRect(self.origin, event.position().toPoint()).normalized())

    def mouseReleaseEvent(self, event):
        if not self.origin:
            return
        rect = QRect(self.origin, event.position().toPoint()).normalized()
        self.rubber.hide()
        self.hide()
        if rect.width() > 30 and rect.height() > 30:
            # Map logical screen coordinates to physical pixels for high-DPI displays.
            screen = QGuiApplication.primaryScreen()
            ratio = screen.devicePixelRatio()
            self.selected.emit({
                "left": int(rect.x() * ratio),
                "top": int(rect.y() * ratio),
                "width": int(rect.width() * ratio),
                "height": int(rect.height() * ratio),
            })
        self.close()


class TranslatorWindow(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.setWindowFlags(Qt.WindowType.Window | Qt.WindowType.WindowStaysOnTopHint)
        self.resize(520, 560)
        self.region = None
        self.worker = None
        self.busy = False
        self.last_text = ""
        self.engine_mode = "online"
        self._build_ui()

        self.timer = QTimer(self)
        self.timer.setInterval(1800)
        self.timer.timeout.connect(self.capture)
        self.timer.start()

    def _build_ui(self):
        self.setStyleSheet("""
            QWidget { background: #171a21; color: #edf0f5; font-family: Segoe UI; font-size: 10pt; }
            QLabel#heading { font-size: 15pt; font-weight: 700; }
            QLabel#muted { color: #aab2c0; }
            QTextEdit { background: #222733; border: 1px solid #394253; border-radius: 8px; padding: 8px; selection-background-color: #4169a8; }
            QPushButton, QComboBox { background: #2b3443; border: 1px solid #465267; border-radius: 7px; padding: 8px; }
            QPushButton:hover { background: #39465a; }
            QPushButton:disabled { color: #778092; }
        """)
        root = QVBoxLayout(self)
        root.setSpacing(9)

        header = QHBoxLayout()
        title = QLabel("JHZ Screen Translator")
        title.setObjectName("heading")
        header.addWidget(title)
        header.addStretch()
        self.status = QLabel("Listo")
        self.status.setObjectName("muted")
        header.addWidget(self.status)
        root.addLayout(header)

        controls = QHBoxLayout()
        self.source = QComboBox()
        self.source.addItems(["Detectar automáticamente", "English"])
        self.mode = QComboBox()
        self.mode.addItems(["Online (más preciso)", "Offline (sin Internet)"])
        self.mode.currentIndexChanged.connect(self.change_mode)
        controls.addWidget(self.source, 2)
        controls.addWidget(self.mode, 2)
        root.addLayout(controls)

        buttons = QHBoxLayout()
        self.select_btn = QPushButton("Seleccionar zona")
        self.select_btn.clicked.connect(self.select_region)
        self.pause_btn = QPushButton("Pausar")
        self.pause_btn.clicked.connect(self.toggle_pause)
        self.clear_btn = QPushButton("Limpiar")
        self.clear_btn.clicked.connect(self.clear_text)
        buttons.addWidget(self.select_btn)
        buttons.addWidget(self.pause_btn)
        buttons.addWidget(self.clear_btn)
        root.addLayout(buttons)

        self.region_label = QLabel("Zona: pantalla completa")
        self.region_label.setObjectName("muted")
        root.addWidget(self.region_label)

        root.addWidget(QLabel("Texto original"))
        self.original = QTextEdit()
        self.original.setReadOnly(True)
        self.original.setPlaceholderText("El texto detectado aparecerá aquí…")
        root.addWidget(self.original, 1)

        root.addWidget(QLabel("Traducción al español"))
        self.translated = QTextEdit()
        self.translated.setReadOnly(True)
        self.translated.setPlaceholderText("La traducción aparecerá aquí…")
        root.addWidget(self.translated, 1)

        footer = QHBoxLayout()
        self.auto_scroll = QCheckBox("Mantener siempre visible")
        self.auto_scroll.setChecked(True)
        footer.addWidget(self.auto_scroll)
        footer.addStretch()
        self.copy_btn = QPushButton("Copiar traducción")
        self.copy_btn.clicked.connect(self.copy_translation)
        footer.addWidget(self.copy_btn)
        root.addLayout(footer)

        hint = QLabel("Arrastra la ventana para moverla. El contenido original de la pantalla no se modifica.")
        hint.setObjectName("muted")
        hint.setWordWrap(True)
        root.addWidget(hint)

    def change_mode(self, index):
        self.engine_mode = "online" if index == 0 else "offline"

    def select_region(self):
        self.timer.stop()
        self.selector = RegionSelector()
        self.selector.selected.connect(self.set_region)
        self.selector.show()

    def set_region(self, region):
        self.region = region
        self.region_label.setText(
            f"Zona seleccionada: {region['width']} × {region['height']} px"
        )
        self.timer.start()

    def toggle_pause(self):
        if self.timer.isActive():
            self.timer.stop()
            self.pause_btn.setText("Reanudar")
            self.status.setText("Pausado")
        else:
            self.timer.start()
            self.pause_btn.setText("Pausar")
            self.status.setText("En vivo")

    def clear_text(self):
        self.original.clear()
        self.translated.clear()
        self.last_text = ""

    def copy_translation(self):
        QApplication.clipboard().setText(self.translated.toPlainText())

    def capture(self):
        if self.busy:
            return
        if self.region is None:
            screen = QGuiApplication.primaryScreen()
            geom = screen.geometry()
            ratio = screen.devicePixelRatio()
            region = {
                "left": int(geom.x() * ratio),
                "top": int(geom.y() * ratio),
                "width": int(geom.width() * ratio),
                "height": int(geom.height() * ratio),
            }
        else:
            region = self.region

        self.busy = True
        self.status.setText("Analizando…")
        source_lang = "English" if self.source.currentIndex() == 1 else "Auto"
        self.worker = CaptureWorker(region, source_lang, self.engine_mode)
        self.worker.result.connect(self.on_result)
        self.worker.failed.connect(self.on_error)
        self.worker.finished.connect(self.on_finished)
        self.worker.start()

    def on_result(self, original, translated):
        if not original:
            self.status.setText("No se detectó texto")
            return
        # Avoid refreshing the same text repeatedly.
        if original != self.last_text:
            self.original.setPlainText(original)
            self.translated.setPlainText(translated)
            self.last_text = original
            if self.auto_scroll.isChecked():
                self.original.moveCursor(self.original.textCursor().MoveOperation.End)
                self.translated.moveCursor(self.translated.textCursor().MoveOperation.End)
        self.status.setText("En vivo")

    def on_error(self, message):
        self.status.setText("Error")
        self.translated.setPlainText(
            "No se pudo completar la traducción.\n\n"
            + message
            + "\n\nComprueba la conexión o instala el paquete de traducción offline."
        )

    def on_finished(self):
        self.busy = False

    def closeEvent(self, event):
        self.timer.stop()
        if self.worker and self.worker.isRunning():
            self.worker.wait(1500)
        event.accept()


def main():
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    window = TranslatorWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
