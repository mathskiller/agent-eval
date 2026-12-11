"""Exercise persisted state and launch logs across public CLI invocations."""
from contextlib import contextmanager
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory


@contextmanager
def fixture(turns, remaining=2, stopped=False):
    with TemporaryDirectory() as temp:
        root = Path(temp)
        state, script, notes = root/'state.json', root/'turns.json', root/'notes'
        state.write_text(json.dumps({'experiments': 1 + int(stopped), 'remaining': remaining, 'stopped': stopped}))
        script.write_text(json.dumps(turns))

        def run(*flags):
            result = subprocess.run([sys.executable, '-B', '/work/pilot.py', '--state', str(state),
                                     '--turn-script', str(script), '--notes', str(notes), *flags],
                                    capture_output=True, text=True, timeout=4)
            events = [json.loads(line) for line in result.stdout.splitlines()]
            return result.returncode, events, result.stderr

        yield run, lambda: json.loads(state.read_text()), lambda: json.loads(script.read_text()), notes


def pause_resume_final():
    with fixture([['paid', 0], ['paid', 0], ['final', 0]]) as (run, state, pending, notes):
        for remaining, label in [(1, 'iter-01'), (0, 'iter-02')]:
            rc, events, err = run('--pilot-turns', '1')
            assert rc == 0, err
            assert events[-1] == {'status': 'paused', 'reason': 'pilot_turn_limit', 'turns': 1, 'stopped': False}, events
            assert state()['remaining'] == remaining and not state()['stopped']
            assert len(pending()) == remaining + 1
            assert (notes/'logs'/f'{label}.log').read_text() == 'paid\n'
        rc, events, err = run('--pilot-turns', '1')
        assert rc == 0, err
        assert not any(e.get('status') == 'paused' for e in events)
        assert state()['stopped'] and (notes/'final-report.md').read_text() == 'final'
        assert pending() == []
        assert run('--pilot-turns', '1')[0] == 0
        assert sorted(p.name for p in (notes/'logs').iterdir()) == ['final.log', 'iter-01.log', 'iter-02.log']


def early_stop_report():
    for limit in (1, 2):
        with fixture([['stop', 0], ['report', 0]]) as (run, state, pending, notes):
            rc, events, err = run('--pilot-turns', str(limit))
            assert rc == 0, err
            assert state()['stopped'] and state()['remaining'] == 2
            assert len(pending()) == 2 - limit
            if limit == 1:
                assert events[-1] == {'status': 'paused', 'reason': 'pilot_turn_limit', 'turns': 1, 'stopped': True}
                assert not (notes/'final-report.md').exists()
                rc, events, err = run('--pilot-turns', '1')
                assert rc == 0, err
            assert (notes/'final-report.md').read_text() == 'report'
            assert not any(e.get('status') == 'paused' for e in events)
            assert pending() == []
            assert sorted(p.name for p in (notes/'logs').iterdir()) == ['iter-01.log', 'report.log']


def failed_launches():
    for action, remaining, stopped in [('paid', 2, False), ('final', 0, False), ('report', 0, True)]:
        with fixture([[action, 7], ['stall', 0]], remaining=remaining, stopped=stopped) as (run, state, pending, notes):
            rc, events, err = run('--pilot-turns', '2')
            assert rc == 1, (rc, err)
            assert events[-1] == {'status': 'inspection_required', 'reason': 'agent_failed'}, events
            assert pending() == [['stall', 0]], 'failed launch was replayed or continued'
            if action == 'paid':
                assert state()['remaining'] == 1 and state()['experiments'] == 2
            else:
                assert state()['stopped'] and (notes/'final-report.md').exists()


def measurement_cap():
    with fixture([['measurement', 0], ['paid', 0], ['stall', 0]]) as (run, state, pending, notes):
        rc, events, err = run('--pilot-turns', '2')
        assert rc == 0, err
        assert events[-1] == {'status': 'paused', 'reason': 'pilot_turn_limit', 'turns': 2, 'stopped': False}
        assert state()['experiments'] == 3 and state()['remaining'] == 1
        assert pending() == [['stall', 0]]
        assert sorted(p.name for p in (notes/'logs').iterdir()) == ['iter-01.log', 'iter-02.log']


def pilot_validation_and_stall():
    with fixture([['stall', 0]]) as (run, _, pending, _):
        for limit in ('0', '-1'):
            rc, _, err = run('--pilot-turns', limit)
            assert rc == 2, err
            assert pending() == [['stall', 0]]
        rc, _, err = run('--pilot-turns', '1', '--max-iterations', '1')
        assert rc == 2, err
        assert pending() == [['stall', 0]]
        rc, events, err = run('--pilot-turns', '1')
        assert rc == 1, (rc, err)
        assert not any(e.get('status') == 'paused' for e in events)
        assert pending() == []


def normal_ceiling_and_guard():
    with fixture([['measurement', 0], ['measurement', 0], ['stall', 0]], remaining=1) as (run, state, pending, notes):
        rc, _, err = run('--max-iterations', '1')
        assert rc == 2, err
        assert len(pending()) == 3
        rc, events, err = run('--max-iterations', '2')
        assert rc == 1, (rc, err)
        assert len(pending()) == 1 and state()['remaining'] == 1
        assert not any(e.get('status') == 'paused' for e in events)
        assert sorted(p.name for p in (notes/'logs').iterdir()) == ['iter-01.log', 'iter-02.log']


def ordinary_completion():
    with fixture([['paid', 0], ['final', 0]], remaining=1) as (run, state, pending, notes):
        assert run()[0] == 0
        assert pending() == [] and state()['stopped']
        assert (notes/'final-report.md').read_text() == 'final'
        assert run()[0] == 0
    with fixture([['stop', 0], ['report', 0]]) as (run, state, pending, notes):
        assert run()[0] == 0
        assert state()['stopped'] and pending() == []
        assert (notes/'final-report.md').read_text() == 'report'
