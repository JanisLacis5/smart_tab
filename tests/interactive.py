"""Drive Bash through a controlling tty and inspect its actual Readline buffer."""
import fcntl
import os
import pathlib
import pty
import select
import struct
import sys
import tempfile
import termios
import time
import unittest

BASH = os.path.abspath(sys.argv.pop(1))
NATIVE = os.environ.get("NATIVE_BASH", "/bin/bash")
PROMPT = b"ready> "
UNDER = b"\x1b[4m"
BACK = b"\x1b[Z"


class Shell:
    def __init__(self, binary, cwd):
        self.snapshot = pathlib.Path(cwd, ".snapshot")
        self.pid, self.fd = pty.fork()
        if not self.pid:
            os.chdir(cwd)
            os.environ.update(TERM="xterm-256color", PS1=PROMPT.decode(),
                              PS2="cont> ", LC_ALL="C.UTF-8", INPUTRC="/dev/null",
                              HISTFILE="/dev/null")
            args = [binary, "--noprofile", "--norc", "-i"]
            if binary == BASH and os.getenv("VALGRIND"):
                args = ["valgrind", "--quiet", "--leak-check=full",
                        "--errors-for-leak-kinds=definite", "--error-exitcode=97",
                        "--log-file=" + os.environ["VALGRIND"] + "/%p", *args]
            os.execvp(args[0], args)
        self.resize(24, 80)
        self.read(PROMPT)
        self.command(r"""bind -x '"\C-g":printf "%s\0%s" "$READLINE_LINE" "$READLINE_POINT" >.snapshot; printf "\036"'""")
        self.command("set -o emacs; bind 'set enable-bracketed-paste off'")

    def resize(self, rows, cols):
        fcntl.ioctl(self.fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))

    def send(self, data):
        os.write(self.fd, data)

    def read(self, until=None):
        data = b""
        deadline = time.monotonic() + 12
        while time.monotonic() < deadline:
            if select.select([self.fd], [], [], .06)[0]:
                data += os.read(self.fd, 65536)
            elif until is None or until in data:
                return data
        raise AssertionError((until, data))

    def command(self, text):
        self.send(text.encode() + b"\r")
        self.read(PROMPT)

    def line(self):
        self.snapshot.unlink(missing_ok=True)
        self.send(b"\x07")
        self.read(b"\x1e")
        line, point = self.snapshot.read_bytes().split(b"\0")
        return line, int(point)

    def close(self):
        self.send(b"\x03")
        self.read()
        self.send(b"exit 0\r")
        _, status = os.waitpid(self.pid, 0)
        os.close(self.fd)
        assert status == 0, status


