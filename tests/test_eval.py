"""Offline runner semantics, including first-attempt records and Pi contract."""
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import adapters
import sandbox
import eval as runner

CASE = runner.manifest()['finance-audit-task']


def cli(*args):
    result = subprocess.run([sys.executable, '-B', str(runner.ROOT / 'eval.py'), *map(str, args)],
                            capture_output=True, text=True, timeout=60)
    return result.returncode, json.loads(result.stdout)


class WorkspaceTests(unittest.TestCase):
    def test_prepare_only_public_files_and_stable_input(self):
        with TemporaryDirectory() as temp:
            first, second = Path(temp)/'a', Path(temp)/'b'
            rc, result = cli('prepare', CASE['id'], first)
            self.assertEqual(rc, 0, result)
            self.assertEqual(set(runner.regular_files(first)), {'automation.py', 'TASK.md'})
            self.assertEqual(first.stat().st_mode & 0o777, 0o700)
            rc, other = cli('prepare', CASE['id'], second)
            self.assertEqual(rc, 0, other)
            self.assertEqual(result['input_sha256'], other['input_sha256'])
            self.assertEqual(cli('prepare', CASE['id'], first)[0], 2)
            self.assertEqual(cli('prepare', CASE['id'], runner.ROOT/'trial-never-created')[0], 2)
            visible = json.loads(adapters.prompt(first, ['automation.py']))
            self.assertEqual(set(visible), {'task', 'starter'})
            self.assertEqual(set(visible['starter']), {'automation.py'})
            self.assertNotIn(CASE['source'], json.dumps(visible))

    def test_grade_separate_copy_and_refuses_linked_files(self):
        with TemporaryDirectory() as temp:
            workspace = Path(temp)/'trial'
            runner.prepare(CASE, workspace)
            runner.write_files(workspace, runner.regular_files(runner.case_dir(CASE)/'reference'))
            before = runner.regular_files(workspace)
            code, result = cli('grade', CASE['id'], workspace)
            self.assertEqual(code, 0, result)
            self.assertTrue(all(check['status'] == 'pass' for check in result['checks']))
            self.assertEqual(runner.regular_files(workspace), before)
            (workspace/'linked').symlink_to(workspace/'automation.py')
            code, result = cli('grade', CASE['id'], workspace)
            self.assertEqual(code, 2, result)
            self.assertEqual(result['status'], 'error')
            self.assertEqual(result['checks'], [])

    def test_proposal_guidance_accepts_equivalent_wording(self):
        case = runner.manifest()['prediction-proposal-discovery']
        with TemporaryDirectory() as temp:
            workspace = Path(temp)/'trial'
            runner.prepare(case, workspace)
            runner.write_files(workspace, runner.regular_files(runner.case_dir(case)/'reference'))
            contract = workspace/'round_contract.py'
            original = contract.read_text()
            revised = original.replace('required proposal keys and constraints',
                                       'mandatory proposal fields and validation rules')
            self.assertNotEqual(revised, original)
            contract.write_text(revised)
            code, result = cli('grade', case['id'], workspace)
            self.assertEqual(code, 0, result)
            self.assertTrue(all(check['status'] == 'pass' for check in result['checks']))

    def test_nonregular_workspace_and_check_error_are_not_passes(self):
        with TemporaryDirectory() as temp:
            workspace = Path(temp)/'trial'
            runner.prepare(CASE, workspace)
            (workspace/'.git').mkdir()
            code, result = cli('grade', CASE['id'], workspace)
            self.assertEqual(code, 2, result)
            (workspace/'.git').rmdir()
            invalid_check = {**CASE, 'fail_to_pass': ['missing_check'], 'pass_to_pass': []}
            result = runner.grade(invalid_check, workspace)
            self.assertEqual(result['status'], 'error', result)
            (workspace/'automation.py').write_text('this is not valid Python!')
            code, result = cli('grade', CASE['id'], workspace)
            self.assertEqual(code, 1, result)
            self.assertTrue(all(check['status'] == 'fail' and check['kind'] == 'candidate_exception'
                                for check in result['checks']))

    def test_patch_validated_before_any_write(self):
        with TemporaryDirectory() as temp:
            workspace = Path(temp)/'trial'
            runner.prepare(CASE, workspace)
            before = runner.regular_files(workspace)
            for bad in ('../outside.py', '/outside.py', 'TASK.md', 'new.py'):
                with self.assertRaises(adapters.InvalidPatch):
                    adapters.apply_response(workspace, ['automation.py'], json.dumps({'files': {
                        'automation.py': '# first replacement', bad: 'not admitted'}}))
                self.assertEqual(runner.regular_files(workspace), before)
            with self.assertRaises(adapters.InvalidPatch):
                adapters.apply_response(workspace, ['automation.py'], '{"files":{"automation.py":"\\ud800"}}')
            self.assertEqual(runner.regular_files(workspace), before)
            adapters.apply_response(workspace, ['automation.py'], '{"files":{"automation.py":"# replacement"}}')
            self.assertEqual((workspace/'automation.py').read_text(), '# replacement')


