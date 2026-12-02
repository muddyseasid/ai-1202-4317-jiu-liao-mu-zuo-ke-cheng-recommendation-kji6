from collections import Counter

from .present import render
from ..primitives import Problem, decode, fingerprint, stable


def stored(connection, owner, request):
    packet = connection.execute('SELECT * FROM served_requests WHERE owner = ? AND request_id = ?',(owner,request)).fetchone()
    if packet is None:
        return None
    attrs = {key:packet[key] for key in ('edition','signal_head','question','input_stamp')}
    attrs['result'] = decode(packet['response'])
    return attrs


def guard(connection, owner, request, message):
    digest = fingerprint(message)
    receipt = stored(connection,owner,request)
    if receipt is not None:
        original = receipt['input_stamp']
        if original != digest:
            raise Problem('REQUEST_ID_CONFLICT','request',409)
    return receipt,digest


def issue(connection, original, owner, stamp, frame, terms, retrieval, policy):
    view = render(frame,terms,retrieval,policy)
    result = view.summary()
    compact = stable(result)
    lookup = {'edition':view.edition,'signal':view.signal_head,'question':terms.original,'response':compact,
              'owner':owner,'request':view.request,'stamp':stamp}
    if original is not None:
        if stable(original['result']) == compact:
            return result
        sql = '''UPDATE served_requests SET edition=:edition,signal_head=:signal,question=:question,response=:response
                  WHERE owner=:owner AND request_id=:request AND input_stamp=:stamp'''
    else:
        sql = '''INSERT INTO served_requests (owner,request_id,input_stamp,edition,signal_head,question,response)
                 VALUES (:owner,:request,:stamp,:edition,:signal,:question,:response)'''
    written = connection.execute(sql,lookup)
    if written.rowcount != 1:
        raise Problem('REQUEST_ID_CONFLICT','request',409)
    return result


def previous(connection, actor, follows):
    saved = stored(connection,actor,follows) if follows else None
    if saved:
        return {key:saved[key] for key in ('edition','question')}
    return None


def reconcile(connection, capacity=150):
    recent = connection.execute("SELECT response FROM served_requests ORDER BY rowid DESC LIMIT ?",(capacity,))
    receipts = tuple(decode(row[0]) for row in recent)
    reasons = Counter()
    for receipt in receipts:
        counts = receipt['metrics']
        if counts['considered'] != counts['eligible'] + counts['withheld']:
            raise RuntimeError('stored disposition does not reconcile')
        reasons.update(receipt['filters'])
    return {'recent_receipts':len(receipts),'outcomes':dict(Counter(r['status'] for r in receipts)),
            'by_edition':dict(Counter(str(r['edition']) for r in receipts)),
            'observed_signal_head':max((r['signal_head'] for r in receipts),default=0),
            'uncovered':sum(not r['metrics']['query_coverage'] for r in receipts),
            'reason_totals':dict(reasons),'workshop_choices':inspect_workshop_exposure(receipts)}


def inspect_workshop_exposure(recommendations):
    from collections import Counter

    demand, teaching = Counter(), {}
    bounded = 0
    for ballot in recommendations:
        bounded += ballot['filters'].get('RECENT_EXPOSURE_LIMIT',0)
        for course in ballot['rows']:
            details = course['details']
            demand.update(details['material_overlap'])
            appearances = teaching.setdefault(details['facilitator'],Counter())
            appearances[details['prior_impressions']] += 1
    exposures = {name: {str(recent): observed for recent,observed in sorted(hist.items())}
                 for name,hist in sorted(teaching.items())}
    return {'recommendations_by_salvage_material': dict(demand), 'repeat_views_by_facilitator': exposures,
            'rejected_by_frequency_cap': bounded}
