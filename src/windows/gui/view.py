"""Window가 만든 FlowState를 화면 배치·문구·후보 행으로 표현한다.

입력/선택의 원본 상태는 core.Session에 있다. FlowView는 위젯을 소유하고
가림 선택·입력·복사 의도만 signal로 보낸다. 행 포커스·확대·위치 탐색은 view
안에서 처리한다. 체크 상태는 가림 선택, 행 포커스는 위치 탐색이다. 두 상태를 혼동하면 선택하지 않은 후보를 가렸다고 표시할 수 있다.
"""

from pathlib import Path as _Path
_APP_ROOT = _Path(__file__).resolve().parents[3]

from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QEvent, QPointF, QRect, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QIcon, QImage, QKeySequence, QPainter, QPainterPath, QPen, QPixmap, QPolygonF, QShortcut, QTextOption
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFrame, QGraphicsScene, QGraphicsView, QHeaderView, QHBoxLayout, QLabel,
    QMenu, QPushButton, QProgressBar, QSizePolicy, QSplitter, QStackedWidget,
    QStyle, QStyledItemDelegate, QTabWidget, QTextEdit, QTreeWidget, QTreeWidgetItem, QToolButton, QVBoxLayout, QWidget, QWidgetAction,
)


import numpy as np

import windows.gui.session as core


ICONS = _APP_ROOT / 'assets/windows/gui/flow_icons'
TYPE_NAMES = {'NAME': '이름', 'PHONE': '전화번호', 'EMAIL': '이메일', 'ACCOUNT_ID': '계정'}


PNG_INPUT_ERRORS = {
    'transparent_image': '투명하거나 반투명한 픽셀이 있는 PNG는 지원하지 않습니다. 모든 픽셀이 불투명한 RGB·RGBA PNG를 여세요. 현재 입력은 복사할 수 없습니다.',
    'unsupported_format': '지원하지 않는 이미지 형식입니다. 8비트 불투명 RGB·RGBA PNG만 지원하며 팔레트·회색조·16비트·tRNS·애니메이션·회전 방향은 지원하지 않습니다. 현재 입력은 복사할 수 없습니다.',
}


@dataclass(frozen=True)
class FlowState:
    """한 번의 화면 갱신에 사용할 값 객체. 동작 허용권이나 분석 결과가 아니다."""
    page: str
    title: str
    metadata: str = ''
    heading: str = ''
    description: str = ''
    detail_title: str = ''
    detail_text: str = ''
    footer_title: str = ''
    footer_text: str = ''
    tone: str = 'neutral'
    individual: bool = False
    source: str = ''
    mode: str = ''
    next_step: str = ''


class WindowPages(QStackedWidget):
    """Only the visible page contributes minimum and preferred dimensions."""

    def sizeHint(self):
        return self.currentWidget().sizeHint() if self.currentWidget() else QSize(448, 182)

    def minimumSizeHint(self):
        return self.currentWidget().minimumSizeHint() if self.currentWidget() else QSize()


def label(role, text=''):
    item = QLabel(text)
    item.setObjectName(role)
    item.setTextFormat(Qt.TextFormat.PlainText)
    item.setWordWrap(True)
    item.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
    return item


class InputLabel(QLabel):
    """Keep a long filename inside the viewport; retain the full input identity."""

    def __init__(self, role):
        super().__init__()
        self.setObjectName(role)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.full_text = ''

    def setText(self, text):
        self.full_text = text
        self.setToolTip(text)
        self.setAccessibleName(text)
        self.fit_text()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit_text()

    def fit_text(self):
        value = self.fontMetrics().elidedText(
            self.full_text, Qt.TextElideMode.ElideMiddle, self.contentsRect().width())
        if value != self.text():
            super().setText(value)


def line():
    rule = QFrame()
    rule.setObjectName('rule')
    rule.setFixedHeight(1)
    return rule


class SummaryText(QTextEdit):
    """A short caption that can also hold a scrollable list of unresolved spans."""

    def __init__(self, role):
        super().__init__()
        self.setObjectName(role)
        self.setReadOnly(True)
        self.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse |
                                     Qt.TextInteractionFlag.TextSelectableByKeyboard)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.document().setDocumentMargin(0)
        self.setWordWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self._value = None

    def setText(self, value):
        if value != self._value:
            self._value = value
            self.setPlainText(value)
            self.update_height()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if event.oldSize().width() != event.size().width():
            self.update_height()

    def update_height(self):
        height = int(self.document().size().height()) + 3
        self.setFixedHeight(min(108, max(self.fontMetrics().height()+2, height)))


