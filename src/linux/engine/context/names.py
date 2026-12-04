"""Bounded, original-source NAME corrections; no model inference or name list.

Only FULL changes. OCR/model evidence and historical stage snapshots remain
unchanged. Geometry and RGB provide local context, never replacement offsets.
"""
import copy
import hashlib
import json
import re

import cv2
import numpy as np


VERSION = 'real-names-v0.1'
HANGUL = re.compile(r'[가-힣]+')
CLOCK = re.compile(r'(?:(?:오전|오후)\s*(?:[1-9]|1[0-2])|(?:[01]?\d|2[0-3]))\s*:\s*[0-5]\d')
ROLE = set(('엄마 아빠 어머니 아버지 할아버지 할머니 형 누나 언니 오빠 동생 팀장 팀장님 부장 부장님 '
            '과장 과장님 사장님 선생님 연구원 교수 기자 작가 배우 관리자 운영자 진행자 사용자 담당자 '
            '고객 고객님 친구 본인 이름 성명 없음 익명 비공개 미입력 미정 담당 미등록 확인 필요 그녀 '
            '그분 여러분 우리 모두 고모 이모 삼촌 숙모 조부 조모 조카 친척 부모 자녀 가족 사람 인원 '
            '직원 선임 후임 연구자 강사 강연자 수강생 방문객 보호자 운영진 당직자 야간당직자 '
            '보조관리자 게스트 고객상담원 상담원 사회자 접수자 관람객 안내원 책임자').split())
PLACEHOLDERS = set('없음 미정 익명 비공개 미등록 미입력 성명 이름 값 내용 입력 예정 선택 이름값 입력값 이름없음 해당없음'.split())
RELATION = re.compile(r'(?:내|제)\s*(?:여자\s*친구|남자\s*친구|여친|남친|친구|동료|누나|형|동생|언니|오빠|'
                      r'아버지|어머니|엄마|아빠|배우자|아내|남편)(?:임|이야|야|입니다|예요|이에요|이다)'
                      r'[\s!?！？.,。~ㅋㅎ하]*')
# General action nouns, not person names or observed fragment characters.
VERB_NOUNS = frozenset(('준비 포함 확인 정리 공유 추가 삭제 선택 수정 저장 입력 전달 첨부 제출 연락 신청 '
                        '등록 설정 검토 작성 복사 이동 계산 시작 종료 참고 예약 안내 처리 검사 완료 결정 접수 '
                        '취소 비교 변경 측정 인식').split())
VERB_ENDING = re.compile(r'(?:해|해서|해도|해요|했어|했다|했습니다|하고|하며|하면|하는|한|할|하기|합니다|하세요|하십시오)[,，.!?！？。]*')


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                    separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def key(candidate):
    return candidate['type'], tuple((s['block_id'], s['start'], s['end']) for s in candidate['segments'])


def span(unit):
    return dict(block_id=unit['id'], start=0, end=len(unit['text']), text=unit['text'])


def overlap(a, b):
    return any(x['block_id'] == y['block_id'] and x['start'] < y['end'] and y['start'] < x['end']
               for x in a for y in b)


def eligible(ocr, baseline, detection, relations):
    return (ocr.get('status') == baseline.get('raw_names_status') == detection.get('status')
            == relations.get('status') == 'ok'
            and all(s == 'ok' for s in detection.get('config_statuses', {}).values())
            and all(baseline.get('config_statuses', {}).get(k) == 'ok' for k in ('N1', 'C1', 'FULL')))


def validate(units, candidates):
    for candidate in candidates:
        if candidate['type'] != 'NAME':
            continue
        for s in candidate['segments']:
            text = units[s['block_id']]['text']
            a, z = s['start'], s['end']
            if (type(a) is not int or type(z) is not int or not 0 <= a < z <= len(text)
                    or s['text'] != text[a:z]):
                raise ValueError('invalid_real_name_source_interval')


def excluded(text):
    return (text in ROLE or text in PLACEHOLDERS
            or any(text == role + honor for role in ROLE for honor in ('님', '씨')))


def same_row(a, b):
    h, hh = a[3] - a[1], b[3] - b[1]
    return min(h, hh) >= .65 * max(h, hh) and abs((a[1] + a[3] - b[1] - b[3]) / 2) <= .3 * min(h, hh)


