from collections import defaultdict

from .contracts import Listing
from ..primitives import Problem, fingerprint, integer, key, real, text, vector, words


from dataclasses import dataclass

@dataclass(frozen=True)
class ClassCatalogAttributes:
    materials: tuple[str, ...]
    tools: tuple[str, ...]
    skill: int
    facilitator: str
    free_seats: int
    hours: int

    @classmethod
    def read(cls, attributes):
        unknown = sorted(set(attributes) - {'materials', 'tools', 'skill', 'facilitator', 'free_seats', 'hours'})
        if unknown:
            raise Problem('UNRECOGNIZED_ATTRIBUTE', unknown[0])
        if 'materials' not in attributes:
            raise Problem('ATTRIBUTE_MISSING', 'materials')
        materials = words(attributes['materials'], 'materials')
        if 'tools' not in attributes:
            raise Problem('ATTRIBUTE_MISSING', 'tools')
        tools = words(attributes['tools'], 'tools')
        if 'skill' not in attributes:
            raise Problem('ATTRIBUTE_MISSING', 'skill')
        skill = integer(attributes['skill'], 'skill', 0, 12)
        if 'facilitator' not in attributes:
            raise Problem('ATTRIBUTE_MISSING', 'facilitator')
        facilitator = text(attributes['facilitator'], 'facilitator', 96)
        if 'free_seats' not in attributes:
            raise Problem('ATTRIBUTE_MISSING', 'free_seats')
        free_seats = integer(attributes['free_seats'], 'free_seats', 0, 1000)
        if 'hours' not in attributes:
            raise Problem('ATTRIBUTE_MISSING', 'hours')
        hours = integer(attributes['hours'], 'hours', 1, 24)
        return cls(
            materials=materials,
            tools=tools,
            skill=skill,
            facilitator=facilitator,
            free_seats=free_seats,
            hours=hours,
        )

    def export(self):
        return {
            'materials': self.materials,
            'tools': self.tools,
            'skill': self.skill,
            'facilitator': self.facilitator,
            'free_seats': self.free_seats,
            'hours': self.hours,
        }


def class_material_plan(fields):
    if not fields['materials'] or not fields['tools']:
        raise Problem('EMPTY_WORKSHOP_SUPPLY_PLAN')


def validate_fields(fields, schema):
    verified = ClassCatalogAttributes.read(fields).export()
    class_material_plan(verified)
    return verified


def review_rows(stream, policy, market):
    versions = defaultdict(list)
    rejected = []
    for line, raw in enumerate(stream, 1):
        try:
            listing = Listing.read(raw, market)
            row = listing.envelope()
            if not listing.withdraw:
                row['fields'] = validate_fields(listing.fields, policy)
        except Problem as error:
            rejected.append({'line': line, **error.response()})
            continue
        versions[listing.key].append((line, row))
    ordered = []
    for identity, candidates in sorted(versions.items()):
        values = defaultdict(list)
        newest = max(row['revision'] for _, row in candidates)
        for line, row in candidates:
            if row['revision'] == newest:
                values[fingerprint(row)].append((line,row))
            else:
                rejected.append({'line': line, 'error': 'SUPERSEDED_FEED_ROW', 'key': identity})
        if len(values) != 1:
            for colliding in values.values():
                rejected.extend({'line': line, 'error': 'REVISION_CONTENT_COLLISION', 'key': identity} for line, _ in colliding)
            continue
        copies = next(iter(values.values()))
        ordered.append(copies[0][1])
        rejected.extend({'line': line, 'error': 'DUPLICATE_FEED_ROW', 'key': identity} for line, _ in copies[1:])
    return ordered, sorted(rejected, key=lambda issue: issue['line'])
