"""Tests for volume discovery and lsblk JSON parsing."""

import json
from galeria.core.volumes import ascii_bar, format_bytes, parse_lsblk_json, read_mount_ids


def test_read_mount_ids_handles_escaped_and_unicode_paths():
    signature = (
        r"11 1 8:1 / /media/Fotos\040particulares rw - ext4 /dev/teste rw" + "\n"
        "12 1 8:1 / /media/Fotos\u00a0particulares rw - ext4 /dev/teste rw\n"
    )
    assert read_mount_ids(signature) == {
        "/media/Fotos particulares": ("11",),
        "/media/Fotos\u00a0particulares": ("12",),
    }


def test_format_bytes():
    assert format_bytes(0) == "0 B"
    assert format_bytes(512) == "512 B"
    assert format_bytes(1024) == "1 KB"
    assert format_bytes(5 * 1024 * 1024) == "5.00 MB"


def test_ascii_bar():
    assert ascii_bar(0, width=6) == "[░░░░░░]"
    assert ascii_bar(50, width=6) == "[███░░░]"
    assert ascii_bar(100, width=6) == "[██████]"


def test_parse_lsblk_luks_and_regular():
    sample = {
        "blockdevices": [
            {
                "name": "sda",
                "kname": "sda",
                "type": "disk",
                "size": 120000000000,
                "mountpoint": None,
                "fstype": None,
                "model": "KINGSTON SA400",
                "tran": "sata",
                "rm": False,
                "rota": 0,
                "children": [
                    {
                        "name": "sda1",
                        "kname": "sda1",
                        "type": "part",
                        "size": 1000000000,
                        "mountpoint": "/boot",
                        "fstype": "ext4",
                        "label": "boot",
                    },
                    {
                        "name": "sda2",
                        "kname": "sda2",
                        "type": "part",
                        "size": 110000000000,
                        "mountpoint": None,
                        "fstype": "crypto_LUKS",
                        "children": [
                            {
                                "name": "luks-root",
                                "kname": "dm-0",
                                "type": "crypt",
                                "size": 110000000000,
                                "mountpoint": "/",
                                "fstype": "ext4",
                            }
                        ],
                    },
                ],
            },
            {
                "name": "loop0",
                "kname": "loop0",
                "type": "loop",
                "size": 100000000,
                "mountpoint": "/snap/core/123",
                "fstype": "squashfs",
            },
        ]
    }
    disks = parse_lsblk_json(json.dumps(sample))
    assert len(disks) == 1
    sda = disks[0]
    assert sda.media_type == "SSD"
    assert len(sda.volumes) == 2

    boot_vol, root_vol = sda.volumes
    assert boot_vol.mountpoint == "/boot"
    assert boot_vol.is_encrypted is False
    assert root_vol.mountpoint == "/"
    assert root_vol.is_encrypted is True
    assert "[LUKS]" in root_vol.display_tag
