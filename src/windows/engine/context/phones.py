"""Accept a previously deferred 3-line mobile number only inside one labeled panel."""

import copy
import re
from windows.runtime.request_protocol import digest

VERSION='real-phone-v0.1'
DECLARATION=re.compile(r'(?:내|제)\s*(?:전화\s*)?번호는')
SHAPES=(re.compile(r'010-'),re.compile(r'[0-9]{4}-'),re.compile(r'[0-9]{4}'))


def apply(ocr,detection,relations,rgb,*,layout):
    result=copy.deepcopy(detection);updated=copy.deepcopy(relations)
    if not (ocr['status']==detection['status']==relations['status']=='ok'):
        return result,updated,[]
    units={u['id']:u for u in ocr['units']};panels=layout.Panels(rgb);box=layout.box;choices=[]
    for index,relation in enumerate(updated['relations']):
        if (relation['type']!='PHONE' or relation['status']!='deferred'
                or relation['reason']!='phone_continuation_without_contact_context'):
            continue
        segments=relation['value_segments']
        if len(segments)!=3 or any(not pattern.fullmatch(s['text']) for pattern,s in zip(SHAPES,segments)):continue
        chain=[units[s['block_id']] for s in segments]
        if any(s['start']!=0 or s['end']!=len(u['text']) or u['text']!=s['text'] for s,u in zip(segments,chain)):continue
        if len({u['id'] for u in chain})!=3:continue
        panel=panels.same(chain)
        if panel is None:continue
        first=box(chain[0]);h=first[3]-first[1]
        label_units=[u for u in units.values() if box(u) and panel==panels.for_unit(u)
                     and box(u)[3]<=first[1]+.1*h and first[1]-box(u)[3]<=2*h]
        label_units.sort(key=lambda u:box(u)[0])
        if not label_units or not DECLARATION.fullmatch(' '.join(u['text'].strip() for u in label_units)):continue
        # No fourth numeric row, unrelated words or another visible owner inside.
        inside=[u for u in units.values() if panel==panels.for_unit(u)]
        if {u['id'] for u in inside}!={u['id'] for u in chain+label_units}:continue
        if any(box(b)[1]<box(a)[3]-.1*h or box(b)[1]-box(a)[3]>.5*h
               or abs(box(b)[0]-box(a)[0])>.25*h for a,b in zip(chain,chain[1:])):continue
        proposed=relation['proposed_candidates']
        if len(proposed)!=1 or proposed[0]['segments']!=segments or proposed[0]['type']!='PHONE':continue
        if any(a['block_id']==b['block_id'] and a['start']<b['end'] and b['start']<a['end']
               for p in result['configs']['FULL'] for a in p['segments'] for b in segments):continue
        choices.append((index,relation,segments,label_units,panel))
    counts={s['block_id']:sum(s['block_id'] in {v['block_id'] for v in row[2]} for row in choices)
            for row in choices for s in row[2]}
    actions=[]
    for index,relation,segments,label_units,panel in choices:
        if any(counts[s['block_id']]!=1 for s in segments):continue
        rid='real-phone-r-'+digest(dict(previous=relation['id'],segments=segments))[:20]
        candidate=dict(relation['proposed_candidates'][0],id='real-phone-'+digest(segments)[:20],
                       sources=[*relation['proposed_candidates'][0]['sources'],VERSION],field_relation_ids=[rid])
        labels=[dict(block_id=u['id'],start=0,end=len(u['text']),text=u['text']) for u in label_units]
        accepted=dict(relation,id=rid,source=VERSION,status='accepted',reason='same_panel_explicit_own_number',
                      candidate_ids=[candidate['id']],proposed_candidates=[copy.deepcopy(candidate)],label_segments=labels,
                      evidence=dict(previous_relation_id=relation['id'],panel=panel,previous_evidence=relation['evidence']))
        updated['relations'][index]=accepted;result['configs']['FULL'].append(candidate)
        actions.append(dict(previous_relation=relation,candidate_id=candidate['id'],relation_id=rid,
                            label_segments=labels,panel=panel))
    return result,updated,actions
