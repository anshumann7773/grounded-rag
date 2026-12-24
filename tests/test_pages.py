from grounded.pages import clean, read_page

PAGE = """---
title: Time Off
controlled_document: true
---
<!-- a note to editors -->
Read [the policy](/handbook/pto/) and **ask** your `manager`.

{{% alert title="Careful" color="danger" %}}
Give notice.
{{% /alert %}}

## Sick days {#sick}

* Tell your manager
* Rest

```yaml
# not a heading
key: <value>
```

## Sick days

| Days | Rule |
|---|---|
| 6 | See a doctor<br>first |
"""


def test_sections_follow_the_headings():
    page = read_page("handbook/people/time-off.md", PAGE)
    assert page.title == "Time Off" and page.controlled
    assert page.url == "https://handbook.gitlab.com/handbook/people/time-off/"
    assert [s.path for s in page.sections] == [["Time Off"], ["Time Off", "Sick days"], ["Time Off", "Sick days"]]
    assert [s.anchor for s in page.sections] == ["", "sick-days", "sick-days-1"]


def test_readers_see_words_and_not_markup():
    page = read_page("handbook/people/time-off.md", PAGE)
    intro = "\n".join(b.text for b in page.sections[0].blocks)
    assert "Read the policy and ask your manager." in intro
    assert "Careful" in intro and "Give notice." in intro
    assert "editors" not in intro and "{{" not in intro
    assert page.sections[2].blocks[0].text.endswith("| 6 | See a doctor first |")


def test_code_is_left_alone():
    code = read_page("handbook/a.md", PAGE).sections[1].blocks[1]
    assert code.kind == "code" and "# not a heading\nkey: <value>" in code.text


def test_index_pages_get_the_folder_as_address():
    assert read_page("handbook/legal/_index.md", "# Legal\n\nHi").url == "https://handbook.gitlab.com/handbook/legal/"


def test_names_with_underscores_and_stars_survive():
    assert clean("set `max_wal_size` to 2 * 3 and *stop*") == "set max_wal_size to 2 * 3 and stop"


def test_includes_cannot_leave_their_folder(tmp_path):
    (tmp_path / "inside").mkdir()
    (tmp_path / "secret.md").write_text("secret")
    (tmp_path / "inside" / "ok.md").write_text("---\ntitle: x\n---\nincluded")
    text = '{{% include "ok.md" %}}\n\n{{% include "../secret.md" %}}'
    blocks = read_page("handbook/a.md", text, tmp_path / "inside").sections[0].blocks
    assert [b.text for b in blocks] == ["included"]
