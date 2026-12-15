"""The page reader of `mojimlyrics`, on an invented page. No test reads real data or the network."""

import io
import json
import tarfile
from pathlib import Path

from songs.stage_00_ingest import mojimlyrics, site_pages

PAGE = (Path(__file__).parent / "fixtures" / "mojimlyrics" / "song.html").read_text(
    encoding="utf-8"
)
URL = "https://mojimlyrics.com/song/90000100010001"


def test_the_reader_keeps_the_plain_lines_the_year_and_the_name_in_both_scripts():
    row, artists, reason = mojimlyrics.parse_song(PAGE, URL)
    assert row is not None
    assert reason == ""
    assert row["lyrics"] == "第一行是編的字\n第二行也是編的\n\n副歌是編的字"
    assert row["release_year_raw"] == "2012"
    assert row["album_name"] == "虛構專輯"
    assert row["language_label"] == "繁體中文"
    assert artists == [("900001", "Invented Band 虛構樂團")]
    assert row["artist_url"] == f"{mojimlyrics.BASE}/artist/900001"


def test_a_page_without_text_or_song_data_gives_no_row():
    empty = PAGE.replace("第一行是編的字\\n第二行也是編的\\n\\n", "").replace("副歌是編的字\\n", "")
    assert mojimlyrics.parse_song(empty, URL)[2] == "empty_text"
    assert mojimlyrics.parse_song("<html></html>", URL) == (None, [], "no_song_data")
    assert mojimlyrics.song_id(f"{mojimlyrics.BASE}/artist/900001") is None


def test_parse_folder_reads_a_page_before_its_receipt(tmp_path):
    receipt = {"url": URL, "status": 200, "error": None, "fetched_at_utc": "2026-10-29T00:00:00Z"}
    folder = tmp_path / "raw"
    folder.mkdir()
    with tarfile.open(folder / "pages-00001.tar.gz", "w:gz", encoding="utf-8") as tar:
        for name, data in (
            ("data/mojimlyrics/raw/song/900/9_1.html", PAGE.encode("utf-8")),
            ("data/mojimlyrics/raw/song/900/9_1.json", json.dumps(receipt).encode("utf-8")),
            ("data/mojimlyrics/raw/song/900/9_2.html", PAGE.encode("utf-8")),
        ):
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    rows, credits, counts = site_pages.read_pages([folder], mojimlyrics)
    assert [row["provider_song_id"] for row in rows] == ["90000100010001"]
    assert credits == [("90000100010001", 1, "900001", "Invented Band 虛構樂團")]
    assert (counts["pages_in"], counts["songs_out"], counts["no_receipt"]) == (2, 1, 1)
