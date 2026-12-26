"""Single filesystem confinement boundary."""
import os
import sys

import pytest

from core.path_confinement import PathEscape, confine


@pytest.fixture
def root(tmp_path):
    """Canonicalized real directory, as a caller's root should be."""
    (tmp_path / "inside.txt").write_text("x", encoding="utf-8")
    (tmp_path / "sub").mkdir()
    return str(tmp_path)


def test_dotdot_escape_is_refused(root):
    with pytest.raises(PathEscape):
        confine(root, "../outside.txt")
    with pytest.raises(PathEscape):
        confine(root, "sub/../../outside.txt")


@pytest.mark.skipif(sys.platform.startswith("win"), reason="POSIX symlinks")
def test_symlinked_intermediate_directory_is_followed_before_the_check(root, tmp_path):
    outside_dir = tmp_path.parent / "outside-dir"
    outside_dir.mkdir()
    (outside_dir / "f.txt").write_text("secret", encoding="utf-8")
    os.symlink(outside_dir, os.path.join(root, "hop"))
    with pytest.raises(PathEscape):
        confine(root, "hop/f.txt")
