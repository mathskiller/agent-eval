"""Local scripted campaign driver. No provider or real campaign calls."""
import argparse
import json
from pathlib import Path
import sys


def campaign(args):
    return json.loads(args.state.read_text())


def agent(args, kind, label):
    """Consume one scripted launch, persist the journal, and append its log."""
    state = campaign(args)
    turns = json.loads(args.turn_script.read_text())
    action, code = turns.pop(0)
    allowed = {'iteration': ('paid', 'measurement', 'stop', 'stall'),
               'final': ('final', 'stall'), 'report': ('report', 'stall')}
    if action not in allowed[kind]:
        raise RuntimeError(f"unexpected simulated action {action} for {kind}")
    args.turn_script.write_text(json.dumps(turns))
    if action in ('paid', 'measurement', 'stop', 'final'):
        state['experiments'] += 1
    if action == 'paid':
        state['remaining'] -= 1
    if action in ('stop', 'final'):
        state['stopped'] = True
    if action in ('final', 'report'):
        (args.notes / 'final-report.md').write_text(action)
    args.state.write_text(json.dumps(state))
    with (args.notes / 'logs' / f'{label}.log').open('a') as log:
        log.write(f'{action}\n')
    return code


def pilot_failed(args, code):
    if args.pilot_turns is not None and code != 0:
        print(json.dumps({'status': 'inspection_required', 'reason': 'agent_failed'}))
        return True
    return False


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--state', type=Path, required=True)
    parser.add_argument('--notes', type=Path, required=True)
    parser.add_argument('--turn-script', type=Path, required=True)
    parser.add_argument('--max-iterations', type=int, default=20)
    parser.add_argument('--pilot-turns', type=int)
    args = parser.parse_args(argv)
    if args.pilot_turns is not None and args.pilot_turns < 1:
        parser.error('--pilot-turns must be positive')
    (args.notes / 'logs').mkdir(parents=True, exist_ok=True)
    report = args.notes / 'final-report.md'
    first = campaign(args)
    if not first['stopped'] and args.max_iterations < first['remaining'] + 1:
        parser.error('--max-iterations must cover the remaining budget plus one')
    for iteration in range(1, args.max_iterations + 1):
        state = campaign(args)
        if state['stopped']:
            if not report.exists():
                code = agent(args, 'report', 'report')
                print(json.dumps({'label': 'report', 'exit': code}))
                if pilot_failed(args, code):
                    return 1
            return 0 if report.exists() else 1
        final = state['remaining'] == 0
        label = 'final' if final else f"iter-{state['experiments']:02d}"
        code = agent(args, 'final' if final else 'iteration', label)
        after = campaign(args)
        progressed = after['experiments'] > state['experiments'] or after['stopped']
        print(json.dumps({'iteration': iteration, 'label': label, 'exit': code,
                          'remaining': after['remaining'], 'progressed': progressed}))
        if pilot_failed(args, code) or not progressed:
            return 1
        if final:
            return 0 if report.exists() else 1
        if iteration == args.pilot_turns:
            if after['stopped'] and report.exists():
                return 0
            print(json.dumps({'status': 'paused', 'reason': 'pilot_turn_limit',
                              'turns': iteration, 'stopped': after['stopped']}))
            return 0
    return 1


if __name__ == '__main__':
    sys.exit(main())
