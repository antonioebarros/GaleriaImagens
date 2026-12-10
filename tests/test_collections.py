from galeria.core.collections import CollectionStore
from galeria.core.file_ops import restore_trash_paths, trash_files, list_trash


def test_collections_are_local_and_follow_moves_and_restore_collisions(tmp_path):
    volume = tmp_path / "a"
    other_volume = tmp_path / "b"
    volume.mkdir()
    other_volume.mkdir()
    original = volume / "foto.png"
    original.write_bytes(b"imagem original")
    store = CollectionStore(str(volume))

    def add(collections):
        collections.favorites.add(original.name)
        collections.albums["Viagem"] = {original.name}

    store.update(add)
    assert CollectionStore(str(other_volume)).load().favorites == set()
    assert str(tmp_path) not in (volume / ".galeria_collections" / "index.json").read_text()

    moved = volume / "movida.png"
    original.rename(moved)
    store.update_paths({str(original): str(moved)})
    assert store.load().favorites == {"movida.png"}
    assert store.load().albums == {"Viagem": {"movida.png"}}

    trash_files(str(volume), [str(moved)])
    moved.write_bytes(b"nova imagem")
    entries = list_trash(str(volume))
    mappings = restore_trash_paths(str(volume), [entries[0].trash_id])
    store.update_paths(dict(mappings))
    assert store.load().favorites == {"movida (1).png"}
    assert store.load().albums == {"Viagem": {"movida (1).png"}}