class CandidateDelegate(QStyledItemDelegate):
    """유형명과 줄인 원문을 표시하고 행 클릭을 체크 역할 변경으로 전달한다."""

    types = TYPE_NAMES

    def __init__(self, tree):
        super().__init__(tree)
        self.tick = QIcon(str(_APP_ROOT / 'assets/windows/gui/flow_icons/tick.svg'))

    def sizeHint(self, option, index):
        return QSize(120, 65)

    def paint(self, painter, option, index):
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        outer = option.rect.adjusted(2, 2, -3, -4)
        checked = index.data(Qt.ItemDataRole.CheckStateRole) == Qt.CheckState.Checked.value
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        focused = selected and bool(option.state & QStyle.StateFlag.State_HasFocus)
        painter.setPen(QPen(QColor('#4640b8' if focused else '#aca9e0' if checked else '#d9dfea'), 2 if focused else 1))
        painter.setBrush(QColor('#eeedfc' if checked else '#ffffff'))
        painter.drawRoundedRect(outer, 6, 6)
        check = QRect(outer.x() + 12, outer.center().y() - 10, 20, 20)
        painter.setPen(QColor('#4640b8' if checked else '#8793a9'))
        painter.setBrush(QColor('#4640b8' if checked else '#ffffff'))
        painter.drawRoundedRect(check, 4, 4)
        if checked:
            self.tick.paint(painter, check.adjusted(3, 3, -3, -3))
        text_x = check.right() + 13
        width = max(0, outer.right() - text_x - 8)
        font = QFont(option.font)
        font.setPixelSize(15)
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(QColor('#171c2c'))
        kind = index.data() or ''
        painter.drawText(QRect(text_x, outer.y()+4, width, 24), Qt.AlignmentFlag.AlignVCenter, self.types.get(kind, kind))
        font.setWeight(QFont.Weight.DemiBold)
        font.setPixelSize(13)
        painter.setFont(font)
        painter.setPen(QColor('#49536b'))
        raw = str(index.siblingAtColumn(1).data() or '').replace('\n', ' ')
        raw = painter.fontMetrics().elidedText(raw, Qt.TextElideMode.ElideRight, width)
        painter.drawText(QRect(text_x, outer.y()+27, width, 24), Qt.AlignmentFlag.AlignVCenter, raw)
        painter.restore()

    def editorEvent(self, event, model, option, index):
        if (event.type() == QEvent.Type.MouseButtonRelease and event.button() == Qt.MouseButton.LeftButton
                and option.rect.contains(event.position().toPoint()) and index.flags() & Qt.ItemFlag.ItemIsUserCheckable):
            was_checked = index.data(Qt.ItemDataRole.CheckStateRole) == Qt.CheckState.Checked.value
            value = Qt.CheckState.Unchecked if was_checked else Qt.CheckState.Checked
            # QTreeWidgetItem.setCheckState/Space 키와 같은 정수 역할을 저장한다.
            # Enum 객체를 저장하면 paint가 읽는 정수와 달라 체크 표시가 어긋난다.
            return model.setData(index, value.value, Qt.ItemDataRole.CheckStateRole)
        return super().editorEvent(event, model, option, index)


def qimage(rgb):
    a = np.ascontiguousarray(rgb)
    h, w, _ = a.shape
    # NumPy 지역 버퍼가 사라져도 Qt가 픽셀을 소유하도록 반드시 복사한다.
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
    """scene의 1단위는 원본 1픽셀이다. 확대·DPI는 view 변환에만 적용한다.

    반투명 예상 영역과 후보 테두리는 검토용이다. 복사할 RGB는 core.render가
    별도로 만든다. 클릭은 mapToScene으로 원본 좌표에 되돌려 후보를 찾는다.
    """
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
            # 검증된 원본 좌표만 표시한다. 문자 수 비율로 정밀 위치를 추정하지 않는다.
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


def describe_input(s, input_kind, basename, automatic_copy_pending):
    """입력 출처·원본 픽셀 크기·선택 모드의 표시값만 만든다."""
    source_name = {'capture': '화면 캡처', 'file': 'PNG 파일', 'saved': '합성 저장본'}[input_kind]
    source = basename if input_kind == 'file' and basename else source_name
    if s.input is not None:
        source += f' · {s.input.width} × {s.input.height} 픽셀'
    mode = '마스킹 OFF · 원본' if not s.enabled else '개별 승인' if s.mode == 'individual' else '완전 자동'
    metadata = source + ' · ' + mode
    next_step = ('원본을 확인하고 직접 복사해요.' if not s.enabled else
                 '체크한 결과를 확인한 뒤 직접 복사해요.' if s.mode == 'individual' else
                 '정상 처리 후 이번 캡처를 한 번 복사해요.' if automatic_copy_pending else
                 '가림 결과를 확인하고 직접 복사해요.')

    return dict(metadata=metadata, source=source, mode=mode, next_step=next_step)


