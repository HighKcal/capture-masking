"""Narrow original-source corrections for one phone split and one account tail."""


from collections import Counter
import re

from windows.runtime.request_protocol import digest


VERSION = 'contact-candidates-v0.1'
PHONE_LEFT = re.compile(r'010-[0-9]{4}-')
PHONE_RIGHT = re.compile(r'-[0-9]{4}')
NUMERIC_UNIT = re.compile(r'[+0-9 \t-]+')
PHONE_LABEL = re.compile(r'전화|연락|휴대|팩스|직통')
ACCOUNT = re.compile(r'(?P<handle>@[A-Za-z0-9_]+(?:[.-][A-Za-z0-9_]+)*)인데')
ACCOUNT_TERMINAL = re.compile(r"[ \t.!?。！？…)”’\"']*")
MAX_GAP_IN_SHORTER_HEIGHTS = .35
MAX_CENTER_DELTA_IN_SHORTER_HEIGHTS = .20
MIN_HEIGHT_RATIO = .75


def eligible(ocr, detection):
    return (ocr['status'] == detection['status'] == detection['raw_names_status'] == 'ok'
            and all(detection['config_statuses'].get(name) == 'ok' for name in ('N1', 'C1', 'FULL')))


def overlap(first, second):
    return any(a['block_id'] == b['block_id'] and a['start'] < b['end'] and b['start'] < a['end']
               for a in first for b in second)


def exact_token_spans(tokens, text, start, end, first_label, next_label):
    """Find contiguous public, exact code-point tokens covering only the interval."""
    cursor = start
    selected = []
    for token in tokens:
        left, right = token['start'], token['end']
        if type(left) is not int or type(right) is not int:
            return []
        if right <= start or left >= end:
            continue
        expected = first_label if not selected else next_label
        if (left != cursor or not left < right <= end or token['label'] != expected
                or token['text'] != text[left:right]
                or any(token.get(key) for key in ('special', 'special_token_id', 'unk'))):
            return []
        selected.append(dict(start=left, end=right, label=expected))
        cursor = right
    return selected if cursor == end else []


def account_overlay(ocr, case, baseline):
    """Narrow only reproducible account_at_v1 candidates before FIELD creates relations."""
    if (baseline['id'] != case['id'] or baseline['input_case_sha256'] != digest(case)
            or case['blocks'] != [dict(id=unit['id'], text=unit['text']) for unit in ocr['units']]):
        raise ValueError('invalid_contact_candidate_input')
    if not eligible(ocr, baseline):
        return baseline, []
    configs = baseline['configs']
    c1, full = (configs[key] for key in ('C1', 'FULL'))
    texts = {block['id']: block['text'] for block in case['blocks']}
    tokens = baseline.get('raw_model', {})
    c1_replacements = {}
    full_replacements = {}
    actions = []
    known_ids = {candidate['id'] for candidate in (*c1, *full)}

    for candidate in full:
        if (candidate['type'] != 'ACCOUNT_ID' or candidate['sources'] != ['account_at_v1']
                or len(candidate['segments']) != 1):
            continue
        segment, = candidate['segments']
        block_id, start, end = (segment[key] for key in ('block_id', 'start', 'end'))
        text = texts[block_id]
        if (type(start) is not int or type(end) is not int or not 0 <= start < end <= len(text)
                or segment['text'] != text[start:end]):
            raise ValueError('invalid_account_original_slice')
        match = ACCOUNT.fullmatch(segment['text'])
        if match is None or text[:start].strip() or not ACCOUNT_TERMINAL.fullmatch(text[end:]):
            continue
        handle_end = start + match.end('handle')
        inside = exact_token_spans(tokens.get(block_id, []), text, start, handle_end, 'B-USER_ID', 'I-USER_ID')
        outside = exact_token_spans(tokens.get(block_id, []), text, handle_end, end, 'O', 'O')
        if not inside or not outside:
            continue
        matching = [item for item in c1 if item['type'] == 'ACCOUNT_ID' and item['sources'] == ['account_at_v1']
                    and item['segments'] == [segment]]
        if len(matching) != 1:
            continue
        c1_candidate, = matching
        others = (item for item in (*c1, *full) if item is not c1_candidate and item is not candidate)
        if any(overlap(item['segments'], [segment]) for item in others):
            continue
        shortened = dict(segment, end=handle_end, text=text[start:handle_end])
        cid = 'contact-account-' + digest(dict(type='ACCOUNT_ID', segments=[shortened]))[:20]
        if cid in known_ids:
            raise ValueError('account_candidate_id_collision')
        known_ids.add(cid)
        for source, replacements in ((candidate, full_replacements), (c1_candidate, c1_replacements)):
            replacements[source['id']] = dict(source, id=cid, segments=[shortened],
                                             sources=[*source['sources'], VERSION])
        actions.append(dict(candidate_id=cid, previous_c1_id=c1_candidate['id'], previous_full_id=candidate['id'],
                            block_id=block_id, start=start, end=handle_end, previous_end=end, tail='인데',
                            user_id_tokens=inside, outside_tail_tokens=outside))

    if not actions:
        return baseline, []
    updated = dict(configs, C1=[c1_replacements.get(item['id'], item) for item in c1],
                   FULL=[full_replacements.get(item['id'], item) for item in full])
    return dict(baseline, configs=updated), actions


