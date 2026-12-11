#!/usr/bin/env python3
"""Private coding eval: prepare, grade, calibrate, or run fresh model trials."""
import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
import time

import adapters
import sandbox

ROOT = Path(__file__).resolve().parent
CHECK_TIMEOUT = 8
THINKING = ('off', 'minimal', 'low', 'medium', 'high', 'xhigh', 'max')


def manifest():
    return {case['id']: case for case in json.loads((ROOT / 'cases.json').read_text())}


def case_dir(case):
    return ROOT / 'cases' / case['id']


def emit(value):
    print(json.dumps(value, indent=2, sort_keys=True), flush=True)


def outside_suite(path):
    path = Path(path).resolve()
    if path.is_relative_to(ROOT) or ROOT.is_relative_to(path):
        raise ValueError('trial path must be outside evaluator checkout')
    return path


def regular_files(directory):
    """Accept a small, regular-file-only tree, not links, devices or a repo history."""
    if not directory.is_dir():
        raise ValueError('workspace directory not found')
    files = {}
    total = 0
    for path in sorted(directory.rglob('*')):
        relative = str(path.relative_to(directory))
        mode = path.lstat()
        if path.name in ('.git', '__pycache__'):
            raise ValueError('return a clean file-only tree (remove .git and __pycache__)')
        if stat.S_ISDIR(mode.st_mode):
            continue
        if not stat.S_ISREG(mode.st_mode) or mode.st_nlink != 1:
            raise ValueError('workspace contains a non-regular or linked file')
        total += mode.st_size
        if len(files) >= 128 or total > 2 * 1024**2:
            raise ValueError('workspace exceeds 128 files or two MiB')
        files[relative] = path.read_bytes()
    return files


def write_files(directory, files):
    for relative, content in files.items():
        path = directory / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)


def digest(files):
    return hashlib.sha256(json.dumps({name: hashlib.sha256(data).hexdigest()
                                      for name, data in files.items()}, sort_keys=True).encode()).hexdigest()


def prepare(case, destination):
    directory = case_dir(case)
    files = regular_files(directory / 'starter')
    if 'TASK.md' in files:
        raise ValueError('starter must not include TASK.md')
    files['TASK.md'] = (directory / 'TASK.md').read_bytes()
    destination = outside_suite(destination)
    destination.mkdir(mode=0o700)
    write_files(destination, files)
    return {'case': case['id'], 'workspace': str(destination), 'input_sha256': digest(files)}


def grade(case, workspace):
    started = time.monotonic()
    checks = []
    try:
        files = regular_files(outside_suite(workspace))
        with TemporaryDirectory(prefix='worker-grade-') as temp:
            copy = Path(temp) / 'workspace'
            copy.mkdir()
            write_files(copy, files)
            for group in ('fail_to_pass', 'pass_to_pass'):
                for name in case[group]:
                    start = time.monotonic()
                    try:
                        result = sandbox.execute(sandbox.check_command(copy, case_dir(case) / 'checks.py',
                                                                      ROOT / 'check_main.py', name), CHECK_TIMEOUT)
                        if result.returncode:
                            outcome = {'status': 'error', 'detail': f'check process exited {result.returncode}'}
                        else:
                            outcome = json.loads(result.stdout)
                            if not isinstance(outcome, dict) or outcome.get('status') not in ('pass', 'fail', 'error'):
                                raise ValueError('invalid check result')
                    except subprocess.TimeoutExpired:
                        outcome = {'status': 'error', 'detail': 'check timed out'}
                    except (OSError, ValueError, sandbox.SandboxError) as exc:
                        outcome = {'status': 'error', 'detail': f'{type(exc).__name__}: {exc}'}
                    checks.append({**outcome, 'name': name, 'group': group, 'seconds': round(time.monotonic() - start, 3)})
        statuses = Counter(check['status'] for check in checks)
        status = 'error' if statuses['error'] else 'fail' if statuses['fail'] else 'pass'
        if not checks:
            raise ValueError('no checks defined')
        return {'case': case['id'], 'status': status, 'checks': checks,
                'seconds': round(time.monotonic() - started, 3), 'submission_sha256': digest(files)}
    except (OSError, ValueError, sandbox.SandboxError) as exc:
        return {'case': case['id'], 'status': 'error', 'checks': checks, 'detail': str(exc),
                'seconds': round(time.monotonic() - started, 3)}


def grade_code(result):
    return {'pass': 0, 'fail': 1, 'error': 2}[result['status']]


