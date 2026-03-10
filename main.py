import sys
import os
import datetime

# Must be set before QApplication to disable High DPI scaling
# This ensures logical coordinates exactly match physical pixels for perfect 1:1 screenshots across all monitors
os.environ["QT_ENABLE_HIGHDPI_SCALING"] = "0"
os.environ["QT_AUTO_SCREEN_SCALE_FACTOR"] = "0"

from PySide6.QtWidgets import QApplication, QMainWindow, QPushButton, QVBoxLayout, QWidget, QLabel, QFileDialog, QMessageBox, QSystemTrayIcon, QHBoxLayout, QColorDialog
from PySide6.QtCore import Qt, QPoint, QUrl
from PySide6.QtGui import QPixmap, QClipboard, QFont, QIcon, QColor, QDesktopServices

from capture_overlay import CaptureOverlay, grab_all_screens
from floating_widget import FloatingScreenshot

class ScreenshotApp(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Screenshot Tool")
        self.setFixedSize(300, 200)
        
        # Use Tool window flag to make the title bar and its buttons smaller
        self.setWindowFlags(Qt.WindowType.Tool)

        # Main Layout
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        layout = QVBoxLayout(central_widget)

        # Title Label
        self.title_label = QLabel("Screenshot Tool")
        self.title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.title_label)

        # Region Capture Button
        self.region_btn = QPushButton("Capture Region")
        self.region_btn.clicked.connect(self.start_region_capture)
        layout.addWidget(self.region_btn)

        # Full Screen Capture Button
        self.full_screen_btn = QPushButton("Capture Full Screen")
        self.full_screen_btn.clicked.connect(self.capture_full_screen)
        layout.addWidget(self.full_screen_btn)
        
        # Border Color Selection
        border_layout = QHBoxLayout()
        self.color_label = QLabel("Border Color:")
        border_layout.addWidget(self.color_label)
        
        self.color_btn = QPushButton()
        self.color_btn.setFixedSize(30, 20)
        self.border_color = QColor(0, 150, 255) # Default blue
        self.update_color_btn_style()
        self.color_btn.clicked.connect(self.choose_color)
        border_layout.addWidget(self.color_btn)
        
        layout.addLayout(border_layout)
        
        # Overlay reference

        self.overlay = None
        
        # References for floating images so they don't get garbage collected
        self.floating_windows = []
        
        # Setup System Tray for notifications
        self.tray_icon = QSystemTrayIcon(self)
        
        # Try to use a standard system icon if available, otherwise just use a blank one.
        # This is required for the tray icon to be capable of showing messages on Windows.
        icon = self.style().standardIcon(self.style().StandardPixmap.SP_ComputerIcon)
        if not icon.isNull():
            self.tray_icon.setIcon(icon)
        else:
            # Fallback blank pixmap to satisfy QSystemTrayIcon requirement
            px = QPixmap(16, 16)
            px.fill(Qt.GlobalColor.transparent)
            self.tray_icon.setIcon(QIcon(px))
            
        self.tray_icon.show()
        
        # Track the last saved file path for opening on click
        self.last_saved_path = ""
        self.tray_icon.messageClicked.connect(self.open_saved_folder)

    def update_color_btn_style(self):
        self.color_btn.setStyleSheet(f"background-color: {self.border_color.name()}; border: 1px solid #aaa;")

    def choose_color(self):
        color = QColorDialog.getColor(self.border_color, self, "Choose Border Color")
        if color.isValid():
            self.border_color = color
            self.update_color_btn_style()

    def show_tray_message(self, file_path):
        self.last_saved_path = file_path
        self.tray_icon.showMessage(
            "截图已关闭",
            f"点击此通知以打开文件所在目录:\n{file_path}",
            QSystemTrayIcon.MessageIcon.Information,
            3000 # 3 seconds
        )

    def open_saved_folder(self):
        if self.last_saved_path:
            import os
            # Use QUrl.fromLocalFile and QDesktopServices to open the folder
            folder_path = os.path.dirname(self.last_saved_path)
            QDesktopServices.openUrl(QUrl.fromLocalFile(folder_path))

    def start_region_capture(self):
        self.hide() # Hide main window before capturing
        
        # Give UI a moment to hide
        QApplication.processEvents()
        
        # Create and show the overlay
        self.overlay = CaptureOverlay()
        self.overlay.capture_finished.connect(self.on_capture_finished)
        self.overlay.capture_cancelled.connect(self.show) # Reshow main window if cancelled
        self.overlay.show()

    def capture_full_screen(self):
        self.hide()
        QApplication.processEvents()
        
        # Wait slightly to ensure window is hidden
        import time; time.sleep(0.2)
        
        # Grab the entire virtual desktop safely using our helper function
        pixmap = grab_all_screens()
        
        self.on_capture_finished(pixmap, QApplication.primaryScreen().geometry())

    def on_capture_finished(self, pixmap: QPixmap, capture_rect=None):
        if not pixmap.isNull():
            # Copy to clipboard
            clipboard = QApplication.clipboard()
            clipboard.setPixmap(pixmap)
            
            # Auto-save to 'pic' folder with current timestamp
            pic_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "pic")
            if not os.path.exists(pic_dir):
                os.makedirs(pic_dir)
                
            timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
            file_path = os.path.join(pic_dir, f"screenshot_{timestamp}.png")
            
            pixmap.save(file_path)
            
            # Hide Main window temporarily if showing QMessageBox
            self.hide()
            
            # Show the floating image right away
            floating_img = FloatingScreenshot(pixmap, file_path, self.border_color)
            floating_img.widget_closed.connect(self.show_tray_message)
            
            if capture_rect is not None:
                # Offset to account for the border we added
                floating_img.move(capture_rect.topLeft() - QPoint(floating_img.padding, floating_img.padding))
            else:
                cursor_pos = QApplication.primaryScreen().geometry().topLeft() # Safe fallback
                try:
                    from PySide6.QtGui import QCursor
                    cursor_pos = QCursor.pos()
                    floating_img.move(cursor_pos)
                except Exception:
                    pass
                
            floating_img.show()
            self.floating_windows.append(floating_img)
            
            # Optional: Show a subtle tray notification instead of a blocking message box if requested?
            # Or just skip the blocking popup entirely since the float is right there!
            # I will omit the blocking popup because the visual float is clear confirmation.
            
        # Do not reshow main, keep it hidden while tools are floating (or reshow it, up to design!)
        # self.show()

if __name__ == "__main__":
    app = QApplication(sys.argv)
    
    # Force a standard Chinese font to prevent fallback font mixing (which causes inconsistent font weights)
    font = QFont("Microsoft YaHei", 10)
    app.setFont(font)
    
    window = ScreenshotApp()
    window.show()
    sys.exit(app.exec())
