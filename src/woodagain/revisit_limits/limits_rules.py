from ..primitives import Problem
from collections import Counter

from .contracts import allow, refuse


def unseen_exposures(es, member, instant):
    return {impression['receipt'] for impression in es if impression['arm'] == member and instant-impression['at'] < 7*86400}


def evaluate(hits, artisan, frame, states, intent):
    qualified, no_session = [], []
    for hit in hits:
        sheet = hit.row['fields']
        matched = set(artisan.materials) & set(sheet['materials'])
        if not matched or not set(sheet['tools']).issubset(artisan.tools):
            no_session.append(refuse(hit, 'MATERIAL_OR_TOOL_UNAVAILABLE'))
            continue
        if sheet['skill'] > artisan.skill or sheet['hours'] > artisan.hours or sheet['free_seats'] == 0:
            no_session.append(refuse(hit, 'SESSION_NOT_BOOKABLE'))
            continue
        observed = states.get(hit.row['key'])
        dates = unseen_exposures(observed.exposure if observed else (), artisan.profile, frame.at)
        if len(dates) >= artisan.frequency_cap:
            no_session.append(refuse(hit, 'RECENT_EXPOSURE_LIMIT', times=len(dates)))
            continue
        base = len(matched)/max(1,len(set(sheet['materials'])))
        score = base*2 + hit.score - len(dates)*0.8
        qualified.append((hit, score, len(dates), sorted(matched)))
    seen = Counter()
    picked = []
    while qualified:
        best = min(qualified, key=lambda row: (seen[row[0].row['fields']['facilitator']],-row[1],row[0].row['key']))
        qualified.remove(best)
        hit, score, count, overlap = best
        local = hit.row['fields']['facilitator']
        seen[local] += 1
        picked.append(allow(hit, 'SESSION_SUGGESTED', score, facilitator=local, material_overlap=overlap, prior_impressions=count))
    return picked + no_session


def facilitator_usage(entries):
    groups = Counter(course.details['facilitator'] for course in entries)
    return {'facilitators': dict(sorted(groups.items())), 'bookable_sessions': sum(groups.values())}



def reuse_workbench(hit, requirements, frame):
    """Only materials supplied by this attendee count toward the fit."""
    listing = hit.row
    row = listing['fields']
    value = len(set(row['materials']) & set(requirements.materials))
    return {
        'covered_material_types': round(value, 6),
        'published_materials': row['materials'],
        'listing_revision': listing['revision'],
        'record_opens': listing['opens'],
        'record_closes': listing['closes'],
    }


def verify_need(self):
    if not self.materials or not self.tools:
        raise Problem('MATERIAL_TOOL_LIST_REQUIRED')



def course_disposition(requirements, confirmed, excluded):
    review = {
        'max_prior_exposures': requirements.frequency_cap,
        'materials_available': len(requirements.materials),
        'available_hours': requirements.hours,
    }
    effects = {reason:0 for reason in ('RECENT_EXPOSURE_LIMIT', 'SESSION_NOT_BOOKABLE')}
    measurements = {}
    for decision in confirmed:
        part = decision.details.get('prior_impressions')
        if part is not None:
            measurements[decision.hit.row['key']] = part
    for deferred in excluded:
        restriction = deferred.reason
        if restriction in effects:
            effects[restriction] += 1
    review['dispositions'] = effects
    review['observed_prior_impressions'] = measurements
    review['material_checks_complete'] = all(item.hit.row['revision']>0 for item in confirmed)
    review['facilitator_usage'] = facilitator_usage(confirmed)
    return {'practice_seat':review}
