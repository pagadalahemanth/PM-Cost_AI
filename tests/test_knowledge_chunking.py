import pytest

from pkg_cost_ai.domain.chunking import split_markdown_by_headings


def test_splits_markdown_by_second_and_third_level_headings():
    content = (
        "# Synthetic title\n"
        "Intro text.\n\n"
        "## Formula\n"
        "Formula paragraph.\n\n"
        "### Rounding\n"
        "Rounding paragraph."
    )

    chunks = split_markdown_by_headings(content)

    assert chunks == [
        ("Introduction", "# Synthetic title\nIntro text."),
        ("Formula", "Formula paragraph."),
        ("Rounding", "Rounding paragraph."),
    ]


def test_splits_long_sections_at_paragraphs_and_long_paragraphs_at_sentences():
    content = (
        "## Policy\n"
        "First sentence fits. Second sentence also fits.\n\n"
        "A separate paragraph follows."
    )

    chunks = split_markdown_by_headings(content, max_chars=32)

    assert all(len(chunk_text) <= 32 for _, chunk_text in chunks)
    assert chunks == [
        ("Policy", "First sentence fits."),
        ("Policy", "Second sentence also fits."),
        ("Policy", "A separate paragraph follows."),
    ]


def test_long_words_split_at_limit_and_empty_documents_return_no_chunks():
    assert split_markdown_by_headings("  \n") == []
    assert split_markdown_by_headings("## Data\nabcdefghijk", max_chars=4) == [
        ("Data", "abcd"),
        ("Data", "efgh"),
        ("Data", "ijk"),
    ]


def test_chunk_size_must_be_positive():
    with pytest.raises(ValueError, match="positive"):
        split_markdown_by_headings("## Heading\nText", max_chars=0)
