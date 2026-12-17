# Figure standards

Every paper figure follows these rules. The code is in `src/songs/common/plot_style.py`. A test checks that this page and the module agree.

A figure calls `apply_paper_matplotlib(plt)` once, draws with the constants in the module, and saves with `save_figure(fig, folder, name, ...)`. If a figure needs something that this page does not cover, add it to the module and to this page first.

## Output

Each figure is one folder with three files. The folder and the files have the name of the figure, in lower case with underscores, with no date and no version number.

```
exhibits/figures/songs_and_population/
  songs_and_population.png    the image
  songs_and_population.tex    the note, as LaTeX text
  songs_and_population.json   the data that the image shows
```

`save_figure(fig, folder, name, ...)` writes the three files. No figure calls `savefig`, `save_png` or `save_note` itself.

The image is a PNG at 300 dpi (`DPI`), with a white background and a tight bounding box.

The data file lets a person or a language model quote the figure and not run the code again. It has five keys:

| Key | Content |
| --- | --- |
| `figure` | The name of the figure. |
| `note` | The text of the note. |
| `source` | The release and the external sources. |
| `sample` | The keys `countries`, `first_year`, `last_year`, `songs`, `by_exception` and `left_out`. `left_out` maps each reason to the ISO3 codes of the countries left out for it. |
| `values` | Every number that the image shows: the points, lines or bars, the axis labels, and the statistics. |

## Sizes

Sizes are in inches, width then height. Pick one of the four names. Do not type a size by hand.

| Name | Width x height | Use |
| --- | --- | --- |
| `SIZE_STANDARD` | 8.0 x 5.0 | Default. One panel, such as a line chart or a bar chart. |
| `SIZE_LARGE` | 8.5 x 6.0 | One panel with many labels or a long legend. |
| `SIZE_WIDE` | 12.0 x 5.0 | Several panels side by side, or a long time series. |
| `SIZE_TALL` | 7.0 x 8.0 | Many rows, such as one row per topic or per country. |

## Typography

The font is Latin Modern Roman. Math uses Computer Modern. All text is black.

The font lookup never fails. It tries an installed font, then a TeX installation through `kpsewhich`. If it finds neither, it uses STIX and gives one warning. A figure made with the fallback font is for a draft only.

Sizes come from `PAPER_MATPLOTLIB_RCPARAMS`: base 10 pt, title 11 pt in regular weight, axis labels 10 pt, tick labels 9 pt, legend 9 pt. Do not set a font size in a figure. The legend has no frame.

## Numbers

Use `thousands` for counts: 1, 100, 1,000, 10,000. Never use `10^n`, scientific notation, or `k` and `M` suffixes.

Use `percent` for shares. It turns a fraction into a whole percent: 0%, 10%, 100%.

Axes show no offset text.

## Colors

Text, axis lines and ticks are black. The background is white.

Each topic family has one color and one marker. A figure that shows topic families uses these values everywhere, so a family looks the same in every figure.

| Family | Color | Marker | Meaning |
| --- | --- | --- | --- |
| A | `#2a78d6` | `o` | Romantic love, desire and conflict |
| B | `#eb6834` | `s` | Inner life, meaning and mortality |
| C | `#1baf7a` | `^` | Selfhood, agency and aspiration |
| D | `#eda100` | `D` | Society, power and material life |
| E | `#e87ba4` | `v` | Social bonds, community and cultural identity |
| F | `#008300` | `P` | Home, place, nature and everyday life |
| G | `#7a4fa3` | `X` | Pleasure, escape and excess |

Each topic has one shade of its family color (`TOPIC_COLORS`). A figure that shows single topics uses these shades, so a topic looks the same in every figure and its family is visible from the hue. `topic_shades` makes them: the shades are evenly spaced from 40% black to 55% white mixed into the family color (`SHADE_MIX_RANGE`), darkest first in the display order of the family. The table is the result.

| Family | Topic | Label | Color |
| --- | --- | --- | --- |
| A | T01 | Romantic love & devotion | `#194880` |
| A | T02 | Romantic longing & separation | `#215fa9` |
| A | T03 | Heartbreak & separation | `#2976d2` |
| A | T04 | Unrequited & hidden love | `#4e8fdd` |
| A | T05 | Desire & casual relationships | `#77a9e5` |
| A | T06 | Betrayal, conflict & dysfunction | `#9fc2ed` |
| B | T07 | Nostalgia & memory | `#8d3e1f` |
| B | T08 | Loneliness & isolation | `#b24f27` |
| B | T09 | Personal struggle & emotional pain | `#d75f30` |
| B | T10 | Existential reflection & uncertainty | `#ec7343` |
| B | T11 | Death & mortality | `#f08b63` |
| B | T12 | Grief & mourning | `#f3a384` |
| B | T13 | Religious faith & spirituality | `#f6bba4` |
| C | T14 | Resilience & hope | `#106949` |
| C | T15 | Personal identity & self-discovery | `#14855d` |
| C | T16 | Personal freedom & empowerment | `#19a070` |
| C | T17 | Ambition, dreams & aspiration | `#2cb584` |
| C | T18 | Self-confidence & bravado | `#50c299` |
| C | T19 | Artistic expression & creativity | `#74ceae` |
| C | T20 | Rebellion & defiance | `#98dbc3` |
| D | T21 | Social injustice & inequality | `#8e6100` |
| D | T22 | Political dissent & resistance | `#bb7f00` |
| D | T23 | Social criticism & corruption | `#e89e00` |
| D | T24 | War, violence & conflict | `#f0b12b` |
| D | T25 | Poverty & hardship | `#f3c35c` |
| D | T26 | Urban street life & crime | `#f7d58c` |
| E | T28 | Family bonds | `#8b4a62` |
| E | T29 | Friendship & companionship | `#d57196` |
| E | T30 | Community, peace & solidarity | `#ed9ab9` |
| E | T31 | Cultural & national identity | `#f5c4d6` |
| F | T32 | Migration, exile & homesickness | `#004f00` |
| F | T33 | Nature & landscape | `#007800` |
| F | T34 | Everyday life & simple living | `#3ca03c` |
| F | T35 | Environmental concern | `#8cc78c` |
| G | T36 | Partying & celebration | `#492f62` |
| G | T37 | Escapism & fantasy | `#704895` |
| G | T38 | Substance use & addiction | `#9978b8` |
| G | T27 | Wealth, status & fame | `#c3b0d6` |

