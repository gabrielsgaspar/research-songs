"""The page tree of site_pages, with invented pages."""

from songs.stage_00_ingest.site_pages import Element, page_tree


def test_an_end_tag_closes_the_elements_opened_after_its_element():
    root = page_tree("<div id='a'><p>one<b>two</p>three</div><span>four</span>")
    div, span = root.find("div"), root.find("span")
    assert div is not None and span is not None
    assert [child.tag for child in div.children if isinstance(child, Element)] == ["p"]
    assert div.children[-1] == "three"
    assert span.parent is root


def test_void_elements_have_no_children_and_stray_end_tags_do_nothing():
    root = page_tree("<div>one<br>two<img src='x'>three</span>four<br/></div>")
    div = root.find("div")
    assert div is not None
    assert [child.tag for child in div.children if isinstance(child, Element)] == [
        "br",
        "img",
        "br",
    ]
    line_break = div.find("br")
    assert line_break is not None and line_break.children == []
    assert div.children[4] == "threefour"


def test_attributes_classes_and_text():
    root = page_tree(
        "<p class=' first  second ' hidden data-x='1' data-x='2'>One <!-- note --> "
        "<script>var x;</script><a href='/x'>two</a>&amp; three</p>"
    )
    paragraph = root.find(cls="second")
    assert paragraph is not None
    assert paragraph.tag == "p" and paragraph.classes() == ["first", "second"]
    assert paragraph.attrs["hidden"] == "" and paragraph.attrs["data-x"] == "2"
    assert paragraph.text() == "One two & three"
    assert paragraph.text(lambda element: element.tag == "a") == "One & three"
    assert root.find_all("a")[0].attrs["href"] == "/x"
    assert root.find("table") is None
