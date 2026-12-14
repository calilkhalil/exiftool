"""Run with `python windows-unicode.py path/to/ExifTool` on Windows.

Use only throwaway copies of t/images/Writer.jpg. Pass filenames as UTF-8
through -@ unless specifically testing the Windows command line.
"""

import ctypes
import datetime
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(sys.argv.pop(1)).resolve()
CLI = ROOT / os.environ.get("EXIFTOOL_CLI", "exiftool")
SOURCE = (ROOT / "t/images/Writer.jpg").read_bytes()
EMOJI = "photo needed 💢💢.jpg"
WINDOWS = sys.platform == "win32"


def run(cmd, data=b""):
    result = subprocess.run(cmd, input=data, capture_output=True, timeout=30)
    if result.returncode or result.stderr:
        error = result.stderr.decode("utf-8", errors="replace").strip()
        raise AssertionError(f"exit {result.returncode}: {error or result.stdout!s}")
    return result.stdout


def cli(*args, direct=False):
    command = ["perl", str(CLI), "-config", "", "-q", "-charset", "filename=utf8"]
    if direct:
        return run([*command, *map(str, args)])
    data = "".join(f"{arg}\n" for arg in args).encode("utf-8")
    return run([*command, "-@", "-"], data)


class WindowsNames(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.file = self.folder / EMOJI
        self.file.write_bytes(SOURCE)

    def check_names(self, path, *names, direct=False):
        data = cli("-j", "-FileName", "-FileType", path, direct=direct)
        self.assertTrue(data, f"No output for {path}")
        rows = json.loads(data)
        self.assertCountEqual([(r["FileName"], r["FileType"]) for r in rows],
                              [(name, "JPEG") for name in names])
        self.assertEqual(self.file.read_bytes(), SOURCE)

    def test_ascii_and_cjk(self):
        for name in ("photo.jpg", "photo_中文测试.jpg", "photo_𠀀.jpg"):
            path = self.folder / name
            path.write_bytes(SOURCE)
            self.check_names(path, name)

    def test_literal_utf8(self):
        self.check_names(self.file, EMOJI)

    def test_command_line(self):
        self.check_names(self.file, EMOJI, direct=True)

    def test_similar_names(self):
        # A lossy conversion of the two emoji to ???? also matches 1234.
        other = self.folder / "photo needed 1234.jpg"
        other.write_bytes(SOURCE)
        self.check_names(self.file, EMOJI)
        self.check_names(self.file, EMOJI, direct=True)
        if WINDOWS:
            # An intentional wildcard should still select both files.
            self.check_names(self.folder / "photo needed ????.jpg", EMOJI, other.name, direct=True)
        cli("-Artist=target", self.file, direct=True)
        self.assertEqual(other.read_bytes(), SOURCE)
        self.assertFalse(Path(str(other) + "_original").exists())
        self.assertEqual(cli("-s3", "-Artist", self.file).strip(), b"target")

    @unittest.skipUnless(WINDOWS, "Windows wildcard matching")
    def test_filename_charset(self):
        path = self.folder / "café_🎉.jpg"
        path.write_bytes(SOURCE)
        args = f"-j\n-FileName\n{self.folder}/café*.jpg\n".encode("cp1252")
        rows = json.loads(run(["perl", str(CLI), "-config", "", "-q", "-charset",
                               "filename=latin", "-@", "-"], args))
        self.assertEqual([r["FileName"] for r in rows], [path.name])

    def test_directory(self):
        for name in ("plain.jpg", "photo_中文测试.jpg"):
            (self.folder / name).write_bytes(SOURCE)
        self.check_names(self.folder, EMOJI, "plain.jpg", "photo_中文测试.jpg")

    @unittest.skipUnless(WINDOWS, "on Unix the shell expands wildcards")
    def test_wildcard(self):
        (self.folder / "photo.jpg").write_bytes(SOURCE)
        (self.folder / "photo.jpg_original").write_bytes(SOURCE)
        self.check_names(self.folder / "photo*.jpg", EMOJI, "photo.jpg")

    @unittest.skipUnless(WINDOWS, "Windows wildcard matching")
    def test_question_marks(self):
        name = "日本_😀.jpg"
        (self.folder / name).write_bytes(SOURCE)
        self.check_names(self.folder / "日本_??.jpg", name)

    @unittest.skipUnless(WINDOWS, "Windows wildcard matching")
    def test_no_match(self):
        with self.assertRaisesRegex(AssertionError, "No matching files"):
            cli("-FileName", self.folder / "absent*.jpg")

    def test_unicode_directory(self):
        sub = self.folder / "🎉"
        sub.mkdir()
        (sub / "plain.jpg").write_bytes(SOURCE)
        self.check_names(sub, "plain.jpg")

    def test_long_path(self):
        sub = self.folder / ("a" * 120) / ("b" * 120) / "🎉"
        sub.mkdir(parents=True)
        path = sub / EMOJI
        path.write_bytes(SOURCE)
        self.assertGreater(len(str(path)), 260)
        self.check_names(path, EMOJI)
        if WINDOWS:
            self.check_names(sub / "*.jpg", EMOJI)

    def test_output_directory(self):
        dest = self.folder / "out"
        dest.mkdir()
        cli("-o", str(dest) + "/", "-Artist=output", self.folder)
        self.assertEqual(self.file.read_bytes(), SOURCE)
        self.assertEqual(list(dest.iterdir()), [dest / EMOJI])
        self.assertEqual(cli("-s3", "-Artist", dest / EMOJI).strip(), b"output")

    def test_write_and_backup(self):
        cli("-Artist=changed", self.file)
        self.assertEqual((self.folder / (EMOJI + "_original")).read_bytes(), SOURCE)
        self.assertEqual(cli("-s3", "-Artist", self.file).strip(), b"changed")
        self.assertEqual(len(list(self.folder.iterdir())), 2)

    @unittest.skipUnless(WINDOWS, "FileCreateDate is Windows-specific")
    def test_file_create_date(self):
        cli("-FileCreateDate=2000:01:02 03:04:05", self.file)
        created = datetime.datetime.fromtimestamp(self.file.stat().st_ctime)
        self.assertEqual(created, datetime.datetime(2000, 1, 2, 3, 4, 5))

    def test_perl_api(self):
        script = r"""
            binmode STDIN;
            my $file = <STDIN>;
            my $et = Image::ExifTool->new;
            $et->Options(CharsetFileName => 'UTF8');
            my $info = $et->ImageInfo($file, 'FileType', 'FileName', 'Error');
            die $info->{Error} if $info->{Error};
            die 'wrong type' unless $info->{FileType} eq 'JPEG';
            $et->SetNewValue(Artist => 'api');
            $et->WriteInfo($file) == 1 or die $et->GetValue('Error');
            print $info->{FileName};
        """
        output = run(["perl", "-I" + str(ROOT / "lib"), "-MImage::ExifTool", "-e", script],
                     str(self.file).encode("utf-8"))
        self.assertEqual(output.decode(), EMOJI)
        self.assertEqual(cli("-s3", "-Artist", self.file).strip(), b"api")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    version = cli("-ver").decode().strip()
    print(CLI.name, version, flush=True)
    if WINDOWS:
        with tempfile.TemporaryDirectory() as probe:
            path = Path(probe) / EMOJI
            path.write_bytes(SOURCE)
            buf = ctypes.create_unicode_buffer(32768)
            size = ctypes.windll.kernel32.GetShortPathNameW(str(path), buf, len(buf))
            short = Path(buf.value).name if size else "unavailable"
            print("GetShortPathNameW:", short, flush=True)
    result = unittest.main(verbosity=2, exit=False).result
    failures = [test._testMethodName[5:] for test, _ in result.failures + result.errors]
    if WINDOWS and "GITHUB_STEP_SUMMARY" in os.environ:
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as summary:
            print(f"### {ROOT.name} / {CLI.name} {version}", file=summary)
            print(f"GetShortPathNameW: `{short}`  ", file=summary)
            print(f"Passed: {result.testsRun - len(failures) - len(result.skipped)}/{result.testsRun}",
                  file=summary)
            if failures:
                print("\nFailed: " + ", ".join(failures), file=summary)
    sys.exit(not result.wasSuccessful())
