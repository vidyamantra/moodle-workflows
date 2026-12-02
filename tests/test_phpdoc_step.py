import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
FAKE_PHPDOC = """#!/usr/bin/env bash
if [[ "$*" != 'phpdoc --moodle ./moodle ./plugin' ]]; then
    echo 'Unexpected PHPDoc invocation' >&2
    exit 99
fi
case "$PHPDOC_FIXTURE_CASE" in
    valid) echo 'PHPDoc checker completed' ;;
    diagnostic) echo 'Line 5: Missing documentation'; exit 1 ;;
    missing) echo 'Failed to find Moodle config file' >&2; exit 17 ;;
esac
"""


class PHPDocStepTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        parsed = subprocess.run(
            ['php', '-r',
             "require 'vendor/autoload.php';"
             "echo json_encode(Symfony\\Component\\Yaml\\Yaml::parseFile("
             "'.github/workflows/ci.yml')['jobs']['phpdoc'], JSON_THROW_ON_ERROR);"],
            cwd=ROOT, check=True, capture_output=True, text=True, timeout=15,
        )
        cls.job = json.loads(parsed.stdout)
        cls.step = next(step for step in cls.job['steps'] if step.get('name') == 'Run phpdoc')

    def test_installs_fixture_and_preserves_step_selection(self):
        setup = next(step for step in self.job['steps'] if step.get('name') == 'Run plugin setup (canonical)')
        self.assertEqual(setup['with']['database'], 'pgsql')
        self.assertEqual(self.job['env']['DB_HOST'], 'pgsql')
        self.assertIn('pgsql', self.job['services'])
        self.assertEqual(self.step['if'], '${{ inputs.disable_phpdoc != true }}')
        self.assertEqual(self.step['shell'], 'bash')

    def test_preserves_checker_output_and_status(self):
        for case, status, message in [
            ('valid', 0, 'PHPDoc checker completed'),
            ('diagnostic', 1, 'Line 5: Missing documentation'),
            ('missing', 17, 'Failed to find Moodle config file'),
        ]:
            with self.subTest(case=case), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                executable = root / 'moodle-plugin-ci'
                executable.write_text(FAKE_PHPDOC)
                executable.chmod(0o700)
                summary = root / 'summary'
                env = dict(os.environ, PATH=str(root) + os.pathsep + os.environ['PATH'],
                           GITHUB_STEP_SUMMARY=str(summary), PHPDOC_FIXTURE_CASE=case)
                result = subprocess.run(
                    ['bash', '--noprofile', '--norc', '-e', '-o', 'pipefail', '-c', self.step['run']],
                    cwd=root, env=env, capture_output=True, text=True, timeout=15,
                )
                self.assertEqual(result.returncode, status, result.stdout + result.stderr)
                self.assertIn(message, result.stdout)
                self.assertIn(message, summary.read_text())