def close_right(a, b):
    h = min(a[3] - a[1], b[3] - b[1])
    return same_row(a, b) and -.2 * h <= b[0] - a[2] <= .75 * h


def rows_for(units, panel, panels, layout):
    """Decision-only rows. No joined string becomes a source coordinate."""
    rows = []
    entries = [(u, layout.box(u)) for u in units if panels.for_unit(u) == panel]
    for unit, b in sorted(entries, key=lambda p: ((p[1][1] + p[1][3]) / 2, p[1][0])):
        matches = [r for r in rows if same_row(r['box'], b)]
        if len(matches) == 1:
            row = matches[0]
            row['units'].append(unit)
            a = row['box']
            row['box'] = [min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])]
        else:
            rows.append(dict(box=list(b), units=[unit]))
    for row in rows:
        row['units'].sort(key=lambda u: layout.box(u)[0])
    return sorted(rows, key=lambda r: ((r['box'][1] + r['box'][3]) / 2, r['box'][0]))


def relation_evidence(unit, all_units, panels, layout):
    panel = panels.for_unit(unit)
    if panel is None:
        return None
    rows = rows_for(all_units, panel, panels, layout)
    matches = [r for r in rows if any(u['id'] == unit['id'] for u in r['units'])]
    if len(matches) != 1:
        return None
    members = matches[0]['units']
    # The target must start this message row, not be embedded in another phrase.
    if members[0]['id'] != unit['id'] or not 2 <= len(members) <= 5:
        return None
    if any(not close_right(layout.box(a), layout.box(b)) for a, b in zip(members, members[1:])):
        return None
    view = ' '.join(u['text'] for u in members[1:])
    if not RELATION.fullmatch(view):
        return None
    return dict(panel=panel, relationship_segments=[span(u) for u in members[1:]],
                decision_text=view, mapping='each relationship segment is an original whole unit')


def wrapped_verb(candidate, all_units, panels, layout):
    s, = candidate['segments']
    unit = next(u for u in all_units if u['id'] == s['block_id'])
    if s != span(unit) or len(s['text']) != 1 or not HANGUL.fullmatch(s['text']):
        return None
    panel = panels.for_unit(unit)
    if panel is None:
        return None
    rows = rows_for(all_units, panel, panels, layout)
    if len(rows) < 3:
        return None
    positions = [i for i, r in enumerate(rows) if r['units'][-1]['id'] == unit['id']]
    if len(positions) != 1 or positions[0] + 1 == len(rows):
        return None
    i, = positions
    row, after = rows[i], rows[i + 1]
    following = after['units'][0]
    a, b = layout.box(unit), layout.box(following)
    h, hh = a[3] - a[1], b[3] - b[1]
    p = panel['box']
    # A paragraph wrap reaches the container's right edge, then resumes at its
    # established left margin. An arbitrary nearby new message is insufficient.
    if (min(h, hh) < .65 * max(h, hh) or not -.25 * min(h, hh) <= b[1] - a[3] <= .65 * max(h, hh)
            or not 0 <= p[2] - a[2] <= 1.5 * h
            or not 0 <= b[0] - p[0] <= 1.1 * hh
            or sum(abs(r['box'][0] - b[0]) <= .5 * hh for r in rows) < 3):
        return None
    joined = unit['text'] + following['text']
    lemmas = [stem for stem in VERB_NOUNS if joined.startswith(stem) and VERB_ENDING.fullmatch(joined[len(stem):])]
    if len(lemmas) != 1:
        return None
    return dict(panel=panel, continuation_segment=span(following), decision_text=joined,
                common_action_noun=lemmas[0], mapping='original head + next-row first original unit',
                row_end_box=row['box'], next_row_box=after['box'])