Each World Bank region has one color (`REGION_COLORS`). Every figure that shows regions uses these colors, so a region looks the same in every figure. Regions differ by color only: every region has the same marker, a circle `o` (`REGION_MARKER`). The key is the value of `region_name` in the country table. A country with no region is left out, and the note names it.

| Region | Color |
| --- | --- |
| East Asia & Pacific | `#1f77b4` |
| Europe & Central Asia | `#ff7f0e` |
| Latin America & Caribbean | `#2ca02c` |
| Middle East & North Africa | `#d62728` |
| North America | `#9467bd` |
| South Asia | `#8c564b` |
| Sub-Saharan Africa | `#e377c2` |

For a plot that is about neither families nor regions, use `CATEGORICAL` in order. It holds six colors: `#2a78d6`, `#eb6834`, `#1baf7a`, `#eda100`, `#e87ba4`, `#008300`. Do not use more than six series in one panel.

A map of a count colors each country on a log scale. The colors run from the smallest to the largest count (`MAP_SCALE`): `#c7e9f1`, `#7fcdbb`, `#41b6c4`, `#2c7fb8`, `#08306b`. A country with no count is gray `#d9d9d9` (`MAP_MISSING`). The borders are white. The country shapes come from the source of the concept `Country shapes` in `resources/data_sources.toml`.

## Markers

Seven colors are hard to tell apart. So the marker is a second code for the family. Always draw the family marker with the family color. Label important points directly on the plot.

A scatter with one point for each country draws every point as a circle in the color of its region. It writes the ISO3 code next to each point, in gray `#8c8c8c` (`POINT_LABEL_COLOR`) at 6 pt (`POINT_LABEL_FONT_SIZE`). These labels are the one text that is not black.

## Axis labels

An axis label is short: the name of the variable, and no more. Write `Log` in front when the axis is in logs: `Log GDP per capita`, `Log population`, `Log songs`. The year, the unit and the source of the variable go in the note.

Do not tilt the text of an axis. An axis label and its tick labels are level, and the label of the y-axis reads from the bottom to the top. The one exception is the row of topic ids under a matrix of topics, which reads from the bottom to the top because 38 ids do not fit side by side.

A figure that shows all the topics, such as a matrix of correlations, shows them in the display order (`TOPIC_DISPLAY_IDS`). Do not sort them in another way.

## Notes

Every figure has a note. The note is not part of the PNG: LaTeX writes it under the image. `save_figure` makes the text with `figure_note` and writes it, with LaTeX escapes, to the `.tex` file of the figure. The paper and the slides read that file with `\input` under `\includegraphics`. Do not draw a note, a title or a source line in a figure, and do not write a note by hand.

The note says, in this order: what the data is (with the year and the unit of each variable), the source, the sample (countries, years, songs, and the songs that entered by exception), and each country that is left out, with the reason. Add more sentences with `more`: the method for the standard errors of a regression, the number of country-years of a panel, or a known gap in the scores.

Every number in a note comes from the data at run time. Never type a count.

A slide has less room than a page. `uv run songs figures to-presentation` writes a short note for slides, `<name>_slide.tex`, beside the copy of each figure. `slide_note` makes it from the data file: the first sentences of the note, the sample, and the number of countries left out for each reason.

## Samples

Every figure states its sample in the same way. Start from every country with songs in the release (`figure_data.countries` or `figure_data.country_years`). Leave rows out with `sample_tiers.split_sample`, which takes the reasons in order and names each country under the first reason that removes it. Take the reasons of the named samples (Total, Core, Extended) from `figure_data.sample_reasons`, then add the reasons of the figure: no region, no value of a variable, too few songs. Count the sample with `figure_data.sample_of`.

Figures that use the same variables use the same countries. The note names the countries left out for each reason. When a reason leaves out more than 50 countries (`LEFT_OUT_NAMES_LIMIT`), the note gives the count and the data file names the countries.

## Legends

A legend is the key of the colors and markers. It has no frame. It is always under the x-axis, outside the plot area, so it never covers data. Draw it with `legend_below(ax)`. Do not call `ax.legend` or `fig.legend` in a figure. Name each entry with the label from `songs.stage_30_topics.topic_ids`, not with a typed copy.

## Ticks

Linear axes have labeled five-unit major ticks when the scale allows.

No axis has minor ticks. An axis has one tick for each number that it shows.

Set a log scale only with `log_axes(ax, x=True, y=True)`. It puts one tick at each number shown, removes the small ticks between them, and writes the numbers with `thousands`. A test fails when other code sets a log scale.
