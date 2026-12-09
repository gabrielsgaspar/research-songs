# Iran source archives

The Navahang archive covers the song URLs in the December 1, 2026 sitemap and the song URLs found through links in those pages. The crawl saved 73,605 responses from 73,606 URLs. It found lyrics for 18,387 songs. The Navahang live run records count requests and saved pages. They add zero songs to the country.

The packed responses and source evidence are in `raw/navahang/20261201/`. The parser input, audit tables, and Persian song titles and credits are in `raw/navahang/20261209/`. The `verified/` subfolder holds the three audit tables and the archive inventory. The standard dump in `clean/dumps/navahang/20261209/` holds the song table and the artist name table. The artist name table includes 1,081 confirmed Persian aliases. The source date stays in the parser input.

The first collection did not record fetch times for each URL or keep each attempt receipt. The archive preserves the SQLite evidence and the dates of the runs. The recorded code commit for a live run identifies the checkout used by the scratch collector. The offline archive command stages the output of that collector and checks the archived bytes against the audit.

Review the archive against the IRN artist roster and Discogs before a separate import. The previous IRN import identified a gap before 1980.
