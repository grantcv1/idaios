# Keyboard maps to print

IdaiOS puts the Apollo's keys on the keyboard you have. Doing that is an extension of Aegis: the
Apollo had keys of its own for these. Each map marks which keys are extensions. They are US Letter,
landscape. `help dm_keys` in IdaiOS lists all the keys, and holding Ctrl or Shift down by itself shows
F1 to F12 on the screen (extension). `help keycard` tells how to have the keypad there too.

## Any keyboard, and the uConsole

[Function-key cards (PDF)](function-key-cards.pdf): paper strips to cut out, one for above F1 to F12 on a
full-size keyboard and two sizes for a ClockworkPi uConsole. Print them at 100%.

![Function-key cards](function-key-cards.png)

## Keychron K0 Max and K1 Max

[Map (PDF)](keychron-k0-k1-max.pdf): the keypad stands on the left, as the Apollo's left-hand keys. It shows
the codes to program, once. `help keypad` says more.

![The Keychron K0 Max and K1 Max](../keychron-map.png)

## Samsung Galaxy Book5 Pro 14"

[Map (PDF)](galaxy-book5-pro-14.pdf): a laptop without a keypad, with IdaiOS inside Windows. F1 to F12, the arrows
and the Ctrl keys should be the same on other laptops. The keys with Fn often differ.

![The Samsung Galaxy Book5 Pro](galaxy-book5-pro-14.png)

## Making one for your keyboard

Each map is drawn by a Python script here, with the legends and key positions in lists near the top. The
scripts need Node with Playwright (Chromium), and the Inter font.