def avatar_components(rgb):
    """Theme-independent connected foreground shapes against border background."""
    pixels = np.asarray(rgb)
    if pixels.ndim != 3 or pixels.shape[2] < 3:
        return []
    pixels = pixels[:, :, :3]
    border = np.concatenate((pixels[0], pixels[-1], pixels[:, 0], pixels[:, -1]))
    quantized = border // 8
    colors, counts = np.unique(quantized, axis=0, return_counts=True)
    q = colors[counts.argmax()]
    selected = np.all(quantized == q, axis=1)
    if selected.mean() < .6:
        return []
    background = np.median(border[selected], axis=0).astype(np.int16)
    mask = np.any(np.abs(pixels.astype(np.int16) - background) > 18, axis=2).astype(np.uint8)
    _, labels, stats, _ = cv2.connectedComponentsWithStats(mask, 8)
    height, width = mask.shape
    components = []
    for component_id, stat in enumerate(stats[1:], 1):
        x, y, w, h, area = (int(v) for v in stat)
        if (x <= 0 or y <= 0 or x + w >= width or y + h >= height
                or min(w, h) < 8 or not .75 <= w / h <= 1.3 or not .62 <= area / (w * h) <= .95):
            continue
        crop = (labels[y:y + h, x:x + w] == component_id).astype(np.uint8)
        silhouette = cv2.resize(crop, (24, 24), interpolation=cv2.INTER_NEAREST).astype(bool)
        components.append(dict(box=[x, y, x + w, y + h], area=area,
                               background=[int(v) for v in background], silhouette=silhouette))
    return components


def sender_proof(unit, units, panels, layout, avatars):
    b = layout.box(unit)
    if b is None or panels.for_unit(unit) is not None:
        return None
    h = b[3] - b[1]
    cy = (b[1] + b[3]) / 2
    avatar_matches = []
    for avatar in avatars:
        a = avatar['box']
        ah, aw = a[3] - a[1], a[2] - a[0]
        if (1.4 * h <= min(aw, ah) <= max(aw, ah) <= 3.4 * h
                and .2 * h <= b[0] - a[2] <= 1.5 * h
                and cy - .5 * h <= (a[1] + a[3]) / 2 <= cy + 1.2 * h):
            avatar_matches.append(avatar)
    if len(avatar_matches) != 1:
        return None
    choices = {}
    for message in units:
        panel = panels.for_unit(message)
        if panel is None:
            continue
        p = panel['box']
        if not (-.1 * h <= p[1] - b[3] <= 1.05 * h and abs(p[0] - b[0]) <= .8 * h):
            continue
        clocks = []
        for clock in units:
            if not CLOCK.fullmatch(clock['text'].strip()):
                continue
            t = layout.box(clock)
            if t is None or panels.for_unit(clock) is not None:
                continue
            th, tc = t[3] - t[1], (t[1] + t[3]) / 2
            if (.45 * h <= th <= 1.25 * h and -.2 * h <= t[0] - p[2] <= 3 * h
                    and p[1] + .3 * (p[3] - p[1]) <= tc <= p[3] + .65 * h):
                clocks.append(clock)
        if len(clocks) == 1:
            choices[digest(panel)] = dict(panel=panel, clock_segment=span(clocks[0]))
    if len(choices) != 1:
        return None
    avatar, = avatar_matches
    proof, = choices.values()
    return dict(proof, avatar_box=avatar['box'], avatar_area=avatar['area'],
                background=avatar['background'], _silhouette=avatar['silhouette'])


