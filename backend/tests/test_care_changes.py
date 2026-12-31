"""Spec 146: corrections said in ordinary words, on invented entries. Pure."""

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from app import care_changes as changes

PARIS = ZoneInfo("Europe/Paris")
NOW = datetime(2026, 12, 31, 15, 30, tzinfo=UTC)  # 16:30 in Paris


def item(entry_id, entry_type, at, saved=60, mine=True, **values):
    """``at`` is the time in UTC; ``saved`` is how many minutes ago it was saved."""
    moment = datetime.fromisoformat(at + "+00:00")
    return changes.Item(
        entry_id, entry_type, moment, None, values, NOW - timedelta(minutes=saved), mine
    )


JOURNAL = [
    item("milk", "feeding", "2026-12-31T13:00", kind="bottle", amount_ml="180"),
    item("early", "feeding", "2026-12-31T06:00", kind="bottle", amount_ml="150"),
    item(
        "lunch", "feeding", "2026-12-30T11:30", kind="solid", foods=["peas", "rice"], meal="lunch"
    ),
    item("wet", "diaper", "2026-12-31T09:00", kind="wet"),
    item("dirty", "diaper", "2026-12-31T12:00", kind="dirty"),
    item("nap", "sleep", "2026-12-31T12:30", phase="slept", duration_min=40, part="nap"),
    item(
        "dose",
        "medicine",
        "2026-12-31T12:10",
        kind="medicine",
        name="Doliprane",
        amount="2.5",
        unit="ml",
    ),
    item("fever", "temperature", "2026-12-31T12:05", value="38.2", unit="C"),
]


def options(text, journal=JOURNAL, now=NOW):
    change = changes.recognise(text)
    assert change is not None, text
    found = changes.find(change, journal, now, PARIS)
    return change, [
        (o.entry_id, o.values, o.at.astimezone(PARIS).strftime("%d %H:%M") if o.at else None)
        for i in found.items
        for o in (
            [changes.Option(i.entry_id)]
            if change.action != "correct"
            else changes.after(i, change, now, PARIS)
        )
    ]


def just_saved(entry_id):
    """The same journal, with one entry saved two minutes ago."""
    return [
        changes.Item(**{**i.__dict__, "saved_at": NOW - timedelta(minutes=2)})
        if i.entry_id == entry_id
        else i
        for i in JOURNAL
    ]


@pytest.mark.parametrize(
    ("text", "saved", "values", "at"),
    [
        ("No, it was 150", "milk", {"amount_ml": "150"}, None),
        ("no 15 ml", "milk", {"amount_ml": "15"}, None),
        ("sorry, 150 ml at 1:30 pm", "milk", {"amount_ml": "150"}, "31 13:30"),
        ("non, c'était 150", "milk", {"amount_ml": "150"}, None),
        ("en fait il a bu 210 ml", "milk", {"amount_ml": "210"}, None),
        ("no, era 150 ml", "milk", {"amount_ml": "150"}, None),
        ("It was 150, not 180", "milk", {"amount_ml": "150"}, None),
        ("no, it was at 13:45", "milk", None, "31 13:45"),
        ("non, à 13h45", "milk", None, "31 13:45"),
        ("no, it was both", "wet", {"kind": "both"}, None),
        ("it was dirty, not wet", "wet", {"kind": "dirty"}, None),
        ("No, it was carrots, not peas", "lunch", {"foods": ["carrots", "rice"]}, None),
        ("c'était des carottes, pas peas", "lunch", {"foods": ["carottes", "rice"]}, None),
        ("no, 1h30", "nap", {"duration_min": 90}, None),
        ("no, half an hour", "nap", {"duration_min": 30}, None),
        ("no, it was 5 ml", "dose", {"amount": "5"}, None),
        ("no, 5 mg", "dose", {"amount": "5", "unit": "mg"}, None),
        ("no, 3 drops at 1 pm", "dose", {"amount": "3", "unit": "drops"}, "31 13:00"),
        ("no, 39 c", "fever", {"value": "39"}, None),
        ("it was ibuprofen, not doliprane", "dose", {"name": "Ibuprofen"}, None),
        ("no, 38,5", "fever", {"value": "38.5"}, None),
    ],
)  # fmt: skip
def test_no_it_was_means_what_was_just_saved(text, saved, values, at):
    _, found = options(text, just_saved(saved))
    (entry_id, after, time) = found[0]
    assert len(found) == 1 and entry_id == saved and time == at
    before = next(i for i in JOURNAL if i.entry_id == saved).values
    assert after == (None if values is None else {**before, **values})


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("the last nap ended at 3", [("nap", 90, None)]),
        ("the last bottle was 150", [("milk", "150", None)]),
        ("le dernier biberon était de 150 ml", [("milk", "150", None)]),
        ("change the bottle at 7 to 160 ml", [("early", "160", None)]),
        ("change the 14:00 bottle to 160", [("milk", "160", None)]),
        ("corrige le dernier doliprane en 5 ml", [("dose", "5", None)]),
        ("cambia el ultimo biberon a 120 ml", [("milk", "120", None)]),
        # Two entries fit: both are shown.
        ("change the bottle today to 170 ml", [("milk", "170", None), ("early", "170", None)]),
    ],
)
def test_an_entry_can_be_named(text, expected):
    _, found = options(text)
    key = {"nap": "duration_min", "dose": "amount"}
    assert [(e, v[key.get(e, "amount_ml")], a) for e, v, a in found] == expected