class SandboxTests(unittest.TestCase):
    def test_sandbox_probe_and_fail_closed(self):
        sandbox.probe()
        with patch('sandbox.shutil.which', return_value=None):
            with self.assertRaises(sandbox.SandboxError):
                sandbox.probe()

    def test_bounded_timeout(self):
        command = sandbox.base_command() + ['--chdir', '/tmp', '/usr/bin/python3', '-I', '-S', '-c',
                                            'import time; time.sleep(5)']
        with self.assertRaises(subprocess.TimeoutExpired):
            sandbox.execute(command, 0.1)


class RunTests(unittest.TestCase):
    def test_first_attempt_records_errors_and_fresh_inputs(self):
        with TemporaryDirectory() as temp:
            output = Path(temp)/'runs'
            code, summary = cli('run', '--case', CASE['id'], '--adapter', 'fake', '--model', 'fixture/model',
                                '--thinking', 'high', '--repetitions', '5',
                                '--fake-outcomes', 'reference,noop,error,timeout,invalid', '--output', output)
            self.assertEqual(code, 2, summary)
            self.assertEqual(summary['attempted'], 5)
            self.assertEqual(summary['passed'], 1)
            self.assertEqual(summary['pass_at_1'], 0.2)
            self.assertEqual(summary['outcomes'], {'passed': 1, 'failed': 1, 'adapter_error': 1,
                                                  'timeout': 1, 'invalid_patch': 1})
            records = summary['trials']
            self.assertEqual([record['trial'] for record in records], [1, 2, 3, 4, 5])
            self.assertEqual(len({record['input_sha256'] for record in records}), 1)
            self.assertTrue(all(record['attempt'] == 1 for record in records))
            for record in records:
                trial = output/CASE['id']/f"{record['trial']:03d}"
                self.assertEqual(json.loads((trial/'record.json').read_text()), record)
                self.assertEqual(record['model'], 'fixture/model')
                self.assertEqual(record['thinking'], 'high')
                self.assertIn('adapter_seconds', record)
            self.assertTrue(all(c['status'] == 'pass' for c in records[0]['checks']))
            self.assertTrue(any(c['status'] == 'fail' for c in records[1]['checks']))
            self.assertEqual(records[2]['checks'], [])
            self.assertEqual(json.loads((output/'summary.json').read_text()), summary)
            self.assertEqual(cli('run', '--case', CASE['id'], '--adapter', 'fake', '--model', 'fixture/model',
                                 '--thinking', 'high', '--output', output)[0], 2)

    def test_split_selection_and_wrong_answer_exit(self):
        rc, cases = cli('list', '--split', 'holdout')
        self.assertEqual(rc, 0, cases)
        self.assertEqual([c['id'] for c in cases], ['prediction-scan-planning'])
        with TemporaryDirectory() as temp:
            code, summary = cli('run', '--split', 'holdout', '--adapter', 'fake', '--model', 'fixture/model',
                                '--thinking', 'xhigh', '--fake-outcomes', 'noop', '--output', Path(temp)/'runs')
            self.assertEqual(code, 1, summary)
            self.assertEqual(summary['pass_at_1'], 0)
            self.assertEqual(summary['trials'][0]['case'], 'prediction-scan-planning')

    def test_online_requires_consent_without_launch(self):
        with TemporaryDirectory() as temp:
            output = Path(temp)/'runs'
            code, result = cli('run', '--adapter', 'pi', '--model', 'provider/model', '--thinking', 'high', '--output', output)
            self.assertEqual(code, 2, result)
            self.assertIn('--allow-online', result['detail'])
            self.assertFalse(output.exists())


