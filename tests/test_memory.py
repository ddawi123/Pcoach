from pcoach.memory import Memory

from hands import heads_up


def review_with(tag):
    return {"streets": [{"street": "river", "leak_tag": tag}], "summary": {}}


def test_save_read_and_reset():
    memory = Memory()
    saved = memory.save(heads_up(), review_with("calls_too_light_river"), "hand one")
    assert saved["saved"] and saved["hand_id"] == 1 and saved["patterns"] == []
    assert memory.recent_hands()[0]["leaks"] == ["river:calls_too_light_river"]
    assert "calls_too_light_river: seen on 1 earlier hand(s)" in memory.context_for_coach("summary")
    assert memory.context_for_coach("none") == ""
    assert "hand one" in memory.context_for_coach("raw")
    memory.reset()
    assert memory.leak_profile() == {}


def test_memory_survives_reopening_the_file():
    Memory().save(heads_up(), review_with("calls_too_light_river"), "hand one")
    assert Memory().leak_profile()["calls_too_light_river"]["count"] == 1


def test_a_hand_is_not_its_own_earlier_hand():
    memory = Memory()
    saved = memory.save(heads_up(), review_with("calls_too_light_river"), "hand one")
    assert memory.context_for_coach("summary", exclude_hand_id=saved["hand_id"]).endswith("no earlier hands saved.")


def test_reviewing_the_same_hand_again_replaces_its_tags():
    memory = Memory()
    memory.save(heads_up(), review_with(None), "hand one")
    again = memory.save(heads_up(), review_with("calls_too_light_river"), "hand one")
    assert again["duplicate"] and again["hand_id"] == 1
    assert memory.leak_profile()["calls_too_light_river"]["count"] == 1
    assert len(memory.recent_hands()) == 1
