import sys
import os
import datetime
import threading

# Must be set before QApplication to disable High DPI scaling
# This ensures logical coordinates exactly match physical pixels for perfect 1:1 screenshots across all monitors
os.environ["QT_ENABLE_HIGHDPI_SCALING"] = "0"
os.environ["QT_AUTO_SCREEN_SCALE_FACTOR"] = "0"

from PySide6.QtWidgets import QApplication, QMainWindow, QPushButton, QVBoxLayout, QWidget, QLabel, QFileDialog, QMessageBox, QSystemTrayIcon, QHBoxLayout, QColorDialog, QMenu, QKeySequenceEdit, QDialog, QFormLayout
from PySide6.QtCore import Qt, QPoint, QUrl, Signal as QtSignal, QObject, QKeyCombination
from PySide6.QtGui import QPixmap, QClipboard, QFont, QIcon, QColor, QDesktopServices, QAction, QKeySequence

from capture_overlay import CaptureOverlay, grab_all_screens
from floating_widget import FloatingScreenshot

# Bridge object to emit signals from the hotkey thread to the Qt main thread
class HotkeyBridge(QObject):
    region_capture_requested = QtSignal()

hotkey_bridge = HotkeyBridge()

class SettingsDialog(QDialog):
    def __init__(self, parent, current_hotkey_str, current_color):
        super().__init__(parent)
        self.setWindowTitle("设置")
        self.setFixedSize(300, 160)
        
        layout = QFormLayout(self)
        
        # Hotkey edit
        self.hotkey_edit = QKeySequenceEdit()
        # Reverse-convert current pynput string to display
        display = current_hotkey_str.replace('<ctrl>', 'Ctrl').replace('<alt>', 'Alt').replace('<shift>', 'Shift').replace('<cmd>', 'Meta').replace('+', '+')
        # Clean up for QKeySequence
        parts = display.split('+')
        clean_parts = [p.strip().capitalize() if len(p.strip()) == 1 else p.strip() for p in parts]
        self.hotkey_edit.setKeySequence(QKeySequence('+'.join(clean_parts)))
        layout.addRow("快捷键:", self.hotkey_edit)
        
        # Border color
        self._color = QColor(current_color)
        self.color_btn = QPushButton()
        self.color_btn.setFixedHeight(25)
        self.color_btn.setStyleSheet(f"background-color: {self._color.name()}; border: 1px solid #aaa;")
        self.color_btn.clicked.connect(self.pick_color)
        layout.addRow("边框颜色:", self.color_btn)
        
        # Buttons
        btn_layout = QHBoxLayout()
        ok_btn = QPushButton("确定")
        ok_btn.clicked.connect(self.accept)
        cancel_btn = QPushButton("取消")
        cancel_btn.clicked.connect(self.reject)
        btn_layout.addWidget(ok_btn)
        btn_layout.addWidget(cancel_btn)
        layout.addRow(btn_layout)
    
    def pick_color(self):
        color = QColorDialog.getColor(self._color, self, "选择边框颜色")
        if color.isValid():
            self._color = color
            self.color_btn.setStyleSheet(f"background-color: {self._color.name()}; border: 1px solid #aaa;")
    
    def get_values(self):
        seq = self.hotkey_edit.keySequence()
        pynput_str = self.parent().qkeysequence_to_pynput(seq) if not seq.isEmpty() else None
        return pynput_str, self._color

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

        # Top bar with title + gear
        top_bar = QHBoxLayout()
        self.title_label = QLabel("Screenshot Tool")
        self.title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        top_bar.addStretch()
        top_bar.addWidget(self.title_label)
        top_bar.addStretch()
        
        self.settings_btn = QPushButton("⚙")
        self.settings_btn.setFixedSize(28, 28)
        self.settings_btn.setStyleSheet("font-size: 16px; border: none;")
        self.settings_btn.clicked.connect(self.open_settings)
        top_bar.addWidget(self.settings_btn)
        layout.addLayout(top_bar)
        
        # Hotkey Hint
        self.hotkey_label = QLabel("快捷键: Ctrl+Alt+S 区域截图")
        self.hotkey_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.hotkey_label.setStyleSheet("color: #666; font-size: 9pt;")
        layout.addWidget(self.hotkey_label)

        # Region Capture Button
        self.region_btn = QPushButton("Capture Region")
        self.region_btn.clicked.connect(self.start_region_capture)
        layout.addWidget(self.region_btn)

        # Full Screen Capture Button
        self.full_screen_btn = QPushButton("Capture Full Screen")
        self.full_screen_btn.clicked.connect(self.capture_full_screen)
        layout.addWidget(self.full_screen_btn)
        
        # Overlay reference
        self.border_color = QColor(0, 150, 255) # Default blue

        self.overlay = None
        
        # Capture in progress guard (prevents double-trigger)
        self.capture_in_progress = False
        
        # References for floating images so they don't get garbage collected
        self.floating_windows = []
        
        # Current hotkey string for pynput
        self.current_hotkey_str = '<ctrl>+<alt>+s'
        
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
        
        # Tray context menu
        tray_menu = QMenu()
        action_region = QAction("区域截图 (Ctrl+Alt+S)", self)
        action_region.triggered.connect(self.start_region_capture)
        tray_menu.addAction(action_region)
        
        action_full = QAction("全屏截图", self)
        action_full.triggered.connect(self.capture_full_screen)
        tray_menu.addAction(action_full)
        
        tray_menu.addSeparator()
        
        action_show = QAction("显示主窗口", self)
        action_show.triggered.connect(self.show)
        tray_menu.addAction(action_show)
        
        action_exit = QAction("退出", self)
        action_exit.triggered.connect(self.full_quit)
        tray_menu.addAction(action_exit)
        
        self.tray_icon.setContextMenu(tray_menu)
        
        # Connect global hotkey bridge (use UniqueConnection to prevent double-connect)
        hotkey_bridge.region_capture_requested.connect(self.start_region_capture, Qt.ConnectionType.UniqueConnection)
        
        # Start the global hotkey listener in a background thread
        self._hotkey_listener = None
        self.start_hotkey_listener()

    def open_settings(self):
        dialog = SettingsDialog(self, self.current_hotkey_str, self.border_color)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            new_hotkey_str, new_color = dialog.get_values()
            
            if new_color.isValid():
                self.border_color = new_color
            
            if new_hotkey_str and new_hotkey_str != self.current_hotkey_str:
                self.current_hotkey_str = new_hotkey_str
                display_str = dialog.hotkey_edit.keySequence().toString()
                self.hotkey_label.setText(f"快捷键: {display_str} 区域截图")
                self.start_hotkey_listener()

    def apply_custom_hotkey(self, seq_str):
        seq = QKeySequence(seq_str)
        if seq.isEmpty():
            return
        pynput_str = self.qkeysequence_to_pynput(seq)
        if pynput_str:
            self.current_hotkey_str = pynput_str
            display_str = seq.toString()
            self.hotkey_label.setText(f"快捷键: {display_str} 区域截图")
            self.start_hotkey_listener()

    def qkeysequence_to_pynput(self, seq: QKeySequence):
        """Convert a QKeySequence to a pynput HotKey parse string like '<ctrl>+<alt>+s'"""
        text = seq.toString().lower() # e.g. "Ctrl+Alt+S" -> "ctrl+alt+s"
        parts = text.split('+')
        pynput_parts = []
        for p in parts:
            p = p.strip()
            if p in ('ctrl', 'control'):
                pynput_parts.append('<ctrl>')
            elif p in ('alt',):
                pynput_parts.append('<alt>')
            elif p in ('shift',):
                pynput_parts.append('<shift>')
            elif p in ('meta', 'win', 'super'):
                pynput_parts.append('<cmd>')
            elif len(p) == 1:
                pynput_parts.append(p)
            elif p.startswith('f') and p[1:].isdigit():
                # Function keys like f1, f2, ...
                pynput_parts.append(f'<{p}>')
            else:
                pynput_parts.append(p)
        return '+'.join(pynput_parts)

    def start_hotkey_listener(self):
        from pynput import keyboard
        
        # Stop existing listener if running
        if self._hotkey_listener is not None:
            self._hotkey_listener.stop()
            self._hotkey_listener = None
        
        def on_hotkey():
            hotkey_bridge.region_capture_requested.emit()
        
        hotkey_combo = keyboard.HotKey(
            keyboard.HotKey.parse(self.current_hotkey_str),
            on_hotkey
        )
        
        def on_press(key):
            hotkey_combo.press(self._canonical(key))
        
        def on_release(key):
            hotkey_combo.release(self._canonical(key))
        
        self._hotkey_listener = keyboard.Listener(
            on_press=on_press,
            on_release=on_release
        )
        self._hotkey_listener.daemon = True
        self._hotkey_listener.start()
    
    def _canonical(self, key):
        from pynput import keyboard
        try:
            return self._hotkey_listener.canonical(key)
        except Exception:
            return key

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
        # Guard: prevent double-trigger
        if self.capture_in_progress:
            return
        self.capture_in_progress = True
        
        self.hide() # Hide main window before capturing
        
        # Give UI a moment to hide
        QApplication.processEvents()
        
        # Clean up old overlay if it exists
        if self.overlay is not None:
            self.overlay.close()
            self.overlay.deleteLater()
            self.overlay = None
        
        # Create and show the overlay
        self.overlay = CaptureOverlay()
        self.overlay.capture_finished.connect(self.on_capture_finished)
        self.overlay.capture_cancelled.connect(self.on_capture_cancelled)
        self.overlay.show()

    def on_capture_cancelled(self):
        if self.overlay is not None:
            self.overlay.close()
            self.overlay.deleteLater()
            self.overlay = None
        self.capture_in_progress = False
        self.show()

    def capture_full_screen(self):
        if self.capture_in_progress:
            return
        self.capture_in_progress = True
        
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
            if getattr(sys, 'frozen', False):
                # If running as an EXE, save 'pic' folder next to the EXE
                pic_dir = os.path.join(os.path.dirname(sys.executable), "pic")
            else:
                # If running as a script, save 'pic' folder in the script directory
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
            
        # Clean up overlay
        if self.overlay is not None:
            self.overlay.close()
            self.overlay.deleteLater()
            self.overlay = None
        
        # Reset capture guard
        self.capture_in_progress = False
        # Do not reshow main, keep it hidden while tools are floating
        # The user can use the hotkey or tray icon to trigger more captures

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.full_quit()
        else:
            super().keyPressEvent(event)

    def full_quit(self):
        """Completely quit the application and clean up all resources."""
        # Stop the hotkey listener
        if self._hotkey_listener is not None:
            self._hotkey_listener.stop()
            self._hotkey_listener = None
        
        # Close all floating windows and their toolbars
        for fw in self.floating_windows:
            try:
                fw.close()
            except Exception:
                pass
        self.floating_windows.clear()
        
        # Clean up overlay
        if self.overlay is not None:
            self.overlay.close()
            self.overlay = None
        
        # Hide and remove tray icon
        self.tray_icon.hide()
        
        # Quit the application
        QApplication.instance().quit()

    def closeEvent(self, event):
        self.full_quit()
        event.accept()

if __name__ == "__main__":
    app = QApplication(sys.argv)
    
    # Force a standard Chinese font to prevent fallback font mixing (which causes inconsistent font weights)
    font = QFont("Microsoft YaHei", 10)
    app.setFont(font)
    
    # Prevent app from quitting when the last window closes (keep tray icon alive)
    app.setQuitOnLastWindowClosed(False)
    
    window = ScreenshotApp()
    window.show()
    sys.exit(app.exec())
