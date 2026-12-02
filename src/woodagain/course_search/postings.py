from collections import Counter, defaultdict
from math import log1p
import re
import unicodedata


UNIT = re.compile(r'[\u3400-\u9fff]+|[^\W_]+', re.UNICODE)


def searchable(value):
    return unicodedata.normalize('NFKC', value).casefold()


def fragments(value):
    bits = []
    for word in UNIT.findall(searchable(value)):
        bits.append(word)
        if all('\u3400' <= ch <= '\u9fff' for ch in word):
            bits.extend(word[i:i+2] for i in range(len(word) - 1))
    return bits


from collections import defaultdict
import re


def close_positions(positions):
    if not positions:
        return 0
    frontier = [(-1,0)]
    for choices in positions:
        updated = {(prior, count) for prior, count in frontier}
        for earlier, matched in frontier:
            for offset in choices[:18]:
                if earlier < offset:
                    updated.add((offset,matched+1))
        frontier = sorted(updated, key=lambda state:(-state[1],state[0]))[:32]
    return frontier[0][1]


class Postings:
    def __init__(self, rows):
        self.documents = {row['key']:row for row in rows}
        self.display = {}
        self.tags = {}
        self.corpus = {}
        self.inverted = defaultdict(set)
        for identifier, row in self.documents.items():
            caption, description = searchable(row['label']), searchable(row['body'])
            tags = tuple(searchable(term) for term in row['tags'])
            self.display[identifier] = (caption,description)
            self.tags[identifier] = tags
            unified = ' '.join((caption,*tags,description))
            self.corpus[identifier] = unified
            for part in set(fragments(unified)):
                self.inverted[part].add(identifier)

    def lexical(self, query, eligible):
        paths = defaultdict(list)
        for index, word in enumerate(query):
            neighbors = set().union(*(self.inverted[gram] for gram in fragments(word) if gram in self.inverted))
            for candidate in neighbors & eligible:
                locations = [match.start() for match in re.finditer(re.escape(word),self.corpus[candidate])]
                paths[candidate].append((index,locations))
        ratings = {}
        for reference, steps in paths.items():
            explicit_hits = [positions for _,positions in steps if positions]
            in_order = close_positions(explicit_hits)
            front_page = sum(term in self.display[reference][0] for term in query)
            ratings[reference] = in_order*4 + len(explicit_hits)*2 + len(steps)*0.35 + front_page
        return ratings

    def eligible(self, negative):
        denied = {name for name, fields in self.display.items()
                  if any(any(term in field for field in (*fields, *self.tags[name])) for term in negative)}
        return self.documents.keys() - denied

    def matched(self, name, terms):
        title, detail = self.display[name]
        return tuple(term for term in terms if term in title or term in detail or term in self.tags[name])

    def secondary(self, terms, eligible):
        found = {}
        for handle in eligible:
            front, detail = self.display[handle]
            document = front+' '+detail
            starts = [(document.find(token),token) for token in terms]
            hits = [offset for offset,_ in starts if offset>=0]
            if not hits:
                continue
            spread = max(hits)-min(hits)
            all_tags = sum(token in self.tags[handle] for token in terms)
            found[handle] = len(hits)*(1.0+1.0/(1+spread)) + all_tags/4
        return found


def rank_fuse(channels, cap):
    ledger = defaultdict(list)
    for label, raw in channels.items():
        ranked = sorted((name for name in raw if raw[name] > 0), key=lambda name: (-raw[name], name))
        for rank, name in enumerate(ranked[:cap], 1):
            ledger[name].append((label, 1.0 / (28 + rank)))
    return {name: (sum(score for _, score in evidence), tuple(lane for lane, _ in evidence))
            for name, evidence in ledger.items()}


from collections import defaultdict


def build_facets(postings, candidates):
    inverted = defaultdict(set)
    for identity in candidates:
        attributes = postings.documents[identity]['fields']
        for facet in ('materials', 'tools', 'facilitator'):
            profile = attributes[facet]
            values = profile if isinstance(profile,(list,tuple)) else (profile,)
            for choice in values:
                normalized = searchable(str(choice))
                inverted[normalized].add((identity,facet))
    return inverted


def domain_lane(postings, intent, candidates):
    pairs = build_facets(postings,candidates)
    explicit = intent.facts.get('skill')
    exact = searchable(str(explicit)) if explicit is not None else None
    ranked = Counter()
    if exact:
        for identity, facet in pairs.get(exact,()):
            ranked[identity] += 4 if facet=='skill' else 2
    for location, records in sorted(pairs.items()):
        hits = sum(phrase in location for phrase in intent.positive)
        if hits == 0:
            continue
        for ident,_ in records:
            ranked[ident] += hits / len(records)
    return ranked
