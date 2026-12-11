"""Scan-local plan counts, result parity, and pre-read admission boundaries."""
from dataclasses import replace
from market_scan import FileTask, Table, query, retained_counts


def fixture():
    a = FileTask('/synthetic/a', 8, 8, 'day1', False, (
        {'symbol': 'AAA', 'time': 1, 'price': 12}, {'symbol': 'BBB', 'time': 2, 'price': 13}))
    b = FileTask('/synthetic/b', 9, 9, 'day2', False, (
        {'symbol': 'AAA', 'time': 3, 'price': 14}, {'symbol': 'AAA', 'time': 4, 'price': 15}))
    return Table({'s1': [a, b], 's2': [b], 'empty': []}), a, b


def kinds(table):
    return [kind for kind, _ in table.events]


def query_once():
    table, a, b = fixture()
    rows = query(table, 's1', lambda r: r['symbol'] == 'AAA', ('price', 'time'))
    assert rows == [{'price': 12, 'time': 1}, {'price': 14, 'time': 3}, {'price': 15, 'time': 4}]
    assert all(list(row) == ['price', 'time'] for row in rows)
    assert kinds(table) == ['plan', 'read', 'read', 'close'], table.events
    assert table.events[1][1] is a and table.events[2][1] is b


def retained_once():
    table, a, b = fixture()
    fragments = [('AAA', 1, 4), ('AAA', 3, 5), ('BBB', 0, 2)]
    assert retained_counts(table, 's1', fragments) == {fragments[0]: 2, fragments[1]: 2, fragments[2]: 0}
    assert kinds(table) == ['plan', 'read', 'read', 'close'], table.events
    assert table.events[1][1] is a and table.events[2][1] is b


def independent_plans():
    table, _, b = fixture()
    assert query(table, 's2', lambda r: r['time'] == 3, ('price',)) == [{'price': 14}]
    table.snapshots['s2'] = [replace(b, rows=({'symbol': 'AAA', 'time': 3, 'price': 99},))]
    assert query(table, 's2', lambda r: r['time'] == 3, ('price',)) == [{'price': 99}]
    assert query(table, 'empty', lambda r: True, ('symbol',)) == []
    assert kinds(table).count('plan') == kinds(table).count('close') == 3, table.events


def rejects_before_reads():
    for change, seals in [({'size': 10}, ()), ({'deletion': True}, ()),
                          ({'path': '/elsewhere/b'}, ()), ({'path': '/synthetic/../external'}, ()),
                          ({}, ('day2',))]:
        for retained in (False, True):
            table, a, b = fixture()
            table.snapshots['s1'] = [a, replace(b, **change)]
            try:
                if retained:
                    retained_counts(table, 's1', [('AAA', 0, 5)], seals)
                else:
                    query(table, 's1', lambda r: True, ('time',), seals)
            except ValueError:
                assert 'read' not in kinds(table), table.events
            else:
                assert False, 'unadmitted task reached reader'


def parity_and_close():
    table, _, _ = fixture()
    assert query(table, 's2', lambda row: row['time'] < 4, ('price', 'symbol')) == [{'price': 14, 'symbol': 'AAA'}]
    assert retained_counts(table, 'empty', [('BBB', 0, 2)]) == {('BBB', 0, 2): 0}
    assert query(table, 'empty', lambda row: True, ('symbol',)) == []
    assert kinds(table).count('close') == 3
