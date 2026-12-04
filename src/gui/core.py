"""Read-only ACCOUNT-02 adapter. No inference, disk rendering or temporary copies."""
import sys
sys.dont_write_bytecode = True

import copy
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
from types import ModuleType

import numpy as np
from PIL import Image
import type_labels

VERSION = 'GUI-LABEL03-v0.1'
DEFAULT_PRESENTATION = 'type_label'

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'ocr-integration-v0'))
from dependencies import load
output = load('gui_account2_output', HERE.parent / 'account-field-link-v1/runtime/account2_output.py')
api, mm = output.api, output.mm
_TAIL_PATH = HERE.parent / 'contact-coordinate-fix-v0/tail_boundary.py'
_TAIL_BYTES = _TAIL_PATH.read_bytes()
_TAIL_SHA = hashlib.sha256(_TAIL_BYTES).hexdigest()
tail_boundary = ModuleType('gui_terminal_ink_separator')
tail_boundary.__file__ = str(_TAIL_PATH)
exec(compile(_TAIL_BYTES, str(_TAIL_PATH), 'exec'), tail_boundary.__dict__)
del _TAIL_BYTES
METHOD = 'segment_hull_caps_v1'
UPSTREAM = {'OCR', 'NER', 'detection', 'N1', 'C1', 'FULL', 'FIELD', 'RECALL', 'ACCOUNT', 'ACCOUNT2', 'relations'}
# These are explicit geometry application failures, not arbitrary runtime errors.
GEOMETRY_ERRORS = {'Possible segment must contain valid original-coordinate token quads',
                   'Polygon has no area', 'Degenerate polygon', 'Invalid token edge',
                   'Invalid convex polygon', 'invalid quad', 'quad out of bounds',
                   'nonconvex or degenerate quad'}


class BoundaryError(Exception):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def rgb_hash(rgb):
    return hashlib.sha256(rgb.tobytes()).hexdigest()


def catalog():
    return json.loads((HERE / 'catalog.json').read_text(encoding='utf-8'))


def upstream_issues(analysis):
    stages = analysis.get('statuses', {}).get('stages', {})
    problems = [f'{key}: {stages.get(key, "unconfirmed")}' for key in sorted(UPSTREAM) if stages.get(key) != 'ok']
    problems += [f'{key}: {value}' for key, value in stages.items()
                 if key not in UPSTREAM | {'detail'} and value != 'ok']
    if stages.get('detail') not in {'ok', 'partial_failure', 'failure'}:
        problems.append('detail cause: unconfirmed')
    # A partial aggregate is explainable only by actual detail/coordinate states.
    statuses = analysis.get('statuses', {})
    if statuses.get('status') not in {'ok', 'partial_failure', 'failure'}:
        problems.append('aggregate: unconfirmed')
    if (statuses.get('status') != 'ok' and stages.get('detail') == 'ok'
            and all(v == 'possible' for v in statuses.get('coordinates', {}).values())):
        problems.append('aggregate cause: unconfirmed')
    return problems


@dataclass
class Document:
    key: str
    analysis: dict
    blobs: dict
    rgb: np.ndarray
    binding: str

    @property
    def candidates(self):
        return self.blobs['refined']['candidates']

    def fingerprint(self):
        return api.digest(dict(analysis=self.analysis, blobs=self.blobs, rgb=rgb_hash(self.rgb)))

    def validate(self):
        if self.rgb.dtype != np.uint8 or self.rgb.ndim != 3 or self.rgb.shape[2] != 3:
            raise BoundaryError('RGB_INVALID')
        identity = self.analysis['identity']
        if (self.rgb.shape != (identity['height'], identity['width'], 3)
                or rgb_hash(self.rgb) != identity['rgb_sha256'] or self.fingerprint() != self.binding):
            raise BoundaryError('DOCUMENT_CHANGED')


