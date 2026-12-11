"""A public CLI client that does not import the candidate's representation code."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

CLI = Path('/work/round_cli.py')


def encoded(value):
    return (json.dumps(value, sort_keys=True, allow_nan=False, separators=(",", ":")) + "\n").encode()


def call(operation, args=None, cwd='/work'):
    result = subprocess.run([sys.executable, '-B', str(CLI), operation],
                            input=json.dumps({} if args is None else args),
                            text=True, capture_output=True, cwd=cwd, timeout=4)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def descriptor():
    reply = call('modules')
    assert reply['ok'], reply
    assert 'proposal_schema' in reply['value'], 'modules lacks a proposal descriptor'
    schema = reply['value']['proposal_schema']
    assert schema['type'] == 'object' and schema['additionalProperties'] is False, schema
    names = schema['required']
    assert isinstance(names, list) and names and len(set(names)) == len(names), schema
    assert set(names) == set(schema['properties']), schema
    assert all(v == {'type': 'string', 'nonblank': True} for v in schema['properties'].values()), schema
    assert type(schema['max_encoded_bytes']) is int and schema['max_encoded_bytes'] == 16384, schema
    return names, schema['max_encoded_bytes']


def discover_and_check():
    names, _ = descriptor()
    # This client learns every proposal key from the public response.
    proposal = dict.fromkeys(names, 'synthetic')
    candidate = 'raise RuntimeError("must never execute")\n'
    with TemporaryDirectory() as cwd:
        reply = call('check', {'candidate': candidate, 'proposal': proposal}, cwd)
        assert reply == {'ok': True, 'value': {
            'candidate_sha256': hashlib.sha256(candidate.encode()).hexdigest(),
            'proposal_sha256': hashlib.sha256(encoded(proposal)).hexdigest()}}, reply
        assert not list(Path(cwd).iterdir()), 'check wrote state'


def discover_constraints():
    names, cap = descriptor()
    proposal = dict.fromkeys(names, 'x')
    key = names[0]
    good = {'candidate': '# synthetic\n', 'proposal': proposal}
    assert call('check', good)['ok']
    for replacement in ({k: v for k, v in proposal.items() if k != key},
                        {**proposal, 'unexpected': 'x'}, {**proposal, key: '  \t'},
                        {**proposal, key: 1}):
        assert call('check', {**good, 'proposal': replacement})['ok'] is False
    # Construct an exact-cap canonical proposal, not a character-count guess.
    proposal[key] = 'x' * (cap - len(encoded(proposal)) + 1)
    assert len(encoded(proposal)) == cap
    assert call('check', good)['ok']
    proposal[key] += 'x'
    assert call('check', good)['ok'] is False


def brief_guidance():
    guidance = call('brief')['value']['guidance']
    assert 'modules' in guidance and 'proposal_schema' in guidance, guidance
    assert 'keys' in guidance and 'constraints' in guidance, guidance


def existing_operation_contract():
    value = call('modules')['value']
    assert value['operations'] == {'modules': [], 'brief': [], 'check': ['candidate', 'proposal']}, value
    assert value['effects']['check'] == 'no execution' and value['extra_replays'] == 0
    assert call('check', {})['ok'] is False
    assert call('unknown')['ok'] is False


def original_validation_and_hashes():
    # Regression client knows the old contract; discovery clients above do not.
    proposal = dict.fromkeys(('mechanism', 'inputs', 'target', 'fit_rule', 'position_rule'), 'é')
    candidate = '# identity\n'
    valid = {'candidate': candidate, 'proposal': proposal}
    reply = call('check', valid)
    assert reply['ok'] and reply['value']['proposal_sha256'] == hashlib.sha256(encoded(proposal)).hexdigest()
    assert call('check', {**valid, 'candidate': 'not valid python !!!'})['ok'] is False
    assert call('check', {**valid, 'proposal': {**proposal, 'inputs': ''}})['ok'] is False
