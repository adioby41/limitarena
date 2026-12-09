from limit_arena.winapp import migrate_home


def test_migrate_from_old_russian_folder(tmp_path):
    old = tmp_path / "Контроллер"
    (old / "media").mkdir(parents=True)
    (old / "media" / "a.png").write_bytes(b"x")
    (old / "limit.key").write_text("K")
    (old / "Контроллер.vbs").write_text("v")
    (old / "_internal").mkdir()
    new = tmp_path / "Controller"
    new.mkdir()
    (new / "portal.key").write_text("new")
    (old / "portal.key").write_text("old")
    migrate_home(new)
    assert (new / "limit.key").read_text() == "K"
    assert (new / "media" / "a.png").exists()
    assert (new / "portal.key").read_text() == "new"      # новое не перезаписывается
    assert not (new / "_internal").exists() and not (new / "Контроллер.vbs").exists()
    (old / "limit.key").write_text("K2")
    migrate_home(new)                                       # только один раз
    assert (new / "limit.key").read_text() == "K"


def test_no_old_folder(tmp_path):
    new = tmp_path / "Screen"
    new.mkdir()
    migrate_home(new)
    assert not (new / ".migrated").exists()