def call_cli(*args):
    result = subprocess.run([sys.executable, str(ROOT / 'eval.py'), *map(str, args)],
                            capture_output=True, text=True, check=False)
    return result.returncode, json.loads(result.stdout)


def calibrate(cases):
    """Use the exposed prepare and grade commands for both sides of each case."""
    results = []
    with TemporaryDirectory(prefix='worker-calibrate-') as temp:
        for case in cases:
            sides = {}
            for side in ('baseline', 'reference'):
                workspace = Path(temp) / f"{case['id']}-{side}"
                code, prepared = call_cli('prepare', case['id'], workspace)
                if code != 0:
                    raise RuntimeError(f'prepare failed: {prepared}')
                if side == 'reference':
                    write_files(workspace, regular_files(case_dir(case) / 'reference'))
                rc, result = call_cli('grade', case['id'], workspace)
                sides[side] = {'exit': rc, **result}
            expected_baseline = {name: ('fail' if group == 'fail_to_pass' else 'pass')
                                 for group in ('fail_to_pass', 'pass_to_pass') for name in case[group]}
            correct = (sides['baseline']['exit'] == 1 and sides['reference']['exit'] == 0
                       and {c['name']: c['status'] for c in sides['baseline']['checks']} == expected_baseline
                       and all(c.get('kind') == 'assertion' for c in sides['baseline']['checks']
                               if c['group'] == 'fail_to_pass')
                       and {c['name']: c['status'] for c in sides['reference']['checks']}
                       == dict.fromkeys(expected_baseline, 'pass'))
            results.append({'case': case['id'], 'calibrated': correct, **sides})
    return {'calibrated': all(r['calibrated'] for r in results), 'cases': results}


def run_trials(args, cases):
    # Preflight the grader before spending any live model budget.
    sandbox.probe()
    destination = outside_suite(args.output)
    destination.mkdir(mode=0o700)
    revision = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=ROOT, capture_output=True, text=True)
    suite_revision = revision.stdout.strip() if revision.returncode == 0 else None
    tree_status = subprocess.run(['git', 'status', '--porcelain', '--untracked-files=all'],
                                 cwd=ROOT, capture_output=True, text=True)
    suite_dirty = bool(tree_status.stdout) if tree_status.returncode == 0 else None
    records = []
    for case in cases:
        for trial in range(1, args.repetitions + 1):
            trial_dir = destination / case['id'] / f'{trial:03d}'
            trial_dir.mkdir(parents=True)
            workspace = trial_dir / 'workspace'
            started = time.monotonic()
            prepared = prepare(case, workspace)
            source_files = sorted(regular_files(case_dir(case) / 'starter'))
            record = {'case': case['id'], 'split': case['split'], 'trial': trial, 'attempt': 1,
                      'adapter': args.adapter, 'model': args.model, 'thinking': args.thinking,
                      'suite_revision': suite_revision, 'suite_dirty': suite_dirty,
                      'input_sha256': prepared['input_sha256'], 'timeout_seconds': args.timeout,
                      'checks': []}
            model_started = time.monotonic()
            try:
                if args.adapter == 'fake':
                    outcome = args.fake_outcomes[trial - 1]
                    record['fake_outcome'] = outcome
                    response, metadata = adapters.fake_response(case_dir(case), outcome)
                else:
                    response, metadata = adapters.pi_response(args, adapters.prompt(workspace, source_files))
                record.update(metadata)
                adapters.apply_response(workspace, source_files, response)
            except subprocess.TimeoutExpired:
                record.update(status='timeout', detail='adapter timed out')
            except adapters.InvalidPatch as exc:
                record.update(status='invalid_patch', detail=str(exc))
            except (adapters.AdapterError, OSError, sandbox.SandboxError) as exc:
                record.update(status='adapter_error', detail=str(exc))
            record['adapter_seconds'] = round(time.monotonic() - model_started, 3)
            if 'status' not in record:
                graded = grade(case, workspace)
                record.update(status={'pass': 'passed', 'fail': 'failed', 'error': 'grader_error'}[graded['status']],
                              checks=graded['checks'], grade_seconds=graded['seconds'])
                for field in ('detail', 'submission_sha256'):
                    if field in graded:
                        record[field] = graded[field]
            record['total_seconds'] = round(time.monotonic() - started, 3)
            (trial_dir / 'record.json').write_text(json.dumps(record, indent=2, sort_keys=True) + '\n')
            records.append(record)
    counts = Counter(record['status'] for record in records)
    summary = {'adapter': args.adapter, 'model': args.model, 'thinking': args.thinking,
               'suite_revision': suite_revision, 'suite_dirty': suite_dirty,
               'attempted': len(records), 'passed': counts['passed'], 'pass_at_1': counts['passed'] / len(records),
               'outcomes': dict(counts), 'trials': records}
    (destination / 'summary.json').write_text(json.dumps(summary, indent=2, sort_keys=True) + '\n')
    rc = 2 if any(counts[s] for s in ('adapter_error', 'timeout', 'grader_error')) else int(counts['passed'] != len(records))
    return rc, summary


