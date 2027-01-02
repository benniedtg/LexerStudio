"""Reading fields and lists from a photo beside its printed lines: the prompt, the values checked against the lines, the
second reading when a list doesn't add up, and what falls back to the text alone. The stub model server only counts
tokens; `models.chat` is replaced."""

import io
import json

import httpx
import pytest
from PIL import Image

from lexer_studio.extract import photo, run, verify
from lexer_studio.extract.run import extract
from lexer_studio.extract.schema import compile_schema
from lexer_studio.gpu import models
from lexer_studio.schema import TableCell
from tests.test_chunking import block, response

pytestmark = pytest.mark.usefixtures("model_server")  # it counts the tokens

RECEIPT = response([
    block("p1-b1", "Text", "CORNER GROCER\nABN 11 222 333 444", top=0.1),
    block("p1-b2", "Text", 'APPLES 1.99\nPEARS 2.84\n0.355 kg @ $7.99/kg\nPIPE 1/2" STEEL 3.00', top=0.2),
    block("p1-b3", "Text", "SUBTOTAL 7.83\nRECEIPT 20011681", top=0.3),
])
NUMBER = {"type": ["number", "null"]}
SCHEMA = compile_schema({
    "type": "object",
    "properties": {
        "receipt_number": {"type": "string"},
        "customer": {"type": "object", "properties": {"name": {"type": ["string", "null"]}}},
        "items": {"type": "array", "items": {"type": "object", "properties": {
            "description": {"type": "string"}, "quantity": NUMBER, "unit_price": NUMBER, "amount": NUMBER,
        }}},
        "subtotal": {**NUMBER, "x-lexer-studio-sum": "items[].amount"},
    },
})
FIELDS = {"receipt_number": {"_lines": [8], "value": "20011681"}, "customer.name": {"_lines": [], "value": None}}
APPLES = {"_lines": [3], "description": "APPLES", "quantity": None, "unit_price": None, "amount": 1.99}
PEARS = {"_lines": [4, 5], "description": "PEARS", "quantity": 0.355, "unit_price": 7.99, "amount": 2.84}
PIPE = {"_lines": [6], "description": "PIPE 1/2″ STEEL", "quantity": None, "unit_price": None, "amount": 3.0}


def listed(*items, subtotal=7.83) -> dict:
    return {"_items": list(items), "subtotal": subtotal}


def picture(size=(2000, 3000)) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", size, "white").save(out, "WEBP")
    return out.getvalue()


@pytest.fixture
def ask(monkeypatch):
    """Replaces models.chat by the replies given, in order, for the prompts that come with a picture; the text route's
    prompts get an empty reply. Gives the calls made, as (picture, prompt)."""

    def start(*replies):
        calls, left = [], list(replies)

        def chat(image, prompt, *, json_schema=None, **kw):
            calls.append((image, prompt))
            if image is None:
                props = json_schema["properties"]
                nothing = {"evidence": [], "value": None}
                empty = {k: [] if v.get("type") == "array" else nothing for k, v in props.items()}
                return models.Reply(json.dumps(empty), -0.1, "stop", 10, 5)
            out = left.pop(0)
            if isinstance(out, Exception):
                raise out
            return out if isinstance(out, models.Reply) else models.Reply(
                json.dumps(out, ensure_ascii=False), -0.1, "stop", 100, 50)

        monkeypatch.setattr(models, "chat", chat)
        return calls

    return start


def read(**kw):
    return extract(RECEIPT, SCHEMA, image=True, pictures=[picture()], **kw)


def test_fields_and_items_come_from_one_call_each_with_the_picture_and_numbered_lines(ask):
    calls = ask(listed(APPLES, PEARS, PIPE), FIELDS)
    x = read(instructions="Prices are in dollars.")
    assert len(calls) == 2 and x.usage["calls"] == 2 and x.usage["prompt_tokens"] == 200
    for image, prompt in calls:
        assert Image.open(io.BytesIO(image)).size[0] <= photo.PICTURE_SIDES[0]
        assert "4: PEARS 2.84\n5: 0.355 kg @ $7.99/kg\n" in prompt and "Prices are in dollars." in prompt
    assert x.result == {
        "receipt_number": "20011681", "customer": {"name": None}, "subtotal": 7.83,
        "items": [
            {"description": "APPLES", "quantity": None, "unit_price": None, "amount": 1.99},
            {"description": "PEARS", "quantity": 0.355, "unit_price": 7.99, "amount": 2.84},
            {"description": 'PIPE 1/2" STEEL', "quantity": None, "unit_price": None, "amount": 3.0},
        ],
    }
    assert x.lists["items"]["route"] == "photo" and x.processing["lists"] == {"table": 0, "text": 0, "photo": 1}
    assert [c["status"] for c in x.lists["items"]["checks"]] == ["passed"]
    assert x.fields["items[1].quantity"]["evidence"][0]["quote"] == "0.355 kg @ $7.99/kg"


