from collections import defaultdict
from ..primitives import Problem


def apply_changes(previous, incoming):
    latest_rows = dict(previous.rows)
    removed = previous.tombstones.copy()
    audiences = previous.scoped.copy()
    compatibility = {identifier:max(row['revision'],removed.get(identifier,0)) for identifier,row in latest_rows.items()}
    compatibility.update({identifier:version for identifier,version in removed.items() if identifier not in compatibility})
    accepted, skipped = set(), set()
    for addition in incoming:
        ident = addition['key']
        old = compatibility.get(ident,0)
        rev = addition['revision']
        if rev == old:
            if not (latest_rows.get(ident) == addition or (addition['withdraw'] and removed.get(ident) == rev)):
                raise Problem('EDITION_RECORD_CONFLICT',ident,409)
            skipped.add(ident)
            continue
        if rev < old:
            raise Problem('STALE_SOURCE_REVISION',ident,409)
        accepted.add(ident)
        if addition['withdraw']:
            removed[ident] = rev
            latest_rows.pop(ident,None)
            audiences.pop(ident,None)
        else:
            latest_rows[ident] = addition
            audiences[ident] = list(addition['audience'])
    return latest_rows,removed,audiences,sorted(accepted),sorted(skipped)


def recover_rows(active, archive):
    precedence = sorted(archive.rows.values(),key=lambda entry:(entry['revision'],entry['key']))
    view = {}
    for entry in precedence:
        ref = entry['key']
        if entry['revision'] <= active.tombstones.get(ref,0):
            continue
        values = entry['audience']
        latest = active.scoped.get(ref,values)
        intersection = set(values).intersection(latest)
        if 'all' in values:
            intersection.update(latest)
        if 'all' in latest:
            intersection.update(values)
        view[ref] = dict(entry,audience=sorted(intersection))
    return view,active.tombstones.copy(),active.scoped.copy()


def material_sessions(classes):
    allocation = defaultdict(list)
    out_of_seats = []
    for session, listing in sorted(classes.items()):
        workshop = listing['fields']
        if workshop['free_seats'] == 0:
            out_of_seats.append(session)
        else:
            for stock in workshop['materials']:
                allocation[stock].append({'course': session, 'tools_for_course': sorted(workshop['tools']),
                                          'skill_floor': workshop['skill'], 'facilitator': workshop['facilitator'],
                                          'remaining_seats': workshop['free_seats']})
    return allocation, out_of_seats


def summarize_change(before, after):
    survivors, sold_out = material_sessions(after)
    previous, _ = material_sessions(before)
    covered = []
    transfers = []
    for material, choices in sorted(survivors.items()):
        facilitators = {choice['facilitator'] for choice in choices}
        accessible = [choice['course'] for choice in choices if choice['skill_floor'] == 0]
        covered.append({'material': material, 'facilitator_options': len(facilitators), 'entry_level_courses': accessible,
                        'course_inventory': choices})
    for session in sorted(before.keys() & after.keys()):
        old_mentor, new_mentor = (catalog[session]['fields']['facilitator'] for catalog in (before,after))
        if old_mentor != new_mentor:
            transfers.append({'course': session, 'previous_facilitator': old_mentor, 'new_facilitator': new_mentor})
    return {'reuse_training_catalog': covered, 'no_longer_supported': sorted(previous.keys()-survivors.keys()),
            'sessions_at_capacity': sold_out, 'facilitator_transfers': transfers}
