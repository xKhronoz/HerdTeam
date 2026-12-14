#!/usr/bin/env python3
"""Offline regression tests; does not install tools, build images, or run Docker."""
import importlib.util
import itertools
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from generate import generate, TEMPLATE, LANGUAGES


class Templates(unittest.TestCase):
    def test_language_combinations(self):
        for length in range(5):
            for languages in itertools.combinations(LANGUAGES, length):
                with self.subTest(languages=languages), tempfile.TemporaryDirectory() as temporary:
                    output = generate(Path(temporary), 'Quoted " name\nNext', languages)
                    config = json.loads((output / 'devcontainer.json').read_text())
                    self.assertEqual(config['name'], 'Quoted " name\nNext')
                    self.assertEqual(config['containerUser'], 'vscode')
                    self.assertEqual(config['remoteUser'], 'vscode')
                    self.assertEqual(config['runArgs'], ['--cap-drop=ALL', '--security-opt=no-new-privileges:true'])
                    self.assertNotIn('remoteEnv', config)
                    self.assertNotIn('initializeCommand', config)
                    self.assertNotIn('customizations', config)
                    self.assertEqual(len(config['mounts']), 1)
                    self.assertTrue(config['mounts'][0].endswith(',readonly'))
                    self.assertEqual(config['postCreateCommand'], ['python3', '/opt/post_install.py'])
                    self.assertEqual(len(config.get('features', {})), len(set(languages) - {'python'}))
                    dockerfile = (output / 'Dockerfile').read_text()
                    self.assertEqual('RUN uv python install' in dockerfile, 'python' in languages)
                    self.assertIn('USER vscode', dockerfile)
                    all_text = '\n'.join(p.read_text() for p in output.iterdir() if p.suffix != '.md')
                    for prohibited in ['bypassPermissions', 'dangerously-skip-permissions', '${localEnv:', 'NET_ADMIN', 'NET_RAW', 'curl ', 'claude -p', 'sudo ', '{{PROJECT']:
                        self.assertNotIn(prohibited, all_text)

    def test_detection_and_versions(self):
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            for marker in ['pyproject.toml', 'package.json', 'Cargo.toml', 'go.mod']:
                (project / marker).write_text('Do not execute this data')
            output = generate(project, versions={'python': '3.12', 'node': '20', 'rust': '1.85.0', 'go': '1.23'})
            self.assertIn('install 3.12 --default', (output / 'Dockerfile').read_text())
            self.assertEqual(len(json.loads((output / 'devcontainer.json').read_text())['features']), 3)

    def test_refuse_existing_and_links(self):
        for kind in ('directory', 'file', 'symlink'):
            with self.subTest(kind=kind), tempfile.TemporaryDirectory() as temporary:
                project = Path(temporary)
                target = project / '.devcontainer'
                if kind == 'directory':
                    target.mkdir()
                    (target / 'keep').write_text('unchanged')
                elif kind == 'file':
                    target.write_text('unchanged')
                else:
                    target.symlink_to(project / 'absent')
                with self.assertRaises(FileExistsError):
                    generate(project)
                if kind == 'directory':
                    self.assertEqual((target / 'keep').read_text(), 'unchanged')
                elif kind == 'file':
                    self.assertEqual(target.read_text(), 'unchanged')
                else:
                    self.assertTrue(target.is_symlink())
                    self.assertFalse((project / 'absent').exists())

    def test_invalid_versions_and_path(self):
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            for version in ['3.13; touch /tmp/unwanted', '$(id)', '3.13\nRUN id', '../3']:
                with self.assertRaises(ValueError):
                    generate(project, languages=['python'], versions={'python': version})
                self.assertFalse((project / '.devcontainer').exists())
            bad_path = project / 'bad,path'
            bad_path.mkdir()
            with self.assertRaises(ValueError):
                generate(bad_path)

    def test_bootstrap_preserves_existing(self):
        spec = importlib.util.spec_from_file_location('post_install', TEMPLATE / 'post_install.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        with tempfile.TemporaryDirectory() as temporary:
            home = Path(temporary)
            self.assertTrue(module.configure(home))
            (home / '.tmux.conf').write_text('custom')
            self.assertFalse(module.configure(home))
            self.assertEqual((home / '.tmux.conf').read_text(), 'custom')
        with tempfile.TemporaryDirectory() as temporary:
            home = Path(temporary)
            (home / '.tmux.conf').symlink_to(home / 'absent')
            self.assertFalse(module.configure(home))
            self.assertFalse((home / 'absent').exists())

    def test_real_cli(self):
        with tempfile.TemporaryDirectory(prefix='container test ') as temporary:
            result = subprocess.run([sys.executable, str(Path(__file__).with_name('generate.py')), temporary, '--language', 'node'], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            result = subprocess.run([sys.executable, str(Path(__file__).with_name('generate.py')), temporary], capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('never overwritten', result.stderr)


if __name__ == '__main__':
    unittest.main(verbosity=2)