def close_right(left, right):
    a, b = left['_g'], right['_g']
    shorter = min(a['h'], b['h'])
    gap = b['box'][0] - a['box'][2]
    center_delta = abs(a['cy'] - b['cy'])
    return (shorter / max(a['h'], b['h']) >= MIN_HEIGHT_RATIO
            and 0 <= gap <= MAX_GAP_IN_SHORTER_HEIGHTS * shorter
            and center_delta <= MAX_CENTER_DELTA_IN_SHORTER_HEIGHTS * shorter)


def same_phone_owner(field, left_owner, right_owner):
    owners = []
    for owner, conflicts in (left_owner, right_owner):
        if conflicts or (owner and (field.NEGATIVE_LABEL.search(owner['text'])
                                    or not field.CONTACT_LABEL.fullmatch(owner['text'])
                                    or not PHONE_LABEL.search(owner['text']))):
            return False
        if owner:
            owners.append(owner['id'])
    return len(set(owners)) <= 1


def extra_numeric_neighbor(units, left, right):
    return any(unit['id'] not in (left['id'], right['id'])
               and (close_right(unit, left) or close_right(right, unit))
               for unit in units)


def phone_relations(field, ocr, rgb, baseline):
    """Add strict PHONE relationship proposals to the frozen FIELD result."""
    result = field.infer_relations(ocr, rgb)
    if not eligible(ocr, baseline) or result['status'] != 'ok':
        return result
    units, _ = field.project_source(ocr)
    numeric = [unit for unit in units if NUMERIC_UNIT.fullmatch(unit['text']) and any(c.isdigit() for c in unit['text'])]
    spans = [(unit, field.trimmed_span(unit)) for unit in numeric]
    left_parts = [(unit, span) for unit, span in spans if span and PHONE_LEFT.fullmatch(span['text'])]
    right_parts = [(unit, span) for unit, span in spans if span and PHONE_RIGHT.fullmatch(span['text'])]
    if not left_parts or not right_parts:
        return result
    occupied = [item['segments'] for item in baseline['configs']['FULL']]
    occupied.extend(relation['value_segments'] for relation in result['relations'] if relation['status'] == 'accepted')
    owners = {unit['id']: field.owner_label(unit, units) for unit, _ in (*left_parts, *right_parts)}
    choices = []
    trials = result['explored_paths']
    for left, a in left_parts:
        for right, b in right_parts:
            if not close_right(left, right) or field.orient(left, right)[0] != 'right':
                continue
            trials += 1
            if trials > field.CONFIG['max_paths']:
                raise ValueError('phone_split_path_budget_exceeded')
            value = [a, b]
            if (field.blocking(left, right, units, 'right', rgb)
                    or not same_phone_owner(field, owners[left['id']], owners[right['id']])
                    or extra_numeric_neighbor(numeric, left, right)
                    or any(overlap(value, segments) for segments in occupied)):
                continue
            # Only the decision view elides the redundant leading delimiter.
            logical = [a, field.span(right, b['start'] + 1, b['end'])]
            proposals, view = field.consume('value_continuation', 'PHONE', logical, [], units)
            if len(proposals) != 1:
                continue
            identity = dict(image_id=ocr['image_id'], ocr_run_id=ocr['run_id'], kind='value_continuation',
                            type='PHONE', value_segments=value, label_segments=[])
            rid = 'r-' + digest(identity)[:20]
            proposed, = proposals
            proposed = dict(proposed, segments=value, sources=[*proposed['sources'], VERSION])
            omitted = dict(block_id=b['block_id'], offset=b['start'])
            relation = dict(identity, id=rid, source=VERSION, status='accepted',
                            reason='same_row_mobile_duplicate_separator', candidate_ids=[],
                            proposed_candidates=[proposed], view=view,
                            evidence=dict(omitted_decision_hyphen=omitted))
            receipt = dict(relation_id=rid, omitted_decision_hyphen=omitted, decision_sha256=digest(view),
                           source_ranges=[{key: span[key] for key in ('block_id', 'start', 'end')} for span in value])
            choices.append((left['id'], right['id'], relation, receipt))

    counts = Counter(unit_id for a, b, _, _ in choices for unit_id in (a, b))
    unique = [(relation, receipt) for a, b, relation, receipt in choices if counts[a] == counts[b] == 1]
    if not unique:
        return result
    relations, receipts = zip(*unique)
    existing_ids = {relation['id'] for relation in result['relations']}
    if existing_ids.intersection(relation['id'] for relation in relations):
        raise ValueError('phone_split_relation_id_collision')
    return dict(result, relations=[*result['relations'], *relations], phone_split_actions=list(receipts))
