from grounded.chunks import chunk_page, split_block
from grounded.pages import Block, read_page


def words(n, word="word"):
    return " ".join(f"{word}{i}" for i in range(n))


def test_nothing_is_lost_and_nothing_is_too_long():
    source = f"# T\n\n{words(500)}\n\n## A\n\n{words(300, 'a')}. {words(100, 'b')}.\n\n## B\n\n{words(5, 'c')}"
    chunks = chunk_page(read_page("handbook/a.md", source))
    text = " ".join(c.text for c in chunks)
    assert all(f"word{i}" in text for i in range(500)) and "a299" in text and "b99" in text and "c4" in text
    assert max(len(c.text.split()) for c in chunks) <= 260 + 25


def test_short_neighbours_are_joined_under_their_parent():
    source = "# T\n\n## Leave\n\n### France\n\nSixteen weeks.\n\n### Spain\n\nNineteen weeks.\n\n## Pay\n\nMonthly."
    first = chunk_page(read_page("handbook/a.md", source))[0]
    assert "France" in first.text and "Spain" in first.text


def test_long_tables_repeat_their_header():
    rows = "\n".join(f"| {i} | {words(20)} |" for i in range(40))
    parts = split_block(Block("table", f"| n | text |\n|---|---|\n{rows}"), 200)
    assert len(parts) > 3 and all(p.startswith("| n | text |\n|---|---|\n|") for p in parts)
    assert sum(p.count("word0 ") for p in parts) == 40


def test_lists_split_between_items():
    items = "\n".join(f"- {words(30)}" for _ in range(20))
    parts = split_block(Block("list", items), 100)
    assert all(p.startswith("- ") and len(p.split()) % 31 == 0 for p in parts)


def test_ids_depend_on_content_only():
    before = chunk_page(read_page("handbook/a.md", f"# T\n\n## A\n\n{words(100)}\n\n## B\n\n{words(100, 'b')}"))
    after = chunk_page(
        read_page("handbook/a.md", f"# T\n\n## New\n\n{words(99)}\n\n## A\n\n{words(100)}\n\n## B\n\n{words(100, 'b')}")
    )
    assert {c.id for c in before} < {c.id for c in after}
