"""Windows tests for bounded GUI-02 snapshots and session cleanup."""

import hashlib
import io
import os
import struct
import subprocess
import sys
import tempfile
import unittest
import uuid
import zlib
from pathlib import Path
from unittest import mock

from PIL import Image

import fresh_storage
from fresh_protocol import MAX_SIDE, read_json
from fresh_storage import Storage, StorageError


HERE = Path(__file__).resolve().parent


@unittest.skipUnless(sys.platform == "win32", "Windows file sharing required")
class StorageTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="gui02 storage ")
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        self.root = self.directory / "sessions"

    def storage(self):
        storage = Storage(self.root)
        self.addCleanup(storage.close)
        return storage

    def image(self, name="synthetic original.png", *, mode="RGB", size=(5, 3), **options):
        path = self.directory / name
        Image.new(mode, size).save(path, format="PNG", **options)
        return path

    def test_snapshot_is_locked_and_retry_uses_identical_bytes(self):
        original = self.image()
        expected = hashlib.sha256(original.read_bytes()).hexdigest()
        storage = self.storage()
        snapshot = storage.capture(original)
        self.assertEqual(snapshot.rgb.shape, (3, 5, 3))
        self.assertEqual(snapshot.file_sha256, expected)
        self.assertEqual(snapshot.rgb_sha256, hashlib.sha256(bytes(45)).hexdigest())
        with self.assertRaises(ValueError):
            snapshot.rgb.setflags(write=True)
        with self.assertRaises(OSError):
            snapshot.path.write_bytes(b"synthetic mutation")
        with self.assertRaises(OSError):
            snapshot.path.unlink()
        with self.assertRaises(OSError):
            snapshot.path.parent.rename(snapshot.path.parent.with_name("moved"))
        first, request1 = storage.request(snapshot, 1)
        original.write_bytes(b"synthetic original changed after capture")
        second, request2 = storage.request(snapshot, 2)
        self.assertNotEqual(first, second)
        self.assertEqual(request1["image_id"], request2["image_id"])
        self.assertEqual(request1["snapshot"], request2["snapshot"])
        self.assertEqual(read_json(first / "request.json"), request1)
        self.assertEqual(read_json(second / "request.json"), request2)
        self.assertNotIn(original.name.encode(), (first / "request.json").read_bytes())
        with self.assertRaisesRegex(StorageError, "^snapshot_in_use$"):
            storage.discard(snapshot)
        storage.discard_request(first)
        storage.discard_request(second)
        storage.discard(snapshot)
        self.assertFalse(snapshot.path.parent.exists())

    def test_original_denies_write_and_delete_only_while_reading(self):
        source = self.image()
        storage = self.storage()
        real_open = fresh_storage._open_regular
        observed = []

        def observe(path, *args, **kwargs):
            stream = real_open(path, *args, **kwargs)
            if path == source:
                with self.assertRaises(OSError):
                    source.write_bytes(b"synthetic mutation")
                with self.assertRaises(OSError):
                    source.unlink()
                observed.append(path)
            return stream

        with mock.patch.object(fresh_storage, "_open_regular", side_effect=observe):
            storage.capture(source)
        self.assertEqual(observed, [source])
        source.unlink()
        self.assertFalse(source.exists())

    def test_rejects_ineligible_pngs_before_snapshot_creation(self):
        storage = self.storage()
        exif = Image.Exif()
        exif[274] = 6
        apng = self.image("animated.png", save_all=True,
                          append_images=[Image.new("RGB", (5, 3), "red")])
        invalid = [self.image("grayscale.png", mode="L"), self.image("palette.png", mode="P"),
                   self.image("rotated.png", exif=exif),
                   self.image("transparent rgb.png", transparency=(0, 0, 0)), apng]
        jpeg = self.directory / 'jpeg.png'
        Image.new('RGB', (5,3)).save(jpeg, format='JPEG')
        invalid.append(jpeg)
        for source in invalid:
            with self.subTest(source=source.name), self.assertRaisesRegex(StorageError, "^unsupported_format$"):
                storage.capture(source)
        too_wide = self.image("too-wide.png", size=(MAX_SIDE + 1, 1))
        with self.assertRaisesRegex(StorageError, "^image_limit$"):
            storage.capture(too_wide)
        self.assertEqual(list(storage.session_dir.glob("image-*")), [])

    def test_opaque_rgba_normalizes_exact_channels_and_binds_snapshot_not_source_bytes(self):
        source = self.directory / 'opaque-rgba.png'
        rgba = bytes(value for i in range(15) for value in ((i*17)%256,(i*29)%256,255-i*7,255))
        Image.frombytes('RGBA',(5,3),rgba).save(source, dpi=(96,96))
        original = source.read_bytes()
        expected = bytes(value for i in range(15) for value in rgba[4*i:4*i+3])
        storage = self.storage()
        snapshot = storage.capture(source)
        encoded = snapshot.path.read_bytes()
        self.assertEqual(encoded[24:26], b'\x08\x02')
        self.assertNotEqual(encoded, original)
        self.assertEqual(snapshot.file_sha256, hashlib.sha256(encoded).hexdigest())
        self.assertNotEqual(snapshot.file_sha256, hashlib.sha256(original).hexdigest())
        self.assertEqual(snapshot.rgb.tobytes(), expected)
        self.assertEqual(snapshot.rgb_sha256, hashlib.sha256(expected).hexdigest())
        self.assertEqual(fresh_storage._decode_rgb8_png(encoded), (expected,5,3))
        with self.assertRaisesRegex(StorageError, '^unsupported_format$'):
            fresh_storage._decode_rgb8_png(original)  # Internal snapshots stay strict RGB.
        self.assertEqual(snapshot.input_info(), dict(image_id=snapshot.image_id,kind='file',metadata={}))
        self.assertEqual(storage.validate_input(snapshot).rgb().tobytes(),expected)
        first, a = storage.request(snapshot,1)
        second, b = storage.request(snapshot,2)
        self.assertEqual(a['snapshot'], b['snapshot'])
        self.assertEqual(a['snapshot']['file_sha256'], hashlib.sha256(encoded).hexdigest())
        storage.discard_request(first);storage.discard_request(second)
        self.assertEqual(source.read_bytes(),original)
        self.assertEqual({p.name for p in self.directory.iterdir()}, {'opaque-rgba.png','sessions'})

    def test_one_nonopaque_pixel_rejected_before_snapshot(self):
        storage = self.storage()
        for alpha in (254,0):
            source = self.directory / f'alpha-{alpha}.png'
            im = Image.new('RGBA',(5,3),(17,28,39,255));im.putpixel((4,2),(17,28,39,alpha));im.save(source)
            with self.subTest(alpha=alpha), self.assertRaisesRegex(StorageError, '^transparent_image$'):
                storage.capture(source)
        self.assertEqual(list(storage.session_dir.glob('image-*')), [])

    def test_rejects_rgba_trns_single_frame_apng_and_16bit_rgba(self):
        def chunk(name,data):
            return struct.pack('>I',len(data))+name+data+struct.pack('>I',zlib.crc32(name+data))
        storage = self.storage()
        for mode in ('RGB','RGBA'):
            out=io.BytesIO();Image.new(mode,(5,3),(10,20,30) if mode=='RGB' else (10,20,30,255)).save(out,format='PNG')
            raw=out.getvalue()
            animation=chunk(b'acTL',struct.pack('>II',1,0))+chunk(b'fcTL',struct.pack('>IIIIIHHBB',0,5,3,0,0,1,10,0,0))
            for name,extra in [('one-frame-apng',animation),('trns',chunk(b'tRNS',struct.pack('>HHH',10,20,30)))]:
                source=self.directory/f'{mode}-{name}.png';source.write_bytes(raw[:33]+extra+raw[33:])
                with self.subTest(mode=mode,kind=name),self.assertRaisesRegex(StorageError,'^unsupported_format$'):
                    storage.capture(source)
        source=self.directory/'rgba16.png'
        header=struct.pack('>IIBBBBB',1,1,16,6,0,0,0)
        source.write_bytes(b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',header)+chunk(b'IDAT',zlib.compress(b'\0'+struct.pack('>HHHH',0x0180,0xabcd,0xfffe,0xffff)))+chunk(b'IEND',b''))
        with mock.patch.object(fresh_storage.Image,'open') as opened,self.assertRaisesRegex(StorageError,'^unsupported_format$'):
            storage.capture(source)
        opened.assert_not_called()
        self.assertEqual(list(storage.session_dir.glob('image-*')), [])

    def test_normalized_rgba_is_redecoded_before_acceptance(self):
        source=self.directory/'opaque.png';Image.new('RGBA',(5,3),(10,20,30,255)).save(source)
        storage=self.storage();save=Image.Image.save
        def wrong(_image,target,**options):
            with Image.new('RGB',(5,3),'red') as bad:save(bad,target,**options)
        with mock.patch.object(Image.Image,'save',new=wrong),self.assertRaisesRegex(StorageError,'^snapshot_changed$'):
            storage.capture(source)
        self.assertEqual(list(storage.session_dir.glob('image-*')), [])

    def test_rejects_16_bit_truecolor_before_pillow_can_quantize(self):
        def chunk(name, data):
            return struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(name + data))

        source = self.directory / "truecolor-16.png"
        header = struct.pack(">IIBBBBB", 1, 1, 16, 2, 0, 0, 0)
        row = b"\0" + struct.pack(">HHH", 0x0180, 0xABCD, 0xFFFE)
        source.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
                           + chunk(b"IDAT", zlib.compress(row)) + chunk(b"IEND", b""))
        with Image.open(source) as decoded:
            self.assertEqual(decoded.mode, "RGB")
            self.assertEqual(decoded.getpixel((0, 0)), (0x01, 0xAB, 0xFF))
        storage = self.storage()
        with mock.patch.object(fresh_storage.Image, "open") as decoded, \
                self.assertRaisesRegex(StorageError, "^unsupported_format$"):
            storage.capture(source)
        decoded.assert_not_called()
        self.assertEqual(list(storage.session_dir.glob("image-*")), [])

    def test_checks_ordinary_before_reading_or_copying(self):
        source = self.image()
        storage = self.storage()
        with mock.patch.object(fresh_storage, "_ordinary", side_effect=ValueError("private-path-marker")) as guard, \
                mock.patch.object(fresh_storage, "_open_regular") as opened, \
                self.assertRaisesRegex(StorageError, "^image_rejected$"):
            storage.capture(source)
        guard.assert_called_once_with(source)
        opened.assert_not_called()
        self.assertEqual(list(storage.session_dir.glob("image-*")), [])

    def test_foreign_snapshot_and_snapshot_limit(self):
        source = self.image()
        storage = self.storage()
        other = self.storage()
        foreign = other.capture(source)
        with self.assertRaisesRegex(StorageError, "^snapshot_changed$"):
            storage.request(foreign, 1)
        held = [storage.capture(source) for _ in range(3)]
        with self.assertRaisesRegex(StorageError, "^snapshot_limit$"):
            storage.capture(source)
        storage.discard(held[0])
        replacement = storage.capture(source)
        self.assertNotIn(replacement.image_id, {item.image_id for item in held})

    def make_stale_session(self):
        before = set(self.root.iterdir())
        program = ("import os,sys; from fresh_storage import Storage; "
                   "store=Storage(sys.argv[1]); (store.session_dir/'synthetic.txt').write_text('fixture'); "
                   "os._exit(0)")
        subprocess.run([sys.executable, "-B", "-c", program, str(self.root)], cwd=HERE,
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       creationflags=subprocess.CREATE_NO_WINDOW, timeout=8, check=True)
        (stale,) = set(self.root.iterdir()) - before
        return stale

    def junction(self, target, link):
        env = dict(os.environ, GUI02_TEST_JUNCTION=str(link), GUI02_TEST_TARGET=str(target))
        subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
             "New-Item -ItemType Junction -Path $env:GUI02_TEST_JUNCTION "
             "-Target $env:GUI02_TEST_TARGET -ErrorAction Stop | Out-Null"],
            env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW, timeout=8, check=True,
        )
        self.addCleanup(link.rmdir)

    def test_reaps_dead_owner_and_skips_live_foreign_reparse(self):
        live = self.storage()
        stale = self.make_stale_session()
        foreign = self.root / f"session-{uuid.uuid4().hex}"
        foreign.mkdir()
        (foreign / "owner.json").write_text('{"schema":"other-tool"}', encoding="utf-8")
        external = self.directory / "external"
        external.mkdir()
        sentinel = external / "preserve.txt"
        sentinel.write_text("fixture", encoding="utf-8")
        reparse = self.root / f"session-{uuid.uuid4().hex}"
        self.junction(external, reparse)
        # Keep a valid stale manifest but put a nested junction beside it.
        blocked = self.root / f"session-{uuid.uuid4().hex}"
        blocked.mkdir()
        manifest = read_json(stale / "owner.json")
        manifest["session_id"] = blocked.name.removeprefix("session-")
        (blocked / "owner.json").write_bytes(fresh_storage.canonical(manifest))
        self.junction(external, blocked / "junction")
        latest = self.storage()
        self.assertEqual(latest.reaped_sessions, 1)
        self.assertFalse(stale.exists())
        self.assertTrue(live.session_dir.exists())
        self.assertTrue((foreign / "owner.json").exists())
        self.assertTrue((blocked / "owner.json").exists())
        self.assertTrue(reparse.exists())
        self.assertTrue((blocked / "junction").exists())
        self.assertEqual(sentinel.read_text(encoding="utf-8"), "fixture")

    def test_rejects_original_with_reparse_parent(self):
        self.image()
        storage = self.storage()
        alias = self.directory / "alias"
        self.junction(self.directory, alias)
        with mock.patch.object(fresh_storage, "_ordinary") as guard, \
                self.assertRaisesRegex(StorageError, "^image_rejected$"):
            storage.capture(alias / "synthetic original.png")
        guard.assert_not_called()
        self.assertEqual(list(storage.session_dir.glob("image-*")), [])

    def test_rejects_mapped_remote_drive_before_path_resolution(self):
        source = self.image()
        storage = self.storage()
        with mock.patch.object(fresh_storage._files(), "GetDriveTypeW", return_value=4), \
                mock.patch.object(fresh_storage, "_ordinary") as guard, \
                mock.patch.object(fresh_storage, "_open_handle") as opened, \
                self.assertRaisesRegex(StorageError, "^image_rejected$"):
            storage.capture(source)
        guard.assert_not_called()
        opened.assert_not_called()

    def test_close_cleans_own_session_and_releases_handles(self):
        storage = self.storage()
        source = self.image()
        snapshot = storage.capture(source)
        request, _ = storage.request(snapshot, 1)
        (request / "synthetic_result.part").write_bytes(b"fixture")
        session = storage.session_dir
        with self.assertRaises(OSError):
            session.rename(session.with_name("moved"))
        storage.close()
        self.assertFalse(session.exists())
        self.assertTrue(source.exists())
        self.assertEqual(list(self.root.iterdir()), [])
        with self.assertRaisesRegex(StorageError, "^session_closed$"):
            storage.capture(source)


if __name__ == "__main__":
    unittest.main(verbosity=2)