def load_document(key):
    matches = [e for e in catalog() if e['key'] == key]
    if len(matches) != 1:
        raise BoundaryError('CATALOG_ENTRY_INVALID')
    e = matches[0]
    run_path, directory, image = map(Path, (e['run'], e['analysis_directory'], e['image_path']))
    if sha(run_path) != e['run_sha256'] or sha(image) != e['file_sha256']:
        raise BoundaryError('CATALOG_SOURCE_CHANGED')
    run = json.loads(run_path.read_text(encoding='utf-8'))
    records = [r for r in run['records'] if r['image_id'] == key]
    if len(records) != 1:
        raise BoundaryError('CATALOG_RECORD_INVALID')
    row = records[0]
    arm = row['arms']['improved']
    if ((run_path.parent / arm['analysis_directory']).resolve() != directory.resolve()
            or Path(row['image_path']).resolve() != image.resolve()
            or sha(directory / 'analysis.json') != e['analysis_sha256']):
        raise BoundaryError('CATALOG_BINDING_INVALID')
    with Image.open(image) as im:
        if im.format != 'PNG' or im.mode != 'RGB' or getattr(im, 'n_frames', 1) != 1 or im.getexif().get(274, 1) != 1:
            raise BoundaryError('INPUT_FORMAT_UNSUPPORTED')
    # Never substitute the generic loader: producer, source, freeze, relations are checked here.
    analysis, blobs, pil = output.load_analysis(directory)
    if (analysis['arm'] != 'improved' or analysis['analysis_digest'] != arm['analysis_digest']
            or analysis['identity']['image_id'] != key or pil.mode != 'RGB'
            or Path(analysis['source']['input_path']).resolve() != image.resolve()):
        raise BoundaryError('ANALYSIS_BINDING_INVALID')
    rgb = np.asarray(pil).copy()
    rgb.setflags(write=False)
    doc = Document(key, analysis, blobs, rgb, '')
    doc.binding = doc.fingerprint()
    doc.validate()
    return doc


def check_mask(mask, shape):
    if not isinstance(mask, np.ndarray) or mask.dtype != bool or mask.shape != shape:
        raise BoundaryError('MASK_SHAPE_DTYPE_INVALID')


@dataclass
class Plan:
    token: str
    generation: int
    revision: int
    binding: str
    selection: dict
    fallback: bool
    union: np.ndarray
    masks: dict
    segments: list
    fallback_segments: list
    unresolved: list
    overlaps: list
    equivalence_unavailable: list


def plan_signature(plan):
    if sha(_TAIL_PATH) != _TAIL_SHA:
        raise BoundaryError('MASK_SOURCE_CHANGED')
    return api.digest(dict(generation=plan.generation, revision=plan.revision, binding=plan.binding,
                           selection=plan.selection, method=METHOD, settings=mm.settings(METHOD),
                           terminal_boundary=tail_boundary.settings(), terminal_source=_TAIL_SHA,
                           fallback=plan.fallback, union=rgb_hash(plan.union),
                           masks={cid: rgb_hash(mask) for cid, mask in plan.masks.items()},
                           segments=plan.segments, fallback_segments=plan.fallback_segments,
                           unresolved=plan.unresolved, overlaps=plan.overlaps,
                           equivalence_unavailable=plan.equivalence_unavailable))


def validate_plan(doc, plan):
    doc.validate()
    api.validate_selection(doc.analysis, doc.candidates, plan.selection)
    if doc.binding != plan.binding or type(plan.fallback) is not bool:
        raise BoundaryError('STALE_PLAN')
    check_mask(plan.union, doc.rgb.shape[:2])
    for mask in plan.masks.values():
        check_mask(mask, doc.rgb.shape[:2])
    if plan_signature(plan) != plan.token:
        raise BoundaryError('PLAN_CHANGED')