@pytest.mark.parametrize(
    ("text", "ids"),
    [
        ("delete the diaper at 10", ["wet"]),
        ("supprime la couche de 10h", ["wet"]),
        ("borra el pañal de las 10:00", ["wet"]),
        ("delete the last diaper", ["dirty"]),
        ("delete the diaper", ["dirty", "wet"]),
        ("delete the wet diaper", ["wet"]),
        ("it was the other parent's Doliprane, not a new one", ["dose"]),
        ("delete the bath", []),
        ("delete the Doliprane", ["dose"]),
        ("delete the ibuprofen", []),
    ],
)
def test_an_entry_can_be_removed(text, ids):
    change, found = options(text)
    assert change.action == "remove" and [f[0] for f in found] == ids


def test_already_saved_removes_only_the_last_save():
    change, found = options("no, already saved", just_saved("wet"))
    assert change.duplicate and [f[0] for f in found] == ["wet"]
    assert options("no, already saved")[1] == []


@pytest.mark.parametrize(
    ("text", "first"),
    [
        ("same bottle again", "milk"),
        ("le même biberon", "milk"),
        ("same lunch as yesterday", "lunch"),
        ("le même déjeuner qu'hier", "lunch"),
        ("otra vez no", None),
        ("same doliprane", None),
        ("same temperature", None),
        ("same nap", None),
    ],
)
def test_the_same_again_is_only_for_food_diapers_and_care(text, first):
    change = changes.recognise(text)
    if first is None:
        assert change is None
    else:
        assert change.action == "copy"
        assert changes.find(change, JOURNAL, NOW, PARIS).items[0].entry_id == first


@pytest.mark.parametrize(
    "text",
    [
        "bottle 150 ml at 9:30",
        "No milk today",
        "no more fever",
        "changé la couche à 10h",
        "change la couche a 10h",
        "changed a wet diaper at 10",
        "his nap was 40 min",
        "la sieste était de 1h30",
        "no, it was a bad night",
        "non il a pas voulu son biberon",
        "nap ended at 3",
        "he had carrots and peas",
        "When was the last bottle?",
        "was it 150?",
        "the baby was tired",
        "no bath tonight",
        "no, not tonight",
        "same bottle at 3",
        "non",
        "same",
        "bottle 150\nno, it was 180",
    ],
)
def test_an_ordinary_entry_is_not_taken_for_a_correction(text):
    assert changes.recognise(text) is None


@pytest.mark.parametrize(
    ("text", "saved"),
    [
        ("no, it was 150, not 170", "milk"),  # the old value is not in the entry
        ("no, it was carrots, not beans", "lunch"),
        ("no, it was 180", "milk"),  # nothing changes
        ("no, 150 mg", "milk"),
        ("no, 5 kg", "dose"),
        ("no, 150 180", "milk"),
        ("no, it was at 23:00", "milk"),  # not yet
        ("the last nap ended at 11", "nap"),  # before it began, and not yet tonight
        ("no, it was dirty", "milk"),
        ("no, it was 45", "nap"),  # minutes or a time?
        ("no, it was ibuprofen, not advil", "dose"),
    ],
)
def test_a_value_that_does_not_fit_is_not_offered(text, saved):
    assert changes.recognise(text) is None or options(text, just_saved(saved))[1] == []


EVENING = item(
    "milk", "feeding", "2026-12-30T18:00", saved=2, kind="bottle", amount_ml="180"
)  # 19:00 in Paris
MORNING = item(
    "milk", "feeding", "2026-12-31T06:00", saved=2, kind="bottle", amount_ml="180"
)  # 07:00 in Paris


