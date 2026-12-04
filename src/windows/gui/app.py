"""Verified inputs, masking previews and capture-scoped clipboard output."""
import sys
sys.dont_write_bytecode = True

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from functools import partial
import math
from pathlib import Path

import numpy as np
from PySide6.QtCore import QObject, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QKeySequence, QPainterPath, QPen, QPixmap, QPolygonF, QShortcut, QTextOption
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox,
    QFileDialog, QGraphicsScene, QGraphicsView, QHBoxLayout, QLabel, QMainWindow, QMessageBox,
    QPushButton, QSplitter, QStackedWidget, QTabWidget, QTextEdit, QTreeWidget, QTreeWidgetItem,
    QVBoxLayout, QWidget)

import core
from fresh_controller import FreshController
from fresh_protocol import ProtocolError
from capture_ui import CaptureFlow
from capture_notice import CaptureNotice
from compact_waiting import CompactWaiting
from flow_view import FlowState, FlowView, WindowPages
from win_clipboard import ClipboardError, current_sequence, publish_rgb, verify_current


PNG_INPUT_ERRORS = {
    'transparent_image': '투명하거나 반투명한 픽셀이 있는 PNG는 지원하지 않습니다. 모든 픽셀이 불투명한 RGB·RGBA PNG를 여세요. 현재 입력은 복사할 수 없습니다.',
    'unsupported_format': '지원하지 않는 이미지 형식입니다. 8비트 불투명 RGB·RGBA PNG만 지원하며 팔레트·회색조·16비트·tRNS·애니메이션·회전 방향은 지원하지 않습니다. 현재 입력은 복사할 수 없습니다.',
}

CAPTURE_NOTICES = {
    'masked': '가린 이미지 복사됨 · Ctrl+V로 붙여넣으세요.',
    'original': '후보 0개 · 이번 캡처 원본 복사됨 · Ctrl+V로 붙여넣으세요.',
    'review': '위치 검토 필요 · 앱에서 넓은 대체 영역 확인을 눌러 주세요.',
    'review_unresolved': '가리지 못한 구간이 있어요 · 앱에서 가리지 못한 구간 확인을 눌러 주세요.',
    'analysis_failed': '캡처 분석 실패 · 앱에서 같은 입력을 재시도하거나 영역을 다시 잡으세요.',
    'result_failed': '캡처 결과 확인 실패 · 앱에서 입력을 다시 열거나 영역을 다시 잡으세요.',
    'publish_failed': '복사 완료를 확인하지 못했습니다 · 앱에서 이 이미지 복사를 다시 시도하세요.',
    'superseded': '다른 내용을 복사하여 자동 복사를 중지했습니다 · 앱에서 현재 결과를 복사할 수 있습니다.',
}


@dataclass(frozen=True)
class CaptureCopyIntent:
    generation: int
    intent: int
    revision: int
    mode: str
    sequence: int


def qimage(rgb):
    a = np.ascontiguousarray(rgb)
    h, w, _ = a.shape
    # copy() detaches Qt ownership before the numpy buffer leaves scope.
    return QImage(a.data, w, h, a.strides[0], QImage.Format.Format_RGB888).copy()


def mask_image(mask, color):
    a = np.zeros((*mask.shape, 4), dtype=np.uint8)
    a[mask] = color
    return QImage(a.data, a.shape[1], a.shape[0], a.strides[0], QImage.Format.Format_RGBA8888).copy()


def checked_pixmap(image, width, height):
    pixmap = QPixmap.fromImage(image)
    if (image.isNull() or pixmap.isNull() or image.width() != width or image.height() != height
            or pixmap.width() != width or pixmap.height() != height):
        raise core.BoundaryError('PREVIEW_INVALID')
    return pixmap


class ImageView(QGraphicsView):
    hit = Signal(list)
    scale_changed = Signal(float)

    def __init__(self):
        super().__init__()
        self.setScene(QGraphicsScene(self))
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName('이미지: 휠 확대 축소, 드래그 이동, 클릭 후보 찾기')
        self.paths = {}
        self.items_by_id = {}
        self.press_position = None
        self.navigation_revision = 0
        self.setBackgroundBrush(QColor('#dedede'))

    def display(self, rgb, candidates=(), plan=None, reset=False):
        pixmap = checked_pixmap(qimage(rgb), rgb.shape[1], rgb.shape[0])
        transform = self.transform()
        scroll_x, scroll_y = self.horizontalScrollBar().value(), self.verticalScrollBar().value()
        self.scene().clear()
        self.paths, self.items_by_id = {}, {}
        self.scene().addPixmap(pixmap).setTransformationMode(Qt.TransformationMode.SmoothTransformation)
        self.scene().setSceneRect(0, 0, rgb.shape[1], rgb.shape[0])
        if plan:
            self.scene().addPixmap(checked_pixmap(mask_image(plan.union, (20, 20, 20, 125)), rgb.shape[1], rgb.shape[0])).setZValue(1)
            coarse = np.zeros(plan.union.shape, bool)
            for s in plan.fallback_segments:
                c = next(c for c in candidates if c['id'] == s['candidate_id'])
                segment = c['segment_results'][s['segment_index']]
                coarse |= core.api.support.raster(segment['coarse_polygons'], (rgb.shape[1], rgb.shape[0]))
            self.scene().addPixmap(checked_pixmap(mask_image(coarse, (240, 140, 0, 115)), rgb.shape[1], rgb.shape[0])).setZValue(2)
        for c in candidates:
            path = QPainterPath()
            # Saved original-coordinate outlines only. Never infer character-width boxes.
            for s in c['segment_results']:
                for polygon in s['coarse_polygons'] or s['detail_polygons']:
                    poly = QPolygonF([QPointF(float(x), float(y)) for x, y in polygon])
                    part = QPainterPath()
                    part.addPolygon(poly)
                    part.closeSubpath()
                    path = path.united(part)
            self.paths[c['id']] = path
            pen = QPen(QColor('#007db6'), 1.5, Qt.PenStyle.DashLine)
            pen.setCosmetic(True)
            item = self.scene().addPath(path, pen)
            item.setZValue(3)
            self.items_by_id[c['id']] = item
        if reset:
            self.fit(initial=True)
        else:
            self.setTransform(transform)
            self.horizontalScrollBar().setValue(scroll_x)
            self.verticalScrollBar().setValue(scroll_y)
            self.scale_changed.emit(self.transform().m11())

    def fit(self, *, initial=False):
        if not self.sceneRect().isEmpty():
            if not initial:
                self.navigation_revision += 1
            self.fitInView(self.sceneRect(), Qt.AspectRatioMode.KeepAspectRatio)
            if initial and self.transform().m11() > 1:
                self.resetTransform()
                self.centerOn(self.sceneRect().center())
            self.scale_changed.emit(self.transform().m11())

    def clear(self):
        self.scene().clear()
        self.paths, self.items_by_id = {}, {}

    def zoom(self, factor):
        target = self.transform().m11() * factor
        if .08 <= target <= 12:
            self.navigation_revision += 1
            self.scale(factor, factor)
            self.scale_changed.emit(self.transform().m11())

    def wheelEvent(self, event):
        self.zoom(1.2 if event.angleDelta().y() > 0 else 1 / 1.2)
        event.accept()

    def mousePressEvent(self, event):
        self.press_position = event.position()
        super().mousePressEvent(event)

    def ids_at(self, point):
        return [cid for cid, path in self.paths.items() if path.contains(point)]

    def mouseReleaseEvent(self, event):
        super().mouseReleaseEvent(event)
        if self.press_position is not None and (event.position() - self.press_position).manhattanLength() >= 4:
            self.navigation_revision += 1
        if self.press_position is not None and (event.position() - self.press_position).manhattanLength() < 4:
            self.hit.emit(self.ids_at(self.mapToScene(event.position().toPoint())))

    def locate(self, cid):
        for key, item in self.items_by_id.items():
            pen = QPen(QColor('#d000a0' if key == cid else '#007db6'), 3 if key == cid else 1.5,
                       Qt.PenStyle.SolidLine if key == cid else Qt.PenStyle.DashLine)
            pen.setCosmetic(True)
            item.setPen(pen)
        path = self.paths.get(cid)
        if path and not path.isEmpty():
            self.navigation_revision += 1
            self.centerOn(path.boundingRect().center())


class Bridge(QObject):
    done = Signal(str, object, object, object)