def describe_interruption(reason, *, input_kind, error=None, retry_available=False):
    """Window가 선택한 차단/취소 이유를 문구로 바꾼다. 오류 우선순위는 호출자가 소유한다."""
    if reason == 'closing':
        return FlowState('progress', '작업을 정리하고 있어요', heading='처리 종료와 임시 자료 정리를 확인하고 있어요',
                     description='정리가 끝나면 창이 닫혀요.', tone='working')
    if reason == 'cleanup':
        return FlowState('recovery', '작업 정리를 확인하지 못했어요', heading='앱을 다시 시작해 주세요',
                     description='현재 작업의 종료나 임시 자료 정리를 확인하지 못해 복사를 잠갔어요.',
                     detail_title='다음 단계', detail_text='앱을 종료한 뒤 다시 실행해 정리 상태를 확인해 주세요.', tone='error')
    if reason == 'input':
        return FlowState('recovery', '이미지를 준비하지 못했어요', heading='입력을 다시 열어 주세요',
                     description=PNG_INPUT_ERRORS.get(error, '현재 입력의 표시나 검증을 마치지 못해 복사를 잠갔어요.'),
                     detail_title='다음 단계', detail_text='영역을 다시 잡거나 PNG 파일을 새로 열어 주세요.', tone='error')
    if reason == 'cancelling':
        return FlowState('progress', '분석을 취소하고 있어요', heading='현재 작업의 종료를 확인하고 있어요',
                     description='종료 후 같은 입력을 재시도하거나 새 입력을 열 수 있어요.', tone='working')
    if reason == 'cancelled':
        return FlowState('recovery', '분석이 취소됐어요', heading='아직 가림 결과를 복사하지 않았어요',
                     description='같은 입력을 다시 분석하거나 다른 영역과 파일을 선택해 주세요.',
                     detail_title='현재 입력', detail_text='취소된 분석 결과는 현재 출력에 사용하지 않아요.', tone='neutral')
    if reason == 'analysis':
        action = ('같은 입력 재시도를 누르거나 새 입력을 열어 주세요.' if retry_available
                  else '영역을 다시 잡거나 PNG 파일을 새로 열어 주세요.')
        return FlowState('recovery', '캡처 분석 실패' if input_kind == 'capture' else '이미지 분석 실패',
                     heading='가림 결과를 준비하지 못했어요', description=action,
                     detail_title='분석이 완료되지 않았어요',
                     detail_text=PNG_INPUT_ERRORS.get(error, '처리를 마치지 못해 현재 입력의 복사를 잠갔어요.'), tone='error')

    if reason == 'empty':
        return FlowState('recovery', '입력이 필요해요', heading='캡처하거나 PNG 파일을 열어 주세요',
                         description='새 입력을 확인한 뒤 분석과 미리보기를 준비해요.', tone='neutral')
    raise ValueError(reason)


def describe_progress(*, input_kind, enabled, stage, has_plan, broad_approved):
    """분석 단계는 controller 알림 값이며 시간 추정값이나 완료 허가가 아니다."""
    stage_text = {
        'startup': '분석 작업을 시작하고 있어요.', 'prepare': '입력 이미지와 처리 환경을 확인하고 있어요.',
        'ocr': '글자와 위치를 확인하고 있어요.', 'ocr_ner_prepare': '글자를 읽고 이름 탐지를 준비하고 있어요.',
        'ner_prepare': '이름 탐지를 준비하고 있어요.', 'ner': '이름과 연락처 후보를 찾고 있어요.',
        'detail': '후보가 있는 글자 위치를 확인하고 있어요.', 'postprocess': '후보와 원본 위치를 연결하고 있어요.',
        'complete': '분석 작업 종료를 확인하고 있어요.', 'adoption': '현재 입력과 결과를 다시 검증하고 있어요.',
    }.get(stage, '현재 입력과 결과를 확인하고 있어요.')
    heading = ('원본 이미지를 확인하고 있어요' if not enabled else
               '최종 가림 이미지를 준비하고 있어요' if has_plan else '글자와 위치를 확인하고 있어요')
    title = ('이번 캡처 분석 중' if input_kind == 'capture' else
             '파일 분석 중' if input_kind == 'file' else '저장본 확인 중')
    if not enabled:
        title = '이번 캡처 확인 중' if input_kind == 'capture' else '원본 확인 중'
    if broad_approved:
        stage_text = '승인한 넓은 대체 영역을 포함해 최종 이미지를 준비하고 있어요.'
    return FlowState('progress', title, heading=heading, description=stage_text, tone='working')