@pytest.mark.parametrize(
    ("entry", "text", "times"),
    [
        (EVENING, "it was at 8 pm, not at 7 pm", ["30 20:00"]),
        (EVENING, "it was at 20:00, not 19:00", ["30 20:00"]),
        (EVENING, "it was at 8 pm, not at 7", ["30 20:00"]),  # "at 7" can be the evening
        (EVENING, "c'était à 20h, pas à 19h", ["30 20:00"]),
        (MORNING, "it was at 8 am, not at 7 am", ["31 08:00"]),
        # The other half of the day is another time.
        (EVENING, "it was at 8 pm, not at 7 am", []),
        (EVENING, "it was at 20:00, not 07:00", []),
        (MORNING, "it was at 8 am, not at 7 pm", []),
        # A second time or anything else that was not understood is asked, not left out.
        (EVENING, "it was at 8 pm at 9 pm, not at 7 pm", []),
        (EVENING, "it was at 8 pm and 5, not at 7 pm", []),
        (EVENING, "it was 150 ml at 8 pm, not at 7 pm", []),
        (EVENING, "it was at 8 pm, not at 7 pm at 6 pm", []),
        (EVENING, "it was at 8 pm at home, not at 7 pm", []),
    ],
)
def test_a_time_is_replaced_only_by_one_time_and_only_if_the_old_one_is_right(entry, text, times):
    _, found = options(text, [entry])
    assert [f[2] for f in found] == times and all(f[1] is None for f in found)


GROWN = item("grown", "growth", "2026-12-31T13:00", saved=2, weight_g="9000", length_cm="75")
SYRUP = item(
    "syrup",
    "medicine",
    "2026-12-31T13:00",
    saved=2,
    kind="medicine",
    name="synthetic",
    amount="5",
    unit="ml",
)
HOT = item("hot", "temperature", "2026-12-31T13:00", saved=2, value="38.5", unit="C")


@pytest.mark.parametrize(
    ("entry", "text", "changed"),
    [
        (SYRUP, "it was 7 ml, not 5 ml", {"amount": "7"}),
        (SYRUP, "it was 7, not 5", {"amount": "7"}),
        (SYRUP, "it was 7 mg, not 5 ml", {"amount": "7", "unit": "mg"}),
        (SYRUP, "it was 7 ml, not 5 mg", None),
        (SYRUP, "it was 7, not 5 drops", None),
        (GROWN, "it was 9.2 kg, not 9 kg", {"weight_g": "9200"}),
        (GROWN, "it was 9200 g, not 9 kg", {"weight_g": "9200"}),
        (GROWN, "it was 76 cm, not 75 cm", {"length_cm": "76"}),
        (GROWN, "it was 76 cm, not 9 kg", None),
        (GROWN, "it was 9 kg, not 75 cm", None),
        (HOT, "it was 38.7, not 38.5", {"value": "38.7"}),
        (HOT, "it was 38.7 c, not 38.5 f", None),
    ],
)
def test_an_amount_is_replaced_only_if_the_old_one_is_right_with_its_unit(entry, text, changed):
    _, found = options(text, [entry])
    assert [f[1] for f in found] == ([] if changed is None else [{**entry.values, **changed}])


def test_an_entry_named_by_its_time_is_the_one_of_that_half_of_the_day():
    both = [EVENING, changes.Item(**{**MORNING.__dict__, "entry_id": "morning"})]
    assert [o[0] for o in options("change the 7 pm bottle to 160", both)[1]] == ["milk"]
    assert [o[0] for o in options("change the 7 am bottle to 160", both)[1]] == ["morning"]
    assert {o[0] for o in options("change the bottle at 7 to 160", both)[1]} == {"milk", "morning"}


@pytest.mark.parametrize(
    "text",
    [
        "delete the diaper at 10:00 at 13:00",
        "delete the diaper at 10 and at 1 pm",
        "delete the 10:00 or 13:00 diaper",
        "supprime la couche de 10h et de 13h",
        "borra el pañal de las 10:00 y las 13:00",
        "change the bottle at 7:00 at 14:00 to 160 ml",
        "delete the diaper from today and yesterday",
        "delete the bottle and the diaper",
        # A word that was not understood could be what tells the entries apart.
        "delete the bottle from Monday",
        "delete the big bottle",
        "delete the diaper before the nap",
        "delete the bottle 3",
        "same bottle as Monday",
        # Two words that cannot both be true of one entry.
        "delete the lunch and dinner",
        "delete the lunch dinner",
        "delete the dinner for lunch",
        "change the lunch for dinner to 160 ml",
        "supprime le déjeuner du dîner",
        "same lunch as dinner",
        "delete the wet dirty diaper",
        "delete the wet dry diaper",
        "delete the breast bottle",
        "delete the doliprane advil",
        "delete the vitamin D doliprane",
        "delete the vitamin D vitamin K",
        # Understood as food or medicine, but it says more than that.
        "delete the compote",
        "delete the drops",
    ],
)
def test_more_than_one_target_or_an_unknown_word_never_picks_an_entry(text):
    change = changes.recognise(text)
    assert change is not None, text
    found = changes.find(change, JOURNAL, NOW, PARIS)
    assert found.unclear and found.items == []


