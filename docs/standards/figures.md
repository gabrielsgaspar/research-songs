# Figure standards

Every paper figure follows these rules. The code is in `src/songs/common/plot_style.py`. A test checks that this page and the module agree.

A figure calls `apply_paper_matplotlib(plt)` once, draws with the constants in the module, and saves with `save_png(fig, path)`. If a figure needs something that this page does not cover, add it to the module and to this page first.

## Output

Figures are PNG only, at 300 dpi (`DPI`), with a white background and a tight bounding box. `save_png` does this. It creates the parent folder. It raises `ValueError` for any suffix other than `.png`. No figure calls `savefig` itself.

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

Each World Bank region has one color and one marker (`REGION_COLORS`, `REGION_MARKERS`). A figure that shows many countries, such as a scatter with one point for each country, uses these values. The key is the value of `region_name` in the country table. A country with no region is left out, and the note names it.

| Region | Color | Marker |
| --- | --- | --- |
| East Asia & Pacific | `#1f77b4` | `o` |
| Europe & Central Asia | `#ff7f0e` | `s` |
| Latin America & Caribbean | `#2ca02c` | `^` |
| Middle East & North Africa | `#d62728` | `D` |
| North America | `#9467bd` | `v` |
| South Asia | `#8c564b` | `P` |
| Sub-Saharan Africa | `#e377c2` | `X` |

For a plot that is about neither families nor regions, use `CATEGORICAL` in order. It holds six colors: `#2a78d6`, `#eb6834`, `#1baf7a`, `#eda100`, `#e87ba4`, `#008300`. Do not use more than six series in one panel.

## Markers

Seven colors are hard to tell apart. So the marker is a second code for the family. Always draw the family marker with the family color. Label important points directly on the plot.

A scatter with one point for each country draws the region marker with the region color. It writes the ISO3 code next to each point, in gray `#8c8c8c` (`POINT_LABEL_COLOR`) at 6 pt (`POINT_LABEL_FONT_SIZE`). These labels are the one text that is not black.

## Notes

Every figure has a note under the plot. Make the text with `figure_note` and draw it with `add_note(fig, note)` before you save. Do not write a note by hand.

The note says, in this order: what the data is, the source, the sample (countries, years, songs, and the songs that entered by exception), and each country that is left out, with the reason. Add more sentences with `more`: the method for the standard errors of a regression, or a known gap in the scores.

Every number in a note comes from the data at run time. Never type a count. The note is 8 pt (`NOTE_FONT_SIZE`).

## Legends

A legend has no frame. Put it inside the plot area where there is space, or below the plot. Never let it cover data. Name each entry with the label from `songs.stage_30_topics.topic_ids`, not with a typed copy.

## Ticks

Linear axes have labeled five-unit major ticks when the scale allows.

Event-time plots label every five years, with unlabeled yearly minor ticks.

Log axes tick at powers of ten only.
