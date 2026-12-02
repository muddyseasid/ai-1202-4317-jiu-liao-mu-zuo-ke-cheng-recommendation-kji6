from woodagain.desk import principal
from woodagain.domain import ROUTE
from woodagain.http_api import dispatch
from woodagain.primitives import Problem
from woodagain.workshop_card.service import stored
from tests import Workspace


AT = 1796176800
WINDOW = (1796173200, 1796205600)


def class_row(key, label, materials, tools, free_seats, *, skill=1, hours=3, group='north'):
    return {
        'audience': ['reader', 'reviewer'],
        'body': f'木作实践 {label} 旧料工位。',
        'closes': WINDOW[1],
        'fields': {
            'facilitator': f'master-{key}',
            'free_seats': free_seats,
            'hours': hours,
            'materials': materials,
            'skill': skill,
            'tools': tools,
        },
        'group': group,
        'key': key,
        'label': label,
        'market': 'studio',
        'opens': WINDOW[0],
        'revision': 1,
        'tags': ['木作', '旧料'],
    }


def query(request, *, tools=('hand-saw', 'square', 'mallet'), materials=('frame', 'box', 'hardwood'),
          profile='guest-a', frequency_cap=2, at=AT):
    return {
        'at': at,
        'facts': {
            'frequency_cap': frequency_cap,
            'hours': 3,
            'materials': list(materials),
            'profile': profile,
            'skill': 1,
            'tools': list(tools),
        },
        'limit': 6,
        'query': '木作 相框 旧料',
        'request': request,
    }


