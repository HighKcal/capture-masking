"""Restrict a terminal mask cap only at a verified flat-background ink gap.

Unsupported cases retain the legacy mask. This never promotes uncertain
geometry or extends masks. CTC geometry is an estimate, not glyph ground truth.
"""
import hashlib
import math
import re

import numpy as np

VERSION = 'terminal-ink-separator-v0.1'
TAILS = {'EMAIL': {'이래', '인데', '라고'}, 'ACCOUNT_ID': {'인데'}}


def settings():
    return dict(version=VERSION, minimum_gap=2, background='exact flat border RGB',
                orientation='horizontal, edge drift <= 0.15 height',
                separator='unique full-height blank run between adjacent token centers',
                cut='verified blank run; at most one estimated raster boundary column removed')


def restrict(mask, rgb, candidate, segment, details):
    """Return a mask and deterministic receipt; never modify either input."""
    receipt = dict(version=VERSION, status='unchanged', reason='ineligible_segment')
    typ = candidate['type']
    if typ not in TAILS or segment['status'] != 'possible':
        return mask, receipt
    source = segment['segment']
    matches = [u for u in details['units'] if u['unit_id'] == source['block_id']]
    if len(matches) != 1:
        return mask, receipt
    unit = matches[0]
    end = source['end']
    if (unit['status'] not in ('possible', 'ok') or unit['text'][source['start']:end] != source['text']
            or unit['text'][end:] not in TAILS[typ] or not re.search(r'[A-Za-z0-9]$', source['text'])):
        return mask, receipt
    last = [t for t in unit['tokens'] if t['start'] == end - 1 and t['end'] == end]
    after = [t for t in unit['tokens'] if t['start'] == end and t['end'] == end + 1]
    if len(last) != 1 or len(after) != 1:
        return mask, receipt
    mapping = segment.get('token_mapping', [])
    if not mapping or not segment.get('detail_polygons'):
        return mask, receipt
    last_index = mapping[-1]['token_index']
    spans = segment.get('full_unit_alignment', {}).get('spans', [])
    if (type(last_index) is not int or not 0 <= last_index < len(unit['tokens']) - 1
            or unit['tokens'][last_index] != last[0] or unit['tokens'][last_index+1] != after[0]
            or last[0]['text'] != unit['text'][end-1:end] or after[0]['text'] != unit['text'][end:end+1]
            or mapping[-1]['span'] != [end-1, end] or mapping[-1]['text'] != last[0]['text']
            or spans[last_index:last_index+2] != [[end-1, end], [end, end+1]]
            or segment['detail_polygons'][-1] != last[0]['polygon']):
        return mask, dict(receipt, reason='token_mapping_mismatch')
    a, b = (np.asarray(t[0]['polygon'], dtype=float) for t in (last, after))
    receipt['reason'] = 'unsupported_geometry'
    if a.shape != (4, 2) or b.shape != (4, 2) or not np.isfinite(np.r_[a, b]).all():
        return mask, receipt
    for quad in (a, b):
        height = float(np.ptp(quad[:, 1]))
        if (height < 4 or abs(quad[0, 1] - quad[1, 1]) > .15 * height
                or abs(quad[2, 1] - quad[3, 1]) > .15 * height
                or abs(quad[0, 0] - quad[3, 0]) > .15 * height
                or abs(quad[1, 0] - quad[2, 0]) > .15 * height):
            return mask, receipt
    ac, bc = float(a[:, 0].mean()), float(b[:, 0].mean())
    ah, bh = np.ptp(a[:, 1]), np.ptp(b[:, 1])
    if (abs(a[:, 1].mean()-b[:, 1].mean()) > .20*min(ah, bh)
            or min(ah, bh) < .75*max(ah, bh)):
        return mask, receipt
    if not ac < bc or float(b[:, 0].min()) < float(a[:, 0].max()):
        return mask, receipt
    both = np.r_[a, b]
    left, right = math.floor(both[:, 0].min()) - 2, math.ceil(both[:, 0].max()) + 2
    # Include the existing cap's entire vertical reach, including dilation.
    ys = np.flatnonzero(np.any(mask, axis=1))
    if not len(ys):
        return mask, receipt
    top = min(math.floor(both[:, 1].min()) - 2, int(ys.min())) - 1
    bottom = max(math.ceil(both[:, 1].max()) + 2, int(ys.max()) + 1) + 1
    if not (0 <= left < right <= rgb.shape[1] and 0 <= top < bottom <= rgb.shape[0]):
        return mask, receipt
    patch = rgb[top:bottom, left:right]
    background = patch[0, 0]
    receipt['reason'] = 'nonuniform_background'
    if not (np.all(patch[0] == background) and np.all(patch[-1] == background)):
        return mask, receipt
    foreground = np.any(patch != background, axis=2)
    occupied = foreground.any(axis=0)
    lo, hi = math.ceil(ac) - left, math.floor(bc) - left
    if not 0 <= lo < hi < len(occupied):
        return mask, receipt
    runs = []
    x = lo
    while x <= hi:
        if occupied[x]:
            x += 1
            continue
        begin = x
        while x <= hi and not occupied[x]:
            x += 1
        if begin > lo and x <= hi and occupied[begin-1] and occupied[x]:
            runs.append((begin, x))
    receipt['reason'] = 'separator_absent_or_ambiguous'
    if len(runs) != 1:
        return mask, receipt
    start, stop = runs[0]
    if stop-start < 2:
        return mask, receipt
    # Bound any clipping into the CTC estimate by its original pixel-center
    # raster: only the first boundary column may lie beyond the verified gap.
    # An interior gap several columns inside a character must not be selected.
    estimate_columns = max(0, math.floor(a[:, 0].max() - .5 + 1e-7) + 1 - (left + stop))
    if estimate_columns > 1:
        return mask, dict(receipt, reason='separator_inside_candidate_estimate')
    cut = min(left + stop, max(left + start, math.ceil(a[:, 0].max())))
    local = mask[top:bottom, left:right]
    receipt['reason'] = 'candidate_ink_not_covered'
    if not foreground[:, :start].any() or not foreground[:, stop:].any():
        return mask, receipt
    if np.any(foreground[:, :start] & ~local[:, :start]):
        return mask, receipt
    receipt['reason'] = 'no_tail_ink_overlap'
    if not np.any(foreground[:, stop:] & local[:, stop:]):
        return mask, receipt
    # The only removed pixels must lie within the verified vertical band and
    # first-tail horizontal extent; do not silently truncate any other area.
    if np.any(mask[:, right:]):
        return mask, dict(receipt, reason='mask_extends_beyond_verified_band')
    result = mask.copy()
    result[:, cut:] = False
    receipt = dict(version=VERSION, status='verified', reason=None,
                   unit_id=source['block_id'], source_end=end, band=[left, top, right, bottom],
                   gap=[left+start, left+stop], cut_x=cut, background=background.tolist(),
                   estimated_raster_columns_beyond_gap=estimate_columns,
                   band_rgb_sha256=hashlib.sha256(patch.tobytes()).hexdigest(),
                   removed_pixels=int(np.count_nonzero(mask & ~result)),
                   removed_foreground=int(np.count_nonzero(foreground & local & ~result[top:bottom, left:right])))
    return result, receipt
