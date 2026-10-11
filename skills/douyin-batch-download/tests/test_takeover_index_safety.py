"""下载索引与 staging 的接手续审反例；仅隔离目录，无网络。"""
import importlib.util
import fcntl
import json
import multiprocessing
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest import mock

SCRIPTS = Path(__file__).resolve().parents[1] / 'scripts'
sys.path.insert(0, str(SCRIPTS))
spec = importlib.util.spec_from_file_location('download_takeover', SCRIPTS / 'download-v2.py')
dl = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dl)


def _publish(root, number, ready=None):
    root = Path(root)
    author = root / 'author'
    author.mkdir(exist_ok=True)
    if ready:
        ready.set()
    (author / f'clip{number}.mp4').write_bytes(b'fixture')
    dl.update_video_index(author, {f'clip{number}': {'aweme_id': str(number)}})
    dl.set_overrides(download_root=str(root))
    stage = root / f'stage{number}'
    source = stage / 'douyin' / 'post' / 'author'
    source.mkdir(parents=True)
    (source / f'clip{number}_cover.jpeg').write_bytes(b'\xff\xd8\xff\xe0' + b'0' * 100)
    dl.reorganize_files('author', 'UID', stage,
                       {f'clip{number}_cover': {'aweme_id': str(number), 'kind': 'cover', 'url': 'fixture'}})


class IndexSafety(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_corrupt_video_index_is_preserved(self):
        p = self.root / '_videos.json'
        p.write_text('{broken')
        with self.assertRaises(ValueError):
            dl.update_video_index(self.root, {'clip': {'aweme_id': '123'}})
        self.assertEqual(p.read_text(), '{broken')

    def test_future_cover_schema_is_rejected(self):
        (self.root / '_covers.json').write_text(json.dumps({'schema_version': 99, 'covers': {}}))
        with self.assertRaises(ValueError):
            dl._load_cover_index(self.root)

    def test_prefix_match_cannot_bind_another_video(self):
        (self.root / 'clip-other.mp4').write_bytes(b'other work')
        dl.update_video_index(self.root, {'clip': {'aweme_id': '123'}})
        entry = json.loads((self.root / '_videos.json').read_text())['videos']['123']
        self.assertIsNone(entry['file'])
        self.assertTrue(entry['file_missing'])

    def test_old_staging_is_not_proof_of_abandonment(self):
        old = self.root / '.f2-staging' / 'run-1-123-active'
        old.mkdir(parents=True)
        (old / 'unfinished.mp4').write_bytes(b'preserve')
        os.utime(old, (time.time() - 172800,) * 2)
        dl.make_staging_root(self.root)
        self.assertEqual((old / 'unfinished.mp4').read_bytes(), b'preserve')

    def test_real_process_lock_and_concurrent_indices_keep_all_entries(self):
        ctx = multiprocessing.get_context('fork')
        author = self.root / 'author'
        author.mkdir()
        ready = ctx.Event()
        child = ctx.Process(target=_publish, args=(self.root, 0, ready))
        with (author / '._download-index.lock').open('a+') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            child.start()
            try:
                self.assertTrue(ready.wait(5))
                child.join(.2)
                self.assertTrue(child.is_alive(), 'writer must wait before reading the index')
                self.assertFalse((author / '_videos.json').exists())
            finally:
                fcntl.flock(lock, fcntl.LOCK_UN)
        child.join(5)
        self.assertEqual(child.exitcode, 0)
        children = [ctx.Process(target=_publish, args=(self.root, n)) for n in range(1, 9)]
        for worker in children:
            worker.start()
        for worker in children:
            worker.join(10)
            self.assertEqual(worker.exitcode, 0)
        for name, key in [('_videos.json', 'videos'), ('_covers.json', 'covers')]:
            self.assertEqual(set(json.loads((author / name).read_text())[key]), {str(n) for n in range(9)})

    def test_replace_failure_keeps_previous_index(self):
        dl.update_video_index(self.root, {'clip1': {'aweme_id': '1'}})
        index = self.root / '_videos.json'
        before = index.read_bytes()
        with mock.patch.object(dl.os, 'replace', side_effect=OSError('fixture full disk')):
            with self.assertRaises(OSError):
                dl.update_video_index(self.root, {'clip2': {'aweme_id': '2'}})
        self.assertEqual(index.read_bytes(), before)
        self.assertEqual(list(self.root.glob('*.tmp')), [])


if __name__ == '__main__':
    unittest.main()
