from pr_triage.edit_check import changed_later

OPENED = "2025-10-01T10:00:00Z"


def test_no_edit_is_no_change():
    assert not changed_later(OPENED, [])


def test_the_first_version_is_no_change():
    assert not changed_later(OPENED, ["2025-10-01T10:00:00Z", "2025-10-01T10:01:00Z"])


def test_an_edit_after_one_minute_counts():
    assert changed_later(OPENED, ["2025-10-01T10:00:00Z", "2025-10-01T10:01:01Z"])