def build_plan(doc, selected_ids, generation, revision, fallback=True):
    doc.validate()
    from fresh_protocol import MAX_MASK_BYTES, MAX_CANDIDATES
    if (len(doc.candidates) > MAX_CANDIDATES
            or (len(doc.candidates) + 4) * doc.rgb.shape[0] * doc.rgb.shape[1] > MAX_MASK_BYTES):
        raise BoundaryError('MASK_MEMORY_LIMIT')
    if type(fallback) is not bool:
        raise BoundaryError('FALLBACK_NOT_BOOL')
    selection = api.make_selection(doc.analysis, doc.candidates, list(selected_ids))
    api.validate_selection(doc.analysis, doc.candidates, selection)
    size = (doc.rgb.shape[1], doc.rgb.shape[0])
    selected = set(selection['selected_ids'])
    union = np.zeros(doc.rgb.shape[:2], dtype=bool)
    masks, segments, substitutions, unresolved, equiv_missing = {}, [], [], [], []
    for candidate in doc.candidates:
        cid = candidate['id']
        mask = np.zeros_like(union)
        legacy_mask = np.zeros_like(union)
        known_errors = []
        rows = candidate['segment_results']
        if ([s['segment_index'] for s in rows] != list(range(len(candidate['segments'])))
                or [s['segment'] for s in rows] != candidate['segments']):
            raise BoundaryError('SEGMENT_BINDING_INVALID')
        for segment in rows:
            if segment['status'] not in {'possible', 'uncertain', 'unavailable'}:
                raise BoundaryError('SEGMENT_STATUS_INVALID')
            projection = dict(candidate, segment_results=[segment])
            state, error, boundary = 'applied', None, None
            try:
                part, applied = mm.candidate_mask(projection, size, method=METHOD, fallback=fallback)
                check_mask(part, union.shape)
                legacy_mask |= part
                part, boundary = tail_boundary.restrict(part, doc.rgb, candidate, segment,
                                                        doc.blobs.get('detail_geometry', doc.blobs['detail']))
            except ValueError as ex:
                if str(ex) not in GEOMETRY_ERRORS:
                    raise BoundaryError('UNEXPECTED_MASK_ERROR') from None
                error = str(ex)
                known_errors.append(error)
                part, applied, state = np.zeros_like(union), [], 'geometry_failure'
            if state == 'applied' and not part.any():
                state = 'empty'
            mask |= part
            rec = dict(candidate_id=cid, segment_index=segment['segment_index'],
                       segment=copy.deepcopy(segment['segment']), status=segment['status'],
                       state=state, pixels=int(part.sum()), fallback_attempted=bool(applied),
                       used_fallback=bool(applied) and bool(part.any()),
                       reason=segment.get('reason'), error=error, terminal_boundary=boundary)
            if cid in selected:
                segments.append(rec)
                if state != 'applied':
                    unresolved.append(rec)
                if applied and part.any():
                    substitutions.append(rec)
        try:
            whole, _ = mm.candidate_mask(candidate, size, method=METHOD, fallback=fallback)
            check_mask(whole, union.shape)
            if not np.array_equal(legacy_mask, whole):
                raise BoundaryError('SEGMENT_UNION_MISMATCH')
        except ValueError as ex:
            if str(ex) not in known_errors:
                raise BoundaryError('UNEXPECTED_CANDIDATE_ERROR') from None
            if cid in selected:
                equiv_missing.append(cid)
        mask.setflags(write=False)
        masks[cid] = mask
        if cid in selected:
            union |= mask
    overlaps = [dict(candidate_id=cid, pixels=int((mask & union).sum()))
                for cid, mask in masks.items() if cid not in selected and (mask & union).any()]
    union.setflags(write=False)
    doc.validate()
    plan = Plan('', generation, revision, doc.binding, selection, fallback, union, masks,
                segments, substitutions, unresolved, overlaps, equiv_missing)
    plan.token = plan_signature(plan)
    return plan


def default_presentation(plan):
    if plan.selection['selected_ids'] and plan.union.any():
        presentation = type_labels.settings(DEFAULT_PRESENTATION)
        if not isinstance(presentation, dict) or presentation.get('style') != DEFAULT_PRESENTATION:
            raise type_labels.LabelError('LABEL_SETTINGS_INVALID')
        return presentation
    return None


def label_patches(doc, plan, presentation):
    if presentation is None:
        return [], []
    selected = set(plan.selection['selected_ids'])
    types = {c['id']: c['type'] for c in doc.candidates if c['id'] in selected}
    return type_labels.layout(plan.masks, types, presentation)


def validate_pixels(doc, plan, rgb, presentation=None):
    validate_plan(doc, plan)
    presentation = default_presentation(plan) if presentation is None else presentation
    if not isinstance(rgb, np.ndarray) or rgb.dtype != np.uint8 or rgb.shape != doc.rgb.shape:
        raise BoundaryError('OUTPUT_RGB_INVALID')
    # Independently rebuild fixed ink on a zero base. Never derive expected ink
    # from output or original pixels. Work in row strips to bound extra memory.
    patches, _ = label_patches(doc, plan, presentation)
    for top in range(0, rgb.shape[0], 128):
        bottom = min(top + 128, rgb.shape[0])
        expected = doc.rgb[top:bottom].copy()
        expected[plan.union[top:bottom]] = 0
        for patch in patches:
            x, y, bitmap = patch['x'], patch['y'], patch['bitmap']
            lo, hi = max(top, y), min(bottom, y + bitmap.shape[0])
            if lo < hi:
                expected[lo-top:hi-top, x:x+bitmap.shape[1]] = bitmap[lo-y:hi-y, :, None]
        if not np.array_equal(rgb[top:bottom], expected):
            raise BoundaryError('OUTPUT_PIXELS_INVALID')