def describe_result(s, *, ready, input_kind, unresolved_review_token, prepare_action,
                    publication_state, has_receipt):
    """현재 Session의 검토/출력 상태를 읽기만 한다. 결과 화면이 아니면 None이다.

    정상 후보 0개 표시와 자동 원본 복사 허가는 다른 판정이다. 여기서는 설명을
    만들고, 실제 복사는 Session.normal_zero_capture/ready_to_publish가 검증한다.
    Qt 위젯이나 Window를 받지 않으므로 표시 계산은 독립적으로 비교할 수 있다.
    """
    p = s.plan
    individual = s.enabled and s.mode == 'individual' and s.doc is not None
    unresolved = p.unresolved if p is not None else []
    broad = p.fallback_segments if p is not None else []
    broad_approved = bool(broad and s.fallback_confirmed == p.token)
    needs_review = bool(p is not None and (
        unresolved and s.incomplete_confirmed != p.token
        or broad and not broad_approved))
    # 개별 승인에서는 체크/계획/렌더 갱신 중에도 같은 검토 화면을 유지한다.
    # 경고가 있어도 사용자가 원본의 문제 구간을 볼 수 있어야 한다.
    result_page = ready or individual or needs_review or bool(unresolved)
    if not result_page:
        return None

    total = len(s.doc.candidates) if s.doc is not None else None
    selected = len(s.selected)
    names = TYPE_NAMES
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
    masked = s.has_applied_mask()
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
                 if unresolved_review_token == p.token else '가림 결과 검토 필요')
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
        title = '가림 검토' if individual else '이번 캡처 원본' if input_kind == 'capture' else '원본 미리보기'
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
            footer_text = prepare_action + ' 버튼에서 구간을 확인한 뒤 미리보기를 준비해 주세요.'
        else:
            tone = 'working'
            footer_title = '미리보기 갱신 중 · 복사 잠김'
            footer_text = '최신 선택의 실제 이미지가 준비되면 복사할 수 있어요.'
    elif publication_state == 'publishing':
        tone = 'working'
        footer_title, footer_text = '클립보드 게시·확인 중', '검증을 마친 뒤 복사 완료를 표시해요.'
    elif has_receipt:
        footer_title = ('불완전한 가림 결과 복사됨' if unresolved else
                        '원본 복사됨 · 가림 없음' if not s.enabled or selected == 0 and not normal_zero else
                        '후보 0개 · 이번 캡처 원본 복사됨' if normal_zero and input_kind == 'capture' else
                        '후보 0개 · 원본 복사됨' if normal_zero else '가린 이미지 복사됨')
        footer_text = 'Ctrl+V로 붙여넣으세요. 공유 전 남은 글자를 확인해 주세요.'
        if not (unresolved or broad or detail_failure):
            tone = 'success'
    elif publication_state == 'superseded':
        title, detail_title = '자동 복사 중지', '다른 복사물 보존'
        detail_text = '대기 중 다른 내용을 복사해 자동 게시를 중지했어요.'
        tone, footer_title = 'warning', '다른 내용을 복사하여 자동 복사 중지됨'
        footer_text = '다른 클립보드 내용은 유지했어요. 현재 이미지가 필요하면 복사 버튼을 눌러 주세요.'
    elif publication_state in {'failed', 'unavailable'}:
        tone, footer_title = 'warning', '복사 완료를 확인하지 못했어요'
        footer_text = '이 이미지 복사를 다시 누른 뒤 붙여넣어 주세요.'
    elif publication_state == 'changed':
        tone, footer_title = 'warning', '클립보드 확인이 해제됐어요'
        footer_text = '클립보드가 변경됐거나 확인할 수 없어요. 이 이미지 복사를 다시 눌러 주세요.'
    if unresolved and ready:
        footer_text = '가리지 못한 글자가 현재 이미지에 남아 있어요. ' + footer_text
    return FlowState('result', title, heading=heading, description=description,
                 detail_title=detail_title, detail_text=detail_text, footer_title=footer_title,
                 footer_text=footer_text, tone=tone, individual=individual)


def describe_flow_state(window):
    """이전 호출자를 위한 이름. Window의 내부 상태를 읽는 표시 구현은 제거했다."""
    return window.flow_state()