class TestSeatPlan(Workspace):
    def publish(self, rows):
        feed = {'batch': 'seat-feed', 'rows': rows}
        staged = self.desk.stage(feed)
        return self.desk.release({'batch': staged['batch'], 'expected': 0, 'at': AT})

    def frame_box_catalog(self, frame_seats=1, box_seats=1):
        return self.publish([
            class_row('frame-class', '木作相框修复组', ['frame', 'hardwood'],
                      ['hand-saw', 'square'], frame_seats),
            class_row('box-class', '木作旧盒榫接组', ['box', 'hardwood'],
                      ['mallet', 'square'], box_seats, group='south'),
        ])

    def exposure(self, target, arm, receipt, at):
        return {'event': f'exp-{receipt}', 'target': target, 'revision': 1, 'kind': 'exposure',
                'at': at, 'data': {'arm': arm, 'propensity': 0.5, 'receipt': receipt}}

    def seated_keys(self, plan):
        return {item['request']: item['assignment']['key']
                for item in plan['decisions'] if item['status'] == 'seated'}

    def test_scarce_learner_takes_last_seat_and_earlier_order_is_reassigned(self):
        self.frame_box_catalog()
        flexible = query('early-order')
        restricted = query('late-order', tools=('hand-saw', 'square'), materials=('frame', 'hardwood'))
        plan = self.desk.seat_plan({'queries': [flexible, restricted]}, self.reader)
        self.assertEqual(plan['totals'], {'orders': 2, 'seated': 2, 'unassigned': 0, 'errors': 0})
        keys = self.seated_keys(plan)
        self.assertEqual(keys['late-order'], 'frame-class')
        self.assertEqual(keys['early-order'], 'box-class')
        by_request = {item['request']: item for item in plan['decisions']}
        self.assertFalse(by_request['late-order']['assignment']['reassigned'])
        self.assertTrue(by_request['early-order']['assignment']['reassigned'])
        self.assertEqual(by_request['early-order']['assignment']['option_rank'], 2)

    def test_batch_suggestions_never_break_remaining_seat_limits(self):
        self.frame_box_catalog(frame_seats=1, box_seats=1)
        only_frame = query('a', tools=('hand-saw', 'square'), materials=('frame', 'hardwood'))
        orders = [only_frame,
                  {**only_frame, 'request': 'b'},
                  {**only_frame, 'request': 'c'}]
        plan = self.desk.seat_plan({'queries': orders}, self.reader)
        self.assertEqual(plan['totals']['seated'], 1)
        self.assertEqual(plan['totals']['unassigned'], 2)
        self.assertEqual(plan['seats']['remaining']['frame-class'], 0)
        statuses = [item['status'] for item in plan['decisions']]
        self.assertEqual(statuses.count('no_seat_available'), 2)
        self.assertEqual(plan['decisions'][1]['status'], 'no_seat_available')
        self.assertEqual(plan['decisions'][1]['eligible_options'], 1)

    def test_seven_day_exposure_cap_blocks_a_class_even_when_reassigning(self):
        self.frame_box_catalog()
        # 近七日两次曝光，frequency_cap=2 时 frame-class 对该学员被屏蔽，
        # 换班建议只能落到未触顶的班次。
        self.desk.update(self.exposure('frame-class', 'capped-learner', 'r1', AT - 2 * 86400))
        self.desk.update(self.exposure('frame-class', 'capped-learner', 'r2', AT - 86400))
        capped = query('capped-order', profile='capped-learner', frequency_cap=2)
        plan = self.desk.seat_plan({'queries': [capped]}, self.reader)
        decision = plan['decisions'][0]
        self.assertEqual(decision['status'], 'seated')
        self.assertEqual(decision['assignment']['key'], 'box-class')
        self.assertIn('RECENT_EXPOSURE_LIMIT', self.read_receipt_filters('capped-order'))

    def read_receipt_filters(self, request):
        owner = f'{self.reader.market}:{self.reader.role}:{self.reader.name}'
        with self.desk.store.transaction() as conn:
            return stored(conn, owner, request)['result']['filters']

    def test_exposure_cap_can_leave_no_seat_when_every_class_is_capped(self):
        self.publish([class_row('only-class', '木作专修组', ['frame', 'hardwood'],
                                ['hand-saw', 'square'], 1)])
        self.desk.update(self.exposure('only-class', 'capped-learner', 'r1', AT - 3600))
        self.desk.update(self.exposure('only-class', 'capped-learner', 'r2', AT - 1800))
        capped = query('alone', profile='capped-learner', frequency_cap=2,
                       tools=('hand-saw', 'square'), materials=('frame', 'hardwood'))
        plan = self.desk.seat_plan({'queries': [capped]}, self.reader)
        self.assertEqual(plan['decisions'][0]['status'], 'no_seat_available')
        self.assertEqual(plan['totals'], {'orders': 1, 'seated': 0, 'unassigned': 1, 'errors': 0})
        self.assertEqual(plan['seats']['remaining'], {})

    def test_one_bad_order_is_returned_alone_while_others_still_seat(self):
        self.frame_box_catalog()
        good = query('good-order')
        bad = {**query('bad-order'), 'facts': {**query('x')['facts'], 'unknown-fact': 7}}
        also_good = query('third-order')
        plan = self.desk.seat_plan({'queries': [good, bad, also_good]}, self.reader)
        self.assertEqual(plan['totals'], {'orders': 3, 'seated': 2, 'unassigned': 0, 'errors': 1})
        error_item = plan['decisions'][1]
        self.assertEqual(error_item['status'], 'error')
        self.assertEqual(error_item['error'], 'UNKNOWN_QUERY_FACT')
        self.assertEqual(error_item['index'], 1)
        self.assertEqual({item['status'] for item in plan['decisions']},
                         {'seated', 'error'})
        self.assertEqual(len(self.seated_keys(plan)), 2)

    def test_malformed_query_envelope_is_isolated_per_order(self):
        self.frame_box_catalog()
        plan = self.desk.seat_plan({'queries': [query('fine'), []]}, self.reader)
        self.assertEqual(plan['totals']['errors'], 1)
        self.assertEqual(plan['decisions'][1]['error'], 'OBJECT_REQUIRED')
        self.assertEqual(plan['decisions'][0]['status'], 'seated')

    def test_replay_returns_same_assignment_and_does_not_double_book_seats(self):
        self.frame_box_catalog()
        packet = {'queries': [query('first'), query('second')]}
        first = self.desk.seat_plan(packet, self.reader)
        second = self.desk.seat_plan(packet, self.reader)
        self.assertEqual(first['decisions'], second['decisions'])
        owner = f'{self.reader.market}:{self.reader.role}:{self.reader.name}'
        with self.desk.store.transaction() as conn:
            self.assertIsNotNone(stored(conn, owner, 'first'))
            self.assertIsNotNone(stored(conn, owner, 'second'))

    def test_request_id_conflict_is_scoped_to_single_order(self):
        self.frame_box_catalog()
        original = query('repeat-id')
        self.desk.seat_plan({'queries': [original]}, self.reader)
        clashing = {**original, 'query': '木作'}
        plan = self.desk.seat_plan({'queries': [clashing, query('neighbor')]}, self.reader)
        self.assertEqual(plan['decisions'][0]['status'], 'error')
        self.assertEqual(plan['decisions'][0]['error'], 'REQUEST_ID_CONFLICT')
        self.assertEqual(plan['decisions'][1]['status'], 'seated')

    def test_seat_plan_route_requires_reader_identity(self):
        self.frame_box_catalog()
        status, answer = dispatch(self.desk, 'POST', ROUTE + '/seat-plan',
                                  {'queries': [query('http-order')]})
        self.assertEqual(status, 200)
        self.assertEqual(answer['totals']['seated'], 1)
        self.assertEqual(answer['decisions'][0]['assignment']['key'], 'frame-class')

    def test_empty_query_list_is_rejected_as_a_structural_error(self):
        self.frame_box_catalog()
        with self.assertRaisesRegex(Problem, 'LIST_REQUIRED_OR_TOO_LARGE'):
            self.desk.seat_plan({'queries': []}, self.reader)

    def test_reassignment_still_carries_fit_evidence_and_revision(self):
        self.frame_box_catalog()
        flexible = query('early')
        restricted = query('late', tools=('hand-saw', 'square'), materials=('frame', 'hardwood'))
        plan = self.desk.seat_plan({'queries': [flexible, restricted]}, self.reader)
        moved = next(item for item in plan['decisions'] if item['request'] == 'early')
        assignment = moved['assignment']
        self.assertEqual(assignment['key'], 'box-class')
        self.assertGreater(assignment['score'], 0)
        self.assertEqual(assignment['revision'], 1)
        self.assertIn('hardwood', assignment['material_overlap'])
        self.assertEqual(assignment['remaining_seats'], 0)
