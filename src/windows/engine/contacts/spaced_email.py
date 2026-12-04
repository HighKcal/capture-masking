"""Context-gated ASCII emails with horizontal gaps beside @ or domain dots.

Decision text alone loses gaps. Candidates keep exact original half-open Unicode
code-point slices, including source whitespace. Separate OCR units can join only
on one row inside the same visually established message panel.
"""

import copy
import re
import unicodedata

from windows.runtime.request_protocol import digest


VERSION = 'spaced-email-v0.1'
ATOM = r"[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+"
LOCAL = ATOM + r'(?:\.' + ATOM + r')*'
LABEL = r'[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?'
ADDRESS = re.compile(r'(?<![\w.@+\-])' + LOCAL + r'[ \t]*@[ \t]*' + LABEL
                     + r'(?:[ \t]*\.[ \t]*' + LABEL + r')+(?![\w@\-])')
MAIL = re.compile(r'(?:이[ \t]*메일|전자[ \t]*우편|메일|e-?mail)', re.I)
REQUEST = re.compile(r'(?:알려|보내[ \t]*줘|보내[ \t]*주|적어[ \t]*줘|적어[ \t]*주|남겨[ \t]*줘|남겨[ \t]*주|어디|뭐)')
SPACING = re.compile(r'(?:공백|띄어[ \t]*쓰기|빈[ \t]*칸|space)', re.I)
REMOVE = re.compile(r'(?:빼|제거|없애|제외|지워|붙여|없이|remove|omit)', re.I)
MARK = re.compile(r'(?:@|골뱅이|점|dot)', re.I)
AT_MARK = re.compile(r'(?:@|골뱅이)')
EXCLUDED = re.compile(r'(?:코드|소스|파일|폴더|경로|변수|함수|열[ \t]*구분|명령|정규[ \t]*식|'
                      r'code|source|filename|file[ \t]*name|path|variable|column|regex|mailto:|://|[<>{};`])', re.I)
INLINE_LABEL = re.compile(r'(?:(?:내|제|연락|수신|회신)[ \t]*)?(?:이[ \t]*메일|전자[ \t]*우편|메일|e-?mail)'
                          r'(?:[ \t]*주소)?[ \t]*[:：=＝]?[ \t]*', re.I)
POTENTIAL_GAP = re.compile(r'[ \t]+@|@[ \t]+|[ \t]+\.|\.[ \t]+|@[ \t]*$|^[ \t]*@')
DOMAIN_DOT_BOUNDARY = re.compile(r'\.[ \t]*$|^[ \t]*\.')


def refs(segments):
    return {(s['block_id'], i) for s in segments for i in range(s['start'], s['end'])}


def normalize(raw):
    """판단용 이메일의 허용된 @/도메인 점 주변 공백만 제거한다. 원문 구간은 별도 보존한다."""
    local, domain = raw.split('@')
    # The extractor never permits gaps at local-part dots or inside tokens.
    return local.rstrip(' \t') + '@' + re.sub(r'[ \t]*\.[ \t]*', '.', domain.lstrip(' \t'))


def _segments(mapping, start, end, units):
    """view [start, end)를 원문 구간으로 복원하고 OCR 조각 사이 가상 공백은 생략한다.

    이 모듈의 None은 _joined가 넣은 조각 구분자다. recall.normalize_view의
    이메일 라벨 구분자와 의미가 달라, None을 거절하는 그쪽 복원 함수와 합치지 않는다.
    """
    groups = []
    for ref in mapping[start:end]:
        if ref is None:
            continue  # An OCR-fragment separator has no source code point.
        uid, index = ref
        if groups and groups[-1][0] == uid and groups[-1][2] == index:
            groups[-1][2] += 1
        else:
            groups.append([uid, index, index + 1])
    return [dict(block_id=uid, start=a, end=z, text=units[uid]['text'][a:z]) for uid, a, z in groups]


