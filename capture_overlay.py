from PySide6.QtWidgets import QWidget, QApplication
from PySide6.QtCore import Qt, Signal, QRect, QPoint
from PySide6.QtGui import QPainter, QColor, QPen, QPixmap

def grab_all_screens() -> QPixmap:
    screens = QApplication.screens()
    virtual_geometry = QRect()
    for screen in screens:
        virtual_geometry = virtual_geometry.united(screen.geometry())

    # With High DPI scaling disabled globally, size == physical pixels
    full_pixmap = QPixmap(virtual_geometry.size())
    full_pixmap.fill(Qt.GlobalColor.transparent)
    
    painter = QPainter(full_pixmap)
    for screen in screens:
        screen_pixmap = screen.grabWindow(0)
        logical_rect = screen.geometry()
        # Offset in logical space relative to virtual desktop
        offset = logical_rect.topLeft() - virtual_geometry.topLeft()
        painter.drawPixmap(offset, screen_pixmap)
    
    painter.end()
    return full_pixmap

class CaptureOverlay(QWidget):
    capture_finished = Signal(QPixmap, QRect)
    capture_cancelled = Signal()

    def __init__(self):
        super().__init__()
        
        # Setup as a frameless, tool window that covers everything
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setCursor(Qt.CursorShape.CrossCursor)

        # Determine total size of all screens to capture everything
        self.virtual_geometry = QRect()
        for screen in QApplication.screens():
            self.virtual_geometry = self.virtual_geometry.united(screen.geometry())

        self.setGeometry(self.virtual_geometry)

        # Grab the entire screen behind us
        self.original_pixmap = grab_all_screens()
        
        # State variables for selection
        self.start_point = QPoint()
        self.end_point = QPoint()
        self.is_selecting = False


    def paintEvent(self, event):
        painter = QPainter(self)
        
        # Draw the original desktop image
        painter.drawPixmap(0, 0, self.original_pixmap)

        # Draw a translucent dark overlay over everything
        painter.fillRect(self.rect(), QColor(0, 0, 0, 120))

        # If we are selecting a region, draw the chosen area clear and bordered
        if self.is_selecting or (self.start_point and self.end_point):
            sel_rect = QRect(self.start_point, self.end_point).normalized()
            
            # Draw the clear part (restore the original pixels here)
            painter.drawPixmap(sel_rect, self.original_pixmap, sel_rect)
            
            # Draw a border around it
            pen = QPen(QColor(0, 150, 255), 2)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(sel_rect)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.start_point = event.pos()
            self.end_point = self.start_point
            self.is_selecting = True
            self.update()
        elif event.button() == Qt.MouseButton.RightButton:
            # Right click cancels
            self.cancel_capture()

    def mouseMoveEvent(self, event):
        if self.is_selecting:
            self.end_point = event.pos()
            self.update()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.is_selecting:
            self.end_point = event.pos()
            self.is_selecting = False
            self.finish_capture()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.cancel_capture()

    def finish_capture(self):
        # Calculate selected rect
        sel_rect = QRect(self.start_point, self.end_point).normalized()
        
        # Hide immediately so dialogs appear over the normal desktop!
        self.hide()
        QApplication.processEvents()
        
        if sel_rect.width() > 0 and sel_rect.height() > 0:
            # Crop the pixmap
            cropped = self.original_pixmap.copy(sel_rect)
            self.capture_finished.emit(cropped, sel_rect)
        else:
            self.cancel_capture()
            return
            
        self.close()

    def cancel_capture(self):
        self.hide()
        self.capture_cancelled.emit()
        self.close()