def render(doc, plan, presentation=None):
    if upstream_issues(doc.analysis):
        raise BoundaryError('UPSTREAM_BLOCKED')
    validate_plan(doc, plan)
    presentation = default_presentation(plan) if presentation is None else presentation
    patches, _ = label_patches(doc, plan, presentation)
    result = doc.rgb.copy()
    result[plan.union] = 0
    for patch in patches:
        x, y, bitmap = patch['x'], patch['y'], patch['bitmap']
        result[y:y+bitmap.shape[0], x:x+bitmap.shape[1]] = bitmap[:, :, None]
    validate_pixels(doc, plan, result, presentation)
    result.setflags(write=False)
    return result


class Session:
    """Current verified input, optional analysis, approval and output lifetime.

    Generation changes for a new input/analysis; revision changes for every
    approval/output intent. Settings persist only in this in-memory instance.
    """
    def __init__(self):
        self.generation = 0
        self.revision = 0
        self.enabled = True
        self.mode = 'auto'
        self._bound_presentation = None
        self.presentation_error = None
        self.input = None
        self.doc = None
        self.selected = []
        self.individual_selection = None
        self.analysis_state = 'unrequested'
        self.input_blocked = False
        self.plan = None
        self.result = None
        self.result_token = None
        self.fallback_confirmed = None
        self.incomplete_confirmed = None

    def invalidate(self):
        self.plan = self.result = None
        self.result_token = None
        self._bound_presentation = None
        self.fallback_confirmed = self.incomplete_confirmed = None

    def changed(self):
        self.revision += 1
        self.invalidate()

    def fail_presentation(self, code):
        self.presentation_error = code
        self._bound_presentation = None
        self.result = self.result_token = None

    def begin_input(self, *, preserve_input=False):
        self.generation += 1
        self.revision = 0
        if not preserve_input:
            self.input = None
            self.input_blocked = False
        self.doc = None
        self.selected = []
        self.individual_selection = None
        self.analysis_state = 'unrequested'
        self.presentation_error = None
        self.invalidate()
        return self.generation

    def accept_input(self, generation, proof):
        if generation != self.generation:
            return False
        proof.validate()
        if self.input is not None and (self.input.image_id != proof.image_id
                or self.input.rgb_sha256 != proof.rgb_sha256
                or self.input.file_sha256 != proof.file_sha256
                or (self.input.width, self.input.height) != (proof.width, proof.height)
                or self.input.input_info() != proof.input_info()):
            raise BoundaryError('INPUT_CHANGED')
        self.input = proof
        return True

    def accept_document(self, generation, doc):
        if generation != self.generation:
            return False
        doc.validate()
        if self.input is None:
            from verified_input import ValidatedInput
            self.accept_input(generation, ValidatedInput.from_document(doc))
        self.input.validate()
        identity = doc.analysis['identity']
        if (self.input.image_id != doc.key or self.input.rgb_sha256 != rgb_hash(doc.rgb)
                or any(identity[name] != getattr(self.input, name)
                       for name in ('image_id', 'file_sha256', 'rgb_sha256', 'width', 'height'))):
            raise BoundaryError('INPUT_DOCUMENT_MISMATCH')
        self.doc = doc
        self.analysis_state = 'failed' if upstream_issues(doc.analysis) else 'complete'
        self._apply_selection()
        return True

    def _apply_selection(self):
        if self.doc is None:
            self.selected = []
            return
        all_ids = [c['id'] for c in self.doc.candidates]
        if self.mode == 'individual':
            if self.individual_selection is None:
                self.individual_selection = list(all_ids)
            self.selected = list(self.individual_selection)
        else:
            self.selected = all_ids

    def set_enabled(self, enabled):
        if type(enabled) is not bool:
            raise BoundaryError('MASKING_NOT_BOOL')
        if self.enabled == enabled:
            return False
        self.enabled = enabled
        self._apply_selection()
        self.changed()
        return True

    def set_mode(self, mode):
        if mode not in {'auto', 'individual'}:
            raise BoundaryError('MODE_INVALID')
        if not self.enabled or self.mode == mode:
            return False
        self.mode = mode
        self._apply_selection()
        self.changed()
        return True

    def select(self, ids):
        if not self.enabled or self.mode != 'individual' or self.doc is None:
            raise BoundaryError('INDIVIDUAL_SELECTION_REQUIRED')
        selection = api.make_selection(self.doc.analysis, self.doc.candidates, list(ids))
        if self.selected == selection['selected_ids']:
            return False
        self.selected = selection['selected_ids']
        self.individual_selection = list(self.selected)
        self.changed()
        return True

    def accept_plan(self, plan):
        if (not self.enabled or not self.doc or (plan.generation, plan.revision, plan.binding) !=
                (self.generation, self.revision, self.doc.binding)):
            return False
        validate_plan(self.doc, plan)
        if plan.selection['selected_ids'] != self.selected:
            return False
        if self.plan is not None and self.plan.token != plan.token:
            self.invalidate()
        self.plan = plan
        return True

    def preparation_token(self):
        if (not self.enabled or self.plan is None
                or self.input_blocked or self.presentation_error):
            return None
        return self.plan.token

    def bind_presentation(self):
        token = self.preparation_token()
        if token is None:
            raise BoundaryError('PREPARATION_NOT_CURRENT')
        if self._bound_presentation is None:
            self._bound_presentation = token, default_presentation(self.plan)
        return copy.deepcopy(self._bound_presentation[1])

    def original_token(self):
        if self.enabled or self.input is None or self.input_blocked:
            return None
        return api.digest(dict(kind='verified_original', generation=self.generation,
            revision=self.revision, input=self.input.input_info(), rgb=self.input.rgb_sha256,
            file=self.input.file_sha256, mode=self.mode))

    def output_token(self):
        if not self.enabled:
            return self.original_token()
        token = self.preparation_token()
        if self._bound_presentation is not None and token == self._bound_presentation[0]:
            return api.digest(dict(plan=token, style=DEFAULT_PRESENTATION,
                                   presentation=self._bound_presentation[1]))
        return None

    def current(self, token):
        return token is not None and token == self.output_token() and not self.input_blocked

    def ready_to_publish(self, token, rgb):
        if not self.current(token):
            raise BoundaryError('STALE_RENDER')
        if self.input is None:
            raise BoundaryError('INPUT_UNVERIFIED')
        self.input.validate()
        if not self.enabled:
            if (not isinstance(rgb, np.ndarray) or rgb.dtype != np.uint8
                    or rgb.shape != (self.input.height, self.input.width, 3)
                    or not np.array_equal(rgb, self.input.rgb())):
                raise BoundaryError('ORIGINAL_PIXELS_INVALID')
            return
        if ((self.plan.generation, self.plan.revision, self.plan.binding) !=
                (self.generation, self.revision, self.doc.binding)
                or self.plan.selection['selected_ids'] != self.selected):
            raise BoundaryError('STALE_RENDER')
        if any(self.doc.analysis['identity'][name] != getattr(self.input, name)
               for name in ('image_id', 'file_sha256', 'rgb_sha256', 'width', 'height')):
            raise BoundaryError('INPUT_DOCUMENT_MISMATCH')
        if upstream_issues(self.doc.analysis):
            raise BoundaryError('UPSTREAM_BLOCKED')
        if self.plan.fallback_segments and self.fallback_confirmed != self.plan.token:
            raise BoundaryError('FALLBACK_CONFIRMATION_REQUIRED')
        if self.plan.unresolved and self.incomplete_confirmed != self.plan.token:
            raise BoundaryError('INCOMPLETE_CONFIRMATION_REQUIRED')
        validate_pixels(self.doc, self.plan, rgb, self._bound_presentation[1])

    def accept_result(self, token, rgb):
        self.ready_to_publish(token, rgb)
        self.result, self.result_token = rgb, token


def render_original(proof):
    proof.validate()
    rgb = proof.rgb().copy()
    rgb.setflags(write=False)
    return rgb