def test_a_quotation_mark_in_the_text_is_not_shown_as_one(ask):
    calls = ask(listed(APPLES, PEARS, PIPE), FIELDS)
    read()
    assert "6: PIPE 1/2″ STEEL 3.00" in calls[0][1]


def test_a_value_its_lines_do_not_print_is_unverified(ask):
    ask(listed({**APPLES, "quantity": 2, "amount": 2.84}, subtotal=None), FIELDS)
    x = read()
    # 2.84 is printed, but on the line of another item
    assert [x.fields[f"items[0].{k}"]["status"] for k in ("description", "quantity", "amount")] == [
        "verified", "unverified", "unverified"]


def test_a_field_cited_on_the_wrong_line_is_found_where_it_is_printed(ask):
    ask(listed(APPLES, PEARS, PIPE), {**FIELDS, "receipt_number": {"_lines": [1], "value": "20011681"}})
    record = read().fields["receipt_number"]
    assert record["status"] == "verified" and record["evidence"][0]["block_id"] == "p1-b3"


def test_items_that_do_not_add_up_are_read_again_and_kept_when_they_then_do(ask):
    calls = ask(listed(PEARS, PIPE), listed(APPLES, PEARS, PIPE), FIELDS)
    x = read()
    assert len(x.result["items"]) == 3 and x.lists["items"]["checks"][0]["status"] == "passed"
    assert "add up to 5.84, but the document prints 7.83" in calls[1][1]


@pytest.mark.parametrize("second", [
    listed(PIPE), listed(APPLES, PEARS, {**PIPE, "amount": 9.99}), models.Reply('{"_items": [', -0.1, "length", 10, 5),
])
def test_a_second_reading_that_does_not_add_up_either_is_not_kept(ask, second):
    ask(listed(PEARS, PIPE), second, FIELDS)
    x = read()
    assert [i["description"] for i in x.result["items"]] == ["PEARS", 'PIPE 1/2" STEEL']
    assert x.lists["items"]["checks"][0]["status"] == "failed"


REFUSED = httpx.HTTPStatusError("400", request=httpx.Request("POST", "http://x"), response=httpx.Response(400))


@pytest.mark.parametrize("bad", [REFUSED, models.Reply('{"_items": [{"_li', -0.1, "length", 10, 5),
                                 models.Reply("no JSON", -0.1, "stop", 10, 5)])
def test_a_reply_that_cannot_be_used_falls_back_to_the_text(ask, bad):
    calls = ask(bad, bad)
    x = read()
    assert [image is None for image, _ in calls[:3]] == [False, False, True]  # the list, the fields, then the text
    assert x.lists["items"]["route"] != "photo"


def test_the_total_read_with_the_list_stays_when_the_other_fields_fall_back(ask):
    calls = ask(listed(APPLES, PEARS, PIPE), REFUSED)
    x = read()
    assert x.result["subtotal"] == 7.83 and x.lists["items"]["route"] == "photo" and calls[2][0] is None
    assert x.fields["receipt_number"]["status"] == "not_found"  # as the stub answers the text prompt


def test_without_room_for_the_picture_the_text_is_read_alone(ask, monkeypatch):
    calls = ask()
    monkeypatch.setattr(photo, "PICTURE_TOKENS", 8_000)
    read()
    assert calls and all(image is None for image, _ in calls)


def test_without_a_picture_nothing_changes(ask):
    calls = ask()
    extract(RECEIPT, SCHEMA, image=True)
    assert calls and all(image is None for image, _ in calls)


def test_a_full_reply_fits_the_time_one_call_may_take():
    assert photo.REPLY_TOKENS / 22.9 <= run.TIMEOUT_S


def test_values_that_add_up_to_the_printed_total_are_found_on_whatever_line_prints_them(ask):
    calls = ask(listed({**APPLES, "_lines": [4]}, PEARS, {**PIPE, "quantity": 1}), FIELDS)
    x = read()
    assert len(calls) == 2 and [i["amount"] for i in x.result["items"]] == [1.99, 2.84, 3.0]
    assert x.fields["items[0].amount"]["evidence"][0]["quote"] == "APPLES 1.99"
    assert x.fields["items[2].quantity"]["value"] == 1  # the 1 of 1/2", on the item's own line


