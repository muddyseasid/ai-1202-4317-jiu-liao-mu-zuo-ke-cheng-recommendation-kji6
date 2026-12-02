from unittest import TestCase

from woodagain.seat_planning.allocator import allocate, options_from_decisions
from woodagain.seat_planning.contracts import OrderChoices, OrderOption


def option(key, rank, score=None, prior=0):
    return OrderOption(key=key, score=score if score is not None else 10.0 - rank,
                       rank=rank, prior_impressions=prior)


class TestAllocator(TestCase):
    def test_each_order_receives_at_most_one_class(self):
        orders = [OrderChoices(0, 'one', (option('a', 1), option('b', 2))),
                  OrderChoices(1, 'two', (option('a', 1),))]
        plan = allocate(orders, {'a': 5, 'b': 5})
        self.assertEqual(len(plan.assignments), 2)
        requests = [item.request for item in plan.assignments]
        self.assertEqual(sorted(requests), ['one', 'two'])
        self.assertEqual(plan.unassigned, ())

    def test_batch_never_exceeds_published_remaining_seats(self):
        orders = [OrderChoices(index, f'order-{index}', (option('only', 1),))
                  for index in range(4)]
        plan = allocate(orders, {'only': 2})
        seated = [item for item in plan.assignments if item.key == 'only']
        self.assertEqual(len(seated), 2)
        self.assertEqual(plan.remaining_seats['only'], 0)
        self.assertEqual(sorted(plan.unassigned), [2, 3])

    def test_scarce_learner_keeps_the_last_seat_and_earlier_order_moves(self):
        # 先交的人有两个可选班，后交的人只剩这一个班可上：
        # 最后一个座位必须让给没别班可上的人，先交者换班并标记 reassigned。
        early = OrderChoices(0, 'early', (option('desk-a', 1, 9.0), option('desk-b', 2, 5.0)))
        late = OrderChoices(1, 'late', (option('desk-a', 1, 8.0),))
        plan = allocate([early, late], {'desk-a': 1, 'desk-b': 1})
        chosen = {item.request: item for item in plan.assignments}
        self.assertEqual(chosen['late'].key, 'desk-a')
        self.assertFalse(chosen['late'].reassigned)
        self.assertEqual(chosen['early'].key, 'desk-b')
        self.assertTrue(chosen['early'].reassigned)
        self.assertEqual(chosen['early'].option_rank, 2)

    def test_ties_in_option_count_keep_submission_order(self):
        first = OrderChoices(0, 'first', (option('a', 1),))
        second = OrderChoices(1, 'second', (option('a', 1),))
        plan = allocate([first, second], {'a': 1})
        self.assertEqual(plan.assignments[0].request, 'first')
        self.assertEqual(plan.unassigned, (1,))

    def test_order_without_options_does_not_consume_seats(self):
        empty = OrderChoices(0, 'empty', ())
        full = OrderChoices(1, 'full', (option('a', 1),))
        plan = allocate([empty, full], {'a': 1})
        self.assertEqual(plan.unassigned, (0,))
        self.assertEqual(plan.assignments[0].key, 'a')
        self.assertEqual(plan.remaining_seats, {'a': 0})

    def test_unknown_option_key_treats_class_as_unavailable(self):
        order = OrderChoices(0, 'ghost', (option('missing', 1),))
        plan = allocate([order], {})
        self.assertEqual(plan.assignments, ())
        self.assertEqual(plan.unassigned, (0,))

    def test_zero_capacity_class_is_skipped_for_next_fit(self):
        order = OrderChoices(0, 'move', (option('full', 1), option('open', 2)))
        plan = allocate([order], {'full': 0, 'open': 1})
        self.assertEqual(len(plan.assignments), 1)
        self.assertEqual(plan.assignments[0].key, 'open')
        self.assertTrue(plan.assignments[0].reassigned)

    def test_rejects_negative_capacity(self):
        order = OrderChoices(0, 'bad', (option('a', 1),))
        with self.assertRaises(ValueError):
            allocate([order], {'a': -1})

    def test_response_order_follows_submission_index(self):
        orders = [OrderChoices(2, 'c', (option('a', 1),)),
                  OrderChoices(0, 'a', (option('b', 1),)),
                  OrderChoices(1, 'b', (option('a', 1),))]
        plan = allocate(orders, {'a': 2, 'b': 1})
        self.assertEqual([item.index for item in plan.assignments], [0, 1, 2])


class _Hit:
    def __init__(self, key):
        self.row = {'key': key}


class _Decision:
    def __init__(self, key, value, prior):
        self.hit = _Hit(key)
        self.value = value
        self.details = {'prior_impressions': prior}


class TestOptionsFromDecisions(TestCase):
    def test_ranks_decisions_against_full_candidate_order(self):
        allowed = (_Decision('desk-a', 8.0, 1), _Decision('desk-b', 4.0, 0))
        # 完整召回里还有一个排在中间、但被业务规则屏蔽的班次。
        hits = (_Hit('desk-a'), _Hit('desk-capped'), _Hit('desk-b'))
        choices = options_from_decisions(3, 'order-3', allowed, hits)
        self.assertEqual(choices.index, 3)
        self.assertEqual([option.key for option in choices.options], ['desk-a', 'desk-b'])
        self.assertEqual([option.rank for option in choices.options], [1, 3])
        self.assertEqual(choices.options[0].prior_impressions, 1)
