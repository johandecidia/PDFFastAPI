from app.document_reader import (
    DocumentRepresentation,
    extract_full_text,
    read_document,
)
from tests.pdf_factory import write_pdf


def test_single_page_full_text_and_pages(tmp_path):
    path = write_pdf(tmp_path / "one.pdf", [[("Hello", 72, 700), ("World", 120, 700)]])
    doc = read_document(path)

    assert isinstance(doc, DocumentRepresentation)
    assert len(doc.pages) == 1
    assert doc.pages[0].page_number == 1
    assert "Hello World" in doc.full_text


def test_multi_page_numbers_and_joined_text(tmp_path):
    path = write_pdf(
        tmp_path / "multi.pdf",
        [
            [("PageOne", 72, 700)],
            [("PageTwo", 72, 700)],
        ],
    )
    doc = read_document(path)

    assert [p.page_number for p in doc.pages] == [1, 2]
    assert "PageOne" in doc.full_text
    assert "PageTwo" in doc.full_text
    assert doc.page(2) is not None
    assert doc.page(2).words[0].text == "PageTwo"
    assert doc.page(99) is None


def test_empty_page_is_safe(tmp_path):
    path = write_pdf(
        tmp_path / "empty.pdf",
        [
            [("Content", 72, 700)],
            [],  # a page with no text at all
        ],
    )
    doc = read_document(path)

    assert len(doc.pages) == 2
    assert doc.pages[1].text == ""
    assert doc.pages[1].words == []
    # full_text skips the empty page rather than emitting a stray blank line.
    assert doc.full_text.strip() == "Content"


def test_word_coordinates_preserved(tmp_path):
    path = write_pdf(tmp_path / "coords.pdf", [[("Anchor", 100, 650)]])
    doc = read_document(path)

    word = doc.pages[0].words[0]
    assert word.text == "Anchor"
    # x0 maps directly to the placement x; top is measured from the page top.
    assert abs(word.x0 - 100) < 1.0
    assert word.top < word.bottom
    assert 0 < word.top < doc.pages[0].height
    # x_center is between x0 and x1.
    assert word.x0 < word.x_center < word.x1


def test_extract_full_text_helper(tmp_path):
    path = write_pdf(tmp_path / "plain.pdf", [[("Plain", 72, 700), ("Text", 120, 700)]])
    assert "Plain Text" in extract_full_text(path)


def test_all_words_spans_pages(tmp_path):
    path = write_pdf(
        tmp_path / "words.pdf",
        [
            [("A", 72, 700), ("B", 100, 700)],
            [("C", 72, 700)],
        ],
    )
    doc = read_document(path)
    texts = [w.text for w in doc.all_words]
    assert texts == ["A", "B", "C"]
