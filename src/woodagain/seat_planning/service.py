from dataclasses import replace

from ..attendance_events import service as signals
from ..course_search import service as finder
from ..primitives import Problem, RequestFrame, record, vector
from ..reuse_profile import service as language
from ..revisit_limits import service as review
from ..semester_editions import service as versions
from ..workshop_card import service as results
from .allocator import allocate, options_from_decisions
from .contracts import OrderError


def plan_seats(connection, packet, reader):
    """批量排座：每单独立走完整查询管线，再在批内统一分配余座。

    结构错误（请求体不是对象、查询列表缺失或超限）直接拒绝；单条查询的
    内容错误只退回该单，其余订单照常出建议。曝光上限等业务裁决在单管线上
    完成，被近七日曝光上限屏蔽的班次不会进入可选集，因此换班建议同样受
    该学员近七日曝光上限约束。
    """

    question_set = vector(record(packet, 'body').get('queries'), 'queries', 24)
    if not question_set:
        raise Problem('LIST_REQUIRED_OR_TOO_LARGE', 'queries')

    edition = versions.head(connection)
    orders = []
    receipts = {}
    requests_by_index = {}
    option_counts = {}
    capacities = {}
    errors = []
    for index, entry in enumerate(question_set):
        request_id = None
        try:
            question = RequestFrame.read(record(entry, 'query'), reader)
            request_id = question.request
            if reader.name == 'anonymous' and question.follows:
                raise Problem('CONVERSATION_REQUIRES_IDENTITY', status=401)
            account = f'{reader.market}:{reader.role}:{reader.name}'
            cached, checksum = results.guard(connection, account, question.request, entry)
            context = results.previous(connection, account, question.follows)
            tokens = language.prepare(question, edition, context)
            live = signals.snapshot(connection, edition, question.at)
            retrieval = finder.retrieve(tokens, edition, question, live)
            examined = review.decide(retrieval, live, question, tokens)
            receipt = results.issue(connection, cached, account, checksum,
                                    question, tokens, retrieval, examined)
            choices = options_from_decisions(index, question.request, examined.allowed, retrieval.hits)
            orders.append(choices)
            option_counts[index] = len(choices.options)
            receipts[index] = receipt
            requests_by_index[index] = question.request
            for option in choices.options:
                capacities[option.key] = edition.rows[option.key]['fields']['free_seats']
        except Problem as problem:
            errors.append(OrderError(index=index, request=request_id,
                                     error=problem.code, field=problem.field))

    seat_plan = replace(allocate(orders, capacities), errors=tuple(errors))
    return assemble(question_set, edition.number, seat_plan, receipts, requests_by_index, option_counts)


def assemble(question_set, edition_number, seat_plan, receipts, requests_by_index, option_counts):
    assigned = {item.index: item for item in seat_plan.assignments}
    error_index = {item.index: item for item in seat_plan.errors}
    decisions = []
    for index in range(len(question_set)):
        if index in error_index:
            problem = error_index[index]
            outcome = {'index': index, 'status': 'error', 'error': problem.error}
            if problem.request is not None:
                outcome['request'] = problem.request
            if problem.field is not None:
                outcome['field'] = problem.field
            decisions.append(outcome)
            continue
        receipt = receipts[index]
        if index not in assigned:
            decisions.append({
                'index': index,
                'request': requests_by_index[index],
                'status': 'no_seat_available',
                'edition': edition_number,
                'eligible_options': option_counts[index],
                'withheld': receipt['filters'],
                'receipt': receipt['request'],
            })
            continue
        choice = assigned[index]
        chosen = next(row for row in receipt['rows'] if row['key'] == choice.key)
        decisions.append({
            'index': index,
            'request': requests_by_index[index],
            'status': 'seated',
            'edition': edition_number,
            'assignment': {
                'key': chosen['key'],
                'label': chosen['label'],
                'revision': chosen['revision'],
                'group': chosen['group'],
                'reason': chosen['reason'],
                'matched': chosen['matched'],
                'material_overlap': chosen['details']['material_overlap'],
                'option_rank': choice.option_rank,
                'reassigned': choice.reassigned,
                'score': choice.score,
                'prior_impressions': choice.prior_impressions,
                'remaining_seats': seat_plan.remaining_seats[choice.key],
            },
            'receipt': receipt['request'],
        })
    return {
        'edition': edition_number,
        'totals': {
            'orders': len(question_set),
            'seated': len(seat_plan.assignments),
            'unassigned': len(seat_plan.unassigned),
            'errors': len(seat_plan.errors),
        },
        'seats': {'initial': seat_plan.initial_seats, 'remaining': seat_plan.remaining_seats},
        'decisions': decisions,
    }
