from app.ocr import reading_order


def _box(x: float, y: float, width: float = 100, height: float = 20):
    return [(x, y), (x + width, y), (x + width, y + height), (x, y + height)]


def test_reading_order_sorts_rows_and_merges_boxes_of_the_same_row():
    boxes = [
        _box(300, 10),  # right column of the header row, fed out of order
        _box(0, 10),
        _box(0, 60),
        _box(0, 100),
    ]

    assert reading_order(boxes, ["Smith", "John", "Engineer", "Paris"]) == (
        "John Smith\nEngineer\nParis"
    )


def test_reading_order_skips_blank_text_and_tolerates_no_detection():
    assert reading_order([_box(0, 0), _box(0, 40)], ["", "   "]) == ""
    assert reading_order([], []) == ""
    assert reading_order([_box(0, 0), _box(0, 40)], ["Jane", None]) == "Jane"
