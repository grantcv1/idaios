# Fonts

These are the X11 `misc-fixed` bitmap fonts, unchanged, in their original
PCF form. Their licence file says: "Public domain font. Share and enjoy."

| File | Size | Used for |
|---|---|---|
| `7x13.pcf.gz` | 7 × 13 | the default text font |
| `7x13B.pcf.gz` | 7 × 13 bold | prompts and mode boxes |
| `6x10.pcf.gz` | 6 × 10 | small screens such as the uConsole (1280 × 720) |

They come from Ubuntu's `xfonts-base` package. The DM draws them pixel for
pixel through FreeType, so no conversion is needed. No Apollo font files are
used.
