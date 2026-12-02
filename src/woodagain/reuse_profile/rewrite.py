import unicodedata
from ..primitives import integer, key, real
import re

from .contracts import Span, normalize_with_offsets, normalized
from ..primitives import Problem


WORDS = re.compile(r'[\u3400-\u9fff]+|[a-z0-9]+(?:[.:-][a-z0-9]+)*|[^\W_\u3400-\u9fff]+', re.UNICODE)
FILLERS = frozenset({'找', '查', '问', '看', '借', '办', '调', '配', '约', '还有呢', '同前', '呢', 'where', 'please'})


def tokens(value):
    return tuple(dict.fromkeys(word.group(0) for word in WORDS.finditer(normalized(value))
                               if word.group(0) not in FILLERS))


def literal_matches(query, aliases, locale, at):
    seen = set()
    for alias in aliases:
        if not alias['from'] <= at < alias['until'] or alias['locale'] not in ('any', locale):
            continue
        surface = normalized(alias['term'])
        if not surface.strip():
            continue
        left = r'(?<![a-z0-9])' if 'a' <= surface[0] <= 'z' or surface[0].isdigit() else ''
        right = r'(?![a-z0-9])' if 'a' <= surface[-1] <= 'z' or surface[-1].isdigit() else ''
        for match in re.finditer(left + re.escape(surface) + right, query):
            rank = alias['priority'] * 2 + int(alias['locale'] == locale and locale != 'any')
            candidate = (match.start(), match.end(), normalized(alias['target']), rank)
            if candidate not in seen:
                seen.add(candidate)
                yield candidate


def select_matches(options):
    from bisect import bisect_left
    forward = sorted(options,key=lambda span:(span[0],span[1],span[2],-span[3]))
    starts = [span[0] for span in forward]
    solutions = [(0, 0, ())] * (len(forward)+1)
    for index in range(len(forward)-1,-1,-1):
        head = forward[index]
        future = solutions[bisect_left(starts,head[1],index+1)]
        take = (future[0]+head[1]-head[0],future[1]+head[3],(head,)+future[2])
        skip = solutions[index+1]
        solutions[index] = max((take,skip),key=lambda result:(result[0],result[1],-len(result[2])))
    return solutions[0][2]


def expand(raw, aliases, locale, at):
    query, positions = normalize_with_offsets(raw)
    negative = [item.span() for item in re.finditer(r'(?<!\S)(?:[-!]|排除:)[^；;,，、\s]+', query)]
    allowed = (item for item in literal_matches(query, aliases, locale, at)
               if not any(item[0]<end and start<item[1] for start,end in negative))
    selected = select_matches(tuple(allowed))
    replacements, chunks = [], []
    cursor = 0
    for start, finish, target, priority in selected:
        left, right = positions[start][0], positions[finish - 1][1]
        if replacements and left < replacements[-1].stop:
            continue
        chunks.extend((raw[cursor:left], ' ', target, ' '))
        replacements.append(Span(left, right, raw[left:right], target, priority))
        cursor = right
    chunks.append(raw[cursor:])
    changed = ' '.join(''.join(chunks).split())
    if len(changed) > 640:
        raise Problem('QUERY_EXPANSION_TOO_LARGE')
    return changed, tuple(replacements)


def signed_terms(query):
    token_blocks = re.findall(r'\S+',re.sub('[；;,，、]',' ',query))
    accepted = dict()
    discarded = dict()
    for token in token_blocks:
        is_mask = token.startswith(('排除:', '-', '!'))
        live = discarded if is_mask else accepted
        folded = token.removeprefix('排除:').lstrip('!-')
        for term in tokens(folded):
            live.setdefault(term,len(live))
    return tuple(accepted.keys()),tuple(discarded.keys())

INLINE_FOCUS = re.compile(r'(?<!\S)熟练度=([^，；、,;\s]+)')


def extract_focus(body, facts):
    qualifier = None
    filtered = dict(facts)
    for occurrence in INLINE_FOCUS.finditer(body):
        value = unicodedata.normalize('NFKC',occurrence[1])
        try:
            parsed = integer(int(value), 'skill')
        except (ValueError, OverflowError):
            raise Problem('INVALID_INLINE_SKILL', 'skill') from None
        if qualifier is not None and qualifier != parsed:
            raise Problem('CONFLICTING_INLINE_SKILL', 'skill')
        qualifier = parsed
    if qualifier is not None:
        if 'skill' in filtered and filtered['skill'] != qualifier:
            raise Problem('CONFLICTING_INLINE_SKILL', 'skill')
        filtered['skill'] = qualifier
    masked = INLINE_FOCUS.sub(lambda match: ' '*len(match[0]),body)
    return masked, filtered
