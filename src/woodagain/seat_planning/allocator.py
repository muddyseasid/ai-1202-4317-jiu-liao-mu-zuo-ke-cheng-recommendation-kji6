from collections import Counter

from .contracts import Assignment, OrderChoices, OrderOption, SeatPlan


def allocate(orders, capacities):
    """在批内按余座上限分配，每单至多一个班次。

    稀缺优先：可选项越少的学员越先挑，避免后交的人无班可上；可选数相同
    时按提交顺序（批内序号）处理，保证结果确定。每名学员拿走当前仍有余座
    的最优班次；若该班次不是其榜首，则记为换班建议 ``reassigned``。

    ``capacities`` 是班次键到余座上限的映射，批内任一班次的建议人数绝不
    会超过该上限。可选班次为空（含被近七日曝光上限屏蔽的情形）的学员进入
    ``unassigned``，不占用任何座位。
    """

    seats = dict(capacities)
    initial = dict(capacities)
    for name, limit in seats.items():
        if type(limit) is not int or limit < 0:
            raise ValueError(f'capacity for {name} must be a non-negative integer')

    ranked = sorted(
        orders,
        key=lambda order: (sum(1 for option in order.options if seats.get(option.key, 0) > 0)
                           if order.options else 0, order.index),
    )
    assignments = []
    unassigned = []
    taken = Counter()
    for order in ranked:
        feasible = [option for option in order.options if seats.get(option.key, 0) > 0]
        if not feasible:
            unassigned.append(order.index)
            continue
        choice = feasible[0]
        seats[choice.key] -= 1
        taken[choice.key] += 1
        assignments.append(Assignment(
            index=order.index,
            request=order.request,
            key=choice.key,
            option_rank=choice.rank,
            score=choice.score,
            reassigned=choice.rank > 1,
            prior_impressions=choice.prior_impressions,
        ))

    for name, used in taken.items():
        if used > initial[name]:
            raise RuntimeError('seat plan exceeded the published remaining seats')
    assignments.sort(key=lambda item: item.index)
    unassigned.sort()
    return SeatPlan(
        assignments=tuple(assignments),
        unassigned=tuple(unassigned),
        errors=(),
        remaining_seats=dict(sorted(seats.items())),
        initial_seats=dict(sorted(initial.items())),
    )


def options_from_decisions(index, request, allowed, hits):
    """把业务裁决通过的候选转成排座选项，保持适配名次顺序。

    名次沿用检索给出的原始排名：被近七日曝光上限等规则屏蔽的班次不进入
    可选集，但通过项仍保留其在完整候选中的位置，榜首被让出时即可识别为
    换班建议。
    """

    original_rank = {hit.row['key']: position for position, hit in enumerate(hits, 1)}
    options = tuple(
        OrderOption(
            key=entry.hit.row['key'],
            score=round(float(entry.value), 6),
            rank=original_rank[entry.hit.row['key']],
            prior_impressions=int(entry.details.get('prior_impressions', 0)),
        )
        for entry in allowed
    )
    return OrderChoices(index=index, request=request, options=options)