def test_a_number_printed_once_is_one_value_of_its_item(ask):
    ask(listed({**APPLES, "quantity": 1.99, "unit_price": 1.99}, PEARS, PIPE), FIELDS)
    assert read().result["items"][0] == {"description": "APPLES", "quantity": None, "unit_price": None, "amount": 1.99}


@pytest.mark.parametrize(("other", "shown"), [
    ("TAX 1.500", "2: NASI 25000"), ("TAX 1.50", "2: NASI 25.000"), ("TAX 10.00 %\nTOTAL 27.500", "2: NASI 25.000"),
    ("TAX 10.00 %\nTOTAL 27.500\nCASH 30.000", "2: NASI 25000"), ("TOTAL Rp.1.027.500", "4: TOTAL Rp.1027500"),
    ("TOTAL 27,500", "4: TOTAL 27500"), ("TAX 1.234,50", "2: NASI 25.000"),
])
def test_thousands_are_shown_undivided_on_a_page_that_prints_few_cents(ask, other, shown):
    calls = ask(listed(subtotal=None), FIELDS)
    page = response([block("p1-b1", "Text", f"WARUNG\nNASI 25.000\n0.355 kg\n{other}")])
    extract(page, SCHEMA, image=True, pictures=[picture()])
    assert shown in calls[0][1] and "0.355 kg" in calls[0][1]


def test_a_name_printed_over_two_lines_of_a_block_is_found_and_one_put_together_is_not(ask):
    wrapped = {**APPLES, "_lines": [4, 5], "description": "PEARS 2.84 0.355 kg"}
    apart = {**PEARS, "_lines": [3, 6], "description": "APPLES STEEL"}
    ask(listed(wrapped, apart, subtotal=None), FIELDS)
    x = read()
    assert [i["description"] for i in x.result["items"]] == ["PEARS 2.84 0.355 kg", None]
    assert x.fields["items[0].description"]["evidence"][0]["quote"] == "PEARS 2.84 0.355 kg @ $7.99/kg"


def test_a_long_number_keeps_the_spaces_it_is_printed_with(ask):
    ask(listed(subtotal=None), {**FIELDS, "receipt_number": {"_lines": [2], "value": "11222333444"}})
    assert read().result["receipt_number"] == "11 222 333 444"


def test_a_value_deep_in_one_long_line_is_found(ask):
    """A table without cells can be one line, longer than a quote may be."""
    calls = ask(listed({**PEARS, "_lines": [3], "quantity": None, "unit_price": None}, subtotal=None), FIELDS)
    page = response([block("p1-b1", "Table", "word " * 90 + "PEARS 2.84 " + "word " * 90)])
    x = extract(page, SCHEMA, image=True, pictures=[picture()])
    assert "\n3: " in calls[0][1]
    assert x.result["items"] == [{"description": "PEARS", "quantity": None, "unit_price": None, "amount": 2.84}]


PAGES = response([
    block("p1-b1", "Text", "CORNER GROCER\nRECEIPT 20011681\nAPPLES 1.99\nPAGE TOTAL 1.99", page=1),
    block("p2-b1", "Text", "PEARS 2.84\nSUBTOTAL 4.83\nCUSTOMER Ann Lee", page=2),
])


def test_several_pages_are_read_one_at_a_time_and_their_answers_put_together(ask):
    calls = ask(
        listed({**APPLES, "_lines": [3]}, subtotal=1.99),
        listed({**PEARS, "_lines": [1], "quantity": None, "unit_price": None}, subtotal=4.83),
        {"receipt_number": {"_lines": [2], "value": "20011681"}, "customer.name": {"_lines": [], "value": None}},
        {"customer.name": {"_lines": [3], "value": "Ann Lee"}},
    )
    x = extract(PAGES, SCHEMA, pictures=[picture((20, 30)), picture((40, 30))])

    assert [(item["description"], item["amount"]) for item in x.result["items"]] == [("APPLES", 1.99), ("PEARS", 2.84)]
    assert x.result["subtotal"] == 4.83  # the last page's: the first prints only its own
    assert (x.result["receipt_number"], x.result["customer"]["name"]) == ("20011681", "Ann Lee")
    assert x.fields["customer.name"]["evidence"][0]["block_id"] == "p2-b1"
    first, second = calls[0][1], calls[1][1]
    assert "APPLES" in first and "PEARS" not in first and "PEARS" in second and "APPLES" not in second
    assert "receipt_number" not in calls[3][1]  # found on the first page
    assert first.startswith("This is page 1 of 2") and second.startswith("This is page 2 of 2")
    assert x.usage["calls"] == 4


