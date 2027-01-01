from pr_triage.opening_state import opening_lines, opening_text, opening_title, same_text

OPENED = "2025-10-01T10:00:00Z"


def pr(**changes):
    base = {"createdAt": OPENED, "title": "now", "body": "now", "userContentEdits": {"totalCount": 0, "nodes": []},
            "renames": {"filteredCount": 0, "nodes": []}, "pushes": {"filteredCount": 0},
            "commits": {"totalCount": 1, "nodes": [commit("2025-10-01T09:00:00Z", 5)]}}
    return base | changes


def commit(date, additions):
    return {"commit": {"committedDate": date, "additions": additions, "deletions": 1}}


def test_an_unchanged_pr_is_its_own_first_version():
    assert (opening_title(pr()), opening_text(pr()), opening_lines(pr())) == ("now", "now", 6)


def test_a_renamed_pr_gives_the_old_title():
    renamed = {"filteredCount": 2, "nodes": [{"createdAt": OPENED, "previousTitle": "first"}]}
    assert opening_title(pr(renames=renamed)) == "first"


def test_an_edited_text_needs_the_version_from_the_opening_minute():
    def edited(date):
        return pr(userContentEdits={"totalCount": 3, "nodes": [{"editedAt": date, "diff": "first"}]})

    assert opening_text(edited("2025-10-01T10:00:00Z")) == "first"
    assert opening_text(edited("2025-10-01T12:00:00Z")) is None


def test_later_commits_do_not_count():
    commits = {"totalCount": 2, "nodes": [commit("2025-10-01T09:00:00Z", 5), commit("2025-10-02T09:00:00Z", 900)]}
    assert opening_lines(pr(commits=commits)) == 6


def test_unknown_first_commits_give_nothing():
    later = {"totalCount": 1, "nodes": [commit("2025-10-02T09:00:00Z", 5)]}
    too_many = {"totalCount": 80, "nodes": [commit("2025-10-01T09:00:00Z", 5)]}
    assert opening_lines(pr(commits=later)) is None
    assert opening_lines(pr(commits=too_many)) is None
    assert opening_lines(pr(commits={"totalCount": 1, "nodes": [None]})) is None
    assert opening_lines(pr(pushes={"filteredCount": 1})) is None


def test_a_patch_is_not_the_full_text():
    assert same_text("a\r\nb ", "a\nb")
    assert not same_text("-a\n+b", "b")


def test_an_empty_entry_is_unknown():
    assert opening_text(pr(userContentEdits={"totalCount": 1, "nodes": [None]})) is None
    assert opening_text(pr(userContentEdits=None)) is None
