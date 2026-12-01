#!/usr/bin/env python3
"""Focused offline checks for published config bytes; no reference input."""
import argparse
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('config_producer', HERE / 'produce.py')
producer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(producer)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--los', type=Path, required=True)
    parser.add_argument('--a9', type=Path, default=HERE.parents[3])
    args = parser.parse_args()
    contract = json.loads((HERE / 'binding-contract.json').read_text())
    recipe = json.loads((HERE / 'source-map.json').read_text())
    assert producer.sha((HERE / 'produce.py').read_bytes()) == contract['producer_sha256']
    assert producer.sha((HERE / 'source-map.json').read_bytes()) == contract['source_map_sha256']
    assert producer.sha((HERE / 'generation.json').read_bytes()) == contract['generation_sha256']
    with tempfile.TemporaryDirectory(prefix='a9-config-source-') as td:
        generated = Path(td)
        result = producer.produce(args.los, args.a9, generated)
        assert len(contract['outputs']) == len(result['outputs']) == 8
        for row in contract['outputs']:
            committed = (HERE / row['source']).read_bytes()
            actual = (generated / row['destination']).read_bytes()
            assert committed == actual
            assert producer.sha(actual) == row['sha256']
        for row in contract['notices']:
            assert producer.sha((HERE / row['source']).read_bytes()) == row['sha256']
        for entry in recipe['notices'] + recipe['licensing']:
            directory = 'notices' if entry in recipe['notices'] else 'license-declarations'
            assert (generated / directory / entry['role']).read_bytes() == (HERE / directory / entry['role']).read_bytes()
    print('1 PASS: regenerated eight configs equal committed bytes; notice/declaration and contract hashes match')
    wrong = dict(recipe['inputs'][0], sha256='0'*64)
    try:
        producer.blob(wrong, args.los, args.a9)
    except ValueError:
        pass
    else:
        raise AssertionError('modified source hash was accepted')
    wrong_local = dict(next(e for e in recipe['inputs'] if e['project'] == 'a9'), sha256='0'*64)
    try:
        producer.blob(wrong_local, args.los, args.a9)
    except ValueError:
        pass
    else:
        raise AssertionError('modified toolkit source hash was accepted')
    linked_license = dict(next(e for e in recipe['notices'] if e['role'] == 'boringssl-LICENSE'),
                          path='LICENSE', git_blob='da348fc8831da63520cc98e495b1dbfc220f9217')
    try:
        producer.blob(linked_license, args.los, args.a9)
    except ValueError as error:
        assert 'not a regular Git blob' in str(error)
    else:
        raise AssertionError('Git symlink text was accepted as a regular source')
    print('2 PASS: upstream/toolkit hash mismatches and actual Git symlink source refused')
    allowed = {(str(args.los / e['project']),
                e['revision'] + ':' + e['path'])
               for e in recipe['inputs'] + recipe['notices'] + recipe['licensing']
               if e['project'] != 'a9'}
    toolkit_sources = {(args.a9 / e['path']).resolve() for e in recipe['inputs'] if e['project'] == 'a9'}
    calls = []
    original = producer.subprocess.check_output

    def immutable_git_only(argv):
        assert argv[:2] == ['git', '-C']
        if argv[3] == 'show':
            assert len(argv) == 5 and (argv[2], argv[4]) in allowed
        else:
            assert len(argv) == 9 and argv[3:6] == ['ls-tree', '-z', '--full-tree'] and argv[7] == '--'
            assert (argv[2], argv[6] + ':' + argv[8]) in allowed
        calls.append(argv)
        return original(argv)

    # Generation succeeds with reads limited to producer/map, two hash-pinned
    # exported toolkit files and immutable upstream Git blobs.
    real_read_bytes = Path.read_bytes
    real_read_text = Path.read_text

    def read_bytes(path, *a, **kw):
        assert path.resolve() in toolkit_sources | {(HERE / name).resolve() for name in ['produce.py', 'source-map.json']}
        return real_read_bytes(path, *a, **kw)

    def read_text(path, *a, **kw):
        assert path.resolve() == (HERE / 'source-map.json').resolve()
        return real_read_text(path, *a, **kw)

    # Output reads are allowed only within the fresh temporary generation tree.
    with tempfile.TemporaryDirectory(prefix='a9-config-inputs-') as td:
        root = Path(td)
        def output_bytes(path, *a, **kw):
            if path.resolve().is_relative_to(root.resolve()):
                return real_read_bytes(path, *a, **kw)
            return read_bytes(path, *a, **kw)
        def output_text(path, *a, **kw):
            if path.resolve().is_relative_to(root.resolve()):
                return real_read_text(path, *a, **kw)
            return read_text(path, *a, **kw)
        with patch.object(producer.subprocess, 'check_output', immutable_git_only), \
                patch.object(Path, 'read_bytes', output_bytes), \
                patch.object(Path, 'read_text', output_text):
            producer.produce(args.los, args.a9, root)
    assert len(calls) == 2 * len(allowed)
    # Prove the same generation works with a minimal exported toolkit and no Git
    # metadata or old A9 commit, and reject a source symlink escaping that root.
    with tempfile.TemporaryDirectory(prefix='a9-config-export-') as td:
        export = Path(td) / 'toolkit'
        for entry in recipe['inputs']:
            if entry['project'] == 'a9':
                dest = export / entry['path']
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes((args.a9 / entry['path']).read_bytes())
        assert not (export / '.git').exists()
        result = producer.produce(args.los, export, Path(td) / 'generated')
        assert result['outputs'] == json.loads((HERE / 'generation.json').read_text())['outputs']
        local = next(e for e in recipe['inputs'] if e['project'] == 'a9')
        try:
            producer.blob(dict(local, path='../outside.py'), args.los, export)
        except ValueError:
            pass
        else:
            raise AssertionError('parent traversal accepted')
        outside = Path(td) / 'outside.py'
        outside.write_bytes((export / local['path']).read_bytes())
        (export / 'escape.py').symlink_to(outside)
        try:
            producer.blob(dict(local, path='escape.py'), args.los, export)
        except ValueError:
            pass
        else:
            raise AssertionError('escaping source symlink accepted')
    print('3 PASS: finite input reads; plain toolkit export works; traversal/escaping symlink refused')


if __name__ == '__main__':
    main()
