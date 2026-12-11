"""Trusted adapters return text edits. Model-generated code is never run here."""
import json
import os
from pathlib import Path
import re
import subprocess

from sandbox import base_command, execute

SYSTEM = ('You are solving a coding task. You have the complete public starter below and no tools. '
          'Return only one JSON object {"files":{"relative/path.py":"complete replacement contents"}}. '
          'Include only existing starter source files you want to change; unchanged files remain as-is. '
          'Use an empty files object for no changes. Do not return Markdown fences or prose.')


class AdapterError(RuntimeError):
    pass


class InvalidPatch(ValueError):
    pass


def prompt(workspace, source_files):
    return json.dumps({'task': (workspace / 'TASK.md').read_text(),
                       'starter': {name: (workspace / name).read_text() for name in source_files}},
                      ensure_ascii=False, sort_keys=True)


def apply_response(workspace, source_files, text):
    """Validate the complete response before writing any model-supplied bytes."""
    try:
        size = len(text.encode('utf-8'))
    except UnicodeEncodeError as exc:
        raise InvalidPatch('response is not UTF-8 text') from exc
    if size > 1024**2:
        raise InvalidPatch('response exceeds one MiB')
    try:
        result = json.loads(text)
    except (ValueError, RecursionError) as exc:
        raise InvalidPatch('response is not a JSON edit object') from exc
    if not isinstance(result, dict) or set(result) != {'files'} or not isinstance(result['files'], dict):
        raise InvalidPatch('expected exactly a files object')
    for name, body in result['files'].items():
        if name not in source_files or not isinstance(body, str):
            raise InvalidPatch('edits must replace existing starter source files with text')
        try:
            body.encode('utf-8')
        except UnicodeEncodeError as exc:
            raise InvalidPatch('replacement is not UTF-8 text') from exc
    for name, body in result['files'].items():
        (workspace / name).write_text(body, encoding='utf-8')


def fake_response(case_dir, outcome):
    """Deliberately privileged deterministic calibration adapter, never a model trial."""
    if outcome == 'error':
        raise AdapterError('scripted adapter error')
    if outcome == 'timeout':
        raise subprocess.TimeoutExpired('fake', 0)
    if outcome == 'invalid':
        return 'not JSON', {}
    files = {} if outcome == 'noop' else {
        str(path.relative_to(case_dir / 'reference')): path.read_text()
        for path in sorted((case_dir / 'reference').rglob('*.py'))}
    return json.dumps({'files': files}), {}


def pi_command(release, agent_dir, model, thinking, task):
    provider, _, model_id = model.partition('/')
    command = base_command(online=True) + ['--ro-bind', str(release), '/pi',
                                           '--bind', str(agent_dir), '/agent']
    # Online provider transport needs DNS and public CA certificates. No other
    # host configuration or project files are mounted.
    for path in ('/etc/resolv.conf', '/etc/hosts', '/etc/nsswitch.conf', '/etc/ssl/certs'):
        if Path(path).exists():
            command += ['--ro-bind', path, path]
    return command + ['--chdir', '/tmp/home', '/pi/node_modules/.bin/pi', '--agent-dir', '/agent',
                      '--print', '--mode', 'json', '--no-session', '--no-tools', '--no-extensions',
                      '--no-mcp', '--no-skills', '--no-prompt-templates', '--no-context-files',
                      '--no-themes', '--no-approve', '--offline', '--system-prompt', SYSTEM,
                      '--provider', provider, '--model', model_id, '--thinking', thinking, '--', task]


