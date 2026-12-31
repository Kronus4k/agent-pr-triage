from pr_triage.inspect_releases import RELEASES


def test_every_release_belongs_to_the_credited_authors():
    assert all(r.startswith("hao-li/AIDev") for r in RELEASES)