class Window(QMainWindow):
    def __init__(self, *, analysis_mode='resident-ner'):
        super().__init__()
        self.setWindowTitle('가림캡처')
        self.review_title = self.windowTitle()
        self.review_geometry = None
        self.review_maximized = False
        self.waiting_enabled, self.waiting_mode = True, 'auto'
        self.session = core.Session()
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix='gui-local')
        self.futures = set()
        self.bridge = Bridge()
        self.bridge.done.connect(self.completed)
        self.fresh = FreshController(lambda kind, generation, value:
                                     self.bridge.done.emit(kind, generation, value, None),
                                     analysis_mode=analysis_mode)
        self.input_dialog_open = False
        self.capture = CaptureFlow(self)
        self.capture.finished.connect(self.capture_finished)
        self.capture_notice = CaptureNotice(self)
        self.copy_attempt = 0
        self.intent = 0
        self.render_pending = None
        self.plan_pending = None
        self.plan_request = None
        self.plan_timer = QTimer(self)
        self.plan_timer.setSingleShot(True)
        self.plan_timer.timeout.connect(self.dispatch_plan)
        self.auto_prepare_token = None
        self.review_token = None
        self.unresolved_review_token = None
        self.capture_copy_context = None
        self.capture_copy_intent = None
        self.deferred_capture_notice = None
        self.render_capture_intent = None
        self.result_view_generation = None
        self.initial_fit_pending = {}
        self.busy_render = False
        self.preparing = False
        self.input_kind = 'file'
        self.input_basename = None
        self.input_info = None
        self.fresh_image = False
        self.fresh_timing = None
        self.last_error = None
        self.analysis_stage = None
        self.load_pending = None
        self.publication_state = 'idle'
        self.publication_error = None
        self.cancel_waiting = False
        self.cleanup_reported = False
        self.closing = False
        self.receipt = None
        self.busy_copy = False
        self.updating = False
        self.root = QWidget()
        self.pages = WindowPages(self)
        self.compact = CompactWaiting(self)
        self.setWindowIcon(self.compact.windowIcon())
        self.pages.addWidget(self.compact)
        self.pages.addWidget(self.root)
        self.setCentralWidget(self.pages)
        self.compact.capture_requested.connect(self.start_capture)
        self.compact.file_requested.connect(self.choose_file)
        self.compact.enabled_changed.connect(self.waiting_enabled_changed)
        self.compact.mode_changed.connect(self.waiting_mode_changed)
        self.compact.expanded_changed.connect(self.waiting_expanded_changed)
        self.capture_shortcut = QShortcut(QKeySequence('Alt+C'), self)
        self.capture_shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
        self.capture_shortcut.activated.connect(self.start_capture)
        self.input_button = QPushButton('입력으로')
        self.input_button.clicked.connect(self.show_waiting)
        self.capture_button = QPushButton('영역 캡처 (Alt+C)')
        self.capture_button.clicked.connect(self.start_capture)
        self.file_button = QPushButton('PNG 이미지 열기 (&O)')
        self.file_button.clicked.connect(self.choose_file)
        self.retry_button = QPushButton('같은 입력 재시도 (&R)')
        self.retry_button.clicked.connect(self.retry_analysis)
        self.cancel_button = QPushButton('분석 취소')
        self.cancel_button.clicked.connect(self.cancel_analysis)
        self.open_button = QPushButton('합성 저장본')
        self.open_button.clicked.connect(self.choose_input)
        self.input_label = QLabel('캡처하거나 불투명 RGB·RGBA PNG를 여세요.')
        self.masking_on = QCheckBox('마스킹 ON (&S)')
        self.masking_on.setChecked(True)
        self.masking_on.toggled.connect(self.masking_changed)
        self.mode_combo = QComboBox()
        self.mode_combo.setAccessibleName('마스킹 승인 모드')
        for label, mode in [('완전 자동', 'auto'), ('개별 승인', 'individual')]:
            self.mode_combo.addItem(label, mode)
        self.mode_combo.currentIndexChanged.connect(self.mode_changed)
        self.all_button = QPushButton('전체 선택 (&A)')
        self.none_button = QPushButton('전체 해제 (&N)')
        self.all_button.clicked.connect(lambda: self.select_all(True))
        self.none_button.clicked.connect(lambda: self.select_all(False))
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(['가림 / 유형', '원문', '위치 상태'])
        self.tree.setColumnWidth(0, 145)
        self.tree.setColumnWidth(1, 145)
        self.tree.setAccessibleName('후보 목록: Space로 가림 선택 변경')
        self.tree.itemChanged.connect(self.selection_changed)
        self.tree.currentItemChanged.connect(self.locate_item)
        self.fallback = QCheckBox('불확실 위치의 넓은 대체 영역 사용 (&F)')
        self.fallback.setChecked(True)
        self.fallback.toggled.connect(self.options_changed)
        self.details = QTextEdit()
        self.details.setReadOnly(True)
        self.details.setMaximumHeight(160)
        self.details.setAccessibleName('선택 및 구간 적용 상세')
        self.zoom_buttons = []
        for label, func in [('확대 (+)', lambda: self.active_view().zoom(1.25)),
                            ('축소 (−)', lambda: self.active_view().zoom(.8)),
                            ('화면 맞춤', lambda: self.active_view().fit()),
                            ('100%', self.actual_size)]:
            b = QPushButton(label)
            b.clicked.connect(func)
            self.zoom_buttons.append(b)
        self.tabs = QTabWidget()
        self.source_view, self.result_view = ImageView(), ImageView()
        self.source_view.hit.connect(self.image_hit)
        self.tabs.addTab(self.source_view, '선택 · 예상 영역')
        self.tabs.addTab(self.result_view, '현재 결과 없음')
        self.tabs.currentChanged.connect(self.schedule_initial_fit)
        self.legend = QLabel('파란 점선: 후보 위치 · 회색: 선택 마스크 합집합 · 주황: 넓은 대체 영역\n'
                        '이미지 클릭은 후보를 찾습니다. 겹친 후보는 목록에서 구분합니다. 드래그로 이동합니다.\n'
                        '해제한 후보와 겹친 픽셀도 다른 선택 후보의 마스크에 포함될 수 있습니다.')
        self.legend.setWordWrap(True)
        self.status = QLabel('새 캡처는 ON·완전 자동의 정상 처리 후 복사합니다. 정상 후보 0개면 이번 원본이 복사됩니다. 파일·OFF 원본은 복사 버튼을 사용하세요.')
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.prepare_button = QPushButton('가림 결과 보기')
        self.prepare_button.clicked.connect(self.preview_action)
        self.copy_button = QPushButton('복사 (&M)')
        self.copy_button.setMinimumHeight(38)
        self.copy_button.clicked.connect(self.copy_action)
        self.flow = FlowView(self)
        self.refresh_enabled()
        self.clipboard_timer = QTimer(self)
        self.clipboard_timer.timeout.connect(self.check_clipboard)
        self.clipboard_timer.start(1200)
        self.show_waiting()

    @property
    def is_waiting(self):
        return self.pages.currentWidget() is self.compact

    def waiting_expanded_changed(self, expanded):
        if self.is_waiting:
            if self.isMaximized() or self.isFullScreen():
                self.showNormal()
            self.pages.updateGeometry()
            self.resize(448, 308 if expanded else 182)
            self.fit_to_available()

    def fit_to_available(self, area=None):
        if self.isMaximized() or self.isFullScreen():
            return
        area = self.screen().availableGeometry() if area is None else area
        frame = self.frameGeometry()
        extra_w, extra_h = frame.width() - self.width(), frame.height() - self.height()
        self.resize(min(self.width(), max(1, area.width() - extra_w)),
                    min(self.height(), max(1, area.height() - extra_h)))
        frame = self.frameGeometry()
        left = max(area.left(), min(frame.left(), area.right() + 1 - frame.width()))
        top = max(area.top(), min(frame.top(), area.bottom() + 1 - frame.height()))
        self.move(left, top)

    def waiting_enabled_changed(self, enabled):
        if self.is_waiting:
            self.waiting_enabled = bool(enabled)
            self.cancel_capture_copy()
            self.compact.set_settings(self.waiting_enabled, self.waiting_mode)

    def waiting_mode_changed(self, mode):
        if mode not in {'auto', 'individual'}:
            raise core.BoundaryError('MODE_INVALID')
        if self.is_waiting:
            self.waiting_mode = mode
            self.cancel_capture_copy()
            self.compact.set_settings(self.waiting_enabled, self.waiting_mode)

    def show_waiting(self):
        if not self.is_waiting:
            self.review_maximized = self.isMaximized()
            self.review_geometry = self.normalGeometry() if self.review_maximized else self.geometry()
            self.waiting_enabled, self.waiting_mode = self.session.enabled, self.session.mode
        if self.isMaximized() or self.isFullScreen():
            self.showNormal()
        self.cancel_capture_copy()
        self.pages.setCurrentWidget(self.compact)
        self.compact.set_settings(self.waiting_enabled, self.waiting_mode)
        self.compact.set_expanded(False)
        self.pages.updateGeometry()
        self.statusBar().hide()
        self.setWindowTitle('가림캡처')
        self.resize(448, 182)
        if self.review_geometry is None:
            frame = self.frameGeometry()
            frame.moveCenter(self.screen().availableGeometry().center())
            self.move(frame.topLeft())
        self.fit_to_available()
        self.refresh_enabled()

    def show_review(self):
        if self.is_waiting:
            area = self.screen().availableGeometry()
            center = self.frameGeometry().center()
            self.pages.setCurrentWidget(self.root)
            self.compact.set_expanded(False)
            self.pages.updateGeometry()
            self.setWindowTitle(self.review_title)
            if self.review_geometry is not None:
                self.setGeometry(self.review_geometry)
            else:
                self.resize(1040, 660)
                frame = self.frameGeometry()
                frame.moveCenter(center)
                self.move(frame.topLeft())
            self.statusBar().show()
            self.fit_to_available(area)
            if self.review_maximized:
                self.showMaximized()

    def activate_input_settings(self):
        if not self.is_waiting:
            return
        # Waiting controls configure the next input, never reanalyse a hidden
        # previous image. Core changes below have no worker/output side effects.
        s = self.session
        s.set_enabled(True)
        s.set_mode(self.waiting_mode)
        s.set_enabled(self.waiting_enabled)
        for control, value in ((self.masking_on, s.enabled), (self.mode_combo, s.mode)):
            blocked = control.blockSignals(True)
            if control is self.masking_on:
                control.setChecked(value)
            else:
                control.setCurrentIndex(control.findData(value))
            control.blockSignals(blocked)

    def active_view(self):
        return self.source_view if self.tabs.currentIndex() == 0 else self.result_view

    def actual_size(self):
        view = self.active_view()
        view.navigation_revision += 1
        view.resetTransform()
        view.scale_changed.emit(view.transform().m11())

    def request_initial_fit(self, view):
        self.initial_fit_pending[view] = self.session.generation, view.navigation_revision
        self.schedule_initial_fit()

    def schedule_initial_fit(self, *_):
        QTimer.singleShot(0, self.finish_initial_fit)

    def finish_initial_fit(self):
        if self.closing or self.is_waiting or self.flow.state is None or self.flow.state.page != 'result':
            return
        view = self.active_view()
        pending = self.initial_fit_pending.get(view)
        if pending is None:
            return
        generation, navigation = pending
        if generation != self.session.generation or navigation != view.navigation_revision:
            self.initial_fit_pending.pop(view, None)
            return
        if view is self.result_view and (self.session.result is None or self.result_view_generation != generation):
            return
        self.initial_fit_pending.pop(view, None)
        view.fit(initial=True)

    def refresh_enabled(self):
        s = self.session
        if s.enabled and s.presentation_error and not s.input_blocked and not self.fresh.blocked and not self.fresh.cleanup_error:
            self.status.setText('유형 표시 실패 [' + s.presentation_error + ']. 현재 가림 결과를 폐기했습니다. 입력을 다시 열거나 마스킹 OFF에서 원본을 복사할 수 있습니다.')
        loaded = s.enabled and s.doc is not None
        choosing = self.input_dialog_open or self.capture.active
        self.capture_button.setText('영역 다시 잡기 (Alt+C)' if s.input is not None or self.fresh_image else '영역 캡처 (Alt+C)')
        self.capture_button.setEnabled(not choosing and self.capture.quiet and not self.closing)
        self.file_button.setEnabled(not choosing and not self.closing)
        self.open_button.setEnabled(not choosing and not self.closing)
        self.masking_on.setEnabled(not self.closing)
        self.mode_combo.setEnabled(s.enabled and not self.closing)
        self.masking_on.setText('마스킹 ON (&S)' if s.enabled else '마스킹 OFF (&S)')
        editable = loaded and s.mode == 'individual' and not self.closing
        self.tree.setEnabled(loaded and not self.closing)
        self.all_button.setEnabled(editable)
        self.none_button.setEnabled(editable)
        self.fallback.setEnabled(loaded and not self.closing)
        self.compact.capture_button.setEnabled(not choosing and self.capture.quiet and not self.closing)
        self.compact.file_button.setEnabled(not choosing and not self.closing)
        self.compact.settings_button.setEnabled(not choosing and not self.closing)
        self.capture_shortcut.setEnabled(not choosing and self.capture.quiet and not self.closing)
        safe = (not self.closing and not choosing and not self.fresh.active
                and not self.fresh.blocked and not self.fresh.cleanup_error and not s.input_blocked)
        if not s.enabled:
            safe = safe and self.original_allowed()
        else:
            safe = safe and loaded and not core.upstream_issues(s.doc.analysis) and bool(s.preparation_token())
        ready = s.result is not None and s.result_token == s.output_token()
        can_prepare = bool(safe and s.preparation_token() and not self.busy_render and not self.preparing)
        awaiting_review = self.review_token is not None and self.review_token == s.preparation_token()
        unresolved_review = bool(s.plan is not None and s.plan.unresolved and s.incomplete_confirmed != s.plan.token)
        awaiting_review = awaiting_review or unresolved_review
        self.prepare_button.setVisible(s.enabled and not ready and (s.mode != 'individual' or awaiting_review))
        self.prepare_button.setText(('확인 후 미리보기' if self.unresolved_review_token == s.plan.token
                                     else '가리지 못한 구간 확인') if unresolved_review else
                                    '넓은 대체 영역 확인' if s.plan is not None and s.plan.fallback_segments
                                    and s.fallback_confirmed != s.plan.token else '가림 결과 보기')
        self.prepare_button.setEnabled(can_prepare)
        self.copy_button.setEnabled(bool(safe and not self.busy_copy and not self.busy_render and not self.preparing and ready))
        preparing_image = not ready and bool(self.busy_render or self.preparing or self.plan_pending is not None
                                             or self.fresh.active or s.analysis_state == 'running')
        self.copy_button.setText('이미지 준비 중' if preparing_image else
                                 '원본 복사 (가림 없음) (&M)' if not self.has_applied_mask()
                                 else '이 이미지 다시 복사 (&M)' if self.receipt else '이 이미지 복사 (&M)')
        self.copy_button.setVisible(not (awaiting_review and not ready))
        self.retry_button.setEnabled(s.enabled and self.fresh_image and self.fresh.has_snapshot and not self.closing
                                     and not choosing and not s.input_blocked
                                     and not self.fresh.blocked and not self.fresh.cleanup_error)
        self.cancel_button.setEnabled(s.enabled and self.fresh_image and self.fresh.active and not self.closing and not choosing)
        for button in (self.input_button, self.capture_button, self.file_button, self.retry_button,
                       self.cancel_button, self.prepare_button, self.copy_button,
                       self.all_button, self.none_button):
            button.setAccessibleName(button.text().replace('&', ''))
        self.flow.update_state(self.flow_state())
        if self.flow.state.page == 'result' and self.active_view() in self.initial_fit_pending:
            self.schedule_initial_fit()

    def flow_state(self):
        """Present verified session/operation flags without parsing UI messages."""
        s, p = self.session, self.session.plan
        source_name = {'capture': '화면 캡처', 'file': 'PNG 파일', 'saved': '합성 저장본'}[self.input_kind]
        source = self.input_basename if self.input_kind == 'file' and self.input_basename else source_name
        if s.input is not None:
            source += f' · {s.input.width} × {s.input.height} 픽셀'
        mode = '마스킹 OFF · 원본' if not s.enabled else '개별 승인' if s.mode == 'individual' else '완전 자동'
        metadata = source + ' · ' + mode
        next_step = ('원본을 확인하고 직접 복사해요.' if not s.enabled else
                     '체크한 결과를 확인한 뒤 직접 복사해요.' if s.mode == 'individual' else
                     '정상 처리 후 이번 캡처를 한 번 복사해요.' if self.auto_capture_pending() else
                     '가림 결과를 확인하고 직접 복사해요.')

        def state(page, title, **values):
            return FlowState(page=page, title=title, metadata=metadata, source=source, mode=mode,
                             next_step=next_step, **values)

        if self.closing:
            return state('progress', '작업을 정리하고 있어요', heading='처리 종료와 임시 자료 정리를 확인하고 있어요',
                         description='정리가 끝나면 창이 닫혀요.', tone='working')
        blocked = s.input_blocked or self.fresh.blocked or self.fresh.cleanup_error
        if self.fresh.blocked or self.fresh.cleanup_error:
            return state('recovery', '작업 정리를 확인하지 못했어요', heading='앱을 다시 시작해 주세요',
                         description='현재 작업의 종료나 임시 자료 정리를 확인하지 못해 복사를 잠갔어요.',
                         detail_title='다음 단계', detail_text='앱을 종료한 뒤 다시 실행해 정리 상태를 확인해 주세요.', tone='error')
        if blocked or (s.enabled and s.presentation_error):
            return state('recovery', '이미지를 준비하지 못했어요', heading='입력을 다시 열어 주세요',
                         description=PNG_INPUT_ERRORS.get(self.last_error, '현재 입력의 표시나 검증을 마치지 못해 복사를 잠갔어요.'),
                         detail_title='다음 단계', detail_text='영역을 다시 잡거나 PNG 파일을 새로 열어 주세요.', tone='error')
        if self.cancel_waiting:
            return state('progress', '분석을 취소하고 있어요', heading='현재 작업의 종료를 확인하고 있어요',
                         description='종료 후 같은 입력을 재시도하거나 새 입력을 열 수 있어요.', tone='working')
        if s.enabled and s.analysis_state == 'cancelled':
            return state('recovery', '분석이 취소됐어요', heading='아직 가림 결과를 복사하지 않았어요',
                         description='같은 입력을 다시 분석하거나 다른 영역과 파일을 선택해 주세요.',
                         detail_title='현재 입력', detail_text='취소된 분석 결과는 현재 출력에 사용하지 않아요.', tone='neutral')
        if s.enabled and (s.analysis_state == 'failed' or (s.doc is not None and core.upstream_issues(s.doc.analysis))):
            action = ('같은 입력 재시도를 누르거나 새 입력을 열어 주세요.' if self.retry_button.isEnabled()
                      else '영역을 다시 잡거나 PNG 파일을 새로 열어 주세요.')
            return state('recovery', '캡처 분석 실패' if self.input_kind == 'capture' else '이미지 분석 실패',
                         heading='가림 결과를 준비하지 못했어요', description=action,
                         detail_title='분석이 완료되지 않았어요',
                         detail_text=PNG_INPUT_ERRORS.get(self.last_error, '처리를 마치지 못해 현재 입력의 복사를 잠갔어요.'), tone='error')

        ready = s.result is not None and s.result_token == s.output_token() and s.current(s.result_token)
        busy = (self.busy_render or self.preparing or self.plan_pending is not None
                or self.fresh.active or self.load_pending == s.generation
                or s.analysis_state == 'running')
        individual = s.enabled and s.mode == 'individual' and s.doc is not None
        unresolved = p.unresolved if p is not None else []
        broad = p.fallback_segments if p is not None else []
        broad_approved = bool(broad and s.fallback_confirmed == p.token)
        needs_review = bool(p is not None and (
            unresolved and s.incomplete_confirmed != p.token
            or broad and not broad_approved))
        # Accepted individual images stay on one review layout through every
        # checkbox/plan/render update. Warnings also retain the source image.
        result_page = ready or individual or needs_review or bool(unresolved)
        if not result_page:
            if not busy and s.input is None and s.doc is None:
                return state('recovery', '입력이 필요해요', heading='캡처하거나 PNG 파일을 열어 주세요',
                             description='새 입력을 확인한 뒤 분석과 미리보기를 준비해요.', tone='neutral')
            stage_text = {
                'startup': '분석 작업을 시작하고 있어요.', 'prepare': '입력 이미지와 처리 환경을 확인하고 있어요.',
                'ocr': '글자와 위치를 확인하고 있어요.', 'ocr_ner_prepare': '글자를 읽고 이름 탐지를 준비하고 있어요.',
                'ner_prepare': '이름 탐지를 준비하고 있어요.', 'ner': '이름과 연락처 후보를 찾고 있어요.',
                'detail': '후보가 있는 글자 위치를 확인하고 있어요.', 'postprocess': '후보와 원본 위치를 연결하고 있어요.',
                'complete': '분석 작업 종료를 확인하고 있어요.', 'adoption': '현재 입력과 결과를 다시 검증하고 있어요.',
            }.get(self.analysis_stage, '현재 입력과 결과를 확인하고 있어요.')
            heading = ('원본 이미지를 확인하고 있어요' if not s.enabled else
                       '최종 가림 이미지를 준비하고 있어요' if p is not None else '글자와 위치를 확인하고 있어요')
            title = ('이번 캡처 분석 중' if self.input_kind == 'capture' else
                     '파일 분석 중' if self.input_kind == 'file' else '저장본 확인 중')
            if not s.enabled:
                title = '이번 캡처 확인 중' if self.input_kind == 'capture' else '원본 확인 중'
            if broad_approved:
                stage_text = '승인한 넓은 대체 영역을 포함해 최종 이미지를 준비하고 있어요.'
            return state('progress', title, heading=heading, description=stage_text, tone='working')

        total = len(s.doc.candidates) if s.doc is not None else None
        selected = len(s.selected)
        names = {'NAME': '이름', 'PHONE': '전화번호', 'EMAIL': '이메일', 'ACCOUNT_ID': '계정'}
        candidates = {c['id']: c for c in s.doc.candidates} if s.doc else {}

        def segments_text(rows):
            return '\n'.join(names.get(candidates.get(row['candidate_id'], {}).get('type'), '후보')
                             + ' · ' + row['segment']['text'] for row in rows)

        detail_failure = False
        if s.enabled and s.doc is not None:
            effective = s.doc.blobs.get('detail_geometry', {} if s.doc.analysis.get('arm') == 'fresh_improved'
                                        else s.doc.blobs.get('detail', {}))
            refined = s.doc.blobs.get('refined', {})
            detail_failure = (s.doc.analysis['statuses']['stages'].get('detail') != 'ok'
                              or effective.get('status') != 'ok'
                              or refined.get('source_status') != 'ok' or refined.get('detail_status') != 'ok')
        normal_zero = bool(s.enabled and s.doc is not None and total == 0 and p is not None
                           and not s.selected and not p.union.any() and not unresolved and not detail_failure
                           and s.doc.analysis['statuses'].get('status') == 'ok'
                           and s.doc.analysis['statuses'].get('state') in {'normal_no_text', 'normal_zero_candidates'})
        masked = self.has_applied_mask()
        tone = 'neutral'
        title = '가림 검토' if individual else '가림 결과'
        heading = '가릴 항목' if individual else f'후보 {selected}개를 가렸어요'
        description = (f'후보 {total}개 · {selected}개 선택' if individual else
                       '남아 있는 글자를 확인하고 공유해 주세요.')
        counts = {kind: sum(c['type'] == kind and c['id'] in s.selected for c in candidates.values()) for kind in names}
        type_counts = ' · '.join(f'{names[kind]} {count}개' for kind, count in counts.items() if count)
        detail_title, detail_text = ('선택한 후보', type_counts) if not individual and type_counts else ('', '')
        if unresolved:
            title = ('불완전한 가림 결과' if ready or s.incomplete_confirmed == p.token else '가리지 못한 구간'
                     if self.unresolved_review_token == p.token else '가림 결과 검토 필요')
            tone = 'warning'
            detail_title, detail_text = '가리지 못한 구간', segments_text(unresolved)
            if individual:
                detail_text += '\n아래 구간은 현재 결과에 남아요. 내용을 확인한 뒤 계속해 주세요.'
            else:
                heading = f'후보 {total}개 · {selected}개 선택'
                description = '선택한 후보 중 가리지 못한 구간이 있어요.'
                detail_text = ('선택한 후보: ' + type_counts + '\n' if type_counts else '') + detail_text
        elif broad:
            title = '넓은 영역을 포함한 가림 결과' if broad_approved else '가림 결과 검토 필요'
            tone = 'warning'
            detail_title = '넓은 대체 영역 승인됨' if broad_approved else '넓은 대체 영역 확인 필요'
            detail_text = segments_text(broad) + '\n주변 글자도 함께 가려질 수 있어요.'
            if not individual and type_counts:
                detail_text = '선택한 후보: ' + type_counts + '\n' + detail_text
            if not broad_approved and not individual:
                heading = f'후보 {total}개 · {selected}개 선택'
        elif not s.enabled:
            title, heading = '원본 미리보기', '가림 없이 복사돼요'
            description = '마스킹을 끈 원본이에요. 복사 전에 내용을 확인해 주세요.'
            detail_title, detail_text = '가림 없음', '검증한 원본 RGB를 그대로 복사해요.'
        elif normal_zero:
            title = '가림 검토' if individual else '이번 캡처 원본' if self.input_kind == 'capture' else '원본 미리보기'
            if not individual:
                heading = '탐지된 후보가 없어요'
                description = '분석에서 후보를 찾지 못했어요. 공유 전 남아 있는 내용을 확인해 주세요.'
            detail_title, detail_text = '후보 0개', '가림이 없는 원본 이미지예요.'
        elif total is not None and total > 0 and selected == 0:
            title = '가림 검토' if individual else '원본 미리보기'
            if not individual:
                heading, description = '선택한 가림 항목이 없어요', '원본 내용이 그대로 복사돼요.'
            detail_title, detail_text = '가림 없음', '모든 후보의 체크를 해제해 원본 내용이 그대로 복사돼요.'
        elif detail_failure or (ready and not masked):
            title, tone = '가림 결과 검토 필요', 'warning'
            detail_title, detail_text = '위치 확인이 완료되지 않았어요', '현재 결과의 남은 글자를 확인한 뒤 직접 복사해 주세요.'
            if not individual:
                heading, description = f'후보 {total}개 · {selected}개 선택', '가림이 적용되지 않았거나 위치 확인이 완료되지 않은 결과예요.'

        applied_count = sum(bool(p.masks.get(cid) is not None and p.masks[cid].any())
                            and not any(row['candidate_id'] == cid and row['state'] != 'applied' for row in p.segments)
                            for cid in s.selected) if p is not None else 0
        footer_title = ('불완전한 미리보기 · 아직 복사 안 됨' if unresolved else
                        f'{applied_count}개 가림 · 아직 복사 안 됨' if masked else '가림 없음 · 아직 복사 안 됨')
        footer_text = '현재 결과를 확인한 뒤 복사 버튼을 눌러 주세요.'
        if not ready:
            if needs_review:
                footer_title = '확인이 필요해요 · 아직 복사 안 됨'
                footer_text = self.prepare_button.text() + ' 버튼에서 구간을 확인한 뒤 미리보기를 준비해 주세요.'
            else:
                tone = 'working'
                footer_title = '미리보기 갱신 중 · 복사 잠김'
                footer_text = '최신 선택의 실제 이미지가 준비되면 복사할 수 있어요.'
        elif self.publication_state == 'publishing':
            tone = 'working'
            footer_title, footer_text = '클립보드 게시·확인 중', '검증을 마친 뒤 복사 완료를 표시해요.'
        elif self.receipt is not None:
            footer_title = ('불완전한 가림 결과 복사됨' if unresolved else
                            '원본 복사됨 · 가림 없음' if not s.enabled or selected == 0 and not normal_zero else
                            '후보 0개 · 이번 캡처 원본 복사됨' if normal_zero and self.input_kind == 'capture' else
                            '후보 0개 · 원본 복사됨' if normal_zero else '가린 이미지 복사됨')
            footer_text = 'Ctrl+V로 붙여넣으세요. 공유 전 남은 글자를 확인해 주세요.'
            if not (unresolved or broad or detail_failure):
                tone = 'success'
        elif self.publication_state == 'superseded':
            title, detail_title = '자동 복사 중지', '다른 복사물 보존'
            detail_text = '대기 중 다른 내용을 복사해 자동 게시를 중지했어요.'
            tone, footer_title = 'warning', '다른 내용을 복사하여 자동 복사 중지됨'
            footer_text = '다른 클립보드 내용은 유지했어요. 현재 이미지가 필요하면 복사 버튼을 눌러 주세요.'
        elif self.publication_state in {'failed', 'unavailable'}:
            tone, footer_title = 'warning', '복사 완료를 확인하지 못했어요'
            footer_text = '이 이미지 복사를 다시 누른 뒤 붙여넣어 주세요.'
        elif self.publication_state == 'changed':
            tone, footer_title = 'warning', '클립보드 확인이 해제됐어요'
            footer_text = '클립보드가 변경됐거나 확인할 수 없어요. 이 이미지 복사를 다시 눌러 주세요.'
        if unresolved and ready:
            footer_text = '가리지 못한 글자가 현재 이미지에 남아 있어요. ' + footer_text
        return state('result', title, heading=heading, description=description,
                     detail_title=detail_title, detail_text=detail_text, footer_title=footer_title,
                     footer_text=footer_text, tone=tone, individual=individual)

    def cancel_capture_copy(self):
        self.capture_copy_context = None
        self.capture_copy_intent = None
        self.deferred_capture_notice = None
        self.dismiss_capture_notice()

    def dismiss_capture_notice(self):
        if hasattr(self, 'capture_notice'):
            self.capture_notice.dismiss()

    def capture_stamp(self):
        s = self.session
        return s.generation, self.intent, s.revision, s.mode

    def auto_capture_pending(self):
        p = self.capture_copy_intent
        return (p is not None and p.mode == 'auto' and self.session.enabled
                and self.input_kind == 'capture'
                and (p.generation, p.intent, p.revision, p.mode) == self.capture_stamp())

    def capture_notice_pending(self):
        return (self.auto_capture_pending() or self.deferred_capture_notice == self.capture_stamp())

    def notify_capture(self, kind, stamp):
        if (stamp != self.capture_stamp() or stamp[3] != 'auto' or not self.session.enabled
                or self.input_kind != 'capture' or self.closing or self.capture.active
                or self.input_dialog_open or self.isActiveWindow()):
            return
        self.capture_notice.show_message(CAPTURE_NOTICES[kind])

    def revoke_copy(self, *, preserve_capture_intent=False):
        self.dismiss_capture_notice()
        if not preserve_capture_intent:
            self.cancel_capture_copy()
        self.copy_attempt += 1
        self.busy_copy = False
        if self.render_pending is not None and self.render_pending[2]:
            self.render_pending = None
            self.render_capture_intent = None
            self.busy_render = False

    def has_applied_mask(self):
        s = self.session
        if not s.enabled or s.plan is None or not s.selected or not s.plan.union.any():
            return False
        if s.result is not None and s.result_token == s.output_token():
            return not np.array_equal(s.result, s.doc.rgb)
        return True

    def normal_zero_capture(self):
        """Only a completed, internally consistent zero-candidate auto capture.

        Accepted document/plan and final pixel integrity checks remain mandatory
        in Session.ready_to_publish; an empty selection alone grants no output.
        """
        s, p = self.session, self.session.plan
        if (not s.enabled or s.mode != 'auto' or self.input_kind != 'capture'
                or s.input is None or s.input.kind != 'capture' or s.doc is None or p is None
                or s.analysis_state != 'complete' or s.input_blocked or s.presentation_error
                or s.doc.candidates or s.selected or p.selection['selected_ids']
                or p.union.any() or p.masks or p.segments or p.fallback_segments
                or p.unresolved or p.overlaps or p.equivalence_unavailable):
            return False
        a, blobs = s.doc.analysis, s.doc.blobs
        statuses = a.get('statuses', {})
        ocr, refined, effective = blobs.get('ocr', {}), blobs.get('refined', {}), blobs.get('detail_geometry', {})
        units = ocr.get('units')
        normal_state = (statuses.get('state') == 'normal_no_text' and units == []
                        or statuses.get('state') == 'normal_zero_candidates'
                        and isinstance(units, list) and bool(units))
        return (not core.upstream_issues(a) and a.get('arm') == 'fresh_improved'
                and statuses.get('status') == 'ok' and statuses.get('stages', {}).get('detail') == 'ok'
                and statuses.get('coordinates') == {} and statuses.get('coordinate_state') == 'normal_zero_candidates'
                and normal_state and ocr.get('status') == 'ok'
                and blobs.get('detection', {}).get('configs', {}).get('FULL') == []
                and a.get('candidate_version') == core.api.digest([])
                and refined.get('state') == 'normal_zero_candidates' and refined.get('candidates') == []
                and refined.get('source_status') == 'ok' and refined.get('detail_status') == 'ok'
                # fresh_consumer replays and verifies detail_geometry before
                # deriving aggregate/refined status. Raw detail may have been
                # repaired successfully; an absent effective result is unsafe.
                and effective.get('status') == 'ok')

    def validate_zero_capture_pixels(self, rgb):
        if not self.normal_zero_capture() or not np.array_equal(rgb, self.session.input.rgb()):
            raise core.BoundaryError('ZERO_CAPTURE_ORIGINAL_INVALID')

    def arm_capture_copy(self):
        s = self.session
        if self.capture_copy_context != (s.generation, self.intent) or not s.enabled:
            return
        try:
            sequence = current_sequence()
        except ClipboardError:
            self.cancel_capture_copy()
            if s.mode == 'auto':
                self.deferred_capture_notice = self.capture_stamp()
            return
        self.capture_copy_intent = CaptureCopyIntent(s.generation, self.intent, s.revision, s.mode, sequence)

    def capture_copy_current(self, pending):
        s = self.session
        return (pending is not None and pending == self.capture_copy_intent
                and self.capture_copy_context == (s.generation, self.intent)
                and (pending.generation, pending.intent, pending.revision, pending.mode)
                == (s.generation, self.intent, s.revision, s.mode)
                and self.input_kind == 'capture' and s.enabled and s.mode == 'auto'
                and s.input is not None and s.input.kind == 'capture')

    def original_allowed(self):
        s = self.session
        if s.enabled or s.input is None or s.input_blocked or self.fresh.blocked or self.fresh.cleanup_error:
            return False
        if self.fresh_image:
            return self.fresh.can_copy_original(s.input, s.generation, self.intent)
        return not self.fresh.active

    def sync_tree(self):
        self.updating = True
        try:
            for i in range(self.tree.topLevelItemCount()):
                item = self.tree.topLevelItem(i)
                flags = item.flags() & ~Qt.ItemFlag.ItemIsUserCheckable
                if self.session.enabled and self.session.mode == 'individual':
                    flags |= Qt.ItemFlag.ItemIsUserCheckable
                item.setFlags(flags)
                item.setCheckState(0, Qt.CheckState.Checked if item.data(0, Qt.ItemDataRole.UserRole)
                                   in self.session.selected else Qt.CheckState.Unchecked)
        finally:
            self.updating = False

    def masking_changed(self, checked):
        if self.is_waiting:
            self.waiting_enabled_changed(checked)
            return
        if not self.session.set_enabled(bool(checked)):
            return
        self.intent += 1
        self.revoke_copy()
        self.clear_result()
        if self.fresh_image:
            reusable = self.session.doc is not None and not core.upstream_issues(self.session.doc.analysis)
            if checked and not reusable:
                self.session.doc = None
                self.session.selected = []
                self.session.individual_selection = None
                self.tree.clear()
            accepted = self.fresh.set_analysis_enabled(bool(checked), self.session.generation, intent=self.intent,
                                                       reuse_analysis=reusable)
            if not accepted:
                self.session.input_blocked = True
                self.session.analysis_state = 'failed'
                self.status.setText(PNG_INPUT_ERRORS.get(self.last_error,
                    '현재 입력을 재검증할 수 없습니다. 새 입력을 열어 주세요.'))
                self.refresh_enabled()
                return
            if checked and self.session.doc is None:
                self.session.analysis_state = 'running'
        self.apply_mode()

    def mode_changed(self, index):
        if self.is_waiting:
            self.waiting_mode_changed(self.mode_combo.itemData(index))
            return
        if self.session.set_mode(self.mode_combo.itemData(index)):
            self.apply_mode()

    def apply_mode(self, *, preserve_capture_intent=False):
        self.revoke_copy(preserve_capture_intent=preserve_capture_intent)
        self.clear_result()
        self.sync_tree()
        if not self.session.enabled:
            self.prepare_original()
        elif self.session.doc is not None:
            self.schedule_plan(preserve_capture_intent=preserve_capture_intent)
        else:
            self.status.setText('분석 결과를 기다립니다. 완료되면 현재 모드를 적용합니다.')
        self.refresh_enabled()

    def prepare_original(self):
        s = self.session
        if s.input is not None and not s.input_blocked:
            try:
                s.input.validate()
                self.source_view.display(s.input.rgb(), reset=not bool(self.source_view.scene().items()))
            except Exception as ex:
                self.reject_local_result(getattr(ex, 'code', 'UI_VALIDATION_FAILED'))
                return
        self.status.setText(self.off_status())
        self.details.setPlainText('OFF에서는 검증한 원본을 복사합니다. ON으로 전환하면 완료 분석을 재사용하거나 새로 분석합니다.')
        if not self.original_allowed():
            self.status.setText(self.status.text() + ' · 입력 검증·작업 종료·정리를 확인할 때까지 복사할 수 없습니다.')
            return
        token = s.output_token()
        if token and s.result_token != token and self.render_pending is None:
            self.start_render(token, partial(core.render_original, s.input), False)

    def off_status(self):
        s = self.session
        if self.last_error in PNG_INPUT_ERRORS:
            return '마스킹 OFF · ' + PNG_INPUT_ERRORS[self.last_error]
        if self.last_error:
            return ('마스킹 OFF · ' + ('입력 유효성 확인 실패' if s.input_blocked or s.input is None else '분석 실패 이력')
                    + ' [' + self.last_error + '] · 유효한 입력만 원본 복사가 가능합니다.')
        return '마스킹 OFF · 원본 복사 · ' + ('이 입력의 분석 이력이 있습니다.'
            if s.doc is not None or s.analysis_state != 'unrequested' else '이 입력의 분석을 실행하지 않았습니다.')

    def start_capture(self):
        if self.closing or self.input_dialog_open or self.capture.active or not self.capture.quiet:
            return
        was_copying = self.busy_copy
        # Revoke even if capture fails or is cancelled. A plan token alone
        # still identifies the same previous document after Esc.
        self.revoke_copy()
        if was_copying:
            self.status.setText('진행 중이던 복사를 취소했습니다. 캡처 취소 후에는 다시 복사할 수 있습니다.')
        self.capture.start()
        self.refresh_enabled()

    def capture_finished(self, reason, payload):
        if self.closing:
            return
        if reason == 'confirmed':
            self.cancel_waiting = False
            self.fresh_image = True
            self.fresh_timing = None
            self.input_kind = 'capture'
            self.input_basename = None
            generation = self.reset_input('새 캡처 · 선택 영역 검증 중')
            if self.session.enabled and self.session.mode == 'auto':
                self.capture_copy_context = (generation, self.intent)
                self.arm_capture_copy()
            self.status.setText('확정한 영역의 입력을 검증합니다. 이전 결과는 무효화됐습니다.')
            if self.session.enabled:
                self.session.analysis_state = 'running'
            self.fresh.submit_capture(payload, generation, analyze=self.session.enabled, intent=self.intent)
        else:
            messages = dict(cancelled='캡처 취소', focus_lost='포커스를 잃어 캡처 취소',
                            screen_changed='화면 구성이 바뀌어 캡처 취소', capture_failed='화면 캡처 실패')
            # Analysis may have completed while hidden. Do not restore stale
            # status text, document, selection or preview over that completion.
            self.cancel_capture_copy()
            self.statusBar().showMessage(messages.get(reason, '캡처 종료') + ' · 현재 작업 유지 · 영역 다시 잡기 (Alt+C)', 7000)
        self.refresh_enabled()
        self.automatic_prepare()

    def choose_file(self):
        if self.capture.active or self.closing:
            return
        self.revoke_copy()
        self.input_dialog_open = True
        self.refresh_enabled()
        try:
            path, _ = QFileDialog.getOpenFileName(self, '불투명 RGB·RGBA PNG 이미지 열기', '', 'PNG 이미지 (*.png)')
            if path:
                self.open_image(path)
        finally:
            self.input_dialog_open = False
            self.refresh_enabled()
            self.automatic_prepare()

    def reset_input(self, label, *, preserve_input=False):
        self.statusBar().clearMessage()
        if not preserve_input:
            self.activate_input_settings()
        self.show_review()
        generation = self.session.begin_input(preserve_input=preserve_input)
        self.initial_fit_pending.clear()
        self.intent += 1
        self.revoke_copy()
        self.input_info = None
        self.last_error = None
        self.analysis_stage = None
        self.load_pending = None
        self.clear_result()
        self.tree.clear()
        self.source_view.clear()
        self.details.clear()
        self.input_label.setText(label)
        self.refresh_enabled()
        return generation

    def open_image(self, path):
        self.cancel_waiting = False
        self.fresh_image = True
        self.fresh_timing = None
        self.input_kind = 'file'
        self.input_basename = Path(path).name
        generation = self.reset_input('새 PNG · 입력 검증 중')
        self.status.setText('로컬 입력을 검증합니다. 이전 결과는 무효화됐습니다.')
        if self.session.enabled:
            self.session.analysis_state = 'running'
        self.fresh.submit(path, generation, analyze=self.session.enabled, intent=self.intent)
        self.refresh_enabled()

    def retry_analysis(self):
        if (not self.session.enabled or not self.fresh_image or not self.fresh.has_snapshot
                or self.input_dialog_open or self.capture.active or self.closing or self.is_waiting
                or self.session.input_blocked or self.fresh.blocked or self.fresh.cleanup_error):
            return
        generation = self.reset_input('같은 입력 스냅샷 · 재분석 대기', preserve_input=True)
        self.session.analysis_state = 'running'
        self.cancel_waiting = False
        if not self.fresh.retry(generation, intent=self.intent):
            self.session.input_blocked = True
            self.session.analysis_state = 'failed'
            self.last_error = 'retry_input_unavailable'
            self.status.setText('재시도할 입력의 소속·유효성을 확인하지 못했습니다. 새 입력을 열어 주세요.')
            self.refresh_enabled()
            return
        self.status.setText('동일한 입력 스냅샷으로 다시 분석합니다. 이전 요청 정리를 먼저 확인합니다.')
        self.refresh_enabled()

    def cancel_analysis(self):
        if not self.fresh_image or not self.fresh.active or self.closing:
            return
        self.intent += 1
        self.session.doc = None
        self.session.selected = []
        self.session.individual_selection = None
        self.session.analysis_state = 'cancelled'
        self.session.changed()
        self.revoke_copy()
        self.clear_result()
        self.tree.clear()
        self.cancel_waiting = True
        if not self.fresh.cancel(intent=self.intent):
            self.cancel_waiting = False
            self.session.input_blocked = True
            self.status.setText('현재 입력·작업 상태를 확인하지 못했습니다. 새 입력을 열어 주세요.')
            self.refresh_enabled()
            return
        self.status.setText('분석 취소 중 · 자식 프로세스가 모두 종료될 때까지 기다립니다.')
        if not self.fresh.active:
            self.cancel_waiting = False
            self.status.setText('분석 취소 완료 · 같은 입력을 재시도하거나 다른 PNG를 열 수 있습니다.')
        self.refresh_enabled()

    def fresh_completed(self, kind, generation, value):
        if self.closing:
            return
        if self.fresh.blocked or self.fresh.cleanup_error or (kind in {'fresh_error', 'fresh_cleanup_error'} and generation == 0):
            notice = self.capture_notice_pending()
            self.session.input_blocked = True
            self.session.changed()
            self.revoke_copy()
            self.clear_result()
            self.status.setText('입력·작업 정리를 확인하지 못했습니다. ON/OFF 모두 복사를 차단합니다. 앱을 종료해 정리 상태를 확인하세요.')
            self.refresh_enabled()
            if notice:
                self.notify_capture('analysis_failed', self.capture_stamp())
            return
        if kind == 'fresh_idle' and not self.fresh.active and not self.fresh_image:
            if not self.session.enabled:
                self.prepare_original()
            else:
                self.automatic_prepare()
            self.refresh_enabled()
            return
        if not isinstance(value, dict) or value.get('intent') != self.intent or 'value' not in value:
            return
        value = value['value']
        if generation != self.session.generation or not self.fresh_image:
            if kind == 'fresh_idle' and not self.fresh.active:
                self.refresh_enabled()
                self.automatic_prepare()
            return
        if kind == 'fresh_input_ready':
            if self.session.accept_input(generation, value):
                self.input_info = value.input_info()
                label = '새 캡처' if value.kind == 'capture' else '새 PNG'
                self.input_label.setText(f'{label} · {value.width} × {value.height} 원본 픽셀')
                if self.session.doc is None:
                    self.source_view.display(value.rgb(), reset=True)
                    self.request_initial_fit(self.source_view)
                if not self.session.enabled:
                    self.prepare_original()
        elif kind == 'fresh_ready':
            if not self.session.enabled:
                return
            self.fresh_timing = value['timing']
            info = value.get('input_info')
            if (self.session.input is None or info != self.session.input.input_info()
                    or info['image_id'] != value['document'].key):
                raise core.BoundaryError('INPUT_PROVENANCE_MISMATCH')
            self.input_info = info
            self._completed('load', generation, (True, value['document']), None)
        elif kind == 'fresh_stage':
            self.analysis_stage = value
            labels = dict(startup='분석 프로세스 시작', prepare='환경·입력 준비', ocr='문자 인식',
                          ocr_ner_prepare='문자 인식·이름 모델 병행 준비',
                          ner_prepare='이름 탐지 모델 준비', ner='이름·패턴 탐지', detail='상세좌표 추출',
                          postprocess='후보 연결·좌표 검증', complete='분석 요청 종료 확인',
                          adoption='현재 입력과 결과 재검증', failure='실패 정리')
            action = ('정상 처리 후 이번 캡처를 복사합니다. 후보 0개면 원본을 복사합니다.'
                      if self.capture_copy_intent is not None and self.session.mode == 'auto'
                      else '가림 완료 후 복사합니다.' if self.capture_copy_intent is not None
                      else '아직 복사되지 않았습니다.')
            self.status.setText(labels.get(value, '분석') + ' 중 · ' + action)
        elif kind == 'fresh_error':
            notice = self.capture_notice_pending()
            self.revoke_copy()
            self.last_error = str(value)
            self.session.input_blocked = self.session.input_blocked or not self.fresh.has_snapshot
            self.session.doc = None
            self.session.selected = []
            self.session.analysis_state = 'failed'
            self.session.changed()
            self.clear_result()
            self.tree.clear()
            self.status.setText(PNG_INPUT_ERRORS.get(str(value),
                '입력·분석 실패 [' + str(value) + ']. ON에서는 복사할 수 없습니다. 재시도하거나 다른 입력을 여세요.'))
            if notice:
                self.notify_capture('analysis_failed', self.capture_stamp())
        elif kind == 'fresh_cancelled':
            self.revoke_copy()
            self.cancel_waiting = False
            if self.session.analysis_state != 'complete':
                self.session.analysis_state = 'cancelled'
            if self.session.enabled:
                self.status.setText('분석 취소 완료 · 같은 입력 재시도 또는 명시적 OFF 전환을 사용할 수 있습니다.')
        elif kind == 'fresh_idle':
            self.cancel_waiting = False
            if not self.session.enabled:
                self.prepare_original()
            elif self.session.doc is not None:
                if self.session.plan is None and self.plan_pending is None:
                    self.schedule_plan(preserve_capture_intent=True)
                self.automatic_prepare()
        self.refresh_enabled()

    def choose_input(self):
        if self.capture.active or self.closing:
            return
        self.revoke_copy()
        self.input_dialog_open = True
        self.refresh_enabled()
        dialog = QDialog(self)
        dialog.setWindowTitle('검증된 합성 저장본')
        lay = QVBoxLayout(dialog)
        lay.addWidget(QLabel('실제 과거 분석이 있는 고정 목록입니다. 취소하면 현재 상태를 유지합니다.'))
        combo = QComboBox()
        labels = {'ach001': '후보 0개', 'ach002': '이름 · 불확실 계정', 'ach003': '이메일 · 계정',
                  'ach010': '이름 · 전화번호', 'ach012': '다중 이름 · 계정',
                  'q020': '두 구간 전화번호 · 계정', 'acf004': '제외 후보 감사 기록 · 계정'}
        for e in core.catalog():
            combo.addItem(e['key'] + ' — ' + labels[e['key']], e['key'])
        lay.addWidget(combo)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Open | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        lay.addWidget(buttons)
        try:
            if dialog.exec() == QDialog.DialogCode.Accepted:
                self.open_key(combo.currentData())
        finally:
            self.input_dialog_open = False
            self.refresh_enabled()
            self.automatic_prepare()

    def submit(self, kind, tag, fn):
        for future in tuple(self.futures):
            future.cancel()
        future = self.pool.submit(fn)
        self.futures.add(future)
        def done(f):
            if f.cancelled():
                self.bridge.done.emit('cancelled', tag, None, f)
                return
            try:
                value = f.result()
                self.bridge.done.emit(kind, tag, (True, value), f)
            except core.type_labels.LabelError as ex:
                self.bridge.done.emit(kind, tag, (False, core.type_labels.LabelError(ex.code)), f)
            except Exception as ex:
                code = getattr(ex, 'code', 'LOCAL_VALIDATION_FAILED')
                self.bridge.done.emit(kind, tag, (False, code), f)
        future.add_done_callback(done)

    def clear_result(self, *, preserve_view=False):
        self.render_pending = None
        self.render_capture_intent = None
        self.plan_pending = None
        self.plan_request = None
        self.plan_timer.stop()
        self.auto_prepare_token = None
        self.review_token = None
        self.unresolved_review_token = None
        self.busy_render = False
        self.receipt = None
        self.load_pending = None
        self.publication_state = 'idle'
        self.publication_error = None
        self.tabs.setTabText(1, '이번 이미지 · 결과 없음')
        self.result_view.clear()
        if not preserve_view:
            self.result_view_generation = None
            self.tabs.setCurrentIndex(0)

    def open_key(self, key):
        self.fresh.retire()
        self.cancel_waiting = False
        self.fresh_image = False
        self.input_kind = 'saved'
        self.input_basename = None
        self.input_info = None
        generation = self.reset_input(key + ' · 저장 분석 검증 중')
        self.load_pending = generation
        self.status.setText('저장 파일의 원본·소속·버전을 확인하고 있습니다. 이전 결과는 현재 출력에 사용하지 않습니다.')
        self.refresh_enabled()
        self.submit('load', generation, partial(core.load_document, key))
        self.refresh_enabled()

    def schedule_plan(self, *, preserve_capture_intent=False):
        s = self.session
        if not s.enabled or not s.doc:
            return
        self.revoke_copy(preserve_capture_intent=preserve_capture_intent)
        self.clear_result(preserve_view=s.mode == 'individual' and self.result_view_generation == s.generation)
        self.source_view.display(s.doc.rgb, s.doc.candidates)
        self.details.setPlainText('현재 선택의 영역 계산 중 · 이전 예상 영역은 무효입니다.')
        self.status.setText('현재 선택의 원본 픽셀 영역을 확인하고 있습니다.')
        self.plan_pending = (s.generation, s.revision)
        self.plan_request = (self.plan_pending, partial(core.build_plan, s.doc,
                    tuple(s.selected), s.generation, s.revision, self.fallback.isChecked()))
        self.refresh_enabled()
        self.plan_timer.start(25)

    def dispatch_plan(self):
        request, self.plan_request = self.plan_request, None
        if self.closing:
            return
        if request is not None and request[0] == self.plan_pending and request[0] == (self.session.generation, self.session.revision):
            self.submit('plan', *request)

    def completed(self, kind, tag, payload, future):
        try:
            if kind.startswith('fresh_'):
                self.fresh_completed(kind, tag, payload)
                return
            self._completed(kind, tag, payload, future)
        except Exception as ex:
            self.reject_local_result(getattr(ex, 'code', 'UI_VALIDATION_FAILED'))

    def reject_local_result(self, code):
        notice = self.capture_stamp() if self.capture_notice_pending() else None
        self.session.input_blocked = True
        self.last_error = str(code)
        self.session.invalidate()
        self.revoke_copy()
        self.clear_result()
        self.status.setText('표시·검증 실패 [' + code + ']. 복사를 차단했습니다. 입력을 다시 열거나 영역을 다시 잡으세요.')
        self.refresh_enabled()
        if notice is not None:
            self.notify_capture('result_failed', notice)

    def reject_presentation(self, error):
        notice = self.capture_stamp() if self.capture_notice_pending() else None
        self.session.fail_presentation(error.code)
        self.revoke_copy()
        self.clear_result()
        self.refresh_enabled()
        if notice is not None:
            self.notify_capture('result_failed', notice)

    def _completed(self, kind, tag, payload, future):
        self.futures.discard(future)
        if self.closing:
            if not self.futures:
                self.close()
            return
        if kind == 'cancelled':
            return
        s = self.session
        valid = (tag == s.generation if kind == 'load' else
                 tag == (s.generation, s.revision) and tag == self.plan_pending if kind == 'plan' else
                 isinstance(tag, tuple) and len(tag) == 3 and tag == self.render_pending
                 and (not tag[2] or tag[0] == self.copy_attempt) and s.current(tag[1]))
        if not valid:
            return
        success, value = payload
        if not success:
            if kind == 'render' and s.enabled and isinstance(value, core.type_labels.LabelError):
                self.reject_presentation(value)
            else:
                self.reject_local_result(getattr(value, 'code', value))
            return
        if kind == 'load':
            self.load_pending = None
            if not s.accept_document(tag, value):
                return
            label = (('새 캡처' if self.input_kind == 'capture' else '새 PNG')
                     if value.analysis.get('arm') == 'fresh_improved' else value.key)
            self.input_label.setText(f'{label} · {value.rgb.shape[1]} × {value.rgb.shape[0]} 원본 픽셀 · improved')
            self.updating = True
            self.tree.clear()
            for c in value.candidates:
                item = QTreeWidgetItem([c['type'], ' / '.join(x['text'] for x in c['segments']), c['status']])
                item.setData(0, Qt.ItemDataRole.UserRole, c['id'])
                item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                item.setCheckState(0, Qt.CheckState.Checked)
                item.setToolTip(1, '\n'.join(f"구간 {i}: [{x['start']},{x['end']}) {x['text']}" for i, x in enumerate(c['segments'])))
                names = {'NAME': '이름', 'PHONE': '전화번호', 'EMAIL': '이메일', 'ACCOUNT_ID': '계정'}
                location = {'possible': '적용 가능', 'uncertain': '검토 필요', 'unavailable': '위치 확인 불가'}[c['status']]
                accessible = (names.get(c['type'], c['type']) + '\n'
                              + '\n'.join(x['text'] for x in c['segments']) + '\n위치 상태: ' + location)
                item.setToolTip(0, accessible)
                item.setData(0, Qt.ItemDataRole.AccessibleTextRole, accessible)
                self.tree.addTopLevelItem(item)
            self.updating = False
            self.source_view.display(value.rgb, value.candidates, reset=True)
            self.request_initial_fit(self.source_view)
            self.apply_mode(preserve_capture_intent=True)
        elif kind == 'plan':
            self.plan_pending = None
            if s.accept_plan(value):
                self.source_view.display(s.doc.rgb, s.doc.candidates, value)
                self.describe_plan()
                self.auto_prepare_token = s.preparation_token()
                QTimer.singleShot(0, self.automatic_prepare)
        elif kind == 'render':
            capture_intent = self.render_capture_intent
            self.render_pending = None
            self.render_capture_intent = None
            self.busy_render = self.busy_copy = False
            try:
                s.accept_result(tag[1], value)
            except core.type_labels.LabelError as ex:
                if s.enabled:
                    self.reject_presentation(ex)
                    return
                raise
            same_image_view = self.result_view_generation == s.generation
            self.result_view.display(value, reset=not same_image_view)
            self.result_view_generation = s.generation
            if not same_image_view:
                self.request_initial_fit(self.result_view)
            self.tabs.setTabText(1, '이번 이미지 · 아직 복사 안 됨')
            if s.mode != 'individual' or not same_image_view:
                self.tabs.setCurrentIndex(1)
            self.status.setText((self.off_status() if not s.enabled else
                                 '미해결 구간이 남은 불완전 결과' if s.plan.unresolved else
                                 '원본과 같은 이미지 (가림 없음)' if not self.has_applied_mask() else '현재 가림 결과')
                                + ' 미리보기 준비됨 · 아직 복사 안 됨 · '
                                + ('원본 복사 버튼으로 가림 없는 이미지를 복사할 수 있습니다.' if not self.has_applied_mask()
                                   else '공유 전 남은 글자를 확인하세요.'))
            if s.enabled and s.doc.analysis['statuses']['stages']['detail'] != 'ok':
                self.status.setText(self.status.text() + ' · 상세좌표 처리 실패 있음 (탐지 상태와 별도).')
            if tag[2]:
                self.publish_result(tag[1], value, capture_intent=capture_intent)
            elif self.deferred_capture_notice is not None:
                notice, self.deferred_capture_notice = self.deferred_capture_notice, None
                if notice == self.capture_stamp():
                    self.publication_state = 'unavailable'
                    self.publication_error = 'sequence_unavailable'
                    self.status.setText(self.status.text() + ' · ' + CAPTURE_NOTICES['publish_failed'])
                    self.notify_capture('publish_failed', notice)
        self.refresh_enabled()

    def select_all(self, checked):
        if not self.session.enabled or self.session.mode != 'individual' or not self.session.doc:
            return
        self.updating = True
        for i in range(self.tree.topLevelItemCount()):
            self.tree.topLevelItem(i).setCheckState(0, Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked)
        self.updating = False
        self.selection_changed()

    def selection_changed(self, *_):
        if self.updating or not self.session.doc:
            return
        if not self.session.enabled or self.session.mode != 'individual':
            self.sync_tree()
            return
        ids = [self.tree.topLevelItem(i).data(0, Qt.ItemDataRole.UserRole) for i in range(self.tree.topLevelItemCount())
               if self.tree.topLevelItem(i).checkState(0) == Qt.CheckState.Checked]
        if self.session.select(ids):
            self.schedule_plan()

    def options_changed(self):
        self.revoke_copy()
        if self.session.enabled and self.session.doc:
            self.session.changed()
            self.schedule_plan()

    def locate_item(self, current, previous=None):
        if current:
            self.source_view.locate(current.data(0, Qt.ItemDataRole.UserRole))
            if self.tabs.currentIndex() == 1:
                self.statusBar().showMessage(f'‘{self.flow.view_toggle.text()}’ 버튼을 눌러 선택한 후보의 위치를 확인하세요.', 5000)

    def image_hit(self, ids):
        if len(ids) == 1:
            for i in range(self.tree.topLevelItemCount()):
                item = self.tree.topLevelItem(i)
                if item.data(0, Qt.ItemDataRole.UserRole) == ids[0]:
                    self.tree.setCurrentItem(item)
                    self.tree.scrollToItem(item)
        if ids:
            self.statusBar().showMessage('이 위치의 후보: ' + ', '.join(ids) + ' · 개별 승인 모드에서 체크박스로 변경할 수 있습니다.', 6000)

    def describe_plan(self):
        s, p = self.session, self.session.plan
        issues = core.upstream_issues(s.doc.analysis)
        text = ('상류 분석 실패/미확인: 일반 복사 차단' if issues else
                '탐지된 후보 없음' if not s.doc.candidates else '가림이 적용되지 않음' if not s.selected
                else f'후보 {len(s.doc.candidates)}개 중 {len(s.selected)}개 선택 · 예상 마스크 {int(p.union.sum()):,}픽셀')
        if issues:
            text += ' · ' + ', '.join(issues) + ' · 다른 유효 저장본을 여세요.'
        if s.doc.analysis['statuses']['stages']['detail'] != 'ok':
            text += ' · 상세좌표 처리 실패 있음 (탐지 상태와 별도)'
        text += ' · 글자 전체 가림이나 탐지 완전성을 보장하지 않습니다.'
        self.status.setText(text)
        lines = ['처리 단계: ' + (', '.join(issues) if issues else '필수 처리 완료 · 개인정보 탐지 완전성을 뜻하지 않습니다.')]
        for row in p.segments:
            lines.append(f"{row['candidate_id']} / 구간 {row['segment_index']} / {row['status']} / {row['state']} / {row['pixels']}px" + (' / 넓은 대체' if row['used_fallback'] else ''))
        if p.overlaps:
            lines.append('해제 후보와 겹침: ' + ', '.join(f"{x['candidate_id']} ({x['pixels']}px)" for x in p.overlaps))
        if p.equivalence_unavailable:
            lines.append('기존 후보 전체 함수 반환 실패로 동등성 비교 불가: ' + ', '.join(p.equivalence_unavailable))
        if s.selected:
            lines.append('가린 영역에는 유형명만 표시합니다. 표시할 공간이 부족한 영역은 검정으로 남습니다.')
        self.details.setPlainText('\n'.join(lines))

    def confirm(self, title, text):
        box = QDialog(self)
        box.setObjectName('warningConfirmation')
        box.setWindowTitle(title)
        box.setSizeGripEnabled(True)
        layout = QVBoxLayout(box)
        body = QTextEdit(box)
        body.setObjectName('warningDetails')
        body.setAccessibleName(title + ' 전체 안내')
        body.setReadOnly(True)
        body.setAcceptRichText(False)
        body.setLineWrapMode(QTextEdit.LineWrapMode.WidgetWidth)
        body.setWordWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        body.setPlainText(text)
        body.setTabChangesFocus(True)
        layout.addWidget(body, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, box)
        buttons.setObjectName('warningActions')
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText('확인 후 계속')
        cancel = buttons.button(QDialogButtonBox.StandardButton.Cancel)
        cancel.setText('취소')
        cancel.setDefault(True)
        buttons.accepted.connect(box.accept)
        buttons.rejected.connect(box.reject)
        layout.addWidget(buttons)
        area = self.screen().availableGeometry()
        box.resize(min(720, max(240, area.width() - 48)), min(520, max(180, area.height() - 80)))

        def keep_actions_visible():
            frame = box.frameGeometry()
            frame.moveCenter(self.frameGeometry().center())
            left = max(area.left(), min(frame.left(), area.right() + 1 - frame.width()))
            top = max(area.top(), min(frame.top(), area.bottom() + 1 - frame.height()))
            box.move(left, top)

        QTimer.singleShot(0, keep_actions_visible)
        body.setFocus(Qt.FocusReason.OtherFocusReason)
        accepted = box.exec() == QDialog.DialogCode.Accepted
        box.deleteLater()
        return accepted

    def automatic_prepare(self):
        token = self.auto_prepare_token
        if (not token or token != self.session.preparation_token()
                or self.closing or self.preparing or self.input_dialog_open or self.capture.active or self.fresh.active):
            return
        self.auto_prepare_token = None
        pending = self.capture_copy_intent
        p = self.session.plan
        if pending is not None and not self.capture_copy_current(pending):
            self.cancel_capture_copy()
            pending = None
        if p.unresolved and self.session.incomplete_confirmed != p.token:
            notice = self.capture_stamp() if self.capture_notice_pending() else None
            self.cancel_capture_copy()
            self.review_token = token
            self.status.setText('미해결 구간이 있습니다. 가리지 못한 구간 확인 후 미리보기를 준비하고 직접 복사하세요.')
            self.refresh_enabled()
            if notice is not None:
                self.notify_capture('review_unresolved', notice)
            return
        needs_confirmation = ((p.fallback_segments and self.session.fallback_confirmed != p.token)
                              or (p.unresolved and self.session.incomplete_confirmed != p.token))
        if needs_confirmation and (self.session.mode == 'individual' or not self.isActiveWindow() or self.is_waiting):
            notice = self.capture_stamp() if self.capture_notice_pending() else None
            self.cancel_capture_copy()
            self.review_token = token
            self.status.setText('위치 확인이 필요합니다. 화면의 구간 확인 버튼으로 검토하세요. 아직 복사하지 않았습니다.')
            self.refresh_enabled()
            if notice is not None:
                self.notify_capture('review_unresolved' if p.unresolved else 'review', notice)
            return
        if pending is not None and not self.has_applied_mask() and not self.normal_zero_capture():
            notice = self.capture_stamp() if self.capture_notice_pending() else None
            self.cancel_capture_copy()
            pending = None
            if notice is not None:
                self.notify_capture('review', notice)
        self.prepare_result(copy_after=pending is not None, capture_intent=pending)

    def preview_action(self):
        self.cancel_capture_copy()
        p = self.session.plan
        if (p is not None and p.unresolved and self.session.incomplete_confirmed != p.token
                and self.unresolved_review_token != p.token):
            self.unresolved_review_token = p.token
            self.status.setText('가리지 못한 구간을 확인하세요. 확인 후 미리보기를 누르면 기존 경고 확인 뒤 결과를 준비합니다.')
            self.refresh_enabled()
            return
        self.prepare_result(copy_after=False)

    def confirmation_current(self, attempt, token):
        return (attempt == self.copy_attempt and self.session.current(token) and not self.closing
                and not self.capture.active and not self.input_dialog_open and not self.fresh.active
                and not self.fresh.blocked and not self.fresh.cleanup_error)

    def confirm_plan(self, attempt, p, *, copy_after=False):
        s = self.session
        token = s.output_token()
        if p.fallback_segments and s.fallback_confirmed != p.token:
            lines = ['주황색 넓은 대체 영역을 이 이미지에 적용합니다. 주변 글자도 함께 가려질 수 있습니다.']
            lines += [f"{x['candidate_id']} · 구간 {x['segment_index']}: {x['segment']['text']} ({x['pixels']}px)" for x in p.fallback_segments]
            lines.append('함께 가려질 수 있는 해제 후보: ' + (', '.join(x['candidate_id'] for x in p.overlaps) or '현재 마스크 기준 겹침 없음'))
            lines.append('취소해도 선택은 유지됩니다. 화면의 확인 버튼으로 다시 검토할 수 있습니다.')
            accepted = self.confirm('넓은 대체 영역 확인', '\n'.join(lines))
            if not self.confirmation_current(attempt, token):
                return False
            if not accepted:
                self.status.setText('넓은 영역 확인 취소 · 복사하지 않았습니다. ' + self.prepare_button.text() + ' 버튼으로 다시 검토하세요.')
                return False
            s.fallback_confirmed = p.token
        if p.unresolved and s.incomplete_confirmed != p.token:
            lines = ['다음 선택 구간을 가리지 못했습니다. 해당 글자가 현재 결과에 남습니다.']
            lines += [f"{x['candidate_id']} · 구간 {x['segment_index']}: {x['segment']['text']} — {x['state']}" for x in p.unresolved]
            if p.equivalence_unavailable:
                lines.append('일부 구간 오류로 기존 후보 전체 마스크와의 동등성은 확인하지 못했습니다.')
            lines.append('미해결 후보의 선택과 실패 상태는 유지됩니다. '
                         + ('이 불완전한 결과를 복사하시겠습니까?' if copy_after else
                            '가리지 못한 글자가 남은 미리보기를 준비하시겠습니까? 클립보드는 바꾸지 않습니다.'))
            accepted = self.confirm('불완전한 결과 복사 확인' if copy_after else '불완전한 결과 미리보기 확인', '\n'.join(lines))
            if not self.confirmation_current(attempt, token):
                return False
            if not accepted:
                self.status.setText('불완전 결과 확인 취소 · 복사하지 않았습니다. ' + self.prepare_button.text() + ' 버튼으로 다시 검토하세요.')
                return False
            s.incomplete_confirmed = p.token
        return True

    def start_render(self, token, function, copy_after, *, capture_intent=None):
        self.render_pending = (self.copy_attempt, token, copy_after)
        self.render_capture_intent = capture_intent
        self.busy_render = True
        self.busy_copy = copy_after
        self.receipt = None
        self.tabs.setTabText(1, '현재 결과 · 준비 중')
        self.status.setText('후보 0개 · 이번 캡처 원본 RGB 생성·검증 중입니다. 완료 후 복사합니다.'
                            if capture_intent is not None and self.normal_zero_capture() else
                            '현재 선택의 최종 RGB 생성·검증 중입니다.')
        self.refresh_enabled()
        self.submit('render', self.render_pending, function)

    def prepare_result(self, *, copy_after=False, capture_intent=None):
        s, p = self.session, self.session.plan
        if (not s.preparation_token() or self.busy_render or self.preparing
                or self.input_dialog_open or self.capture.active or self.fresh.active or self.closing
                or self.fresh.blocked or self.fresh.cleanup_error):
            return
        if capture_intent is not None and not self.capture_copy_current(capture_intent):
            return
        issues = core.upstream_issues(s.doc.analysis)
        if issues:
            notice = self.capture_stamp() if self.capture_notice_pending() else None
            self.cancel_capture_copy()
            self.status.setText('복사 차단: ' + ', '.join(issues) + '. 같은 입력 재시도 또는 다른 이미지 열기를 사용하세요.')
            if notice is not None:
                self.notify_capture('analysis_failed', notice)
            return
        self.copy_attempt += 1
        attempt = self.copy_attempt
        self.preparing = True
        self.refresh_enabled()
        try:
            presentation = s.bind_presentation()
            token = s.output_token()
            if not self.confirm_plan(attempt, p, copy_after=copy_after) or not self.confirmation_current(attempt, token):
                # A modal can drain events for a different input or approval.
                # Cancel only the attempt that opened this confirmation.
                if capture_intent is not None and self.capture_copy_intent == capture_intent:
                    self.cancel_capture_copy()
                return
            self.review_token = None
            if s.result_token == token and s.result is not None:
                if copy_after:
                    self.publish_result(token, s.result, capture_intent=capture_intent)
            else:
                self.start_render(token, partial(core.render, s.doc, p, presentation), copy_after,
                                  capture_intent=capture_intent)
        except core.type_labels.LabelError as ex:
            self.reject_presentation(ex)
        finally:
            self.preparing = False
            self.refresh_enabled()
            if self.auto_prepare_token:
                QTimer.singleShot(0, self.automatic_prepare)

    def copy_action(self):
        s = self.session
        if (self.input_dialog_open or self.capture.active or self.fresh.active or self.closing
                or self.fresh.blocked or self.fresh.cleanup_error or self.busy_render or self.preparing
                or s.input_blocked):
            return
        self.cancel_capture_copy()
        if s.result is not None and s.result_token == s.output_token():
            self.copy_attempt += 1
            self.publish_result(s.result_token, s.result)

    def publish_result(self, token, rgb, *, capture_intent=None):
        s = self.session
        automatic_original = False
        notice = None
        if (self.closing or self.capture.active or self.input_dialog_open or self.fresh.active
                or self.fresh.blocked or self.fresh.cleanup_error or s.input_blocked
                or s.result_token != token or s.result is not rgb or not s.current(token)
                or (not s.enabled and not self.original_allowed())):
            return
        if capture_intent is not None:
            if not self.capture_copy_current(capture_intent):
                return
            # Original output is automatic only for a normal zero-candidate
            # capture; candidates with missing/empty masks remain manual.
            automatic_original = self.normal_zero_capture()
            notice = self.capture_stamp() if capture_intent.mode == 'auto' else None
            self.cancel_capture_copy()
            if (not self.has_applied_mask() and not automatic_original) or s.plan.unresolved:
                return
        self.busy_copy = True
        self.publication_state = 'publishing'
        self.publication_error = None
        self.refresh_enabled()
        try:
            s.ready_to_publish(token, rgb)
            if automatic_original:
                self.validate_zero_capture_pixels(rgb)
            receipt = (publish_rgb(rgb, int(self.winId()), expected_sequence=capture_intent.sequence)
                       if capture_intent is not None else publish_rgb(rgb, int(self.winId())))
            verify_current(receipt)
            s.ready_to_publish(token, rgb)
            if automatic_original:
                self.validate_zero_capture_pixels(rgb)
            self.receipt = receipt
            self.publication_state = 'verified'
            self.tabs.setTabText(1, '이번 이미지 · 복사 확인됨')
            self.tabs.setCurrentIndex(1)
            qualifier = (self.off_status() if not s.enabled else
                         '미해결 구간이 남은 결과' if s.plan.unresolved else
                         '원본과 같은 이미지 (가림 없음)' if not self.has_applied_mask() else '현재 가림 결과')
            lead = '후보 0개 · 이번 캡처 원본 복사됨' if automatic_original else qualifier + ' 복사 완료'
            self.status.setText(lead + ' · Ctrl+V로 붙여넣기 · 공유 전 남은 글자를 확인하세요. 기록·동기화 제외 형식을 확인했습니다.')
            if s.enabled and s.doc.analysis['statuses']['stages']['detail'] != 'ok':
                self.status.setText(self.status.text() + ' · 상세좌표 처리 실패 있음.')
            if notice is not None:
                self.notify_capture('original' if automatic_original else 'masked', notice)
        except core.type_labels.LabelError as ex:
            if s.enabled:
                self.reject_presentation(ex)
            else:
                self.reject_local_result(ex.code)
            if notice is not None:
                self.notify_capture('publish_failed', notice)
        except (core.BoundaryError, ProtocolError) as ex:
            self.reject_local_result(ex.code)
            if notice is not None:
                self.notify_capture('publish_failed', notice)
        except ClipboardError as ex:
            self.receipt = None
            self.publication_state = 'superseded' if ex.code == 'superseded' else 'failed'
            self.publication_error = ex.code
            self.tabs.setTabText(1, '이번 이미지 · 복사 확인 실패')
            self.status.setText('다른 내용을 복사하여 자동 복사를 중지했습니다. 현재 결과는 이 이미지 복사를 눌러 복사하세요.'
                                if capture_intent is not None and ex.code == 'superseded' else
                                '복사 실패 [' + ex.code + ']. 게시를 확인하지 못했습니다. 다시 시도하세요.')
            if notice is not None:
                self.notify_capture('superseded' if ex.code == 'superseded' else 'publish_failed', notice)
        finally:
            self.busy_copy = False
            self.refresh_enabled()

    def check_clipboard(self):
        if self.receipt:
            try:
                verify_current(self.receipt)
            except ClipboardError:
                self.dismiss_capture_notice()
                self.receipt = None
                self.publication_state = 'changed'
                self.publication_error = 'changed'
                self.tabs.setTabText(1, '현재 결과 · 클립보드 확인 해제')
                self.status.setText('클립보드가 변경됐거나 현재 확인할 수 없습니다. 이 결과를 붙여넣으려면 다시 마스킹·복사하세요.')
                self.refresh_enabled()

    def closeEvent(self, event):
        self.closing = True
        self.plan_timer.stop()
        self.plan_request = None
        self.revoke_copy()
        self.capture.shutdown()
        self.fresh.shutdown()
        self.clipboard_timer.stop()
        for f in tuple(self.futures):
            f.cancel()
        if not self.capture.quiet or not self.fresh.finished.is_set() or any(not f.done() for f in self.futures):
            self.status.setText('분석 프로세스 종료·임시 파일 정리를 마친 뒤 종료합니다.')
            self.root.setEnabled(False)
            event.ignore()
            QTimer.singleShot(50, self.close)
            return
        self.pool.shutdown(wait=False, cancel_futures=True)
        if self.fresh.cleanup_error and not self.cleanup_reported:
            self.cleanup_reported = True
            QMessageBox.warning(self, '임시 파일 정리 실패', '분석 프로세스는 종료했지만 임시 세션 정리를 확인하지 못했습니다 ['
                                + self.fresh.cleanup_error + ']. 다음 실행에서 소유권을 확인해 재정리합니다.')
        event.accept()


def main():
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--case', choices=[e['key'] for e in core.catalog()], help='Open a fixed synthetic saved case')
    parser.add_argument('--image', help='Open an eligible opaque RGB or RGBA PNG for fresh analysis')
    parser.add_argument('--analysis-mode', choices=('resident-ner', 'isolated'), default='resident-ner',
                        help='Reuse only NER models in this app, or start a fresh model for every request')
    args = parser.parse_args()
    app = QApplication(sys.argv)
    if args.case and args.image:
        parser.error('--case and --image are mutually exclusive')
    app.setApplicationName('GUI-07')
    window = Window(analysis_mode=args.analysis_mode)
    window.show()
    if args.case:
        window.open_key(args.case)
    elif args.image:
        window.open_image(args.image)
    return app.exec()


if __name__ == '__main__':
    raise SystemExit(main())
