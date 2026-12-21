# Lyric sources

This page is generated from `resources/lyric_sources.toml` and `resources/language_countries.toml`. Do not edit it by hand.

To rebuild it, run `python -m songs.common.lyric_sources --write`.

It answers one question: where can lyrics for a country come from? For one country, with the runs that already used each source, run `uv run songs lyrics sources <ISO3>`.

A run record may name only a source on this page. To use a new source, add its entry to `resources/lyric_sources.toml` first.

| Kind | Meaning |
| --- | --- |
| bulk_dump | A dataset file that we hold. A run sends no requests |
| site_archive | A copy of a whole site that we collected. A run sends no requests |
| manual | Files that a person prepares for the project |
| live_site | A site that a run sends requests to |
| internal | A step of the project itself, not a place that lyrics come from |

| Access | Meaning |
| --- | --- |
| allowed | Requests may be sent, with the stated delay |
| blocked | Do not send requests to the site. A copy that we hold stays usable |
| not_applicable | The source takes no requests |
| unknown | Not confirmed. Confirm before a run sends requests |

"Checked: no" means that the entry comes from notes or from a name only, not from code or data. An empty stored path means that no copy is confirmed.

## Kind: bulk_dump

| Id | Name | Serves | Routes | Access | Stored copy | Checked | Notes |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `genius` | [Genius](https://genius.com) | All countries | genius_local | blocked | - | yes | Use the copy that we hold only. Never send a request to the site. |
| `lrclib` | [LRCLIB](https://lrclib.net) | All countries | lrclib_local | blocked | - | yes | Use the copy that we hold only. Never send a request to the site. The copy is an export dated 2026-08-07. |
| `gutenberg_jamaica` | [Project Gutenberg, Jamaican song book](https://www.gutenberg.org/ebooks/35410) | Countries: JAM | dump_name | not_applicable | - | yes | - |
| `tarab_hf` | [Tarab dataset](https://huggingface.co/datasets/drelhaj/Tarab) | Languages: Arabic | dump_name | not_applicable | - | yes | License CC BY 4.0. |
| `hebrew_lyrics_hf` | [Hebrew lyrics dataset](https://huggingface.co/datasets/Norod78/HebrewLyricsDataet) | Countries: ISR | dump_name | not_applicable | - | yes | - |
| `turkish_folk_kaggle` | Turkish folk songs dataset | Countries: TUR | dump_name | not_applicable | - | yes | On hold: the artist column of the dataset is empty. |
| `giitaayan` | Giitaayan | Countries: IND | local_source | not_applicable | - | yes | A pinned copy of a public file collection, dated 2026-07-07. Never sent requests. |
| `tamilcorpus` | Tamil songs corpus | Countries: IND | local_source | not_applicable | - | yes | A pinned copy of a public file, dated 2026-09-08. Songs in Tamil. |
| `wikisource` | [Wikisource, songs of India](https://en.wikisource.org) | Countries: IND | local_source | not_applicable | - | yes | - |
| `kugeci` | [KuGeci](https://www.kugeci.com) | Countries: CHN, HKG, TWN | dump_name | not_applicable | - | yes | A clean copy dated 2026-10-12 exists, with about 258,000 song rows. No pages were downloaded. |
| `nlb_sg` | [National Library Board, Singapore](https://data.gov.sg) | Countries: MYS, SGP | dump_name | not_applicable | - | yes | - |
| `geniusru` | [Russian Genius dataset](https://huggingface.co/datasets/sevenreasons/genius-lyrics-russian) | Countries: ARM, AZE, BLR, EST, GEO, KAZ, KGZ, LTU, LVA, MDA, RUS, TJK, TKM, UKR, UZB | dump_name | not_applicable | - | yes | A copy dated 2026-09-24 exists. On hold: rows carry no song link. |
| `eurovision_lyrics_hf` | [Eurovision lyrics 1956-2023](https://huggingface.co/datasets/tsterbak/eurovision-lyrics-1956-2023) | Countries: ALB, AND, ARM, AUS, AZE, BIH, BGR, BLR, HRV, CYP, CZE, EST, GEO, HUN, ISL, ISR, LVA, LTU, LUX, MLT, MDA, MCO, MNE, MKD, POL, ROU, SMR, SRB, SVK, SVN, TUR, UKR | dump_name | not_applicable | - | yes | Fetched 2026-12-15. One JSON file with 1,721 rows, one for each contest entry of 1956 to 2023: country, artist, title, language, contest number, year, host, lyrics in the original language and an English translation. The dataset page has no license and no dataset card (license field empty), so the license is unknown. The lyrics are under copyright. The year is the year of the contest, not a release date; most entries were released in that year, some earlier. The dump keeps the original-language text only. Built 2026-12-15: clean/dumps/eurovision_lyrics_hf/20261216/, 1,721 songs, all with a year. |
| `nicolas_bzrd_songs` | [English French songs lyrics, translation and original](https://huggingface.co/datasets/Nicolas-BZRD/English_French_Songs_Lyrics_Translation_Original) | All countries | dump_name | not_applicable | - | yes | Fetched 2026-12-15. One Parquet file with 99,289 rows: artist, album, year, title, original text, French translation, language (38 languages). The dataset card says license: unknown and does not name the origin of the text. The lyrics are under copyright. The dump keeps the original text only. Built 2026-12-15: clean/dumps/nicolas_bzrd_songs/20261216/, 80,811 songs (18,478 rows have no original text), 79,531 with a year; the year is the year of the album, which can be a later compilation. About 82% of the artist and title pairs are in the held genius and lrclib dumps. |
| `wasabi` | [WASABI song corpus](https://zenodo.org/records/4312640) | All countries | dump_name | not_applicable | - | yes | Fetched 2026-12-15 from Zenodo (record 4312640 redirects to 5603369, version 2.0, file wasabi-2-0.tar, 2.7 GB). The Zenodo record gives the license CC BY-NC 4.0 (open access). The GitHub readme of the project (github.com/micbuffa/WasabiDataset) says CC BY-NC-SA 4.0 and also says that the project cannot redistribute the lyrics because they are copyrighted, yet the JSON file song.json holds lyric text for most songs (taken from LyricsWikia). The license forbids commercial use. Mostly English. Not downloaded: the 2.7 GB file came at about 200 KB/s. A sample of 6,651 artist and title pairs of the first songs (artists A...) showed 67.6% already held in the genius and lrclib dumps. The reader exists (songs dumps parse wasabi). |

## Kind: site_archive

| Id | Name | Serves | Routes | Access | Stored copy | Checked | Notes |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `letras` | [Letras](https://www.letras.com) | Languages: Portuguese, Spanish | archive, live, roster_update, recover | allowed, 0.5 s between requests | - | no | A site archive exists. The site also holds songs in other languages; the language list is not confirmed. Up to 5 requests per second were approved for the archive run. |
| `musica` | [Musica.com](https://www.musica.com) | Countries: AND, ARG, BDI, BEL, BEN, BFA, BOL, CAN, CHE, CHL, CIV, CMR, COD, COG, COL, COM, CRI, CUB, DOM, DZA, ECU, ESP, FRA, GIN, GLP, GNQ, GTM, GUF, HND, HTI, LBN, LCA, LUX, MAR, MCO, MDG, MEX, MLI, MTQ, MUS, NCL, NIC, PAN, PER, PRI, PRY, PYF, REU, RWA, SEN, SLV, SPM, SYC, TGO, TUN, URY, VEN | archive, live, roster_update, recover | allowed, 1 s between requests | - | yes | The archive serves Spanish-speaking countries. Artist and title matches in the December 2026 archive and the two catalogs also confirm coverage outside that group. |
| `todotango` | [Todo Tango](https://www.todotango.com) | Countries: ARG, URY | archive | unknown | - | yes | - |
| `hmpu_uy` | [Historia de la musica popular uruguaya](https://www.historiadelamusicapopularuruguaya.com) | Countries: URY | archive | unknown | - | yes | Saved copy raw/hmpu_uy/20261007 read on 2026-12-15, no request sent: 95 pages (artist pages, document pages, sitemaps). The artist pages list albums with a year and a label, and press documents. No page has song titles or lyric text, so no page reader and no clean dump exist. |
| `jaimeroos` | [Jaime Roos](https://jaimeroos.uy) | Countries: URY | archive | unknown | - | yes | - |
| `mangulina` | [Mangulina](https://mangulina.do) | Countries: DOM | archive | unknown | - | yes | Saved copy raw/mangulina/20261007 read on 2026-12-15, no request sent: 27,952 pages, 22,151 song page copies (22,145 distinct songs, 437 artists). Each song page is a record of the catalog: title, performer, album, release year, ISRC. 19,700 songs print a year. No page has lyric text, so no clean dump exists. Use it only as a year catalog. |
| `parolesnet` | [Paroles.net](https://www.paroles.net) | Languages: French | archive, live, roster_update, recover | allowed, 1 s between requests | - | yes | A site archive exists. |
| `paroles2chansons` | [Paroles2Chansons](https://paroles2chansons.lemonde.fr) | Languages: French | archive, live, roster_update, recover | allowed, 1 s between requests | - | yes | A site archive exists. |
| `wikimizik` | [Wikimizik](https://wikimizik.com) | Countries: HTI | archive | unknown | - | yes | - |
| `lyricsaz` | [Lyrics.az](https://lyrics.az) | Countries: ATG, BHS, BRB, CIV, CMR, COD, DMA, GRD, GUY, JAM, KNA, LCA, TTO, VCT | archive, live, roster_update, recover | allowed, 0.75 s between requests | `clean/dumps/lyricsaz/` | no | The list of Caribbean countries is not confirmed. Earlier runs also used it for CIV, CMR and COD. |
| `mentomusic` | [Mento Music](https://www.mentomusic.com) | Countries: JAM | archive | unknown | - | yes | - |
| `afrikalyrics` | [AfrikaLyrics](https://afrikalyrics.com) | Countries: CIV, CMR, COD, ERI, GHA, KEN, MLI, NGA, SEN, TZA, UGA | archive, live, roster_update, recover | blocked | - | yes | A site archive dated 2026-10-19 exists. The site has a page for each of 52 African countries. The earlier pipeline already took most of its songs for GHA, KEN, MLI, SEN, TZA and UGA: on 2026-11-27 a survey gave 20 songs for GHA and 0 to 2 for the others. Checked 2026-12-09. https://afrikalyrics.com/robots.txt blocks AI crawlers. |
| `ethiozeima` | [EthioZeima](https://www.ethiozeima.com) | Countries: ETH | local_source | allowed, 1 s between requests | - | yes | A site archive dated 2026-09-13 exists. Text is in Ethiopic script and in Latin letters. |
| `oromolyrics` | [Oromo Lyrics](https://oromolyrics.wordpress.com) | Countries: ETH | archive | unknown | - | yes | - |
| `tewle` | [Tewle](https://tewle.com) | Countries: ERI | local_source | unknown | - | yes | A site archive dated 2026-09-13 exists. Text is in Tigrinya. |
| `tononkira` | [Tononkira](https://tononkira.serasera.org) | Countries: MDG | archive | unknown | - | yes | - |
| `bongolyrics` | [Bongo Lyrics](https://bongolyrics.com) | Countries: KEN, TZA | archive | unknown | - | yes | - |
| `tooxclusive` | [tooXclusive](https://tooxclusive.com) | Countries: NGA | archive | unknown | - | yes | - |
| `ninejalyrics` | [9jaLyrics](https://9jalyrics.com.ng) | Countries: NGA | archive | unknown | - | yes | - |
| `lingala_cd` | [Lingala.cd](https://lingala.cd) | Countries: COD, COG | archive | unknown | - | yes | - |
| `ndombolo` | [Ndombolo](https://ndombolo.co) | Countries: COD, COG | archive | unknown | - | yes | - |
| `howwe` | [Howwe](https://howwe.ug) | Countries: UGA | archive | unknown | - | yes | - |
| `kasilyrics` | [Kasi Lyrics](https://kasilyrics.co.za) | Countries: KEN, ZAF | archive, dump_name | unknown | - | yes | The site also holds Kenyan songs. On 2026-11-27 a survey gave 39 songs for KEN. |
| `zedlyric` | [Zed Lyric](https://zedlyric.com) | Countries: ZMB | archive | unknown | - | yes | - |
| `aama` | [AAMA](https://www.aama.sa) | Languages: Arabic | local_source, live | allowed, 1 s between requests | - | yes | A site archive dated 2026-09-13 exists. |
| `fnanen` | [Fnanen](https://fnanen.com) | Languages: Arabic | archive, live, roster_update, recover | allowed, 1 s between requests | - | yes | A site archive dated 2026-09-13 exists. |
| `kalimat_anghami` | [Kalimat by Anghami](https://kalimat.anghami.com) | Languages: Arabic | archive | unknown | - | yes | - |
| `aghanylyrics` | [Aghany Lyrics](https://aghanylyrics.com) | Languages: Arabic | archive | unknown | - | yes | - |
| `songnu` | [Song.nu](https://song.nu) | Languages: Arabic | archive | unknown | - | yes | - |
| `altkia` | [Altkia](https://altkia.com) | Languages: Arabic | archive | unknown | - | yes | - |
| `arabiclyrics_net` | [ArabicLyrics.net](http://arabiclyrics.net) | Countries: EGY, LBN, SYR | archive | unknown | - | yes | Titles and names are in Latin letters. On 2026-11-27 a survey gave 26 songs for LBN and 8 for SYR. |
| `aghanilyrics` | [Aghani Lyrics](https://aghanilyrics.com) | Languages: Arabic | archive | unknown | - | yes | The dump holds songs of artists of the whole Arab world, not only of the Maghreb. On 2026-11-27 a survey gave 484 songs for 13 countries outside DZA, MAR and TUN; most are in LBN (164) and EGY (149). |
| `lyricstn` | [LyricsTN](https://lyricstn.tn) | Countries: TUN | archive | blocked | - | yes | The site terms restrict copying and redistribution. Use the existing archive. See https://www.lyricstn.tn/p/terms-and-conditions.html. |
| `navahang` | [Navahang](https://www.navahang.com) | Countries: IRN | live, archive | allowed, 0.5 s between requests | `clean/dumps/navahang/` | yes | The December 2026 archive includes sitemap song pages and linked song pages. The archive keeps Persian credits and the standard dump keeps confirmed Persian artist names as aliases. |
| `mustext` | [Mustext](https://mustext.net) | Countries: AFG, IRN, TJK | archive | unknown | - | yes | On 2026-11-27 the site gave no answer. |
| `ritmahang` | [Ritm Ahang](https://ritmahang.com) | Countries: IRN | archive | unknown | - | yes | - |
| `zibamatn` | [Ziba Matn](https://zibamatn.ir) | Countries: IRN | archive | unknown | - | yes | - |
| `musicdel` | [MusicDel](https://musicdel.ir) | Countries: IRN | archive | unknown | - | yes | - |
| `satext` | [Satext](https://satext.rozblog.com) | Countries: IRN | archive | unknown | - | yes | A Persian blog of song lyrics. A site archive dated 2026-10-07 exists (raw/satext/20261007/, 228 pages). On 2026-12-15 the page reader wrote raw/satext/20261215/ and the clean dump clean/dumps/satext/20261215/ (141 songs). The reader reads the saved copy; it sends no request. A post names the performer only in a tag; 45 posts have no such tag and are left out. The pages print no year and no album. The dump adds no song with a year to IRN. |
| `lyric_erfan` | [Lyric Erfan](https://lyric-erfan.blogfa.com) | Countries: IRN | archive | unknown | - | yes | - |
| `zemereshet` | [Zemereshet](https://www.zemereshet.co.il) | Countries: ISR | archive | unknown | - | yes | - |
| `hngn` | [Hngn](https://hngn.co.il) | Countries: ISR | archive | unknown | - | yes | - |
| `jyrics` | [Jyrics](https://jyrics.com) | Countries: ISR | archive | unknown | - | yes | - |
| `tab4u` | [Tab4u](https://www.tab4u.com) | Countries: ISR | archive | unknown | - | yes | On hold: the pages are chord sheets, and no rows were published. |
| `joinmyjam` | [JoinMyJam](https://joinmyjam.com) | Countries: ISR | archive | unknown | - | yes | A Hebrew chord site. A site archive dated 2026-10-07 exists (raw/joinmyjam/20261007/, 9735 pages, 9716 song JSON answers of /api/songs/<uuid>, 2 HTTP 429 answers). On 2026-12-15 the page reader wrote raw/joinmyjam/20261215/ and the clean dump clean/dumps/joinmyjam/20261215/ (9664 songs, 2148 artists; left out: 48 empty texts, 17 not songs, 3 duplicates, 2 errors, 1 with no artist). The dump comes from the saved copy of 2026-10-07; no new request was sent. The JSON prints release_year (9443 of 9664 songs), the album and the language (he). Year check: of 676 songs that ISR already holds with a year, 67% have the same year, 75% are within 1 year and 17% differ by 6 years or more, nearly always later than the first release (an album or re-release year). A sample of 30: 17 right, 4 doubtful, 9 wrong. Treat the year as source printed and unverified. robots.txt of the site allows all agents. |
| `sarkisozum` | [Sarki Sozum](https://sarkisozum.gen.tr) | Countries: TUR | archive | unknown | - | yes | - |
| `repertukul` | [Repertukul](https://repertukul.com) | Countries: BGR, TUR | archive | unknown | - | yes | - |
| `lidicity` | [Lidicity](https://ip.lidicity.com) | Countries: CHN, HKG | archive | unknown | - | yes | A site archive dated 2026-11-06 exists, with Chinese songs, most of them from the 1930s and 1940s. Most artists are Shanghai singers; some sang later in Hong Kong. The songs have no year and no language. |
| `pmdb_taipei` | [Pop Music Database Taipei](https://pmdb.taipei) | Countries: TWN | archive | unknown | - | yes | - |
| `deungdutjai` | [Deungdutjai](https://deungdutjai.com) | Countries: THA | archive | unknown | - | yes | A site archive dated 2026-11-11 exists. The songs have no year and no language. Many artist names have a Thai and a Latin form. |
| `tkaraoke` | [TKaraoke](https://lyric.tkaraoke.com) | Countries: VNM | archive | unknown | - | yes | - |
| `nhaccuatui` | [NhacCuaTui](https://www.nhaccuatui.com) | Countries: VNM | archive | unknown | - | yes | - |
| `nhac_vn` | [Nhac.vn](https://nhac.vn) | Countries: VNM | archive | unknown | - | yes | - |
| `amnhacmiennam` | [Am nhac mien Nam](https://amnhacmiennam.blogspot.com) | Countries: VNM | archive | unknown | - | yes | Saved copy raw/amnhacmiennam/20261007 read on 2026-12-15, no request sent: 1,667 post pages and 26 feed pages. Of 1,876 post copies, 1,857 have less than 300 characters of text: scanned sheet music as images, titled 'Song (composer)'. The other 19 are index lists of titles. No performer, no year, no lyric text, so no clean dump exists. |
| `opmtunes` | [OPM Tunes](https://opmtunes.com) | Countries: PHL | archive | unknown | - | yes | A chord site of Philippine songs. A site archive dated 2026-10-07 exists (raw/opmtunes/20261007/, 2353 pages). On 2026-12-15 the page reader wrote raw/opmtunes/20261215/ and the clean dump clean/dumps/opmtunes/20261215/ (2310 songs, 647 artists). The reader reads the saved copy; it sends no request. The pages print the performer and the title, and no year and no album. The reader drops chords and section labels from the chord sheet. |
| `lieder_net` | [LiederNet](https://www.lieder.net) | Countries: DEU | archive | unknown | - | yes | The site also holds songs of other countries. |
| `deutscheslied` | [Deutsches Lied](https://deutscheslied.com) | Countries: DEU | archive | unknown | - | yes | - |
| `volksmusikdatenbank` | [Volksmusikdatenbank](https://www.volksmusikdatenbank.at) | Countries: AUT | archive | unknown | - | yes | - |
| `guitarparty` | [Guitarparty](https://www.guitarparty.com) | Countries: ISL | archive | unknown | - | yes | A chord site with Icelandic songs. A site archive dated 2026-10-07 exists (raw/guitarparty/20261007/, 5822 pages: 2862 API answers and the HTML song pages of the same songs). On 2026-12-15 the page reader wrote raw/guitarparty/20261215/ and the clean dump clean/dumps/guitarparty/20261215/ (2794 songs, 1060 artists). The reader reads the saved copy; it sends no request. It uses the API answers only. The performer is the credit of type cover; 66 songs have none and are left out. The pages print no year and no album. |
| `musik_is` | [Musik.is](https://www.musik.is) | Countries: ISL | archive | unknown | - | yes | - |
| `local_file` | Compiled file of Greek songs | Countries: GRC | local_source | not_applicable | - | yes | A file that a researcher gave to the project. Songs carry no page link. |
| `stixoi` | [Stixoi](https://stixoi.info) | Countries: CYP, GRC | archive, live, roster_update, recover | blocked | - | yes | A site archive dated 2026-09-25 exists. It also serves Cyprus, because Cypriot artists sing in Greek. Checked 2026-12-09. The terms at https://stixoi.info/oroi prohibit bulk scraping, and https://stixoi.info/robots.txt blocks AI crawlers. |
| `karaoketexty` | [KaraokeTexty](https://www.karaoketexty.cz) | Countries: CZE, SVK | archive | unknown | - | yes | About 1.0 million songs. Up to 5 requests per second were approved for the archive run. |
| `zoznam_hudba` | [Zoznam Hudba](https://hudba.zoznam.sk) | Countries: SVK | archive | unknown | - | yes | About 568,000 lyrics. Up to 5 requests per second were approved for the archive run. |
| `sergiudo` | [Sergiudo](https://sergiudo.com) | Countries: MDA | archive | unknown | - | yes | - |
| `textovenapesni` | [Textove na pesni](https://textovenapesni.com) | Countries: BGR, MKD | archive | unknown | - | yes | - |
| `pevcheskipodsetnik` | [Pevcheski Podsetnik](https://pevcheskipodsetnik.com) | Countries: BGR, MKD | archive | unknown | - | yes | The site also holds Macedonian folk songs. On 2026-11-27 a survey gave 117 songs for MKD. |
| `bgtekstove` | [BG Tekstove](https://bgtekstove.start.bg) | Countries: BGR | archive | unknown | - | yes | - |
| `tekstomanija` | Tekstomanija | Countries: BIH, HRV, MKD, MNE, SRB, SVN | archive | unknown | - | no | A site archive dated 2026-09-25 exists. The address and the countries are not confirmed. |
| `cuspajz` | [Cuspajz](https://cuspajz.com) | Countries: BIH, GBR, HRV, MKD, MNE, SRB, SVN, USA | archive | unknown | - | yes | Site archive crawled 2026-09-25, packed as raw/cuspajz/20261002/. Parsed and built 2026-11-25: raw/cuspajz/20261125/ and clean/dumps/cuspajz/20261125/ (29,519 songs, 2,646 artists, no years). The countries are those with at least 0.5 % of songs by artists that match the roster of one country only. The site also holds poems by poets; 839 traditional songs with no artist are left out. |
| `pesmarica` | [Pesmarica](https://www.pesmarica.rs) | Countries: BIH, GBR, HRV, MKD, MNE, SRB, USA | archive | unknown | - | yes | A chord site. Site archive crawled 2026-09-25, packed as raw/pesmarica/20261002/. Parsed and built 2026-11-25: raw/pesmarica/20261125/ and clean/dumps/pesmarica/20261125/ (10,269 songs, 2,282 artists, no years). The reader removes chord lines from each chord sheet. Some songs have more than one chord version, so 1,401 songs repeat an artist and title. The countries are those with at least 0.5 % of songs by artists that match the roster of one country only. |
| `dainuzodziai` | [Dainu zodziai](https://dainuzodziai.lt) | Countries: LTU | archive | unknown | - | yes | - |
| `pisni_org_ua` | [Pisni.org.ua](https://www.pisni.org.ua) | Countries: UKR | archive | unknown | - | yes | - |
| `nashe_com_ua` | [Nashe](https://nashe.com.ua) | Countries: UKR | archive | unknown | - | yes | - |
| `tekstpesni` | Tekst-pesni | Countries: ARM, AZE, BLR, EST, GEO, KAZ, KGZ, LTU, LVA, MDA, RUS, TJK, TKM, UKR, UZB | archive, live, roster_update, recover | allowed, 1 s between requests | - | no | A site archive exists. The address of the site is not confirmed. |
| `textpesenok` | [Text-pesenok](https://text-pesenok.ru) | Countries: ARM, AZE, BLR, EST, GEO, KAZ, KGZ, LTU, LVA, MDA, RUS, TJK, TKM, UKR, UZB | archive | blocked | - | yes | A site archive exists. Blocked for live runs: they returned almost no rows. |
| `akkordlar` | [Akkordlar](https://akkordlar.az) | Countries: AZE | archive, live | allowed, 2 s between requests | - | yes | The site was rebuilt in November 2026 with about 6,300 lyric pages. robots.txt, checked on 2026-12-16: 'Disallow: /' for 11 named crawlers (GPTBot, ClaudeBot, anthropic-ai, CCBot, Google-Extended, Applebot-Extended, Bytespider, Meta-ExternalAgent, cohere-training-data-crawler, Diffbot, Omgilibot), 'Allow: /' for every other crawler, and no crawl delay. The collector sends its own name and obeys robots.txt. The terms page (updated 2026-11-02, checked on 2026-12-16) gives the content for personal, non-commercial learning and performing, and says that the rights belong to the authors. It does not forbid bulk copying or crawlers. |
| `georgianlyrics` | [Georgian Lyrics](https://georgianlyrics.com) | Countries: GEO | archive | unknown | - | yes | A site archive dated 2026-10-07 exists (raw/georgianlyrics/20261007/, 1039 pages). The page reader wrote the clean dump clean/dumps/georgianlyrics/20261125/ (413 songs). The site tags do not tell singers from composers and poets, so every person tag is a credit. 53 posts with only genre tags have no artist and are left out. |
| `geolyrics` | [Geolyrics](https://geolyrics.ru) | Countries: GEO | archive | unknown | - | yes | A Russian-language site of Georgian songs; the reader keeps the Georgian text only. A site archive dated 2026-11-16 exists (raw/geolyrics/20261116/, a test crawl of 253 pages). The page reader wrote the clean dump clean/dumps/geolyrics/20261125/ (171 songs). |
| `kyrgyzaudio` | [Kyrgyz Audio](https://kyrgyz-audio.com) | Countries: KGZ | archive | unknown | - | yes | A site archive dated 2026-11-16 exists (raw/kyrgyzaudio/20261116/, 17921 pages). The page reader wrote the clean dump clean/dumps/kyrgyzaudio/20261125/ (7062 songs). 99% of the songs are in the section of Kyrgyz songs; the sections of Kazakh, Uzbek and Russian songs hold under 1% of them. The reader leaves out the books section. |
| `matinder` | [Matinder](https://matinder.kz) | Countries: KAZ | archive | unknown | - | yes | A site archive dated 2026-11-16 exists (raw/matinder/20261116/, 25698 pages). The page reader wrote the clean dump clean/dumps/matinder/20261125/ (6562 songs). 12706 song pages have no text. About 5% of the texts have no Kazakh letters, probably Russian. |
| `mediastar` | [MediaStar](https://mediastar.kz) | Countries: KAZ | archive | unknown | - | yes | A database of Kazakh songs. A site archive dated 2026-11-16 exists (raw/mediastar/20261116/, 3974 pages). The page reader wrote the clean dump clean/dumps/mediastar/20261125/ (2087 songs). The site gives 75 songs the performer "Жасанды интеллект" (artificial intelligence). |
| `mojimlyrics` | [Mojim Lyrics](https://mojimlyrics.com) | Countries: CHN, HKG, TWN, MYS, SGP, MAC | archive | unknown | - | yes | A Chinese-language lyric site. A site archive dated 2026-11-16 exists (raw/mojimlyrics/20261116/, 1061509 song pages in 111 parts; crawled 2026-10-29 to 2026-11-16). The archive holds song pages only, no artist or album pages. The page reader keeps the plain lines of the JSON-LD text and drops the LRC copy that follows them, the credit lines and the site promotion line. The release year comes from the line 'release date' of the page when it has one. The artist name is one string, in the script that the page prints. We only read the copy; we send no request to the site. |
| `uztext` | Uztext | Countries: KAZ, KGZ, TJK, TKM, UZB | archive | unknown | - | no | A site archive dated 2026-09-13 exists. The address of the site is not confirmed. |
| `uzmatn` | Uzmatn | Countries: KAZ, KGZ, TJK, TKM, UZB | archive | unknown | - | no | A site archive dated 2026-09-13 exists. The address of the site is not confirmed. |
| `lyricsmy` | [Lyrics.my](https://www.lyrics.my) | All countries | archive, dump_name | unknown | `clean/dumps/lyricsmy/20261124/` | yes | The clean archive contains performer credits and song URLs for artists from multiple countries. |
| `appleofmyeye` | Apple of my eye | Countries: CHN, HKG, TWN | archive | unknown | - | yes | A Traditional Chinese lyric site (page title: Gecidaquan, 歌詞大全網; paths /geci/<id>.htm and /geshou/<id>.htm). The site address is not in the raw folder, which has no receipts. A site archive dated 2026-10-26 exists (raw/appleofmyeye/20261026/, 380405 lyric pages, 87015 artist pages, 329 index pages). It was read into the clean dump clean/dumps/appleofmyeye/20261120/ (280778 songs, 55910 artists, family kugeci). A lyric page prints the title, the performer and the length of the song, and no year and no album. The dump has no year, no album and no song URL. The lyric text starts with header lines (title, credits), and some songs carry the title and the performer of another song. Songs are mostly Mandarin from Taiwan, Hong Kong and China, with Japanese, Korean and Western artists. On 2026-12-15 the dump was matched to TWN and HKG. The copy is read; no request is sent. |

## Kind: manual

| Id | Name | Serves | Routes | Access | Stored copy | Checked | Notes |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `review_workbook` | Country review workbook | All countries | manual_review | not_applicable | - | yes | A person adds missing songs to the workbook of a country. Each song keeps the link of the site it came from. |

## Kind: live_site

| Id | Name | Serves | Routes | Access | Stored copy | Checked | Notes |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `lyricstranslate` | [LyricsTranslate](https://lyricstranslate.com) | All countries | live, roster_update, recover | blocked | - | yes | Not approved for requests (2026-10-04). An index of artist pages exists from earlier runs. |
| `songlyrics` | [SongLyrics](https://www.songlyrics.com) | All countries | live, roster_update, recover | blocked | - | yes | Blocked by a project decision. |
| `azlyrics` | [AZLyrics](https://www.azlyrics.com) | All countries | live, roster_update, recover | blocked | - | yes | The site answers with an access-request page. |
| `lyrhub` | [Lyrhub](https://lyrhub.com) | All countries | live, roster_update, recover | allowed, 1 s between requests | - | no | The countries that this site serves are not confirmed. |
| `buenamusica` | [BuenaMusica](https://www.buenamusica.com) | Languages: Spanish | live, roster_update, recover | blocked | - | yes | Checked 2026-12-09. The terms at https://www.buenamusica.com/terminos require prior written permission for systematic collection. |
| `catorze` | [Catorze](https://www.catorze.cat) | Countries: AND, ESP | live, roster_update, recover | allowed, 1 s between requests | - | yes | Songs in Catalan. |
| `lacoccinelle` | [La Coccinelle](https://www.lacoccinelle.net) | Languages: French | live, roster_update, recover | blocked | - | yes | Blocked: live runs returned no rows. |
| `solfegebohio` | [Solfege Bohio](https://solfegebohio.com) | Countries: HTI | live, roster_update, recover | allowed, 1 s between requests | - | no | The country is inferred. |
| `jahlyrics` | [Jah Lyrics](https://jah-lyrics.com) | Countries: ATG, BHS, BRB, DMA, GRD, GUY, JAM, KNA, LCA, TTO, VCT | live, roster_update, recover | allowed, 0.75 s between requests | - | no | The list of Caribbean countries is not confirmed. |
| `reggaetranslate` | [Reggae Translate](https://reggaetranslate.com) | Countries: ATG, BHS, BRB, DMA, GRD, GUY, JAM, KNA, LCA, TTO, VCT | live, roster_update, recover | allowed, 0.75 s between requests | - | no | The list of Caribbean countries is not confirmed. |
| `socarecords` | [Soca Records](https://socarecords.com) | Countries: ATG, BHS, BRB, DMA, GRD, GUY, JAM, KNA, LCA, TTO, VCT | live, roster_update, recover | allowed, 0.75 s between requests | - | no | The list of Caribbean countries is not confirmed. |
| `lyricsarabic` | [Lyrics-Arabic](https://lyrics-arabic.com) | Languages: Arabic | live, roster_update, recover | blocked, 1 s between requests | - | yes | Blocked 2026-12-15: /sitemap.xml answered HTTP 403 with a Cloudflare "Attention Required" page, and the project stops at a 403 and does not work around bot detection. robots.txt allows all paths except /search and /share-widget; no terms page was found. |
| `melovy` | [Melovy](https://melovy.ir) | Countries: IRN | live | allowed, 5 s between requests | - | yes | On 2026-12-18, robots.txt listed the sitemap and excluded query URLs and feeds. Read only public sitemaps and HTML pages. The REST API requires authentication (HTTP 401). The contact page asks for credit. Rights to third-party lyrics are unclear. Post dates are not release dates. |
| `ganjoor` | [Ganjoor](https://ganjoor.net) | Countries: IRN | live, roster_update, recover | allowed, 1 s between requests | - | yes | - |
| `afghansonglyrics` | [Afghan Song Lyrics](https://www.afghansonglyrics.com) | Countries: AFG | live, roster_update, recover | allowed, 1 s between requests | - | yes | Dari and Pashto songs, by singer. Each song has the text in Persian script and in Latin letters. The pages print no year. robots.txt has comments only and no rule. The pilot of 2026-11-27 used 4 s between requests. |
| `afghanlyric` | [Afghan Lyric](https://afghanlyric.com) | Countries: AFG | live, roster_update, recover | allowed, 1 s between requests | - | no | The country is inferred from the name. |
| `hebrewsongs` | [HebrewSongs](https://www.hebrewsongs.com) | Countries: ISR | live, roster_update, recover | allowed, 1 s between requests | - | yes | - |
| `shironet` | [Shironet](https://shironet.mako.co.il) | Countries: ISR | live, roster_update, recover | allowed, 1 s between requests | - | yes | - |
| `alternatifim` | [Alternatifim](https://sarki.alternatifim.com) | Countries: TUR | live, roster_update, recover | allowed, 1 s between requests | - | yes | - |
| `bharatlyrics` | [Bharatlyrics](https://bharatlyrics.com) | Countries: IND | live, roster_update, recover | allowed, 1.25 s between requests | - | yes | Text from this source is for local scoring only. |
| `hindigeetmala` | [HindiGeetMala](https://www.hindigeetmala.net) | Countries: IND | live, roster_update, recover | allowed, 1 s between requests | - | yes | Earlier runs used it for ten approved singers only. |
| `bengalisonglyrics4u` | [Bengali Song Lyrics 4U](https://bengalisonglyrics4u.com) | Countries: BGD, IND | live, roster_update, recover | allowed, 1 s between requests | - | no | The countries are inferred. Songs in Bengali. |
| `tagoreweb` | [Tagore Web](https://www.tagoreweb.in) | Countries: BGD, IND | live, roster_update, recover | allowed, 1 s between requests | - | no | The countries are inferred. Songs in Bengali. |
| `gitimala` | [Gitimala](https://gitimala.com) | Countries: BGD, IND | live, roster_update, recover | allowed, 1 s between requests | - | no | The countries are not confirmed. A site of Bengali songs of Bangladesh and of India. A pilot on 2026-11-27 read 57 songs; the site answered HTTP 429 after 61 requests at 2 s between requests, so the delay of this entry is too short and the right delay is not known. robots.txt disallows nothing. Three lyric sitemaps list about 2,700 song pages. The site names an artist and an album for each song and no year. For the 57 pilot songs the artist is the writer Rabindranath Tagore, not a singer. Titles, artist names and lyric text of the pilot are in Latin letters; some titles also have a Bengali part, which the reader drops. |
| `musiccafenepal` | [Music Cafe Nepal](https://lyrics.musiccafenepal.com) | Countries: NPL | live, roster_update, recover | allowed, 1 s between requests | - | yes | - |
| `nepalilyrics` | [Nepali Lyrics](https://nepalilyrics.net) | Countries: NPL | live, roster_update, recover | allowed, 1 s between requests | - | yes | Public artist pages only. Do not use the search or the API of the site. |
| `lyricslk` | [Lyrics.lk](https://lyrics-lk.com) | Countries: LKA | live, roster_update, recover | allowed, 1 s between requests | - | yes | robots.txt allows / and disallows /api/ and /search. The sitemap lists about 9,200 song pages. A song page names the singer, the lyricist and the composer, and no year. The page reader takes the singer as the artist. |
| `lankawebsites` | [Lanka Websites](https://lankawebsites.com) | Countries: LKA | live, roster_update, recover | allowed, 1 s between requests | - | no | The country is inferred from the name. On 2026-11-27 the address answered with a parked page. |
| `mulanci` | [Mulanci](https://www.mulanci.org) | Languages: Chinese | live, roster_update, recover | allowed, 1 s between requests | - | yes | - |
| `qqmusic` | [QQ Music](https://y.qq.com) | Languages: Chinese | live, roster_update, recover | allowed, 1 s between requests | - | yes | Reads the data routes of the site, not its pages. |
| `kugou` | [KuGou](https://www.kugou.com) | Languages: Chinese | live, roster_update, recover | allowed, 1 s between requests | - | yes | Reads the data routes of the site, not its pages. |
| `lyricsasia` | [LyricsAsia](https://lyricsasia.com) | Languages: Chinese | live, roster_update, recover | allowed, 1 s between requests | - | yes | The site also holds songs in Japanese and Korean. |
| `utanet` | [Uta-Net](https://www.uta-net.com) | Countries: JPN | live, roster_update, recover | allowed, 1 s between requests | - | no | The address of the site is inferred. |
| `utaten` | [UtaTen](https://utaten.com) | Countries: JPN | live, roster_update, recover | allowed, 1 s between requests | - | no | The address of the site is inferred. |
| `bugs` | [Bugs](https://music.bugs.co.kr) | Countries: KOR | live, roster_update, recover | allowed, 1 s between requests | - | yes | - |
| `genie` | [Genie](https://www.genie.co.kr) | Countries: KOR | live, roster_update, recover | allowed, 1 s between requests | - | yes | - |
| `lyricscokr` | [Lyrics.co.kr](https://lyrics.co.kr) | Countries: KOR | live, roster_update, recover | allowed, 1 s between requests | - | yes | The site has an index only, with no artist pages. |
| `kpoplyrics` | [K-Pop Lyrics](https://k-poplyrics.com) | Countries: KOR | live, roster_update, recover | allowed, 1 s between requests | - | yes | - |
| `siamzone` | [SiamZone](https://www.siamzone.com) | Countries: THA | live, roster_update, recover | allowed, 1 s between requests | - | yes | - |
| `oldsonghome` | [Old Song Home](https://oldsonghome.com) | Countries: THA | live | allowed, 2 s between requests | - | yes | Checked 2026-12-17. https://oldsonghome.com/robots.txt lists no restricted paths. Use a request limit for public song pages, sheet music sitemaps and public WordPress metadata. The site shows a copyright notice. We found no license for bulk collection or redistribution. |
| `kapanlagi` | [KapanLagi](https://lirik.kapanlagi.com) | Countries: IDN, MYS | live, roster_update, recover | allowed, 1 s between requests | - | yes | robots.txt allows the song pages. The Indonesian artists are under /id/<letter>/, 24 on a page, up to 19 pages for a letter. A pilot of 2026-11-29 read 753 pages of 72 artists and gave 274 songs; an import would add 2 of them. 130 were in the data already, 94 were of artists not on the roster, and 47 had no Discogs track. |
| `lirikid` | [Lirik.id](https://lirik.id) | Countries: IDN | live, roster_update, recover | allowed, 1 s between requests | - | no | The address and the country are inferred. |
| `lyricvn` | [LyricVN](https://lyricvn.com) | Countries: VNM | live, roster_update, recover | allowed, 1 s between requests | - | yes | - |
| `lyricsvn` | [Lyrics.vn](https://lyrics.vn) | Countries: VNM | live, roster_update, recover | allowed, 1 s between requests | - | yes | - |
| `hopamviet` | [Hop Am Viet](https://hopamviet.vn) | Countries: VNM | live | allowed, 2 s between requests | - | yes | Gabriel authorized the crawl on 2026-11-26. robots.txt allows /. Skip /chord/printsong/, /chord/search, /auth/, /user/, and /sheet/download/. |
| `loibaihat` | [Loi bai hat](https://loibaihat.biz) | Countries: VNM | live | allowed, 2 s between requests | - | yes | Gabriel authorized the crawl on 2026-11-26. robots.txt allows /. |
| `hopamchuan` | [Hop Am Chuan](https://hopamchuan.com) | Countries: VNM | live | blocked, 2 s between requests | - | yes | Do not crawl. Every HTML page says a crawl affects guitar players who are using the site, and asks for an API request instead. robots.txt has no Allow or Disallow rule. Gabriel stopped the crawl on 2026-11-26. |
| `musiburma` | [MusiBurma](https://www.musiburma.com) | Countries: MMR | live | allowed, 2 s between requests | - | yes | Gabriel authorized the crawl on 2026-11-26. robots.txt allows /. Skip /api/. |
| `pinoysonghits` | [PinoySongHits](https://www.pinoysonghits.com) | Countries: PHL | live, roster_update, recover | allowed, 60 s between requests | - | yes | The site asks for 60 seconds between requests. |
| `songtexte` | [Songtexte](https://www.songtexte.com) | Languages: German | live, roster_update, recover | allowed, 1 s between requests | - | yes | An index of the site was started and is not complete. |
| `songteksten` | [Songteksten](https://songteksten.net) | Languages: Dutch | live, roster_update, recover | allowed, 1 s between requests | - | no | The address of the site is inferred. |
| `infinititesti` | [InfinitiTesti](https://www.infinititesti.com) | Countries: ITA | live, roster_update, recover | allowed, 1 s between requests | - | yes | - |
| `lyricsmania` | [LyricsMania](https://www.lyricsmania.com) | Countries: ITA | live, roster_update, recover | blocked | - | yes | Suspended: the site banned the client after about 420 pages in 12 minutes. |
| `angolotesti` | [Angolo Testi](https://www.angolotesti.it) | Countries: ITA | live, roster_update, recover | blocked | - | no | Blocked: the site banned the client after about 280 pages. The address is inferred. |
| `bellsirishlyrics` | [Bells Irish Lyrics](https://www.bellsirishlyrics.com) | Countries: IRL | live, roster_update, recover | allowed, 1 s between requests | - | yes | - |
| `glatkistan` | [Glatkistan](https://glatkistan.com) | Countries: ISL | live, roster_update, recover | allowed, 2 s between requests | - | yes | Checked 2026-12-09. The public about page and text index list no bulk access grant or prohibition. The project registry permits public requests at 2 s intervals. Text from this source is for local scoring only. Keep raw, clean, and country versions with this text on disk. |
| `tekstowo` | [Tekstowo](https://www.tekstowo.pl) | Countries: POL | live, roster_update, recover | allowed, 1 s between requests | - | yes | - |
| `teksciory` | [Teksciory](https://teksciory.interia.pl) | Countries: POL | live, roster_update, recover | blocked | - | yes | Blocked: live runs returned one row. |
| `supermusic` | [Supermusic](https://supermusic.cz) | Countries: CZE, SVK | live, roster_update, recover | blocked, 1 s between requests | - | yes | Blocked 2026-12-15: song and artist pages answer with a JavaScript challenge page (about 540 bytes, a proof-of-work script and a browser check) instead of the lyrics. A plain client cannot read a page without solving the challenge, and the project does not work around bot detection. robots.txt allows generic bots and gives named AI bots a 10 s Crawl-delay; it disallows /akord.php?akord=. The www.supermusic.sk host redirects to www.supermusic.cz. |
| `dalszoveg` | [Dalszoveg](https://www.dalszoveg.hu) | Countries: HUN | live, roster_update, recover | blocked, 1 s between requests | - | yes | Checked 2026-12-15. robots.txt allows the song and artist pages. The terms page (s/jogi_informaciok.html) holds the e-commerce law only and does not forbid collection. But the song pages carry no lyric text: 0 of 28 random song pages had any, and the template slot for the text is empty. Most song pages print no album or year. Not worth a crawl. Do not send requests. |
| `zeneszoveg` | [Zeneszoveg](https://www.zeneszoveg.hu) | Countries: HUN | live, roster_update, recover | blocked, 1 s between requests | - | yes | Checked 2026-12-15. robots.txt says: prior written permission required, mass data collection and AI use forbidden, Content-Signal ai-train=no and ai-input=no, and a honeypot with fail2ban. The terms (ASZF 8.2) reserve text and data mining. The same operator runs songbook.hu with the same policy. Do not send requests. |
| `versurius` | [Versuri.us](https://www.versuri.us) | Countries: ROU | live, roster_update, recover | allowed, 2 s between requests | - | yes | Checked 2026-12-15. robots.txt allows all paths and names a sitemap. The terms page (/tos) allows viewing for personal use, teaching and scientific research, and forbids copying or republishing without written consent; it does not mention automated access. Song pages print the credit, the title and the lyrics, with no album and no year. Artist pages (/versuri/<letter>/<artist>) list 50 songs and have /page/<n>. Crawl aimed at roster artists with a Discogs id (seed list in the staging folder). |
| `textove` | [Textove](https://textove.com) | Countries: BGR | live, roster_update, recover | blocked, 1 s between requests | - | yes | Blocked 2026-12-15. robots.txt allows all paths, but the site belongs to Media Land (the footer links to medialand.bg/terms). Those terms, in force since 2026-10-08, tell the user to use the sites only through their official interfaces and not to use automated means, scraping or bots. Never send a request to the site. |
| `akordite` | [Akordite](https://akordite.com) | Countries: BGR | live, roster_update, recover | allowed, 10 s between requests | - | yes | Checked 2026-12-15. robots.txt allows song pages and asks for a crawl delay of 10 seconds. The site shows no terms page. About 1,980 songs, listed on one page by the index; each song page prints the title, the performer and a chord sheet (chords are removed), with no album and no year. Crawl aimed at the songs of roster artists with a Discogs id (seed list in the staging folder). |
| `tekstovi` | [Tekstovi.net](https://tekstovi.net) | Countries: BIH, HRV, MKD, MNE, SRB, SVN | live, roster_update, recover | blocked | - | yes | Do not send requests: the site forbids mass download. A site archive dated 2026-09-25 exists, and rows from earlier runs stay. |
| `tekstovipesama` | [Tekstovi Pesama](https://tekstovi-pesama.com) | Countries: BIH, HRV, MKD, MNE, SRB, SVN | live, roster_update, recover | allowed, 1 s between requests | - | yes | A site archive dated 2026-09-25 exists. |
| `tekstovipjesama` | [Tekstovi Pjesama](https://tekstovi-pjesama.com) | Countries: BIH, HRV, MKD, MNE, SRB, SVN | live, roster_update, recover | allowed, 1 s between requests | - | yes | A site archive dated 2026-09-25 exists. |
| `hitovi` | [Hitovi.ba](https://hitovi.ba) | Countries: BIH, MNE | live, roster_update, recover | allowed, 1 s between requests | - | yes | - |
| `besedilo` | [Besedilo.si](https://besedilo.si) | Countries: SVN | live, roster_update, recover | allowed, 2 s between requests | - | yes | Checked 2026-12-09. The site policy at https://besedilo.si/o-meni says the credited authors retain their rights. The robots file at https://besedilo.si/robots.txt allows public song pages. |
| `slolyrics` | [SloLyrics](https://slolyrics.com) | Countries: SVN | live, roster_update, recover | allowed, 2 s between requests | - | yes | Checked 2026-12-15: the site has no robots.txt (the address answers with the home page). The terms page (pogoji-uporabe.html) says the lyrics belong to their authors and are for non-commercial use only; it does not forbid automated reading. Plain HTML. Artists are listed under /izvajalci/<letter>/ (about 5,450 artists, many foreign), an artist page /<artist>/ lists its songs, a song page is /<artist>/<song>/. Users post the text; a song page prints no release year, and a first text line such as Artist - Album (year) is dropped, not read as a year. The crawl follows the artist pages of the roster artists only (seeds.txt in the staging folder, matched by name key). |
| `pesmi` | [Pesmi.si](https://pesmi.si) | Countries: SVN | live, roster_update, recover | allowed, 1 s between requests | - | no | The address of the site is inferred. |
| `dainutekstai` | [Dainu tekstai](https://www.dainutekstai.lt) | Countries: LTU | live, roster_update, recover | allowed, 2 s between requests | - | yes | Human-started collection only. Offline review on 2026-12-09 found that blank HTTP 200 pages triggered retries. Keep the first collector run to at most 200 requests. |
| `pisniua` | [Pisni.ua](https://pisni.ua) | Countries: UKR | live, roster_update, recover | allowed, 2 s between requests | - | yes | Checked 2026-12-15: robots.txt disallows only cart, checkout, login and profile paths. The site has no terms page (only a privacy policy and a cookie policy). Plain HTML. Artists are listed under /authors/<letter> (about 680 artists), each artist is /<slug> and lists its songs, each song is /<slug>. A song page prints the performers and the lyric text (section marks in brackets are dropped). It prints no album and no release year. |
| `pesninet` | [Pesni.net](https://www.pesni.net) | Countries: UZB | live | allowed, 2 s between requests | - | yes | The Uzbekistan pilot uses selected public song pages. The robots file allows these paths. |
| `tekstpesnionline` | [Tekst-pesni.online](https://naizust.com) | Languages: Russian | live, roster_update, recover | allowed, 1 s between requests | - | yes | Tekst-pesni.online redirects to Naizust.com. Collect selected public song pages on the current host. |
| `ilyrics` | [iLyrics](https://ru.ilyrics.net) | Languages: Russian | live, roster_update, recover | allowed, 1 s between requests | - | yes | Earlier runs also used it for ARM and IRN. |
| `armlyric` | [ArmLyric](https://armlyric.do.am) | Countries: ARM | live, roster_update, recover | allowed, 1 s between requests | - | yes | Allowed on 2026-10-19 for catalog and song pages only. Do not use the search of the site. Text from this source is for local scoring only. |
| `gitar` | [Gitar.az](https://gitar.az) | Countries: AZE | live, roster_update, recover | allowed, 1 s between requests | - | yes | - |
| `songs_lt` | [Songs.lt](https://songs.lt) | Countries: LTU | live | unknown, 2 s between requests | - | yes | Checked 2026-12-09. Robots allows public paths. The site reserves lyric rights for the creators and performers. No public terms authorizing automated collection were found in the footer or sitemap. |
| `besedilo_akordi` | [Besedilo-akordi](https://www.besedilo-akordi.si) | Countries: SVN | live | unknown, 2 s between requests | - | yes | Checked 2026-12-09. Robots allows public pages and excludes admin. No public collection terms were found on the site index. |
| `lyric_si` | [Lyric.si](https://lyric.si) | Countries: SVN | live | unknown, 2 s between requests | - | yes | Checked 2026-12-09. Robots allows public pages. No public collection terms appeared on the site index or in the sitemap. |
| `dziesmas_online` | [Dziesmas.online](https://dziesmas.online) | Countries: LVA | live | unknown, 2 s between requests | - | yes | Checked 2026-12-09. Robots excludes login and admin. The public site states an educational use purpose. No public collection terms were found in the index or sitemap. |

## Kind: internal

| Id | Name | Serves | Routes | Access | Stored copy | Checked | Notes |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `held_songs` | Songs that a country holds with no year | All countries | held_title | not_applicable | - | yes | A match of the songs that a country holds with no year against the Discogs tracks of their artist. It adds no song. |
| `text_copies` | Table of text copies | All countries | drop_copies | not_applicable | - | yes | A new songs folder without the text copies of a song that has a Discogs link. It adds no song. |
| `confirmed_credit_songs` | Songs of a confirmed dump credit | All countries | drop_confirmed | not_applicable | - | yes | A new songs folder without the confirmed-credit songs that the changed rule refuses (a version or an unreleased take). It adds no song. |
| `old_pipeline` | State of a country in the earlier pipeline | All countries | old_layout | not_applicable | - | yes | A one-time import of the songs that a country already had. Each song keeps its first source. |

## Sources by country

These sources serve every country: `review_workbook`, `held_songs`, `text_copies`, `confirmed_credit_songs`, `old_pipeline`, `genius`, `lrclib`, `lyricstranslate`, `songlyrics`, `azlyrics`, `lyrhub`, `lyricsmy`, `nicolas_bzrd_songs`, `wasabi`. The table lists the other sources. A country that is not in the table has only the sources that serve every country.

| Country | Sources |
| --- | --- |
| AFG | `afghanlyric`, `afghansonglyrics`, `mustext` |
| AGO | `letras` |
| ALB | `eurovision_lyrics_hf` |
| AND | `catorze`, `eurovision_lyrics_hf`, `lacoccinelle`, `musica`, `paroles2chansons`, `parolesnet` |
| ARE | `aama`, `aghanilyrics`, `aghanylyrics`, `altkia`, `fnanen`, `kalimat_anghami`, `lyricsarabic`, `songnu`, `tarab_hf` |
| ARG | `buenamusica`, `letras`, `musica`, `todotango` |
| ARM | `armlyric`, `eurovision_lyrics_hf`, `geniusru`, `tekstpesni`, `textpesenok` |
| ATG | `jahlyrics`, `lyricsaz`, `reggaetranslate`, `socarecords` |
| AUS | `eurovision_lyrics_hf` |
| AUT | `songtexte`, `volksmusikdatenbank` |
| AZE | `akkordlar`, `eurovision_lyrics_hf`, `geniusru`, `gitar`, `tekstpesni`, `textpesenok` |
| BDI | `lacoccinelle`, `musica`, `paroles2chansons`, `parolesnet` |
| BEL | `lacoccinelle`, `musica`, `paroles2chansons`, `parolesnet`, `songteksten` |
| BEN | `lacoccinelle`, `musica`, `paroles2chansons`, `parolesnet` |
| BFA | `lacoccinelle`, `musica`, `paroles2chansons`, `parolesnet` |
| BGD | `bengalisonglyrics4u`, `gitimala`, `tagoreweb` |
| BGR | `akordite`, `bgtekstove`, `eurovision_lyrics_hf`, `pevcheskipodsetnik`, `repertukul`, `textove`, `textovenapesni` |
| BHR | `aama`, `aghanilyrics`, `aghanylyrics`, `altkia`, `fnanen`, `kalimat_anghami`, `lyricsarabic`, `songnu`, `tarab_hf` |
| BHS | `jahlyrics`, `lyricsaz`, `reggaetranslate`, `socarecords` |
| BIH | `cuspajz`, `eurovision_lyrics_hf`, `hitovi`, `pesmarica`, `tekstomanija`, `tekstovi`, `tekstovipesama`, `tekstovipjesama` |
| BLM | `lacoccinelle`, `paroles2chansons`, `parolesnet` |
| BLR | `eurovision_lyrics_hf`, `geniusru`, `ilyrics`, `tekstpesni`, `tekstpesnionline`, `textpesenok` |
| BOL | `buenamusica`, `letras`, `musica` |
| BRA | `letras` |
| BRB | `jahlyrics`, `lyricsaz`, `reggaetranslate`, `socarecords` |
| CAF | `lacoccinelle`, `paroles2chansons`, `parolesnet` |
| CAN | `lacoccinelle`, `musica`, `paroles2chansons`, `parolesnet` |
| CHE | `lacoccinelle`, `musica`, `paroles2chansons`, `parolesnet`, `songtexte` |
| CHL | `buenamusica`, `letras`, `musica` |
| CHN | `appleofmyeye`, `kugeci`, `kugou`, `lidicity`, `lyricsasia`, `mojimlyrics`, `mulanci`, `qqmusic` |
| CIV | `afrikalyrics`, `lacoccinelle`, `lyricsaz`, `musica`, `paroles2chansons`, `parolesnet` |
| CMR | `afrikalyrics`, `lacoccinelle`, `lyricsaz`, `musica`, `paroles2chansons`, `parolesnet` |
| COD | `afrikalyrics`, `lacoccinelle`, `lingala_cd`, `lyricsaz`, `musica`, `ndombolo`, `paroles2chansons`, `parolesnet` |
| COG | `lacoccinelle`, `lingala_cd`, `musica`, `ndombolo`, `paroles2chansons`, `parolesnet` |
| COL | `buenamusica`, `letras`, `musica` |
| COM | `lacoccinelle`, `musica`, `paroles2chansons`, `parolesnet` |
| CPV | `letras` |
| CRI | `buenamusica`, `letras`, `musica` |
| CUB | `buenamusica`, `letras`, `musica` |
| CYP | `eurovision_lyrics_hf`, `stixoi` |
| CZE | `eurovision_lyrics_hf`, `karaoketexty`, `supermusic` |
| DEU | `deutscheslied`, `lieder_net`, `songtexte` |
| DJI | `lacoccinelle`, `paroles2chansons`, `parolesnet` |
| DMA | `jahlyrics`, `lacoccinelle`, `lyricsaz`, `paroles2chansons`, `parolesnet`, `reggaetranslate`, `socarecords` |
| DOM | `buenamusica`, `letras`, `mangulina`, `musica` |
| DZA | `aama`, `aghanilyrics`, `aghanylyrics`, `altkia`, `fnanen`, `kalimat_anghami`, `lacoccinelle`, `lyricsarabic`, `musica`, `paroles2chansons`, `parolesnet`, `songnu`, `tarab_hf` |
| ECU | `buenamusica`, `letras`, `musica` |
| EGY | `aama`, `aghanilyrics`, `aghanylyrics`, `altkia`, `arabiclyrics_net`, `fnanen`, `kalimat_anghami`, `lyricsarabic`, `songnu`, `tarab_hf` |
| ERI | `afrikalyrics`, `tewle` |
| ESP | `buenamusica`, `catorze`, `letras`, `musica` |
| EST | `eurovision_lyrics_hf`, `geniusru`, `tekstpesni`, `textpesenok` |
| ETH | `ethiozeima`, `oromolyrics` |
| FRA | `lacoccinelle`, `musica`, `paroles2chansons`, `parolesnet` |
| GAB | `lacoccinelle`, `paroles2chansons`, `parolesnet` |
| GBR | `cuspajz`, `pesmarica` |
| GEO | `eurovision_lyrics_hf`, `geniusru`, `geolyrics`, `georgianlyrics`, `tekstpesni`, `textpesenok` |
| GHA | `afrikalyrics` |
| GIN | `lacoccinelle`, `musica`, `paroles2chansons`, `parolesnet` |
| GLP | `lacoccinelle`, `musica`, `paroles2chansons`, `parolesnet` |
| GNB | `letras` |
| GNQ | `buenamusica`, `lacoccinelle`, `letras`, `musica`, `paroles2chansons`, `parolesnet` |
| GRC | `local_file`, `stixoi` |
| GRD | `jahlyrics`, `lyricsaz`, `reggaetranslate`, `socarecords` |
| GTM | `buenamusica`, `letras`, `musica` |
| GUF | `lacoccinelle`, `musica`, `paroles2chansons`, `parolesnet` |
| GUY | `jahlyrics`, `lyricsaz`, `reggaetranslate`, `socarecords` |
| HKG | `appleofmyeye`, `kugeci`, `kugou`, `lidicity`, `lyricsasia`, `mojimlyrics`, `mulanci`, `qqmusic` |
| HND | `buenamusica`, `letras`, `musica` |
| HRV | `cuspajz`, `eurovision_lyrics_hf`, `pesmarica`, `tekstomanija`, `tekstovi`, `tekstovipesama`, `tekstovipjesama` |
| HTI | `lacoccinelle`, `musica`, `paroles2chansons`, `parolesnet`, `solfegebohio`, `wikimizik` |
| HUN | `dalszoveg`, `eurovision_lyrics_hf`, `zeneszoveg` |
| IDN | `kapanlagi`, `lirikid` |
| IND | `bengalisonglyrics4u`, `bharatlyrics`, `giitaayan`, `gitimala`, `hindigeetmala`, `tagoreweb`, `tamilcorpus`, `wikisource` |
| IRL | `bellsirishlyrics` |
| IRN | `ganjoor`, `lyric_erfan`, `melovy`, `musicdel`, `mustext`, `navahang`, `ritmahang`, `satext`, `zibamatn` |
| IRQ | `aama`, `aghanilyrics`, `aghanylyrics`, `altkia`, `fnanen`, `kalimat_anghami`, `lyricsarabic`, `songnu`, `tarab_hf` |
| ISL | `eurovision_lyrics_hf`, `glatkistan`, `guitarparty`, `musik_is` |
| ISR | `eurovision_lyrics_hf`, `hebrew_lyrics_hf`, `hebrewsongs`, `hngn`, `joinmyjam`, `jyrics`, `shironet`, `tab4u`, `zemereshet` |
| ITA | `angolotesti`, `infinititesti`, `lyricsmania` |
| JAM | `gutenberg_jamaica`, `jahlyrics`, `lyricsaz`, `mentomusic`, `reggaetranslate`, `socarecords` |
| JOR | `aama`, `aghanilyrics`, `aghanylyrics`, `altkia`, `fnanen`, `kalimat_anghami`, `lyricsarabic`, `songnu`, `tarab_hf` |
| JPN | `utanet`, `utaten` |
| KAZ | `geniusru`, `ilyrics`, `matinder`, `mediastar`, `tekstpesni`, `tekstpesnionline`, `textpesenok`, `uzmatn`, `uztext` |
| KEN | `afrikalyrics`, `bongolyrics`, `kasilyrics` |
| KGZ | `geniusru`, `ilyrics`, `kyrgyzaudio`, `tekstpesni`, `tekstpesnionline`, `textpesenok`, `uzmatn`, `uztext` |
| KNA | `jahlyrics`, `lyricsaz`, `reggaetranslate`, `socarecords` |
| KOR | `bugs`, `genie`, `kpoplyrics`, `lyricscokr` |
| KWT | `aama`, `aghanilyrics`, `aghanylyrics`, `altkia`, `fnanen`, `kalimat_anghami`, `lyricsarabic`, `songnu`, `tarab_hf` |
| LBN | `aama`, `aghanilyrics`, `aghanylyrics`, `altkia`, `arabiclyrics_net`, `fnanen`, `kalimat_anghami`, `lacoccinelle`, `lyricsarabic`, `musica`, `paroles2chansons`, `parolesnet`, `songnu`, `tarab_hf` |
| LBY | `aama`, `aghanilyrics`, `aghanylyrics`, `altkia`, `fnanen`, `kalimat_anghami`, `lyricsarabic`, `songnu`, `tarab_hf` |
| LCA | `jahlyrics`, `lacoccinelle`, `lyricsaz`, `musica`, `paroles2chansons`, `parolesnet`, `reggaetranslate`, `socarecords` |
| LKA | `lankawebsites`, `lyricslk` |
| LTU | `dainutekstai`, `dainuzodziai`, `eurovision_lyrics_hf`, `geniusru`, `songs_lt`, `tekstpesni`, `textpesenok` |
| LUX | `eurovision_lyrics_hf`, `lacoccinelle`, `musica`, `paroles2chansons`, `parolesnet` |
| LVA | `dziesmas_online`, `eurovision_lyrics_hf`, `geniusru`, `tekstpesni`, `textpesenok` |
| MAC | `kugou`, `lyricsasia`, `mojimlyrics`, `mulanci`, `qqmusic` |
| MAF | `lacoccinelle`, `paroles2chansons`, `parolesnet` |
| MAR | `aama`, `aghanilyrics`, `aghanylyrics`, `altkia`, `fnanen`, `kalimat_anghami`, `lacoccinelle`, `lyricsarabic`, `musica`, `paroles2chansons`, `parolesnet`, `songnu`, `tarab_hf` |
| MCO | `eurovision_lyrics_hf`, `lacoccinelle`, `musica`, `paroles2chansons`, `parolesnet` |
| MDA | `eurovision_lyrics_hf`, `geniusru`, `sergiudo`, `tekstpesni`, `textpesenok` |
| MDG | `lacoccinelle`, `musica`, `paroles2chansons`, `parolesnet`, `tononkira` |
| MEX | `buenamusica`, `letras`, `musica` |
| MKD | `cuspajz`, `eurovision_lyrics_hf`, `pesmarica`, `pevcheskipodsetnik`, `tekstomanija`, `tekstovi`, `tekstovipesama`, `tekstovipjesama`, `textovenapesni` |
| MLI | `afrikalyrics`, `lacoccinelle`, `musica`, `paroles2chansons`, `parolesnet` |
| MLT | `eurovision_lyrics_hf` |
| MMR | `musiburma` |
| MNE | `cuspajz`, `eurovision_lyrics_hf`, `hitovi`, `pesmarica`, `tekstomanija`, `tekstovi`, `tekstovipesama`, `tekstovipjesama` |
| MOZ | `letras` |
| MRT | `aama`, `aghanilyrics`, `aghanylyrics`, `altkia`, `fnanen`, `kalimat_anghami`, `lacoccinelle`, `lyricsarabic`, `paroles2chansons`, `parolesnet`, `songnu`, `tarab_hf` |
| MTQ | `lacoccinelle`, `musica`, `paroles2chansons`, `parolesnet` |
| MUS | `lacoccinelle`, `musica`, `paroles2chansons`, `parolesnet` |
| MYS | `kapanlagi`, `mojimlyrics`, `nlb_sg` |
| MYT | `lacoccinelle`, `paroles2chansons`, `parolesnet` |
| NCL | `lacoccinelle`, `musica`, `paroles2chansons`, `parolesnet` |
| NER | `lacoccinelle`, `paroles2chansons`, `parolesnet` |
| NGA | `afrikalyrics`, `ninejalyrics`, `tooxclusive` |
| NIC | `buenamusica`, `letras`, `musica` |
| NLD | `songteksten` |
| NPL | `musiccafenepal`, `nepalilyrics` |
| OMN | `aama`, `aghanilyrics`, `aghanylyrics`, `altkia`, `fnanen`, `kalimat_anghami`, `lyricsarabic`, `songnu`, `tarab_hf` |
| PAN | `buenamusica`, `letras`, `musica` |
| PER | `buenamusica`, `letras`, `musica` |
| PHL | `opmtunes`, `pinoysonghits` |
| POL | `eurovision_lyrics_hf`, `teksciory`, `tekstowo` |
| PRI | `buenamusica`, `letras`, `musica` |
| PRT | `letras` |
| PRY | `buenamusica`, `letras`, `musica` |
| PSE | `aama`, `aghanilyrics`, `aghanylyrics`, `altkia`, `fnanen`, `kalimat_anghami`, `lyricsarabic`, `songnu`, `tarab_hf` |
| PYF | `lacoccinelle`, `musica`, `paroles2chansons`, `parolesnet` |
| QAT | `aama`, `aghanilyrics`, `aghanylyrics`, `altkia`, `fnanen`, `kalimat_anghami`, `lyricsarabic`, `songnu`, `tarab_hf` |
| REU | `lacoccinelle`, `musica`, `paroles2chansons`, `parolesnet` |
| ROU | `eurovision_lyrics_hf`, `versurius` |
| RUS | `geniusru`, `ilyrics`, `tekstpesni`, `tekstpesnionline`, `textpesenok` |
| RWA | `lacoccinelle`, `musica`, `paroles2chansons`, `parolesnet` |
| SAU | `aama`, `aghanilyrics`, `aghanylyrics`, `altkia`, `fnanen`, `kalimat_anghami`, `lyricsarabic`, `songnu`, `tarab_hf` |
| SDN | `aama`, `aghanilyrics`, `aghanylyrics`, `altkia`, `fnanen`, `kalimat_anghami`, `lyricsarabic`, `songnu`, `tarab_hf` |
| SEN | `afrikalyrics`, `lacoccinelle`, `musica`, `paroles2chansons`, `parolesnet` |
| SGP | `mojimlyrics`, `nlb_sg` |
| SLV | `buenamusica`, `letras`, `musica` |
| SMR | `eurovision_lyrics_hf` |
| SPM | `lacoccinelle`, `musica`, `paroles2chansons`, `parolesnet` |
| SRB | `cuspajz`, `eurovision_lyrics_hf`, `pesmarica`, `tekstomanija`, `tekstovi`, `tekstovipesama`, `tekstovipjesama` |
| STP | `letras` |
| SUR | `songteksten` |
| SVK | `eurovision_lyrics_hf`, `karaoketexty`, `supermusic`, `zoznam_hudba` |
| SVN | `besedilo`, `besedilo_akordi`, `cuspajz`, `eurovision_lyrics_hf`, `lyric_si`, `pesmi`, `slolyrics`, `tekstomanija`, `tekstovi`, `tekstovipesama`, `tekstovipjesama` |
| SYC | `lacoccinelle`, `musica`, `paroles2chansons`, `parolesnet` |
| SYR | `aama`, `aghanilyrics`, `aghanylyrics`, `altkia`, `arabiclyrics_net`, `fnanen`, `kalimat_anghami`, `lyricsarabic`, `songnu`, `tarab_hf` |
| TCD | `lacoccinelle`, `paroles2chansons`, `parolesnet` |
| TGO | `lacoccinelle`, `musica`, `paroles2chansons`, `parolesnet` |
| THA | `deungdutjai`, `oldsonghome`, `siamzone` |
| TJK | `geniusru`, `mustext`, `tekstpesni`, `textpesenok`, `uzmatn`, `uztext` |
| TKM | `geniusru`, `tekstpesni`, `textpesenok`, `uzmatn`, `uztext` |
| TLS | `letras` |
| TTO | `jahlyrics`, `lyricsaz`, `reggaetranslate`, `socarecords` |
| TUN | `aama`, `aghanilyrics`, `aghanylyrics`, `altkia`, `fnanen`, `kalimat_anghami`, `lacoccinelle`, `lyricsarabic`, `lyricstn`, `musica`, `paroles2chansons`, `parolesnet`, `songnu`, `tarab_hf` |
| TUR | `alternatifim`, `eurovision_lyrics_hf`, `repertukul`, `sarkisozum`, `turkish_folk_kaggle` |
| TWN | `appleofmyeye`, `kugeci`, `kugou`, `lyricsasia`, `mojimlyrics`, `mulanci`, `pmdb_taipei`, `qqmusic` |
| TZA | `afrikalyrics`, `bongolyrics` |
| UGA | `afrikalyrics`, `howwe` |
| UKR | `eurovision_lyrics_hf`, `geniusru`, `nashe_com_ua`, `pisni_org_ua`, `pisniua`, `tekstpesni`, `textpesenok` |
| URY | `buenamusica`, `hmpu_uy`, `jaimeroos`, `letras`, `musica`, `todotango` |
| USA | `cuspajz`, `pesmarica` |
| UZB | `geniusru`, `pesninet`, `tekstpesni`, `textpesenok`, `uzmatn`, `uztext` |
| VCT | `jahlyrics`, `lyricsaz`, `reggaetranslate`, `socarecords` |
| VEN | `buenamusica`, `letras`, `musica` |
| VNM | `amnhacmiennam`, `hopamchuan`, `hopamviet`, `loibaihat`, `lyricsvn`, `lyricvn`, `nhac_vn`, `nhaccuatui`, `tkaraoke` |
| VUT | `lacoccinelle`, `paroles2chansons`, `parolesnet` |
| WLF | `lacoccinelle`, `paroles2chansons`, `parolesnet` |
| YEM | `aama`, `aghanilyrics`, `aghanylyrics`, `altkia`, `fnanen`, `kalimat_anghami`, `lyricsarabic`, `songnu`, `tarab_hf` |
| ZAF | `kasilyrics` |
| ZMB | `zedlyric` |

## Languages

A working table: the countries where a source in that language is worth a run. It is not a list of official languages.

| Code | Language | Countries |
| --- | --- | --- |
| ar | Arabic | ARE, BHR, DZA, EGY, IRQ, JOR, KWT, LBN, LBY, MAR, MRT, OMN, PSE, QAT, SAU, SDN, SYR, TUN, YEM |
| de | German | AUT, CHE, DEU |
| es | Spanish | ARG, BOL, CHL, COL, CRI, CUB, DOM, ECU, ESP, GNQ, GTM, HND, MEX, NIC, PAN, PER, PRI, PRY, SLV, URY, VEN |
| fr | French | AND, BDI, BEL, BEN, BFA, BLM, CAF, CAN, CHE, CIV, CMR, COD, COG, COM, DJI, DMA, DZA, FRA, GAB, GIN, GLP, GNQ, GUF, HTI, LBN, LCA, LUX, MAF, MAR, MCO, MDG, MLI, MRT, MTQ, MUS, MYT, NCL, NER, PYF, REU, RWA, SEN, SPM, SYC, TCD, TGO, TUN, VUT, WLF |
| nl | Dutch | BEL, NLD, SUR |
| pt | Portuguese | AGO, BRA, CPV, GNB, MOZ, PRT, STP, TLS |
| ru | Russian | BLR, KAZ, KGZ, RUS |
| zh | Chinese | CHN, HKG, MAC, TWN |
