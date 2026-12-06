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

## Markers

Seven colors are hard to tell apart. So the marker is a second code for the family. Always draw the family marker with the family color. Label important points directly on the plot.

A scatter with one point for each country draws every point as a circle in the color of its region. It writes the ISO3 code next to each point, in gray `#8c8c8c` (`POINT_LABEL_COLOR`) at 6 pt (`POINT_LABEL_FONT_SIZE`). These labels are the one text that is not black.

## Axis labels

An axis label is short: the name of the variable, and no more. Write `Log` in front when the axis is in logs: `Log GDP per capita`, `Log population`, `Log songs`. The year, the unit and the source of the variable go in the note.

## Notes

Every figure has a note. The note is not part of the PNG: LaTeX writes it under the image. Make the text with `figure_note`, and write it with `save_note(path, note)`, where `path` is the path of the PNG. `save_note` writes the text, with LaTeX escapes, to a file with the same name and the suffix `.tex`. The paper and the slides read that file with `\input` under `\includegraphics`. Do not draw a note, a title or a source line in a figure, and do not write a note by hand.

The note says, in this order: what the data is (with the year and the unit of each variable), the source, the sample (countries, years, songs, and the songs that entered by exception), and each country that is left out, with the reason. Add more sentences with `more`: the method for the standard errors of a regression, or a known gap in the scores.

Every number in a note comes from the data at run time. Never type a count.

## Legends

A legend is the key of the colors and markers. It has no frame. It is always under the x-axis, outside the plot area, so it never covers data. Draw it with `legend_below(ax)`. Do not call `ax.legend` or `fig.legend` in a figure. Name each entry with the label from `songs.stage_30_topics.topic_ids`, not with a typed copy.

## Ticks

Linear axes have labeled five-unit major ticks when the scale allows.

Event-time plots label every five years, with unlabeled yearly minor ticks.

Log axes tick at powers of ten only.