def _views(units, panels, box):
    # Always retain the single original unit. Multi-unit views never cross rows,
    # bubble components, wide column gaps, or intervening nonadjacent units.
    for u in units:
        yield u['text'], [(u['id'], i) for i in range(len(u['text']))], [u]
    groups = {}
    for u in units:
        panel, b = panels.for_unit(u), box(u)
        if panel is not None and b is not None:
            groups.setdefault(tuple(panel['box']), []).append(u)
    for group in groups.values():
        group.sort(key=lambda u: (box(u)[1], box(u)[0]))
        rows = []
        for u in group:
            b = box(u)
            row = next((r for r in rows if min(box(r[0])[3], b[3]) - max(box(r[0])[1], b[1])
                        >= .7 * min(box(r[0])[3] - box(r[0])[1], b[3] - b[1])), None)
            if row is None:
                rows.append([u])
            else:
                row.append(u)
        for row in rows:
            row.sort(key=lambda u: box(u)[0])
            chain = []
            for u in row:
                if chain:
                    a, b = box(chain[-1]), box(u)
                    if b[0] < a[2] or b[0] - a[2] > min(a[3] - a[1], b[3] - b[1]):
                        if len(chain) > 1:
                            yield _joined(chain)
                        chain = []
                chain.append(u)
            if len(chain) > 1:
                yield _joined(chain)


def _joined(chain):
    text, mapping = '', []
    for u in chain:
        if text:
            text += ' '
            mapping.append(None)
        text += u['text']
        mapping.extend((u['id'], i) for i in range(len(u['text'])))
    return text, mapping, chain


def _excluded(text):
    assignments = re.findall(r'(?:^|[ \t])([A-Za-z_][A-Za-z0-9_-]*)[ \t]*=', text)
    return EXCLUDED.search(text) or any(not MAIL.fullmatch(name) for name in assignments)


def _panel_veto(segments, all_units, panels, panel):
    for u in all_units:
        if panel != panels.for_unit(u):
            continue
        residual = list(u['text'])
        for s in segments:
            if s['block_id'] == u['id']:
                residual[s['start']:s['end']] = ' ' * (s['end'] - s['start'])
        residual = ''.join(residual).strip()
        if _excluded(residual) or '@' in residual:
            return True
        # A separate ASCII token can be a detached local/domain continuation.
        if residual and not INLINE_LABEL.fullmatch(residual) and re.fullmatch(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~@ -]+", residual):
            return True
    return False


def _context(text, start, end, owners, all_units, panels, box, segments):
    outside = text[:start] + ' ' * (end - start) + text[end:]
    if _excluded(outside):
        return None
    # A mail field on this same OCR row is direct evidence of the value owner.
    prefix = text[:start]
    panel = panels.same(owners)
    if panel is not None and _panel_veto(segments, all_units, panels, panel):
        return None
    if INLINE_LABEL.fullmatch(prefix):
        return dict(kind='same_row_mail_label', block_ids=[u['id'] for u in owners])
    if panel is None:
        return None
    bounds = [box(u) for u in owners]
    left, top = min(b[0] for b in bounds), min(b[1] for b in bounds)
    right, bottom = max(b[2] for b in bounds), max(b[3] for b in bounds)
    height = max(b[3] - b[1] for b in bounds)
    found = []
    for u in all_units:
        b, value = box(u), u['text']
        if u in owners or b is None or _excluded(value):
            continue
        gap = max(top - b[3], b[1] - bottom, 0)
        overlap = min(right, b[2]) - max(left, b[0])
        if gap > 4 * height or overlap < .25 * min(right - left, b[2] - b[0]):
            continue
        # A nearby code/file explanation makes this reconstruction ambiguous.
        if MAIL.search(value) and REQUEST.search(value):
            kind = 'nearby_explicit_mail_request'
        elif SPACING.search(value) and REMOVE.search(value) and MARK.search(value) and (AT_MARK.search(value) or MAIL.search(value)):
            kind = 'nearby_explicit_spacing_cue'
        else:
            continue
        # Context must itself belong to a message panel. A document heading or
        # text in the image-border background cannot authorize another column.
        if panels.for_unit(u) is None:
            continue
        between = [v for v in all_units if v not in owners and v is not u and box(v) is not None
                   and min(bottom, b[3]) <= box(v)[1] and box(v)[3] <= max(top, b[1])
                   and panels.for_unit(v) is not None]
        if between:
            continue
        found.append(dict(kind=kind, block_ids=[u['id']], panel=panels.for_unit(u)))
    return min(found, key=lambda v: (v['kind'], v['block_ids'])) if found else None