class FlowView(QWidget):
    """검토 위젯·표시·후보 행을 소유한다. Session과 Window 내부 상태는 읽지 않는다.

    사용자 의도만 signal로 내보내고, 선택/활성화/FlowState는 조정자가 전달한다.
    parent는 Qt 수명 연결에만 사용한다. 프로세스·입력 세대·복사 허가는 소유하지 않는다.
    """
    input_requested = Signal()
    capture_requested = Signal()
    file_requested = Signal()
    retry_requested = Signal()
    cancel_requested = Signal()
    saved_input_requested = Signal()
    enabled_changed = Signal(bool)
    mode_changed = Signal(int)
    select_all_requested = Signal(bool)
    selection_changed = Signal()
    options_changed = Signal()
    fit_requested = Signal()
    preview_requested = Signal()
    copy_requested = Signal()
    status_message = Signal(str, int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.updating = False
        self._create_controls()
        self.state = None
        self.icon_cache = {}
        for button in (self.prepare_button, self.copy_button, self.cancel_button, self.retry_button):
            button.setProperty('primary', True)
        self.setObjectName('flowRoot')
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setStyleSheet((_APP_ROOT / 'src/windows/gui/view.qss').read_text(encoding='utf8'))
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.content = QWidget()
        body = QVBoxLayout(self.content)
        body.setContentsMargins(36, 24, 36, 22)
        body.setSpacing(14)
        header = QHBoxLayout()
        self.title = label('pageTitle')
        header.addWidget(self.title, 1)
        self.tools = QHBoxLayout()
        self.tools.setSpacing(6)
        header.addLayout(self.tools)
        self.settings_button = self.make_settings()
        # 팝업/별도 상세창으로 옮긴 설정도 주 검토 화면에서 단축키로 조작할 수 있다.
        for key, control in (('Alt+S', self.masking_on), ('Alt+F', self.fallback)):
            shortcut = QShortcut(QKeySequence(key), self)
            shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            shortcut.activated.connect(control.click)
        header.addWidget(self.settings_button)
        body.addLayout(header)
        self.metadata = InputLabel('muted')
        body.addWidget(self.metadata)
        self.stack = WindowPages()
        self.stack.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        body.addWidget(self.stack, 1)
        outer.addWidget(self.content, 1)
        self.activity = self.make_activity()
        self.review = self.make_review()
        self.stack.addWidget(self.activity)
        self.stack.addWidget(self.review)
        self.footer = QFrame()
        self.footer.setObjectName('footer')
        self.footer_layout = foot = QHBoxLayout(self.footer)
        foot.setContentsMargins(36, 14, 36, 14)
        self.footer_icon = QLabel()
        foot.addWidget(self.footer_icon)
        words = QVBoxLayout()
        words.setSpacing(2)
        self.footer_title = label('footTitle')
        self.footer_text = label('small')
        words.addWidget(self.footer_title)
        words.addWidget(self.footer_text)
        foot.addLayout(words, 1)
        foot.addWidget(self.input_button)
        foot.addWidget(self.prepare_button)
        foot.addWidget(self.copy_button)
        outer.addWidget(self.footer)

    def _create_controls(self):
        self.input_button = QPushButton('입력으로')
        self.input_button.clicked.connect(lambda _checked=False: self.input_requested.emit())
        self.capture_button = QPushButton('영역 캡처 (Alt+C)')
        self.capture_button.clicked.connect(lambda _checked=False: self.capture_requested.emit())
        self.file_button = QPushButton('PNG 이미지 열기 (&O)')
        self.file_button.clicked.connect(lambda _checked=False: self.file_requested.emit())
        self.retry_button = QPushButton('같은 입력 재시도 (&R)')
        self.retry_button.clicked.connect(lambda _checked=False: self.retry_requested.emit())
        self.cancel_button = QPushButton('분석 취소')
        self.cancel_button.clicked.connect(lambda _checked=False: self.cancel_requested.emit())
        self.open_button = QPushButton('합성 저장본')
        self.open_button.clicked.connect(lambda _checked=False: self.saved_input_requested.emit())
        self.input_label = QLabel('캡처하거나 불투명 RGB·RGBA PNG를 여세요.')
        self.masking_on = QCheckBox('마스킹 ON (&S)')
        self.masking_on.setChecked(True)
        self.masking_on.toggled.connect(self.enabled_changed.emit)
        self.mode_combo = QComboBox()
        self.mode_combo.setAccessibleName('마스킹 승인 모드')
        for label, mode in [('완전 자동', 'auto'), ('개별 승인', 'individual')]:
            self.mode_combo.addItem(label, mode)
        self.mode_combo.currentIndexChanged.connect(self.mode_changed.emit)
        self.all_button = QPushButton('전체 선택 (&A)')
        self.none_button = QPushButton('전체 해제 (&N)')
        self.all_button.clicked.connect(lambda: self.select_all_requested.emit(True))
        self.none_button.clicked.connect(lambda: self.select_all_requested.emit(False))
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(['가림 / 유형', '원문', '위치 상태'])
        self.tree.setColumnWidth(0, 145)
        self.tree.setColumnWidth(1, 145)
        self.tree.setAccessibleName('후보 목록: Space로 가림 선택 변경')
        self.tree.itemChanged.connect(self._selection_edited)
        self.tree.currentItemChanged.connect(self.locate_item)
        self.fallback = QCheckBox('불확실 위치의 넓은 대체 영역 사용 (&F)')
        self.fallback.setChecked(True)
        self.fallback.toggled.connect(lambda *_: self.options_changed.emit())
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
        self.tabs.currentChanged.connect(lambda *_: self.fit_requested.emit())
        self.legend = QLabel('파란 점선: 후보 위치 · 회색: 선택 마스크 합집합 · 주황: 넓은 대체 영역\n'
                        '이미지 클릭은 후보를 찾습니다. 겹친 후보는 목록에서 구분합니다. 드래그로 이동합니다.\n'
                        '해제한 후보와 겹친 픽셀도 다른 선택 후보의 마스크에 포함될 수 있습니다.')
        self.legend.setWordWrap(True)
        self.status = QLabel('새 캡처는 ON·완전 자동의 정상 처리 후 복사합니다. 정상 후보 0개면 이번 원본이 복사됩니다. 파일·OFF 원본은 복사 버튼을 사용하세요.')
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.prepare_button = QPushButton('가림 결과 보기')
        self.prepare_button.clicked.connect(lambda _checked=False: self.preview_requested.emit())
        self.copy_button = QPushButton('복사 (&M)')
        self.copy_button.setMinimumHeight(38)
        self.copy_button.clicked.connect(lambda _checked=False: self.copy_requested.emit())

    def make_settings(self):
        button = QToolButton()
        button.setText('가림 설정')
        button.setAccessibleName('가림 설정 및 처리 상세')
        button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QMenu(button)
        container = QWidget()
        controls = QVBoxLayout(container)
        controls.setContentsMargins(12, 10, 12, 10)
        controls.addWidget(self.masking_on)
        controls.addWidget(self.mode_combo)
        action = QWidgetAction(menu)
        action.setDefaultWidget(container)
        menu.addAction(action)
        menu.addSeparator()
        menu.addAction('처리 상세 및 위치 설정', self.show_diagnostics)
        button.setMenu(menu)
        self.diagnostics = QDialog(self)
        self.diagnostics.setWindowTitle('처리 상세 및 위치 설정')
        self.diagnostics.resize(640, 470)
        detail = QVBoxLayout(self.diagnostics)
        for widget in (self.input_label, self.status, self.details, self.fallback, self.open_button):
            detail.addWidget(widget)
        if hasattr(self, 'legend'):
            detail.addWidget(self.legend)
        self.details.setMaximumHeight(16777215)
        close = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, parent=self.diagnostics)
        close.rejected.connect(self.diagnostics.close)
        detail.addWidget(close)
        return button

    def show_diagnostics(self):
        self.diagnostics.show()
        self.diagnostics.raise_()
        self.diagnostics.activateWindow()

    def make_activity(self):
        page = QWidget()
        arrangement = QVBoxLayout(page)
        arrangement.setContentsMargins(0, 8, 0, 0)
        arrangement.setSpacing(24)
        card = QFrame()
        card.setObjectName('card')
        area = QVBoxLayout(card)
        area.setContentsMargins(30, 28, 30, 28)
        area.setSpacing(20)
        row = QHBoxLayout()
        row.setSpacing(18)
        self.activity_icon = label('iconTile')
        self.activity_icon.setFixedSize(54, 54)
        self.activity_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        row.addWidget(self.activity_icon)
        texts = QVBoxLayout()
        self.activity_heading = label('cardTitle')
        self.activity_description = label('muted')
        texts.addWidget(self.activity_heading)
        texts.addWidget(self.activity_description)
        row.addLayout(texts, 1)
        area.addLayout(row)
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(6)
        area.addWidget(self.progress)
        self.info = QWidget()
        facts = QVBoxLayout(self.info)
        facts.setContentsMargins(0, 6, 0, 0)
        facts.setSpacing(10)
        self.facts = []
        for title in ('입력', '승인 방식', '다음 단계'):
            fact = QHBoxLayout()
            key = label('small', title)
            key.setFixedWidth(88)
            key.setMinimumHeight(34)
            value = InputLabel('fact') if title == '입력' else label('fact')
            fact.addWidget(key)
            fact.addWidget(value, 1)
            facts.addLayout(fact)
            self.facts.append(value)
        area.addWidget(self.info)
        self.recovery_rule = line()
        area.addWidget(self.recovery_rule)
        self.recovery_title = label('footTitle')
        self.recovery_text = label('muted')
        area.addWidget(self.recovery_title)
        area.addWidget(self.recovery_text)
        arrangement.addWidget(card)
        self.actions = QHBoxLayout()
        self.actions.setSpacing(10)
        self.actions.addWidget(self.cancel_button)
        self.actions.addWidget(self.retry_button)
        self.actions.addStretch()
        arrangement.addLayout(self.actions)
        arrangement.addStretch()
        return page

    def make_review(self):
        frame = QSplitter(Qt.Orientation.Horizontal)
        frame.setChildrenCollapsible(False)
        frame.setHandleWidth(14)
        canvas = QWidget()
        preview = QVBoxLayout(canvas)
        preview.setSpacing(6)
        preview.setContentsMargins(0, 0, 0, 0)
        zoom = QHBoxLayout()
        self.view_toggle = QToolButton()
        self.view_toggle.setText('원본 위치')
        self.view_toggle.setAccessibleName('원본의 후보 위치와 결과 미리보기 전환')
        self.view_toggle.setCheckable(True)
        self.view_toggle.clicked.connect(lambda checked: self.tabs.setCurrentIndex(0 if checked else 1))
        zoom.addWidget(self.view_toggle)
        zoom.addStretch()
        self.percentage = label('scale')
        self.percentage.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.percentage.setMinimumWidth(50)
        zoom.addWidget(self.percentage)
        for button in self.zoom_buttons:
            button.setProperty('small', True)
            zoom.addWidget(button)
        preview.addLayout(zoom)
        self.tabs.tabBar().hide()
        self.tabs.currentChanged.connect(self.sync_view_tools)
        preview.addWidget(self.tabs, 1)
        for view in (self.source_view, self.result_view):
            view.setBackgroundBrush(QColor('#e9ecf4'))
            view.setFrameShape(QFrame.Shape.NoFrame)
            view.scale_changed.connect(self.sync_view_tools)
        self.sync_view_tools()
        frame.addWidget(canvas)
        self.sidebar = QFrame()
        self.sidebar.setObjectName('card')
        self.sidebar.setMinimumWidth(205)
        side = QVBoxLayout(self.sidebar)
        side.setContentsMargins(16, 16, 16, 16)
        side.setSpacing(8)
        self.summary_icon = label('iconTile')
        self.summary_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.summary_icon.setFixedSize(44, 44)
        side.addWidget(self.summary_icon)
        self.side_heading = label('cardTitle')
        self.side_text = SummaryText('sideDescription')
        self.side_text.setAccessibleName('후보 및 가림 상태')
        side.addWidget(self.side_heading)
        side.addWidget(self.side_text)
        self.tree.setRootIsDecorated(False)
        self.tree.setHeaderHidden(True)
        self.tree.setColumnHidden(1, True)
        self.tree.setColumnHidden(2, True)
        self.tree.header().setStretchLastSection(False)
        self.tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.tree.setFrameShape(QFrame.Shape.NoFrame)
        self.tree.setIndentation(0)
        self.tree.setUniformRowHeights(True)
        self.tree.setItemDelegateForColumn(0, CandidateDelegate(self.tree))
        side.addWidget(self.tree, 1)
        self.selection_actions = QWidget()
        choices = QHBoxLayout(self.selection_actions)
        choices.setContentsMargins(0, 2, 0, 2)
        for button in (self.all_button, self.none_button):
            button.setProperty('linkButton', True)
            choices.addWidget(button)
        choices.addStretch()
        side.addWidget(self.selection_actions)
        self.summary_space = QWidget()
        side.addWidget(self.summary_space, 1)
        side.addWidget(line())
        self.side_detail_title = label('footTitle')
        self.side_detail_text = SummaryText('sideDetail')
        self.side_detail_text.setAccessibleName('결과 및 위치 검토 안내')
        side.addWidget(self.side_detail_title)
        side.addWidget(self.side_detail_text)
        frame.addWidget(self.sidebar)
        frame.setStretchFactor(0, 2)
        frame.setStretchFactor(1, 1)
        frame.setSizes([620, 318])
        return frame

    def sync_view_tools(self, *_):
        self.view_toggle.setChecked(self.tabs.currentIndex() == 0)
        self.percentage.setText(f'{round(self.active_view().transform().m11()*100)}%')

    def icon(self, widget, name, size):
        key = name, size
        if key not in self.icon_cache:
            self.icon_cache[key] = QIcon(str(ICONS / (name + '.svg'))).pixmap(size, size)
        widget.setPixmap(self.icon_cache[key])

    def update_state(self, state, *, has_result=False, closing=False):
        old = self.state
        self.state = state
        result = state.page == 'result'
        working = state.page == 'progress'
        if old is None or (old.page == 'result') != result:
            self.stack.setCurrentWidget(self.review if result else self.activity)
            self.stack.updateGeometry()
            for button in (self.capture_button, self.file_button):
                if result:
                    self.tools.addWidget(button)
                else:
                    self.actions.insertWidget(self.actions.count()-1, button)
                button.show()
            if result:
                self.footer_layout.insertWidget(self.footer_layout.indexOf(self.prepare_button), self.input_button)
            else:
                self.tools.addWidget(self.input_button)
            self.input_button.show()
            self.footer.setVisible(result)
        self.cancel_button.setVisible(working and self.cancel_button.isEnabled())
        self.retry_button.setVisible(state.page == 'recovery' and self.retry_button.isEnabled())
        self.title.setText(state.title)
        self.metadata.setText('아직 복사 전이에요. 기존 클립보드를 유지해요.'
                              if working and not has_result and not closing
                              else state.metadata)
        def set_text(widget, value):
            widget.setText(value)
            widget.setVisible(bool(value))
        if result:
            self.summary_icon.setVisible(not state.individual)
            self.tree.setVisible(state.individual)
            self.selection_actions.setVisible(state.individual)
            self.summary_space.setVisible(not state.individual)
            self.side_heading.setText(state.heading)
            set_text(self.side_text, state.description)
            set_text(self.side_detail_title, state.detail_title)
            set_text(self.side_detail_text, state.detail_text)
            self.footer_title.setText(state.footer_title)
            set_text(self.footer_text, state.footer_text)
            # Qt가 이전의 짧은 '준비 중' 문구로 배치한 직후 렌더가 끝날 수 있다.
            # 새 문구 전체와 버튼 여백을 즉시 확보해 복사 글자가 잘리지 않게 한다.
            for button in (self.prepare_button, self.copy_button):
                if not button.isHidden():
                    button.ensurePolished()
                    width = button.fontMetrics().horizontalAdvance(button.text().replace('&', ''))
                    button.setMinimumWidth(max(button.sizeHint().width(), width + 40))
            self.footer_layout.activate()
        else:
            self.activity_heading.setText(state.heading)
            self.activity_description.setText(state.description)
            self.progress.setVisible(working)
            self.info.setVisible(working)
            for widget, value in zip(self.facts, (state.source, state.mode, state.next_step)):
                widget.setText(value)
            self.recovery_rule.setVisible(not working)
            set_text(self.recovery_title, '' if working else state.detail_title)
            set_text(self.recovery_text, '' if working else state.detail_text)
        tone = state.tone
        if old is None or (old.tone,old.page) != (tone,state.page):
            icon, small, bg, ink = {
                'success': ('success','success-small','#e5f3ed','#09634a'),
                'warning': ('warning','warning-small','#fff0d7','#914600'),
                'error': ('error','warning-small','#fae9ec','#ad243e'),
                'working': ('scan','clock-small','#eeedfc','#4640b8'),
                'neutral': ('stopped' if state.page == 'recovery' else 'layers','layers-small','#eeedfc','#302b86'),
            }.get(tone, ('layers','layers-small','#eeedfc','#49536b'))
            for widget, size in ((self.activity_icon,27),(self.summary_icon,22)):
                self.icon(widget, icon, size)
                widget.setStyleSheet('background: '+bg+'; border-radius: 10px;')
            self.icon(self.footer_icon, small, 19)
            self.footer_title.setStyleSheet('color: '+ink+';')
            self.side_detail_title.setStyleSheet('color: '+ink+';')

    def active_view(self):
        return self.source_view if self.tabs.currentIndex() == 0 else self.result_view

    def actual_size(self):
        view = self.active_view()
        view.navigation_revision += 1
        view.resetTransform()
        view.scale_changed.emit(view.transform().m11())

    def locate_item(self, current, previous=None):
        if current:
            self.source_view.locate(current.data(0, Qt.ItemDataRole.UserRole))
            if self.tabs.currentIndex() == 1:
                self.status_message.emit(f'‘{self.view_toggle.text()}’ 버튼을 눌러 선택한 후보의 위치를 확인하세요.', 5000)

    def image_hit(self, ids):
        if len(ids) == 1:
            for i in range(self.tree.topLevelItemCount()):
                item = self.tree.topLevelItem(i)
                if item.data(0, Qt.ItemDataRole.UserRole) == ids[0]:
                    self.tree.setCurrentItem(item)
                    self.tree.scrollToItem(item)
        if ids:
            self.status_message.emit('이 위치의 후보: ' + ', '.join(ids) + ' · 개별 승인 모드에서 체크박스로 변경할 수 있습니다.', 6000)

    def populate_candidates(self, candidates):
        """행의 UserRole에 후보 ID를 보관한다. 행 포커스와 가림 체크는 별개다.

        itemChanged는 프로그래밍으로 체크를 넣을 때도 발생하므로 updating으로
        선택 처리 재진입을 막는다. 최초 체크 이후 apply_mode가 현재 선택을 맞춘다.
        """
        self.updating = True
        self.tree.clear()
        for c in candidates:
            item = QTreeWidgetItem([c['type'], ' / '.join(x['text'] for x in c['segments']), c['status']])
            item.setData(0, Qt.ItemDataRole.UserRole, c['id'])
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(0, Qt.CheckState.Checked)
            item.setToolTip(1, '\n'.join(f"구간 {i}: [{x['start']},{x['end']}) {x['text']}" for i, x in enumerate(c['segments'])))
            names = TYPE_NAMES
            location = {'possible': '적용 가능', 'uncertain': '검토 필요', 'unavailable': '위치 확인 불가'}[c['status']]
            accessible = (names.get(c['type'], c['type']) + '\n'
                          + '\n'.join(x['text'] for x in c['segments']) + '\n위치 상태: ' + location)
            item.setToolTip(0, accessible)
            item.setData(0, Qt.ItemDataRole.AccessibleTextRole, accessible)
            self.tree.addTopLevelItem(item)
        self.updating = False

    def _selection_edited(self, *_):
        # setCheckState도 itemChanged를 낸다. 행 갱신 중 신호는 사용자 편집이 아니다.
        if not self.updating:
            self.selection_changed.emit()

    def sync_selection(self, selected_ids, *, editable):
        self.updating = True
        try:
            for i in range(self.tree.topLevelItemCount()):
                item = self.tree.topLevelItem(i)
                flags = item.flags() & ~Qt.ItemFlag.ItemIsUserCheckable
                if editable:
                    flags |= Qt.ItemFlag.ItemIsUserCheckable
                item.setFlags(flags)
                item.setCheckState(0, Qt.CheckState.Checked if item.data(0, Qt.ItemDataRole.UserRole)
                                   in selected_ids else Qt.CheckState.Unchecked)
        finally:
            self.updating = False

    def set_all_checked(self, checked):
        self.updating = True
        for i in range(self.tree.topLevelItemCount()):
            self.tree.topLevelItem(i).setCheckState(0, Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked)
        self.updating = False

    def selected_ids(self):
        return [self.tree.topLevelItem(i).data(0, Qt.ItemDataRole.UserRole) for i in range(self.tree.topLevelItemCount())
                if self.tree.topLevelItem(i).checkState(0) == Qt.CheckState.Checked]

