"""Recover an existing ASCII email match rejected only for a listed Korean tail."""


import re
import unicodedata

from windows.runtime.request_protocol import digest


VERSION = 'email-tail-v0.1'
TAILS = ('이래', '이래요', '인데', '인데요', '라고', '라고요', '이야')
TAIL = re.compile('|'.join(sorted(TAILS, key=len, reverse=True)))
EAI = re.compile(r'국제화|비ASCII|비아스키|유니코드|(?<![A-Za-z0-9_])EAI(?![A-Za-z0-9_])', re.I)
MAILBOX = frozenset(".!#$%&'*+/=?^_`{|}~-@")
DOMAIN_DOTS = frozenset('.。｡．')
PUNCTUATION = frozenset("!?！？,，、:：;；…)]}）］｝〉》」』】”’\"'")


def mailbox_character(character):
    return (unicodedata.category(character)[0] in 'LNM'
            or unicodedata.category(character) == 'Cf'
            or character in DOMAIN_DOTS
            or unicodedata.normalize('NFKC', character) in MAILBOX)


def terminal_boundary(text, index):
    # A period followed by domain material may continue a Unicode domain.
    while index < len(text) and text[index] in DOMAIN_DOTS:
        index += 1
    return index == len(text) or text[index].isspace() or text[index] in PUNCTUATION


def overlap(segments, block_id, start, end):
    return any(segment['block_id'] == block_id and segment['start'] < end and start < segment['end']
               for segment in segments)


def supplement(ocr, case, baseline, legacy_contacts):
    """Overlay C1/FULL for postprocessing and preserve the received NER artifact."""
    if ('email_tail_audit' in baseline or baseline['id'] != case['id']
            or baseline.get('input_case_sha256') != digest(case)
            or case['blocks'] != [dict(id=unit['id'], text=unit['text']) for unit in ocr['units']]):
        raise ValueError('invalid_email_tail_input')
    configs = baseline['configs']
    before = configs['FULL']
    eligible = (ocr['status'] == baseline['raw_names_status'] == baseline['status'] == 'ok'
                and all(baseline['config_statuses'].get(key) == 'ok' for key in ('C1', 'N1', 'FULL')))
    additions = []
    actions = []
    if eligible:
        existing = [candidate['segments'] for candidate in (*before, *configs['C1'])]
        ids = {candidate['id'] for candidate in (*before, *configs['C1'])}
        for block in case['blocks']:
            text, block_id = block['text'], block['id']
            if '@' not in text or TAIL.search(text) is None:
                continue
            # Legacy audit coordinates are relative to a view and omit block IDs.
            # Use the unchanged single block so every receipt has an exact owner.
            _, legacy_audit = legacy_contacts(dict(id=case['id'], blocks=[block], links=[]))
            for record in legacy_audit:
                if (record['view'] != 'original' or record['type'] != 'EMAIL'
                        or record['action'] != 'reject' or record['reason'] != 'nonascii_or_ambiguous_domain_tail'):
                    continue
                start, end = record['start'], record['end']
                if type(start) is not int or type(end) is not int or not 0 <= start < end <= len(text):
                    raise ValueError('invalid_email_tail_receipt')
                tail = TAIL.match(text, end)
                body = text[start:end]
                if (tail is None or not terminal_boundary(text, tail.end())
                        or not body.isascii() or body.count('@') != 1 or any(char.isspace() for char in body)
                        or (start and mailbox_character(text[start - 1]))
                        or EAI.search(text, 0, start) or EAI.search(text, tail.end())):
                    continue
                if any(overlap(segments, block_id, start, end) for segments in existing):
                    continue
                segments = [dict(block_id=block_id, start=start, end=end, text=body)]
                identity = dict(type='EMAIL', segments=segments)
                cid = 'email-tail-' + digest(identity)[:20]
                if cid in ids:
                    raise ValueError('email_tail_candidate_id_collision')
                ids.add(cid)
                existing.append(segments)
                additions.append(dict(identity, id=cid, sources=[VERSION]))
                actions.append(dict(action='admitted_legacy_tail_rejection', candidate_id=cid, block_id=block_id,
                                    start=start, end=end, tail_end=tail.end(), tail=tail.group(),
                                    legacy_reason=record['reason']))
    full = [*before, *additions] if additions else before
    audit = dict(version=VERSION, status='applied' if eligible else 'skipped_upstream',
                 input_case_sha256=baseline['input_case_sha256'], before_full_sha256=digest(before),
                 after_full_sha256=digest(full), actions=actions)
    if additions:
        configs = dict(configs, C1=[*configs['C1'], *additions], FULL=full)
    return dict(baseline, configs=configs, email_tail_audit=audit), audit
