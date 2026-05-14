import pytest
from fastapi import HTTPException

from app.utils.path_utils import safe_file_suffix, safe_join, sanitize_name


def test_safe_join_rejects_path_traversal(tmp_path):
    with pytest.raises(HTTPException):
        safe_join(str(tmp_path), "../outside")


def test_sanitize_name_strips_path_components():
    assert sanitize_name("dir/recording.wav") == "recording.wav"


def test_safe_file_suffix_filters_non_alnum_chars():
    assert safe_file_suffix("audio.m4a;rm -rf /") == ".audio"