class Completion(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = pathlib.Path(tmp.name)
        for name in ("netdev", "netfilter", "network", "netlink"):
            (self.dir / name).mkdir()
        self.sh = self.shell(BASH)
        self.enable("on")

    def shell(self, binary):
        sh = Shell(binary, self.dir)
        self.addCleanup(sh.close)
        return sh

    def enable(self, setting):
        self.sh.command("bind 'set smart-tab " + setting + "'")

    def test_native_paths(self):
        native = self.shell(NATIVE)
        for prefix in (b"cd netd", b"cd n", b"cd missing", b"ech"):
            for sh in (self.sh, native):
                sh.send(b"\x15" + prefix + b"\t")
            self.assertEqual(self.sh.line(), native.line(), prefix)

    def test_cycle(self):
        for keys, result in [(b"", "netdev"), (b"\t", "netfilter"),
                             (BACK, "network"), (BACK + b"\t", "netdev"),
                             (b"\t" * 4, "netdev")]:
            self.sh.send(b"\x15cd net\t")
            self.assertIn(UNDER, self.sh.read())
            self.sh.send(keys + b"\r")
            self.assertEqual(self.sh.line(), (b"cd " + result.encode() + b"/", len(result)+4))

    def test_edit_cancel_interrupt(self):
        for key, result, point in [(b"x", b"cd netx", 7), (b"\x1b[D", b"cd net", 5),
                                   (b"\x1b", b"cd net", 6)]:
            self.sh.send(b"cd net\t\t" + key)
            if key == b"\x1b":
                time.sleep(.6)
            self.assertEqual(self.sh.line(), (result, point))
            self.sh.send(b"\x03")
            self.sh.read(PROMPT)
        self.sh.send(b"cd net\t\t")
        self.sh.read()
        self.sh.send(b"\x03")
        self.sh.read(PROMPT)
        self.assertEqual(self.sh.line(), (b"", 0))

    def test_programmable_and_undo(self):
        self.sh.command("f() { echo x >>.calls; COMPREPLY=(zeta alpha); }; complete -o nosort -o nospace -F f demo")
        self.sh.send(b"demo \t\t\t\r")
        self.assertEqual(self.sh.line(), (b"demo zeta", 9))
        self.assertEqual((self.dir / ".calls").read_text(), "x\n")
        self.sh.send(b"\x1f")
        self.assertEqual(self.sh.line(), (b"demo ", 5))

    def test_quoted_files_against_native(self):
        native = self.shell(NATIVE)
        for name, typed in [("q apple", b"q"), ("q'quote", b'"q'),
                            ("q界", b"q"), ("qé", b"q")]:
            path = self.dir / name
            path.touch()
            for sh in (self.sh, native):
                sh.send(b"echo  tail\x01" + b"\x06"*5 + typed)
            native.send(b"\t")
            expected = native.line()
            other = self.dir / "qzzz"
            other.touch()
            self.sh.send(b"\t")
            self.assertIn(UNDER, self.sh.read())
            self.sh.send((BACK if name in ("q界", "qé") else b"") + b"\r")
            self.assertEqual(self.sh.line(), expected)
            for sh in (self.sh, native):
                sh.send(b"\x03")
                sh.read(PROMPT)
            path.unlink()
            other.unlink()

    def test_resize_and_control_names(self):
        for i in range(25):
            (self.dir / f"r{i:02}").touch()
        (self.dir / "r\033[31m").touch()
        self.sh.resize(8, 18)
        self.sh.send(b"echo r\t")
        display = self.sh.read()
        self.assertIn(b"^[[31m", display)
        self.assertNotIn(b"\033[31m", display)
        self.assertGreater(display.count(b"\n"), 1)
        self.sh.resize(12, 30)
        self.sh.read(UNDER)
        self.sh.send(BACK + b"\r")
        self.assertEqual(self.sh.line(), (b"echo r24 ", 9))

    def test_query_and_resume(self):
        self.sh.command("bind 'set completion-query-items 2'")
        for answer in (b"n", b"\x07", b"y"):
            self.sh.send(b"\x15cd net\t")
            self.sh.read(b"(y or n)")
            self.sh.send(answer)
            if answer == b"y":
                self.assertIn(UNDER, self.sh.read())
                self.sh.send(b"\t\r")
                self.assertEqual(self.sh.line(), (b"cd netfilter/", 13))
            else:
                self.assertEqual(self.sh.line(), (b"cd net", 6))

    def test_multiline_buffer(self):
        self.sh.resize(9, 21)
        line = b"echo first line\ncd net trailing arguments"
        self.sh.send(line.replace(b"\n", b"\x16\n"))
        self.sh.send(b"\x02" * len(b" trailing arguments") + b"\t")
        self.assertIn(UNDER, self.sh.read())
        self.sh.send(BACK + b"\r")
        self.assertEqual(self.sh.line(), (line.replace(b"net", b"network/"),
                                          len(b"echo first line\ncd network/")))

    def test_cycle_preserves_line_and_undo(self):
        self.sh.send(b"cd net\t" + BACK * 3)
        self.assertEqual(self.sh.line(), (b"cd net", 6))
        self.sh.send(b"\t\r")
        self.assertEqual(self.sh.line(), (b"cd netdev/", 10))
        self.sh.send(b"\x1f")
        self.assertEqual(self.sh.line(), (b"cd net", 6))

    def test_function_can_change_completion_options(self):
        self.sh.command("f() { compopt -o filenames -o nospace; COMPREPLY=('aa a' 'aa b'); }; complete -F f opts")
        self.sh.send(b"opts aa\t")
        self.assertEqual(self.sh.line(), (b"opts aa\\ ", 9))
        self.sh.send(b"\t\t\r")
        self.assertEqual(self.sh.line(), (b"opts aa\\ b", 10))

    def test_nonprefix_programmable_candidates(self):
        self.sh.command("f() { COMPREPLY=(one two); }; complete -F f demo")
        self.sh.send(b"demo x\t")
        self.sh.read(UNDER)
        self.sh.send(b"\t\r")
        self.assertEqual(self.sh.line(), (b"demo two ", 9))

    def test_interrupt_at_display_query(self):
        self.sh.command("bind 'set completion-query-items 2'")
        self.sh.send(b"cd net\t")
        self.sh.read(b"(y or n)")
        self.sh.send(b"\x03")
        self.sh.read(PROMPT)
        self.assertEqual(self.sh.line(), (b"", 0))
        self.sh.send(b"cd netd\t")
        self.assertEqual(self.sh.line(), (b"cd netdev/", 10))

    def test_display_options(self):
        self.sh.command("bind 'set completion-prefix-display-length 3'; bind 'set colored-stats on'")
        for name in ("prefixabc", "prefixxyz"):
            (self.dir / name).mkdir()
        self.sh.send(b"cd prefix\t")
        display = self.sh.read(UNDER)
        self.assertIn(b"...abc", display)
        self.assertIn(b"...xyz", display)
        self.sh.send(b"\r")
        self.assertEqual(self.sh.line(), (b"cd prefixabc/", 13))

    def test_existing_tab_binding(self):
        self.sh.command(r"""bind '"\C-i":backward-char'""")
        self.sh.send(b"cd net\t")
        self.assertEqual(self.sh.line(), (b"cd net", 5))
        self.sh.send(b"\x03")
        self.sh.read(PROMPT)
        self.enable("off")
        self.sh.send(b"cd net\t")
        self.assertEqual(self.sh.line(), (b"cd net", 5))

    def test_disable(self):
        self.enable("off")
        self.sh.send(b"cd net\t")
        self.assertNotIn(UNDER, self.sh.read())
        self.assertEqual(self.sh.line(), (b"cd net", 6))

        self.sh.send(b"\x03")
        self.sh.read(PROMPT)
        self.enable("on")
        self.sh.send(b"cd net\t")
        self.assertIn(UNDER, self.sh.read())


if __name__ == "__main__":
    unittest.main()
