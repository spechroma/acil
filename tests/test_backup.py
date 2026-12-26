import json
import os
from contextlib import contextmanager

import pytest
from fastapi.testclient import TestClient

from acil import app as app_module
from acil import backup
from acil.config import Config
from acil.usb import UsbDisk, UsbError

POINT = {"name": "Park", "kind": "Su", "lat": 39.9, "lon": 32.8}


def client(folder):
    return TestClient(app_module.create_app(Config(device="mock", data_dir=folder, kiwix_port=1)), base_url="http://127.0.0.1")


@pytest.fixture
def old(tmp_path):
    c = client(tmp_path / "eski")
    c.post("/api/notes", json={"body": "ilaç: ğüşıöç\n2. satır"})
    c.post("/api/points", json=POINT)
    return c


def test_backup_moves_to_a_new_device(old, tmp_path):
    done = old.post("/api/backup").json()
    assert (done["notes"], done["points"]) == (1, 1)
    (tmp_path / "yeni").mkdir()
    (tmp_path / "eski/sahte-usb").rename(tmp_path / "yeni/sahte-usb")
    new = client(tmp_path / "yeni")
    new.post("/api/notes", json={"body": "yeni cihazın notu"})
    assert new.post("/api/backup/list").json()[0]["notes"] == 1
    assert new.post("/api/backup/restore", json={"file": done["file"]}).json() == {"notes": 1, "points": 1, "same": 0}
    assert new.post("/api/backup/restore", json={"file": done["file"]}).json() == {"notes": 0, "points": 0, "same": 2}
    notes = {n["body"]: n["updated"] for n in new.get("/api/notes").json()}
    assert set(notes) == {"yeni cihazın notu", "ilaç: ğüşıöç\n2. satır"}
    assert notes["ilaç: ğüşıöç\n2. satır"] == old.get("/api/notes").json()[0]["updated"]  # tarih korunur
    assert new.get("/api/points").json()["points"][0]["name"] == "Park"


def test_edited_note_is_kept_next_to_the_old_one(old):
    file = old.post("/api/backup").json()["file"]
    old.put("/api/notes/1", json={"body": "değişti"})
    old.post("/api/backup/restore", json={"file": file})
    assert len(old.get("/api/notes").json()) == 2


def test_same_second_does_not_overwrite(old, monkeypatch):
    monkeypatch.setattr(backup.time, "time", lambda: 1_800_000_000.0)
    names = {old.post("/api/backup").json()["file"] for _ in range(3)}
    assert len(names) == 3 == len(old.post("/api/backup/list").json())


@pytest.mark.parametrize("change", [
    lambda d: d.update(version=2), lambda d: d["points"][0].update(lat=99), lambda d: d["notes"].append({"body": 5, "updated": 1}),
])
def test_bad_backup_adds_nothing(old, tmp_path, change):
    file = old.post("/api/backup").json()["file"]
    path = tmp_path / "eski/sahte-usb" / file
    data = json.loads(path.read_text())
    data["notes"].insert(0, {"body": "sağlam", "updated": 1})
    change(data)
    path.write_text(json.dumps(data))
    assert old.post("/api/backup/list").json() == [{"file": file, "broken": True}]
    assert old.post("/api/backup/restore", json={"file": file}).status_code == 409
    assert len(old.get("/api/notes").json()) == 1


def test_only_backup_files_are_read(old, tmp_path):
    old.post("/api/backup/list")
    link = tmp_path / "eski/sahte-usb/acil-yedek-2026-01-01-000000.json"
    os.symlink("/etc/passwd", link)
    os.mkfifo(link.with_name("acil-yedek-2026-01-01-000001.json"))
    for name in ("../notes.db", "/etc/passwd", link.name, "acil-yedek-2026-01-01-000001.json"):
        assert old.post("/api/backup/restore", json={"file": name}).status_code in (409, 502)


