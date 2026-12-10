"""Image preview with crop and drawing gestures in image coordinates."""

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QImage, QPainter, QPainterPath, QPen, QPixmap, QTransform
from PySide6.QtWidgets import (
    QGraphicsItem, QGraphicsPathItem, QGraphicsPixmapItem, QGraphicsRectItem,
    QGraphicsScene, QGraphicsView,
)

from PIL import Image


class EditorCanvas(QGraphicsView):
    cropped = Signal(tuple)
    stroked = Signal(list)
    text_position = Signal(tuple)

    def __init__(self) -> None:
        super().__init__()
        self.setScene(QGraphicsScene(self))
        self._pixmap = self.scene().addPixmap(QPixmap())
        self._pixmap.setTransformationMode(Qt.SmoothTransformation)
        self._guides = self.scene().addRect(QRectF(), QPen(Qt.NoPen))
        self._guides.setFlag(QGraphicsItem.ItemClipsChildrenToShape)
        self._text = QGraphicsPixmapItem(self._guides)
        self._text.setTransformationMode(Qt.SmoothTransformation)
        outline = QPen(QColor("#48C9FF"), 2, Qt.DashLine)
        outline.setCosmetic(True)
        self._text_outline = QGraphicsRectItem(self._text)
        self._text_outline.setPen(outline)
        self._text.hide()
        self._text_anchor: tuple[int, int] | None = None
        self._text_drag_offset: QPointF | None = None
        pattern = QPixmap(20, 20)
        pattern.fill(QColor("#D0D4DA"))
        painter = QPainter(pattern)
        painter.fillRect(0, 0, 10, 10, QColor("#A8ADB5"))
        painter.fillRect(10, 10, 10, 10, QColor("#A8ADB5"))
        painter.end()
        self._checkers = QBrush(pattern)
        self._overlay = None
        self._stroke_path: QPainterPath | None = None
        self._points: list[tuple[int, int]] = []
        self._pan_position: QPoint | None = None
        self._mode = "pan"
        self._size = 16
        self._color = QColor("#FFFFFF")
        self._fit = True
        self.setRenderHint(QPainter.SmoothPixmapTransform)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.AnchorViewCenter)
        self.set_tool("pan", self._size, self._color)

    def set_image(self, image: Image.Image) -> None:
        preview = image
        if max(image.size) > 1600:
            preview = image.copy()
            preview.thumbnail((1600, 1600), Image.Resampling.LANCZOS)
        data = preview.tobytes()
        pixels = QImage(data, preview.width, preview.height, preview.width * 4, QImage.Format_RGBA8888)
        self._pixmap.setPixmap(QPixmap.fromImage(pixels))
        self._pixmap.setTransform(QTransform.fromScale(
            image.width / preview.width, image.height / preview.height
        ))
        rect = QRectF(0, 0, image.width, image.height)
        if rect != self._guides.rect():
            self.setSceneRect(rect)
            self._guides.setRect(rect)
            if self._text_anchor is not None:
                self.set_text_position(self._text_anchor)
            self.fit_image()

    def discard(self) -> None:
        self._clear_gesture()
        self.clear_text()
        self._pixmap.setPixmap(QPixmap())

    def fit_image(self) -> None:
        if not self.sceneRect().isEmpty():
            self._fit = True
            self.resetTransform()
            self.fitInView(self.sceneRect(), Qt.KeepAspectRatio)

    def set_tool(self, mode: str, size: int, color: QColor) -> None:
        self._clear_gesture()
        self._mode, self._size, self._color = mode, size, color
        self._text.setVisible(mode == "text" and not self._text.pixmap().isNull())
        self.setDragMode(QGraphicsView.ScrollHandDrag if mode == "pan" else QGraphicsView.NoDrag)
        self.viewport().setMouseTracking(mode == "text")
        if mode != "pan":
            self.viewport().setCursor(Qt.CrossCursor)

    def _clear_gesture(self) -> None:
        self._points.clear()
        self._pan_position = None
        self._stroke_path = None
        self._text_drag_offset = None
        if self._overlay is not None:
            self.scene().removeItem(self._overlay)
            self._overlay = None

    def set_text_preview(self, image: Image.Image | None) -> None:
        if image is None:
            self._text.setPixmap(QPixmap())
            self._text.hide()
            return
        data = image.tobytes()
        pixels = QImage(data, image.width, image.height, image.width * 4, QImage.Format_RGBA8888)
        self._text.setPixmap(QPixmap.fromImage(pixels))
        self._text_outline.setRect(self._text.boundingRect())
        anchor = self._text_anchor
        if anchor is None:
            center = self.sceneRect().center()
            anchor = (round(center.x() - image.width / 2), round(center.y() - image.height / 2))
        self.set_text_position(anchor)
        self._text.setVisible(self._mode == "text")

    @property
    def text_anchor(self) -> tuple[int, int] | None:
        return self._text_anchor

    def set_text_position(self, position: tuple[int, int]) -> None:
        x, y = position
        bounds = self.sceneRect()
        preview = self._text.boundingRect()
        visible_x = min(12, int(preview.width()), int(bounds.width()))
        visible_y = min(12, int(preview.height()), int(bounds.height()))
        x = min(max(x, visible_x - int(preview.width())), int(bounds.width()) - max(1, visible_x))
        y = min(max(y, visible_y - int(preview.height())), int(bounds.height()) - max(1, visible_y))
        self._text_anchor = (x, y)
        self._text.setPos(x, y)

    def clear_text(self) -> None:
        self._text_anchor = None
        self._text_drag_offset = None
        self.set_text_preview(None)

    def _move_text(self, event) -> None:
        position = self.mapToScene(event.position().toPoint()) - self._text_drag_offset
        self.set_text_position((round(position.x()), round(position.y())))

    def _over_text(self, position: QPointF) -> bool:
        return (
            self._text.isVisible()
            and self.sceneRect().contains(position)
            and self._text.boundingRect().contains(self._text.mapFromScene(position))
        )

    def _point(self, event, *, clamp: bool = False) -> tuple[int, int] | None:
        position = self.mapToScene(event.position().toPoint())
        rect = self.sceneRect()
        if rect.isEmpty() or (not clamp and not rect.contains(position)):
            return None
        crop = self._mode == "crop"
        return (
            max(0, min(round(position.x()), int(rect.width()) - (not crop))),
            max(0, min(round(position.y()), int(rect.height()) - (not crop))),
        )

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MiddleButton:
            self._clear_gesture()
            self._pan_position = event.position().toPoint()
            self.viewport().setCursor(Qt.ClosedHandCursor)
            event.accept()
            return
        if self._pan_position is not None:
            event.accept()
            return
        if self._mode == "pan" or event.button() != Qt.LeftButton:
            super().mousePressEvent(event)
            return
        if self._mode == "text":
            position = self.mapToScene(event.position().toPoint())
            if self._over_text(position):
                self._text_drag_offset = position - self._text.pos()
                self.viewport().setCursor(Qt.ClosedHandCursor)
                event.accept()
                return
        point = self._point(event)
        if point is not None:
            self._points = [point]
            if self._mode == "crop":
                pen = QPen(QColor("#48C9FF"), 2, Qt.DashLine)
                pen.setCosmetic(True)
                self._overlay = self.scene().addRect(QRectF(), pen)
            elif self._mode in ("brush", "eraser"):
                erasing = self._mode == "eraser"
                color = QColor(255, 255, 255, 155) if erasing else self._color
                pen = QPen(color, self._size, Qt.DashLine if erasing else Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
                self._stroke_path = QPainterPath(QPointF(*point))
                self._overlay = QGraphicsPathItem(self._guides)
                self._overlay.setPen(pen)
        event.accept()

    def mouseMoveEvent(self, event) -> None:
        if self._pan_position is not None:
            self._pan_to(event.position().toPoint())
            event.accept()
            return
        if self._text_drag_offset is not None:
            self._move_text(event)
            event.accept()
            return
        if not self._points:
            if self._mode == "text":
                position = self.mapToScene(event.position().toPoint())
                self.viewport().setCursor(Qt.OpenHandCursor if self._over_text(position) else Qt.CrossCursor)
            super().mouseMoveEvent(event)
            return
        point = self._point(event, clamp=True)
        if point is not None and self._overlay is not None:
            if self._mode == "crop":
                self._overlay.setRect(QRectF(QPointF(*self._points[0]), QPointF(*point)).normalized())
            elif self._stroke_path is not None and point != self._points[-1]:
                self._points.append(point)
                self._stroke_path.lineTo(QPointF(*point))
                self._overlay.setPath(self._stroke_path)
        event.accept()

    def mouseReleaseEvent(self, event) -> None:
        if self._pan_position is not None:
            if event.button() == Qt.MiddleButton:
                self._pan_to(event.position().toPoint())
                self._pan_position = None
                position = self.mapToScene(event.position().toPoint())
                if self._mode == "pan":
                    self.viewport().setCursor(Qt.OpenHandCursor)
                elif self._over_text(position):
                    self.viewport().setCursor(Qt.OpenHandCursor)
                else:
                    self.viewport().setCursor(Qt.CrossCursor)
            event.accept()
            return
        if self._text_drag_offset is not None and event.button() == Qt.LeftButton:
            self._move_text(event)
            self._text_drag_offset = None
            self.viewport().setCursor(Qt.OpenHandCursor)
            event.accept()
            return
        if not self._points or event.button() != Qt.LeftButton:
            super().mouseReleaseEvent(event)
            return
        point = self._point(event, clamp=True)
        points = self._points.copy()
        self._clear_gesture()
        event.accept()
        if point is None:
            return
        if self._mode == "crop":
            rect = QRectF(QPointF(*points[0]), QPointF(*point)).normalized()
            if rect.width() >= 1 and rect.height() >= 1:
                self.cropped.emit((int(rect.left()), int(rect.top()), int(rect.right()), int(rect.bottom())))
        elif self._mode == "text":
            self.text_position.emit(points[0])
        else:
            if point != points[-1]:
                points.append(point)
            self.stroked.emit(points)

    def _pan_to(self, position: QPoint) -> None:
        delta = position - self._pan_position
        self._pan_position = position
        for bar, movement in (
            (self.horizontalScrollBar(), delta.x()),
            (self.verticalScrollBar(), delta.y()),
        ):
            bar.setValue(bar.value() - movement)

    def wheelEvent(self, event) -> None:
        delta = event.angleDelta().y()
        if delta:
            factor = 1.15 if delta > 0 else 1 / 1.15
            scale = self.transform().m11() * factor
            if 0.005 <= scale <= 24:
                self._fit = False
                self.scale(factor, factor)
        event.accept()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self._fit:
            self.fit_image()

    def drawBackground(self, painter: QPainter, rect: QRectF) -> None:
        super().drawBackground(painter, rect)
        if not self._pixmap.pixmap().isNull():
            painter.fillRect(rect.intersected(self.sceneRect()), self._checkers)
