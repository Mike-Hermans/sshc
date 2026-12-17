import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


class SSHCTest(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.TemporaryDirectory()
        self.addCleanup(self.home.cleanup)
        self.env = dict(os.environ, HOME=self.home.name, PYTHONDONTWRITEBYTECODE='1')
        ssh_dir = Path(self.home.name) / '.ssh'
        ssh_dir.mkdir(mode=0o700)
        self.config = ssh_dir / 'config'
        self.config.write_text('', encoding='utf-8')

    def run_sshc(self, *args):
        return subprocess.run(
            [sys.executable, str(ROOT / 'main.py'), *args],
            env=self.env, text=True, capture_output=True,
        )

    def test_ssh_command_and_openssh_config(self):
        original = (
            '# global comment\n'
            'ServerAliveInterval 60\n'
            'Host *\n'
            '  IdentityFile ~/.ssh/first\n'
            '  IdentityFile ~/.ssh/second\n'
            '\n'
            'Host existing\n'
            '  HostName existing.example\n'
            'Match all\n'
            '  ForwardAgent no'
        )
        self.config.write_text(original, encoding='utf-8')
        result = self.run_sshc(
            'add', 'server', 'ssh', '-J', 'jumphost',
            'devops@vps-03.shared.lvl.li', '-p', '2228',
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(self.config.read_text(encoding='utf-8').startswith(original + '\n'))
        if shutil.which('ssh'):
            result = subprocess.run(
                ['ssh', '-G', '-F', str(self.config), 'server'],
                env=self.env, text=True, capture_output=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            for value in ('hostname vps-03.shared.lvl.li', 'user devops',
                          'port 2228', 'proxyjump jumphost'):
                self.assertIn(value + '\n', result.stdout)

    def test_legacy_add_and_update_unset(self):
        self.config.write_text('Host existing\n  HostName old.example', encoding='utf-8')
        self.assertEqual(self.run_sshc('add', 'new', 'devops@example.com:2229', 'id_test').returncode, 0)
        config = self.config.read_text(encoding='utf-8')
        self.assertIn('HostName old.example\n', config)
        self.assertIn('IdentityFile ~/.ssh/id_test\n', config)
        self.assertNotIn('ProxyJump', config)
        self.assertEqual(self.run_sshc('update', 'new', 'proxyjump', 'bastion').returncode, 0)
        result = self.run_sshc('update', 'new', 'ProxyJump', 'unset')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('has been removed', result.stdout)
        self.assertNotIn('ProxyJump', self.config.read_text(encoding='utf-8'))

    def test_ssh_options_and_ipv6(self):
        result = self.run_sshc(
            'add', 'ipv6', 'ssh', '-J', 'first,other@second:2200',
            '-i', '/tmp/key', '-l', 'override', 'embedded@[2001:db8::1]', '-p', '2228',
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        config = self.config.read_text(encoding='utf-8')
        for line in ('ProxyJump first,other@second:2200', 'IdentityFile /tmp/key',
                     'HostName 2001:db8::1', 'User override', 'Port 2228'):
            self.assertIn(line + '\n', config)
        if shutil.which('ssh'):
            result = subprocess.run(
                ['ssh', '-G', '-F', str(self.config), 'ipv6'],
                env=self.env, text=True, capture_output=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn('proxyjump first,other@second:2200\n', result.stdout)
            self.assertIn('hostname 2001:db8::1\n', result.stdout)

    def test_invalid_commands_do_not_change_config(self):
        self.config.write_text('Host existing\n  HostName old.example', encoding='utf-8')
        before = self.config.read_text(encoding='utf-8')
        for args in (
            ('add', 'new', 'ssh', '-J'),
            ('add', 'new', 'ssh', '-J', '', 'devops@example.com'),
            ('add', 'new', 'ssh', '-i', '', 'devops@example.com'),
            ('add', 'new', 'ssh', '-l', '', 'devops@example.com'),
            ('add', 'new', 'ssh', '-p', '99999', 'devops@example.com'),
            ('add', 'new', 'ssh', '-o', 'ProxyJump=bastion', 'devops@example.com'),
            ('add', 'existing', 'devops@example.com'),
            ('add', 'EXISTING', 'devops@example.com'),
        ):
            with self.subTest(args=args):
                result = self.run_sshc(*args)
                self.assertNotEqual(result.returncode, 0)
                self.assertTrue(result.stderr)
                self.assertEqual(self.config.read_text(encoding='utf-8'), before)

    def test_remove_preserves_comments_for_following_hosts(self):
        self.config.write_text(
            'Host first\n  HostName first.example\n\n'
            '# Next server\nHost second\n  HostName second.example\n',
            encoding='utf-8',
        )
        result = self.run_sshc('remove', 'FIRST')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            self.config.read_text(encoding='utf-8'),
            '\n# Next server\nHost second\n  HostName second.example\n',
        )

    def test_sort_without_trailing_newline_and_preserve_patterns(self):
        self.config.write_text(
            'Host *\n  ServerAliveInterval 60\n'
            'Host zebra\n  HostName z.example\n'
            'Host alpha\n  HostName a.example',
            encoding='utf-8',
        )
        result = self.run_sshc('sort')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            self.config.read_text(encoding='utf-8'),
            'Host *\n  ServerAliveInterval 60\n'
            'Host alpha\n  HostName a.example\n'
            'Host zebra\n  HostName z.example\n',
        )

    def test_shared_host_cannot_be_removed_or_updated(self):
        original = 'Host first second\n  HostName example.com\n'
        self.config.write_text(original, encoding='utf-8')
        for args in (('remove', 'first'), ('update', 'first', 'User', 'devops')):
            result = self.run_sshc(*args)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('shared Host', result.stderr)
            self.assertEqual(self.config.read_text(encoding='utf-8'), original)


if __name__ == '__main__':
    unittest.main()