def selected(cases, args):
    return [case for case in cases.values() if (not getattr(args, 'case', None) or case['id'] in args.case)
            and (not getattr(args, 'split', None) or case['split'] == args.split)]


def main(argv=None):
    os.umask(0o077)
    cases = manifest()
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest='command', required=True)
    listing = subs.add_parser('list', help='list private case metadata')
    listing.add_argument('--split', choices=('dev', 'holdout'))
    for name in ('prepare', 'grade'):
        command = subs.add_parser(name)
        command.add_argument('case', choices=cases)
        command.add_argument('workspace', type=Path)
    subs.add_parser('calibrate', help='verify all baseline and reference check outcomes')
    subs.add_parser('probe', help='verify offline bubblewrap capability')
    run = subs.add_parser('run', help='run one independent attempt per selected case/repetition')
    run.add_argument('--case', choices=cases, action='append')
    run.add_argument('--split', choices=('dev', 'holdout'))
    run.add_argument('--adapter', required=True, choices=('fake', 'pi'))
    run.add_argument('--model', required=True, help='exact provider/model ID')
    run.add_argument('--thinking', required=True, choices=THINKING)
    run.add_argument('--repetitions', type=int, default=1)
    run.add_argument('--timeout', type=int, default=180, help='wall seconds per adapter attempt')
    run.add_argument('--output', type=Path, required=True, help='new private trial directory outside suite')
    run.add_argument('--fake-outcomes', help='comma-separated reference,noop,error,timeout,invalid (one per repetition)')
    run.add_argument('--allow-online', action='store_true')
    run.add_argument('--pi-release', type=Path)
    run.add_argument('--pi-agent-dir', type=Path)
    run.add_argument('--pi-env', action='append', default=[], help='explicit exported credential variable name')
    args = parser.parse_args(argv)
    try:
        if args.command == 'list':
            emit(selected(cases, args))
            return 0
        if args.command == 'prepare':
            emit(prepare(cases[args.case], args.workspace))
            return 0
        if args.command == 'grade':
            result = grade(cases[args.case], args.workspace)
            emit(result)
            return grade_code(result)
        if args.command == 'probe':
            sandbox.probe()
            emit({'status': 'pass', 'boundary': 'offline bubblewrap'})
            return 0
        if args.command == 'calibrate':
            result = calibrate(list(cases.values()))
            emit(result)
            return 0 if result['calibrated'] else 1
        chosen = selected(cases, args)
        if not chosen or args.repetitions < 1 or args.timeout < 1:
            raise ValueError('select at least one case; repetitions and timeout must be positive')
        provider, _, model_id = args.model.partition('/')
        if (not provider or not model_id or any(c.isspace() or c in '*?' for c in args.model)
                or any(model_id.endswith(':' + level) for level in THINKING)):
            raise ValueError('model must be an exact provider/model ID (no globs or effort suffix)')
        if args.adapter == 'fake':
            if args.allow_online or args.pi_release or args.pi_agent_dir or args.pi_env:
                raise ValueError('fake adapter accepts no online/Pi settings')
            args.fake_outcomes = (args.fake_outcomes or 'reference').split(',')
            if len(args.fake_outcomes) != args.repetitions or any(v not in ('reference', 'noop', 'error', 'timeout', 'invalid') for v in args.fake_outcomes):
                raise ValueError('provide one legal fake outcome per repetition')
        else:
            if args.fake_outcomes is not None:
                raise ValueError('fake outcomes only apply to the fake adapter')
            adapters.validate_pi_args(args, ROOT)
        rc, summary = run_trials(args, chosen)
        emit(summary)
        return rc
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as exc:
        emit({'status': 'error', 'detail': str(exc)})
        return 2


if __name__ == '__main__':
    sys.exit(main())