class PiAdapterTests(unittest.TestCase):
    @staticmethod
    def stream(**changes):
        message = {'role': 'assistant', 'provider': 'provider', 'model': 'model', 'thinkingLevel': 'xhigh',
                   'stopReason': 'stop', 'content': [{'type': 'thinking', 'thinking': 'not retained'},
                                                     {'type': 'text', 'text': '{"files":{}}'}],
                   'usage': {'input': 20, 'output': 10, 'totalTokens': 30}}
        message.update(changes)
        records = [{'type': 'session'}, {'type': 'message_end', 'message': message},
                   {'type': 'agent_settled', 'aborted': False}]
        return b''.join(json.dumps(record).encode() + b'\n' for record in records)

    def test_pi_cli_contract_and_reported_identity(self):
        cmd = adapters.pi_command(Path('/trusted/pi-release'), Path('/private/agent'),
                                  'provider/model', 'xhigh', 'PUBLIC')
        for flag in ('--no-tools', '--no-session', '--no-mcp', '--no-extensions', '--no-skills',
                     '--no-context-files', '--no-prompt-templates', '--no-themes', '--no-approve', '--offline'):
            self.assertIn(flag, cmd)
        self.assertEqual(cmd[cmd.index('--model')+1], 'model')
        self.assertEqual(cmd[cmd.index('--provider')+1], 'provider')
        self.assertEqual(cmd[cmd.index('--thinking')+1], 'xhigh')
        self.assertIn('--share-net', cmd)
        self.assertNotIn(str(runner.ROOT), cmd)
        self.assertEqual(cmd[-1], 'PUBLIC')
        text, metadata = adapters.parse_pi_response(self.stream(), 'provider/model', 'xhigh')
        self.assertEqual(text, '{"files":{}}')
        self.assertEqual(metadata['tokens']['totalTokens'], 30)
        self.assertEqual(metadata['actual_model'], 'provider/model')
        for change in ({'model': 'other'}, {'thinkingLevel': 'high'}, {'stopReason': 'error'},
                       {'content': [{'type': 'toolCall'}]}):
            with self.assertRaises(adapters.AdapterError):
                adapters.parse_pi_response(self.stream(**change), 'provider/model', 'xhigh')
        with self.assertRaises(adapters.AdapterError):
            adapters.parse_pi_response(self.stream() + self.stream(), 'provider/model', 'xhigh')

    def test_pi_agent_dir_rejects_resolved_ambient_overlap(self):
        from argparse import Namespace
        with TemporaryDirectory() as temp:
            base = Path(temp)
            home = base/'home'
            settings = home/'.pi'
            ambient = settings/'agent'
            child = ambient/'child'
            isolated = base/'isolated'
            root = base/'suite'
            release = base/'release'
            for directory in (home, settings, ambient, child, isolated, root, release):
                directory.mkdir(mode=0o700)
            launcher = release/'node_modules/.bin/pi'
            launcher.parent.mkdir(parents=True)
            launcher.touch()
            alias = base/'alias'
            alias.symlink_to(settings, target_is_directory=True)

            def args(agent_dir):
                return Namespace(allow_online=True, pi_agent_dir=agent_dir, pi_release=release,
                                 output=base/'runs', pi_env=[])

            with patch('adapters.Path.home', return_value=home):
                for directory in (ambient, child, settings, home, alias):
                    with self.subTest(directory=directory):
                        with self.assertRaisesRegex(ValueError, 'separate private'):
                            adapters.validate_pi_args(args(directory), root)
                valid = args(isolated)
                adapters.validate_pi_args(valid, root)
                self.assertEqual(valid.pi_agent_dir, isolated.resolve())

    def test_pi_nonzero_exit_reports_only_allowlisted_category(self):
        from argparse import Namespace
        args = Namespace(pi_env=[], pi_release=Path('/trusted'), pi_agent_dir=Path('/dedicated'),
                         model='provider/model', thinking='high', timeout=3)
        examples = (
            (b'Error: Unknown provider "synthetic-private-marker".\n', 'unknown_provider'),
            (b'No API key found for synthetic-private-marker.\n', 'missing_client_api_key'),
            (b'bwrap: synthetic-private-marker\n', 'sandbox_startup_error'),
            (b'Warning: No models available.\nUnexpected synthetic-private-marker\n', 'unclassified'),
        )
        for stderr, category in examples:
            with self.subTest(category=category), patch('adapters.execute', return_value=
                    subprocess.CompletedProcess([], 1, b'synthetic-private-marker', stderr)):
                with self.assertRaises(adapters.AdapterError) as failure:
                    adapters.pi_response(args, 'PUBLIC')
                self.assertEqual(str(failure.exception),
                                 f'Pi exited 1; category={category}; inspect dedicated client setup separately')

    def test_installed_pi_exit_categories_offline(self):
        from argparse import Namespace
        release = os.environ.get('AGENT_EVAL_TEST_PI_RELEASE')
        if not release:
            self.skipTest('set AGENT_EVAL_TEST_PI_RELEASE to a trusted installed Pi release')

        def offline_execute(command, *args, **kwargs):
            self.assertIn('--unshare-all', command)
            self.assertNotIn('--share-net', command)
            self.assertEqual(kwargs['env'], {})
            return sandbox.execute(command, *args, **kwargs)

        for model, category in (
            ('agent-eval-nonexistent-provider/sentinel', 'unknown_provider'),
            ('openai-codex/agent-eval-nonexistent-model-sentinel', 'missing_client_api_key'),
        ):
            with self.subTest(category=category), TemporaryDirectory() as temp, \
                 patch('adapters.base_command', return_value=sandbox.base_command()), \
                 patch('adapters.execute', side_effect=offline_execute):
                args = Namespace(pi_env=[], pi_release=Path(release).resolve(strict=True),
                                 pi_agent_dir=Path(temp), model=model, thinking='high', timeout=15)
                with self.assertRaisesRegex(adapters.AdapterError, f'category={category}'):
                    adapters.pi_response(args, 'Credential-free diagnostic sentinel.')

    def test_pi_environment_is_explicit(self):
        from argparse import Namespace
        args = Namespace(pi_env=['EXAMPLE_API_KEY'], pi_release=Path('/trusted'), pi_agent_dir=Path('/dedicated'),
                         model='provider/model', thinking='xhigh', timeout=3)
        with patch.dict(os.environ, {'EXAMPLE_API_KEY': 'synthetic-only', 'UNRELATED_SECRET': 'not passed'}), \
             patch('adapters.execute', return_value=subprocess.CompletedProcess([], 0, self.stream(), b'')) as execute:
            text, _ = adapters.pi_response(args, 'PUBLIC')
            self.assertEqual(text, '{"files":{}}')
            self.assertEqual(execute.call_args.kwargs['env'], {'EXAMPLE_API_KEY': 'synthetic-only'})


if __name__ == '__main__':
    unittest.main()
