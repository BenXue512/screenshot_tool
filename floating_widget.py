from PySide6.QtWidgets import QWidget, QLabel, QApplication, QVBoxLayout, QPushButton
from PySide6.QtCore import Qt, QPoint, Signal, QRect
from PySide6.QtGui import QPixmap, QPainter, QPen, QColor

class FloatingScreenshot(QWidget):
    widget_closed = Signal(str)

    def __init__(self, pixmap: QPixmap, file_path: str, border_color: QColor):
        super().__init__()
        
        # Frameless window that stays on top
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        
        self.pixmap = pixmap
        self.file_path = file_path
        self.border_color = border_color
        
        # Display the pixmap using a QLabel
        self.label = QLabel(self)
        self.label.setPixmap(self.pixmap)
        
        # Make the parent widget slightly larger to accommodate the border
        self.border_width = 2
        self.padding = self.border_width
        self.label.move(self.padding, self.padding)
        self.label.resize(self.pixmap.size())
        
        # Resize widget to perfectly fit the image + border
        self.resize(self.pixmap.size().width() + self.padding*2, self.pixmap.size().height() + self.padding*2)

        
        # State for size
        self.is_shrunk = False
        
        # Modes: 'move' or 'draw'
        self.mode = 'move'
        self.is_drawing = False
        self.last_draw_pos = QPoint()
        
        # State for dragging
        self._drag_active = False
        self._drag_start_pos = QPoint()
        
        # Build Hover Toolbar
        self.build_toolbar()
        
    def build_toolbar(self):
        self.toolbar = QWidget()
        self.toolbar.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool | Qt.WindowType.WindowStaysOnTopHint)
        self.toolbar.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        # Use a light background so black text is visible, with black font
        self.toolbar.setStyleSheet("QWidget { background-color: rgba(240, 240, 240, 200); border-radius: 5px; } QPushButton { color: black; background-color: transparent; border: none; padding: 10px 5px; font-weight: bold; } QPushButton:hover { background-color: rgba(0,0,0,30); border-radius: 3px;}")
        
        self.t_layout = QVBoxLayout(self.toolbar)
        self.t_layout.setContentsMargins(5, 5, 5, 5)
        self.t_layout.setSpacing(5)
        
        self.btn_toggle = QPushButton("▶")
        self.btn_move = QPushButton("✥\n移\n动")
        self.btn_draw = QPushButton("✏️\n画\n笔")
        self.btn_save = QPushButton("💾\n保\n存")
        self.btn_close = QPushButton("❌\n关\n闭")
        
        self.t_layout.addWidget(self.btn_toggle)
        self.t_layout.addWidget(self.btn_move)
        self.t_layout.addWidget(self.btn_draw)
        self.t_layout.addWidget(self.btn_save)
        self.t_layout.addWidget(self.btn_close)
        
        self.btn_toggle.clicked.connect(self.toggle_toolbar)
        self.btn_move.clicked.connect(lambda: self.set_mode('move'))
        self.btn_draw.clicked.connect(lambda: self.set_mode('draw'))
        self.btn_save.clicked.connect(self.save_image)
        self.btn_close.clicked.connect(self.close_widget)
        
        self.toolbar_expanded = False
        self.btn_move.setVisible(False)
        self.btn_draw.setVisible(False)
        self.btn_save.setVisible(False)
        self.btn_close.setVisible(False)
        self.btn_toggle.setText("◀")
        self.toolbar.show()
        
    def toggle_toolbar(self):
        self.toolbar_expanded = not self.toolbar_expanded
        visible = self.toolbar_expanded
        self.btn_move.setVisible(visible)
        self.btn_draw.setVisible(visible)
        self.btn_save.setVisible(visible)
        self.btn_close.setVisible(visible)
        self.btn_toggle.setText("▶" if visible else "◀")
        self.toolbar.adjustSize()
        self.update_toolbar_pos()
        
    def update_toolbar_pos(self):
        if hasattr(self, 'toolbar') and self.toolbar.isVisible():
            self.toolbar.move(self.geometry().topRight() + QPoint(5, 0))

    def moveEvent(self, event):
        super().moveEvent(event)
        self.update_toolbar_pos()
        
    def showEvent(self, event):
        super().showEvent(event)
        self.update_toolbar_pos()
        
    def closeEvent(self, event):
        if hasattr(self, 'toolbar'):
            self.toolbar.close()
        super().closeEvent(event)

    def set_mode(self, new_mode):
        self.mode = new_mode
        if new_mode == 'draw':
            self.setCursor(Qt.CursorShape.CrossCursor)
            self.btn_move.setStyleSheet("color: black;")
            self.btn_draw.setStyleSheet("color: #00aaff;")
        else:
            self.setCursor(Qt.CursorShape.ArrowCursor)
            self.btn_move.setStyleSheet("color: #00aaff;")
            self.btn_draw.setStyleSheet("color: black;")

    def save_image(self):
        # Already auto-saved previously, but we update the file since it's edited!
        self.pixmap.save(self.file_path)
        import os
        from PySide6.QtWidgets import QMessageBox
        QMessageBox.information(self, "已保存", f"图片已重新保存至: \n{os.path.basename(self.file_path)}")

    def close_widget(self):
        self.pixmap.save(self.file_path) # Auto save before close just in case
        self.widget_closed.emit(self.file_path)
        self.close()

    def paintEvent(self, event):
        # Draw a dashed border around the entire widget
        painter = QPainter(self)
        pen = QPen(self.border_color, self.border_width, Qt.PenStyle.DashLine)
        painter.setPen(pen)
        # Draw rect slightly inside to prevent clipping
        rect = self.rect().adjusted(self.border_width//2, self.border_width//2, -self.border_width//2, -self.border_width//2)
        painter.drawRect(rect)
        painter.end()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            if self.mode == 'move':
                self._drag_active = True
                self._drag_start_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            elif self.mode == 'draw':
                self.is_drawing = True
                self.last_draw_pos = event.pos() - QPoint(self.padding, self.padding)
        elif event.button() == Qt.MouseButton.RightButton:
            # Right click to close
            self.close_widget()

    def mouseMoveEvent(self, event):
        if self._drag_active and self.mode == 'move':
            self.move(event.globalPosition().toPoint() - self._drag_start_pos)
        elif self.is_drawing and self.mode == 'draw':
            current_pos = event.pos() - QPoint(self.padding, self.padding)
            
            # Map coordinates to original pixmap if shrunk
            scale_x = self.pixmap.width() / self.label.width()
            scale_y = self.pixmap.height() / self.label.height()
            
            p1 = QPoint(int(self.last_draw_pos.x() * scale_x), int(self.last_draw_pos.y() * scale_y))
            p2 = QPoint(int(current_pos.x() * scale_x), int(current_pos.y() * scale_y))
            
            painter = QPainter(self.pixmap)
            pen = QPen(Qt.GlobalColor.red, 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.drawLine(p1, p2)
            painter.end()
            
            self.last_draw_pos = current_pos
            
            # Update label pixmap
            if self.is_shrunk:
                # Need to update the shrunk version
                shrunk_pixmap = self.pixmap.scaled(
                    self.pixmap.size() / 2, 
                    Qt.AspectRatioMode.KeepAspectRatio, 
                    Qt.TransformationMode.SmoothTransformation
                )
                self.label.setPixmap(shrunk_pixmap)
            else:
                self.label.setPixmap(self.pixmap)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_active = False
            self.is_drawing = False

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.is_shrunk = not self.is_shrunk
            if self.is_shrunk:
                # Shrink to half size using smooth transformation
                shrunk_pixmap = self.pixmap.scaled(
                    self.pixmap.size() / 2, 
                    Qt.AspectRatioMode.KeepAspectRatio, 
                    Qt.TransformationMode.SmoothTransformation
                )
                self.label.setPixmap(shrunk_pixmap)
                self.label.resize(shrunk_pixmap.size())
                self.resize(shrunk_pixmap.size())
            else:
                # Restore original size
                self.label.setPixmap(self.pixmap)
                self.label.resize(self.pixmap.size())
                self.resize(self.pixmap.size().width() + self.padding*2, self.pixmap.size().height() + self.padding*2)