def apply(ocr, baseline, detection, relations, rgb, *, layout):
    """Return detection, relations, actions; skip all changes on upstream failure."""
    if not eligible(ocr, baseline, detection, relations):
        return detection, relations, []
    units = {u['id']: u for u in ocr['units']}
    if len(units) != len(ocr['units']) or baseline['id'] != detection['id']:
        raise ValueError('invalid_real_name_input_identity')
    original = detection['configs']['FULL']
    validate(units, original + baseline.get('raw_names', []))
    full = copy.deepcopy(original)
    actions = []
    panels = layout.Panels(rgb)
    all_units = list(units.values())
    raw_keys = {key(p) for p in baseline.get('raw_names', [])}
    seeds = [p for p in original if p['type'] == 'NAME' and key(p) in raw_keys and len(p['segments']) == 1]
    seed_texts = {p['segments'][0]['text'] for p in seeds if HANGUL.fullmatch(p['segments'][0]['text'])
                  and len(p['segments'][0]['text']) >= 2 and not excluded(p['segments'][0]['text'])}

    def add(unit, reason, evidence):
        segment = span(unit)
        if any(overlap([segment], p['segments']) for p in full):
            return
        identity = dict(case_id=baseline['id'], type='NAME', segments=[segment], reason=reason)
        candidate = dict(id='real-name-' + digest(identity)[:20], type='NAME', segments=[segment],
                         sources=[VERSION], real_name_evidence=dict(reason=reason, **copy.deepcopy(evidence)))
        if any(p['id'] == candidate['id'] for p in full):
            raise ValueError('real_name_identity_collision')
        full.append(candidate)
        actions.append(dict(action='add', reason=reason, candidate=copy.deepcopy(candidate),
                            evidence=copy.deepcopy(evidence)))

    for unit in all_units:
        if unit['text'] not in seed_texts:
            continue
        witnesses = [p for p in seeds if p['segments'][0]['text'] == unit['text']
                     and p['segments'][0]['block_id'] != unit['id']]
        evidence = relation_evidence(unit, all_units, panels, layout) if witnesses else None
        if evidence is not None:
            add(unit, 'raw_backed_repeated_name_with_relationship_identity',
                dict(evidence, witness_candidates=copy.deepcopy(witnesses)))

    referenced = {cid for r in relations['relations']
                  for field in ('candidate_ids', 'supported_candidate_ids') for cid in r.get(field, [])}
    referenced.update(p.get('id') for r in relations['relations'] for p in r.get('proposed_candidates', []))
    for candidate in list(full):
        if (candidate['type'] != 'NAME' or len(candidate['segments']) != 1 or key(candidate) not in raw_keys
                or candidate['id'] in referenced or candidate.get('field_relation_ids')
                or any(overlap(candidate['segments'], r.get('value_segments', [])) for r in relations['relations'])):
            continue
        evidence = wrapped_verb(candidate, all_units, panels, layout)
        if evidence is not None:
            full.remove(candidate)
            actions.append(dict(action='remove', reason='line_wrapped_common_verb_fragment',
                                original_candidate=copy.deepcopy(candidate), evidence=evidence))

    avatars = avatar_components(rgb)
    senders = []
    for unit in all_units:
        if not 2 <= len(unit['text']) <= 4 or not HANGUL.fullmatch(unit['text']) or excluded(unit['text']):
            continue
        if any(overlap([span(unit)], p['segments']) for p in full):
            continue
        tokens = baseline.get('raw_model', {}).get(unit['id'], [])
        if not tokens or any(t.get('label') != 'O' or t.get('special') or t.get('unk') for t in tokens):
            continue
        proof = sender_proof(unit, all_units, panels, layout, avatars)
        if proof is not None:
            senders.append((unit, proof))
    for unit, proof in senders:
        b = layout.box(unit)
        h = b[3] - b[1]
        corroborating = []
        for other, other_proof in senders:
            if other['id'] == unit['id'] or other['text'] != unit['text']:
                continue
            a = layout.box(other)
            hh = a[3] - a[1]
            if (abs(a[0] - b[0]) > .5 * min(h, hh) or min(h, hh) < .75 * max(h, hh)
                    or abs(a[1] - b[1]) < 2 * max(h, hh)):
                continue
            first, second = proof['_silhouette'], other_proof['_silhouette']
            if np.count_nonzero(first & second) / np.count_nonzero(first | second) >= .7:
                corroborating.append(dict(sender_segment=span(other),
                                          proof={k: v for k, v in other_proof.items() if k != '_silhouette'}))
        if corroborating:
            evidence = {k: v for k, v in proof.items() if k != '_silhouette'}
            add(unit, 'repeated_sender_slot_with_avatar_bubble_clock',
                dict(evidence, corroborating_sender_slots=corroborating))

    if not actions:
        return detection, relations, []
    validate(units, full)
    if len({key(p) for p in full}) != len(full) or len({p['id'] for p in full}) != len(full):
        raise ValueError('duplicate_real_name_candidate')
    protected = lambda ps: [p for p in ps if p['type'] != 'NAME']
    if protected(full) != protected(original):
        raise ValueError('protected_real_name_candidate_changed')
    result = copy.deepcopy(detection)
    result['configs']['FULL'] = full
    return result, relations, actions