def test_an_hour_that_can_be_two_times_is_offered_as_both():
    late = [item("milk", "feeding", "2026-12-30T10:00", saved=2, kind="bottle", amount_ml="180")]
    assert [o[2] for o in options("no, it was at 9", late)[1]] == ["30 09:00", "30 21:00"]


def test_it_was_means_only_my_own_save_of_the_last_ten_minutes():
    old = [item("milk", "feeding", "2026-12-31T13:00", saved=11, kind="bottle", amount_ml="180")]
    other = [
        item(
            "milk",
            "feeding",
            "2026-12-31T13:00",
            saved=2,
            mine=False,
            kind="bottle",
            amount_ml="180",
        )
    ]
    assert options("no, it was 150", old)[1] == [] and options("no, it was 150", other)[1] == []


def test_an_unusual_amount_is_said():
    change = changes.recognise("no, it was 1500")
    (option,) = changes.after(JOURNAL[0], change, NOW, PARIS)
    assert "Check the amount" in option.warning


def test_a_sleep_past_midnight_ends_the_next_day():
    night = item("night", "sleep", "2026-12-30T22:00", saved=600, phase="slept", duration_min=60)
    change = changes.recognise("the last sleep ended at 1:30 am")
    (option,) = changes.after(night, change, NOW, PARIS)
    assert option.values["duration_min"] == 150


APART = [
    item("lunch", "feeding", "2026-12-31T11:30", kind="solid", foods=["peas"], meal="lunch"),
    item("dinner", "feeding", "2026-12-30T18:30", kind="bottle", amount_ml="150", meal="dinner"),
    item("breast", "feeding", "2026-12-31T09:00", kind="breast"),
    item("dry", "diaper", "2026-12-31T08:00", kind="dry"),
    item("both", "diaper", "2026-12-31T07:00", kind="both"),
    item("wet", "diaper", "2026-12-31T06:00", kind="wet"),
    item("night", "sleep", "2026-12-30T20:00", phase="slept", duration_min=600, part="night"),
    item("nap", "sleep", "2026-12-31T12:30", phase="slept", duration_min=40, part="nap"),
    item("d", "medicine", "2026-12-31T08:10", kind="vitamin", name="Vitamin D"),
    item("para", "medicine", "2026-12-31T08:20", kind="medicine", name="Paracetamol"),
    item("weight", "growth", "2026-12-31T08:30", weight_g="9000"),
    item("length", "growth", "2026-12-31T08:40", length_cm="75"),
    item("calm", "mood", "2026-12-31T08:50", mood="calm"),
    item("tired", "mood", "2026-12-31T08:55", mood="tired"),
]


@pytest.mark.parametrize(
    ("text", "ids"),
    [
        ("delete the lunch", ["lunch"]),
        ("delete the dinner", ["dinner"]),
        ("supprime le dîner", ["dinner"]),
        ("delete the dinner bottle", ["dinner"]),
        ("delete the lunch bottle", []),
        ("delete the milk", ["breast", "dinner"]),
        ("delete the milk bottle", ["dinner"]),
        ("delete the meal", ["lunch", "breast", "dinner"]),
        ("delete the dry diaper", ["dry"]),
        ("delete the both diaper", ["both"]),
        ("delete the diaper", ["dry", "both", "wet"]),
        ("delete the nap", ["nap"]),
        ("delete the sleep", ["nap", "night"]),
        ("delete the vitamin D", ["d"]),
        ("delete the vitamin", ["d"]),
        ("delete the doliprane", ["para"]),
        ("delete the weight", ["weight"]),
        ("delete the length", ["length"]),
        ("delete the last tired", ["tired"]),
    ],
)
def test_every_word_that_tells_entries_apart_counts(text, ids):
    change = changes.recognise(text)
    assert change is not None, text
    found = changes.find(change, APART, NOW, PARIS)
    assert not found.unclear and [i.entry_id for i in found.items] == ids


@pytest.mark.parametrize(
    ("cards", "kept"),
    [
        (["no", "bottle 150 ml"], ["bottle 150 ml"]),
        (["Non", "biberon 150 ml", "couche mouillée"], ["biberon 150 ml", "couche mouillée"]),
        (["Sorry.", "no", "wet diaper"], ["wet diaper"]),
        # Only the opening: a "no" further on, alone or with other words stays.
        (["lunch: peas", "no", "carrots"], ["lunch: peas", "no", "carrots"]),
        (["no milk", "wet diaper"], ["no milk", "wet diaper"]),
        (["no"], ["no"]),
        (["no", "sorry"], ["sorry"]),
    ],
)
def test_the_opening_word_of_a_new_entry_gets_no_card(cards, kept):
    found = changes.without_opening([{"source_text": c} for c in cards])
    assert [f["source_text"] for f in found] == kept
