"""Executed inside the offline grading sandbox, once per named check."""
import contextlib
import io
import json
import runpy
import sys
import traceback


def main():
    sys.path.insert(0, '/work')
    try:
        # Candidate diagnostic output is not the grading protocol.
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            checks = runpy.run_path(sys.argv[1])
            checks[sys.argv[2]]()
        result = {'status': 'pass'}
    except AssertionError as exc:
        result = {'status': 'fail', 'kind': 'assertion', 'detail': str(exc)[:1000]}
    except Exception as exc:
        # Obvious candidate syntax/runtime failures are wrong answers, not
        # infrastructure failures. Unattributed exceptions remain check errors.
        filenames = [frame.f_code.co_filename for frame, _ in traceback.walk_tb(exc.__traceback__)]
        if isinstance(exc, SyntaxError) and exc.filename:
            filenames.append(exc.filename)
        candidate_failure = any(name.startswith('/work/') for name in filenames)
        result = {'status': 'fail' if candidate_failure else 'error',
                  'detail': f'{type(exc).__name__}: {str(exc)[:950]}'}
        if candidate_failure:
            result['kind'] = 'candidate_exception'
    print(json.dumps(result))


if __name__ == '__main__':
    main()