def test_failed_write_leaves_no_backup(tmp_path, old, monkeypatch):
    def full(*_):
        raise OSError(28, "dolu")
    monkeypatch.setattr(backup.os, "fsync", full)
    answer = old.post("/api/backup")
    assert answer.status_code == 502 and "yer yok" in answer.json()["detail"]
    assert list((tmp_path / "eski/sahte-usb").iterdir()) == []


def test_guest_cannot_back_up(tmp_path):
    guest = TestClient(app_module.create_guest_app(Config(device="mock", data_dir=tmp_path, kiwix_port=1)))
    for path in ("/api/backup", "/api/backup/list", "/api/backup/restore"):
        assert guest.post(path, json={}).status_code in (404, 405)


# --- USB belleği bulma ve bağlama ---
def part(path, fstype="vfat", size=100, mounts=()):
    return {"path": path, "tran": None, "fstype": fstype, "size": size, "mountpoints": list(mounts) or [None]}


def disk(path, *children, tran="usb", size=1000, fstype=None):
    return {"path": path, "tran": tran, "fstype": fstype, "size": size, "mountpoints": [None], **({"children": list(children)} if children else {})}


SD = disk("/dev/mmcblk0", part("/dev/mmcblk0p2", "ext4", 900, ["/"]), tran=None)


class Commands:
    def __init__(self, *disks, folder="/run/media/acil/X"):
        self.disks, self.folder, self.calls, self.mounted, self.stuck = disks, folder, [], False, False

    def __call__(self, *c):
        if c[0] == "udisksctl":
            self.calls.append(" ".join(a for a in c[1:] if a != "--no-user-interaction"))
            if c[1] == "unmount" and self.stuck:
                raise OSError("meşgul")
            self.mounted = c[1] == "mount"
            return ""
        if c[-1].startswith("/dev/"):
            return json.dumps({"blockdevices": [{"path": c[-1], "mountpoints": [self.folder if self.mounted else None]}]})
        return json.dumps({"blockdevices": self.disks})


def test_finds_the_stick_and_never_the_system_disk():
    assert UsbDisk(Commands(SD, disk("/dev/sda", part("/dev/sda1", size=5), part("/dev/sda2", "exfat", 90)))).find() == "/dev/sda2"
    assert UsbDisk(Commands(SD, disk("/dev/sda", fstype="vfat"))).find() == "/dev/sda"  # bölümsüz bellek
    system_on_usb = disk("/dev/sda", part("/dev/sda1", "vfat", 5, ["/boot/firmware"]), part("/dev/sda2", "ext4", 900, ["/"]))
    for disks in ([SD], [system_on_usb], [disk("/dev/sda", size=0)], [disk("/dev/sda", part("/dev/sda1", "ext4"))],
                  [disk("/dev/sda", part("/dev/sda1")), disk("/dev/sdb", part("/dev/sdb1"))]):
        with pytest.raises(UsbError):
            UsbDisk(Commands(*disks)).find()


def test_stick_is_always_unmounted():
    run = Commands(disk("/dev/sda", part("/dev/sda1")))
    with UsbDisk(run).open(False) as folder:
        assert str(folder) == run.folder
    assert run.calls == ["mount -o ro -b /dev/sda1", "unmount -b /dev/sda1"]
    with pytest.raises(ValueError), UsbDisk(run).open(True):
        raise ValueError
    assert run.calls[-1].startswith("unmount") and not run.mounted


def test_failed_unmount_after_writing_is_reported():
    run = Commands(disk("/dev/sda", part("/dev/sda1")))
    with pytest.raises(UsbError, match="ayrılamadı"), UsbDisk(run).open(True):
        run.stuck = True


def test_second_request_waits_its_turn(tmp_path, monkeypatch):
    class Nested:
        def __init__(self, _):
            pass

        @contextmanager
        def open(self, write):
            assert c.post("/api/backup/list").status_code == 409
            yield tmp_path

    monkeypatch.setattr(app_module, "FolderDisk", Nested)
    c = client(tmp_path)
    assert c.post("/api/backup").status_code == 200
    assert c.post("/api/backup").status_code == 200  # kilit bırakıldı