def test_a_list_with_a_page_that_cant_be_read_is_read_from_the_text(ask):
    cut = models.Reply("{", -0.1, "length", 100, 50)
    missing = {"_lines": [], "value": None}
    calls = ask(
        listed(APPLES, subtotal=1.99), cut, {**FIELDS, "subtotal": missing},
        {"customer.name": {"_lines": [3], "value": "Ann Lee"}, "subtotal": {"_lines": [2], "value": 4.83}},
    )
    x = extract(PAGES, SCHEMA, pictures=[picture(), picture()])
    assert x.processing["lists"].get("photo") is None and any(image is None for image, _ in calls)
    assert (x.result["customer"]["name"], x.result["subtotal"]) == ("Ann Lee", 4.83)


def test_a_pdfs_fields_can_be_high_and_an_images_never(ask, monkeypatch):
    monkeypatch.setattr(verify, "TYPE_THRESHOLDS", {})  # no logprobs here
    replies = listed(APPLES, PEARS, PIPE), FIELDS
    ask(*replies)
    assert read().fields["receipt_number"]["confidence"] == "low"
    ask(*replies)
    x = extract(RECEIPT, SCHEMA, image=False, pictures=[picture()])
    assert x.fields["receipt_number"]["confidence"] == "high"


def table(*rows: tuple[str, ...]):
    made = block("p1-b2", "Table", "", top=0.2)
    made.cells = [
        TableCell(row=r, col=c, row_span=1, col_span=1, text=text, is_column_header=False, is_row_header=False, bbox=None)
        for r, row in enumerate(rows) for c, text in enumerate(row)
    ]
    return response([block("p1-b1", "Text", "CORNER GROCER", top=0.1), made])


@pytest.mark.parametrize(("rows", "name", "status"), [
    ((("1", "GURAME FILLET M", "163.00"), ("", "ASAM MANIS", "")), "GURAME FILLET M ASAM MANIS", "verified"),
    ((("2", "UDANG RE", "216.00"), ("2", "=*LARGE*==", "")), "UDANG RE =*LARGE*==", "verified"),
    ((("1", "KUPON 15", "100.00"), ("1", "CHICKEN BOX", "9.00")), "KUPON 15 CHICKEN BOX", "unverified"),  # two items
    ((("1", "GURAME", "163.00"), ("", "MANIS", "")), "GURAME ASAM", "unverified"),  # not what is printed
    ((("1", "ICED TEA", "9.00"), ("", "ICED TEA L", "")), "ICED TEA ICED TEA L", "unverified"),  # one thing, twice
])
def test_a_name_printed_over_two_rows_of_a_table(ask, rows, name, status):
    amount = float(rows[0][2])
    ask(listed({"_lines": [2, 3], "description": name, "quantity": None, "unit_price": None, "amount": amount}, subtotal=None),
        {"receipt_number": {"_lines": [], "value": None}, "customer.name": {"_lines": [], "value": None}})
    x = extract(table(*rows), SCHEMA, image=True, pictures=[picture()])
    field = x.fields["items[0].description"]
    assert (field["value"], field["status"]) == (name, status)
    if status == "verified":
        assert [(e["row"], e["quote"]) for e in field["evidence"]] == [(0, rows[0][1]), (1, rows[1][1])]


def test_an_address_printed_over_two_blocks_beside_other_text(ask):
    page = table(("Bill to", "Date"), ("46 Harbour Drive", "2026-01-02"), ("Subiaco WA 6008", "2026-02-02"))
    schema = compile_schema({"type": "object", "properties": {"address": {"type": "string"}}})
    ask({"address": {"_lines": [3, 4], "value": "46 Harbour Drive Subiaco WA 6008"}})
    field = extract(page, schema, image=True, pictures=[picture()]).fields["address"]
    assert field["status"] == "verified" and [e["row"] for e in field["evidence"]] == [1, 2]

    page = response([block("p1-b1", "Text", "46 Harbour Drive", top=0.1), block("p1-b2", "Text", "Subiaco WA 6008", top=0.2)])
    ask({"address": {"_lines": [1], "value": "46 Harbour Drive Subiaco WA 6008"}})
    field = extract(page, schema, image=True, pictures=[picture()]).fields["address"]
    assert field["status"] == "verified" and [e["block_id"] for e in field["evidence"]] == ["p1-b1", "p1-b2"]