def parse_pi_response(raw, model, thinking):
    """Use Pi 1.9.1's completed JSON-mode assistant messages, not stream deltas."""
    try:
        records = [json.loads(line) for line in raw.split(b'\n') if line.strip()]
        messages = [record['message'] for record in records if record.get('type') == 'message_end'
                    and record['message'].get('role') == 'assistant']
        settled = [record for record in records if record.get('type') == 'agent_settled']
        tool_calls = any(record.get('type') == 'tool_execution_start' for record in records)
        if len(messages) != 1 or len(settled) != 1 or settled[0]['aborted'] or tool_calls:
            raise AdapterError('expected one settled tool-less assistant attempt')
        message = messages[0]
        if message['stopReason'] != 'stop':
            raise AdapterError('assistant did not complete normally')
        actual_model = f"{message['provider']}/{message['model']}"
        actual_thinking = message.get('thinkingLevel')
        if actual_model != model or actual_thinking != thinking:
            raise AdapterError('reported model or thinking level differs from request')
        content = message['content']
        if any(block['type'] not in ('text', 'thinking') for block in content):
            raise AdapterError('unexpected non-text assistant response')
        text = ''.join(block['text'] for block in content if block['type'] == 'text')
        usage = message.get('usage', {})
        tokens = {key: usage[key] for key in ('input', 'output', 'cacheRead', 'cacheWrite', 'totalTokens')
                  if type(usage.get(key)) is int and usage[key] >= 0}
        return text, {'actual_model': actual_model, 'actual_thinking': actual_thinking, 'tokens': tokens}
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError) as exc:
        raise AdapterError('invalid Pi JSON event stream') from exc


def pi_exit_category(stderr):
    """Classify recognized startup diagnostics without retaining client output."""
    for line in stderr.splitlines():
        line = line.strip().lower()
        if line.startswith(b'bwrap:'):
            return 'sandbox_startup_error'
        if line.startswith(b'error: unknown provider '):
            return 'unknown_provider'
        if line.startswith((b'no api key found for ', b'error: no api key found for ')):
            return 'missing_client_api_key'
    return 'unclassified'


def pi_response(args, task):
    # Credentials are selected explicitly by the operator, never inherited or
    # recorded. The trusted Pi client has credentials; the model has no tools.
    env = {name: os.environ[name] for name in args.pi_env}
    result = execute(pi_command(args.pi_release, args.pi_agent_dir, args.model, args.thinking, task),
                     args.timeout, env=env, output_limit=32 * 1024**2, memory_limit=None)
    if result.returncode != 0:
        category = pi_exit_category(result.stderr)
        raise AdapterError(f'Pi exited {result.returncode}; category={category}; inspect dedicated client setup separately')
    return parse_pi_response(result.stdout, args.model, args.thinking)


def validate_pi_args(args, root):
    if not args.allow_online:
        raise ValueError('Pi invokes a live provider; explicit --allow-online required')
    if not args.pi_release or not args.pi_agent_dir:
        raise ValueError('supply trusted --pi-release and dedicated --pi-agent-dir paths')
    args.pi_release = args.pi_release.resolve(strict=True)
    args.pi_agent_dir = args.pi_agent_dir.resolve(strict=True)
    ambient_agent = (Path.home() / '.pi/agent').resolve()
    if (args.pi_agent_dir.is_relative_to(ambient_agent) or ambient_agent.is_relative_to(args.pi_agent_dir)
            or args.pi_agent_dir.is_relative_to(root) or root.is_relative_to(args.pi_agent_dir)
            or not args.pi_agent_dir.is_dir() or args.pi_agent_dir.stat().st_mode & 0o077):
        raise ValueError('use a separate private (0700) agent directory, not ambient Pi or suite resources')
    if not (args.pi_release / 'node_modules/.bin/pi').is_file():
        raise ValueError('pi-release must be an installed Pi release directory')
    output = args.output.resolve()
    for directory in (args.pi_release, args.pi_agent_dir):
        if output.is_relative_to(directory) or directory.is_relative_to(output):
            raise ValueError('trial outputs must be separate from the Pi release and agent directories')
    for name in args.pi_env:
        if not re.fullmatch(r'[A-Z][A-Z0-9_]*(?:_API_KEY|_AUTH_TOKEN|_OAUTH_TOKEN)', name) or not os.environ.get(name):
            raise ValueError('pi-env must name an explicitly exported provider API key or auth token')