def apply(ocr, case, detection, relations, rgb, legacy_contacts, *, layout):
    if (case['blocks'] != [dict(id=u['id'], text=u['text']) for u in ocr['units']]
            or detection.get('input_case_sha256') != digest(case)
            or 'spaced_email_audit' in detection or 'spaced_email_stage' in relations):
        raise ValueError('invalid_spaced_email_input')
    result, updated = copy.deepcopy(detection), copy.deepcopy(relations)
    units = {u['id']: u for u in ocr['units']}
    # Adjacent OCR fragments can supply a horizontal separator on either side
    # of a domain dot. Geometry still decides whether they may share a view.
    dot_boundary = len(units) > 1 and any(DOMAIN_DOT_BOUNDARY.search(u['text']) for u in units.values())
    if (not any('@' in u['text'] for u in units.values())
            or not (dot_boundary or any(POTENTIAL_GAP.search(u['text']) for u in units.values()))):
        return result, updated, []
    panels, box = layout.Panels(rgb), layout.box
    proposals = {}
    for text, mapping, chain in _views(list(units.values()), panels, box):
        for match in ADDRESS.finditer(text):
            raw = match.group()
            normalized = normalize(raw)
            if raw == normalized:
                continue
            # Do not rescue a suffix of a broken mailbox, Unicode domain, code,
            # or a local part separated at an unsupported dot/word gap.
            prefix, suffix = text[:match.start()], text[match.end():]
            if (re.search(r'[.@][ \t]*$', prefix)
                    or re.match(r'[ \t]*[.。｡．][ \t]*[\w-]', suffix)
                    or re.search(r'[A-Za-z0-9_][ \t]+$', prefix) and not INLINE_LABEL.fullmatch(prefix)
                    or prefix and (unicodedata.category(prefix[-1]).startswith('M') or unicodedata.category(prefix[-1]) == 'Cf')
                    or suffix and (unicodedata.category(suffix[0]).startswith('M') or unicodedata.category(suffix[0]) == 'Cf')):
                continue
            found, _ = legacy_contacts(dict(id='spaced-email-decision', blocks=[dict(id='value', text=normalized)], links=[]))
            if not any(p['type'] == 'EMAIL' and p['segments'] == [dict(block_id='value', start=0, end=len(normalized), text=normalized)] for p in found):
                continue
            segments = _segments(mapping, match.start(), match.end(), units)
            owners = [u for u in chain if u['id'] in {s['block_id'] for s in segments}]
            context = _context(text, *match.span(), owners, list(units.values()), panels, box, segments)
            if context is None:
                continue
            identity = dict(type='EMAIL', segments=segments)
            cid = 'spaced-email-' + digest(identity)[:20]
            proposals[cid] = dict(identity, id=cid, sources=[VERSION],
                                  spaced_email_evidence=dict(normalized=normalized, context=context,
                                                            normalization='horizontal_gaps_at_at_or_domain_dots_only'))
    actions, replacements = [], {}
    for candidate in proposals.values():
        new = refs(candidate['segments'])
        overlaps = [p for p in result['configs']['FULL'] if p['type'] in ('EMAIL', 'ACCOUNT_ID') and new & refs(p['segments'])]
        if any(not refs(p['segments']) < new for p in overlaps):
            continue
        if any(p['id'] == candidate['id'] for p in result['configs']['FULL']):
            raise ValueError('spaced_email_id_collision')
        for old in overlaps:
            result['configs']['FULL'].remove(old)
            replacements[old['id']] = candidate['id']
        result['configs']['FULL'].append(candidate)
        actions.append(dict(candidate_id=candidate['id'], segments=candidate['segments'],
                            context=candidate['spaced_email_evidence']['context'], removed_candidates=overlaps))
    for relation in updated.get('relations', []):
        old = relation.get('candidate_ids', [])
        if any(cid in replacements for cid in old):
            relation['pre_spaced_email_candidate_ids'] = list(old)
            relation['candidate_ids'] = list(dict.fromkeys(replacements.get(cid, cid) for cid in old
                                                         if cid not in replacements or relation['type'] == 'EMAIL'))
    return result, updated, actions
