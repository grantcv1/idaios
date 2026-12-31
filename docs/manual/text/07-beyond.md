# Going Beyond Aegis {.chapter}

Forty years have passed since Aegis, and there are things you want from a computer today that no Apollo could do. This chapter describes how IdaiOS fits them in. Except for the statistics display at the end, **everything in this chapter is an extension of Aegis.**

## Using a Web Browser {.ext}

The Display Manager shows text. A web browser needs the whole screen to draw on, so it **borrows** it. x{} Some large programs on the Apollo worked this way. i{web browser} i{borrowed screen} i{BORROW command}

```
$ «firefox wikipedia.org»
```

The browser fills the screen, and you use it as you would anywhere. Your shells and pads go on behind it.

* **CTRL/E** brings you back to IdaiOS. The browser goes on running. i{CTRL/E}
* The window you started it from now has the prompt `Firefox>`. Press k{RETURN} there to go to the browser again.
* Type an address at that prompt to open it, `scale 1.5` to make the pages larger, or `quit` to end the browser.
* Text you copy in the browser can be pasted in a pad, and the other way round. See Chapter 3.

Other desktop programs work the same way. If the shell doesn't know that a program needs the screen, say so: `borrow` *program*. One program at a time can borrow it.

The browser needs a few extra Linux packages. If they weren't put in when the node was set up, run the installer again with the option `--apps`. See Appendix A.

## Asking a Question {.ext}

ASK puts your question to a **language model**, a program that can read and write ordinary English. x{} The one it uses is Claude, made by Anthropic. i{ASK command} i{language model} i{Claude}

```
$ «ask how do I rename all my .txt files?»
```

You get one answer, and then the `$` prompt again.

If the line ends in a question mark, you can leave ASK out: x{} i{question mark!at the end of a line} i{ASK command!leaving it out}

```
$ «what's a pad?»
```

A question mark is also a wildcard, so commands come first. `ld notes?` lists files, as it always did. A line goes to ASK only if it could not have worked as a command. If your question begins with the name of a command, such as *find* or *date*, type ASK in front of it. `help ask` has the exact rule.

You can also send it something to read:

```
$ «catf build.log | ask what went wrong here?»
```

ASK by itself begins a conversation. The prompt changes to `Claude>`, and you type one question after another until you type `quit`. The conversation is kept as a file in `~/user_data/ask/chats`, and `ask -resume` goes on with it.

It knows this system. It can read the help pages, look at files on any node, and run commands. What only looks at things, it does at once. Before it does anything else, it shows you the command and waits for your `y`.

Before ASK can use Claude, you need an **API key** from Anthropic, which is something you pay for as you use it. `help ask` has the steps. Then give it to the node: i{API key}

```
$ «ask -key»
```

Without a key, ASK uses a model on one of your own nodes, if there is one. The next section is about that.

> **NOTE:** Your question, and everything the model reads in order to answer it, leaves your network and goes to Anthropic over the internet. ASK asks you before it opens files that usually hold passwords or keys.

If you use Claude Code or another program that works with MCP, the Model Context Protocol, it can use your nodes through the same tools and under the same rules. See `help mcp`. i{MCP}

### A Model on Your Own Node {.ext}

ASK can also use a model that runs on one of your nodes, such as an NVIDIA Jetson. x{} Nothing you ask it leaves your network, and it costs nothing to use. Any node can ask: i{ASK command!with a local model} i{local model}

```
$ «ask -model local which command deletes a file?»
```

A program named **Ollama** keeps the model and runs it. The model is Granite 4.1, made by IBM, unless you choose another. `help local` has the steps to set it up. `ask -local` lists the models your nodes have, and `ask -default local` makes yours the usual one even if you have a key for Claude. i{Ollama}

A model that fits on a small node knows less than Claude and is wrong more often. IdaiOS helps it in two ways. It finds the help pages that fit your question and sends them along, because the model has never heard of IdaiOS. And it lets the model look but not touch: when something is to be changed, you get the command to type. Read it before you type it.

## Going to the Linux Desktop {.ext}

If the node also has a Linux desktop, one command puts IdaiOS aside and takes you there: x{} i{ASIDE command} i{DESKTOP command}

```
Command: «aside»
```

IdaiOS closes, and the desktop's log-in screen comes up. To come back, open the IdaiOS icon among the desktop's programs. Only one of the two runs at a time. When you turn the node on, it always starts in IdaiOS. The command's first name, `desktop`, works too.

## Joining a Wi-Fi Network {.ext}

WIFI lists the networks that it can hear, the strongest first. x{} Type the number of the one you want, and the password if there is one. The node remembers it. i{WIFI command} i{Wi-Fi}

```
$ «wifi»
```

## Connecting a Bluetooth Device {.ext}

Put the keyboard, mouse or other device in pairing mode, and type: x{} i{BLUETOOTH command} i{Bluetooth}

```
$ «bluetooth»
```

After ten seconds you see a list. Type the number of the device. If a keyboard has to prove itself, a code appears on the screen: type the code on *that* keyboard, and press its Enter key. From then on the device connects by itself.

If one doesn't come back after a restart, press a key on it to wake it, and type `bluetooth -l`. The list says what is wrong and Appendix E says what to do.

## Watching the Node Work

DSPST, for DISPLAY_PROCESS_STATUS, *was* a command of Aegis. It shows as bar charts what your node is doing: which processes use the processor, and how much goes to and from the disks and the network. i{DSPST command} i{statistics display}

```
$ «dspst»
```

!fig(dspst | The Statistics Display and the Clock | f_dspst.png | 4.8in)

"Null Process" is the time that nobody wanted, so a long bar there means a node with little to do. Press k{EXIT} to end the display. To watch another node, add `-n` and its name. In a window of its own (`cp dspst` on the DM line x{}), you can leave it running, or make it an icon.

CLOCK x{} puts a small clock on the screen. `wc clock` takes it away. i{CLOCK command}

## Using the Calculator {.ext}

CALC opens a pocket calculator. i{CALC command} i{calculator} Click its keys, or type the sum and press k{RETURN}. The keys of a numeric keypad type numbers here.

```
Command: «calc»
```

!fig(calc | The Calculator | f_calc.png | 1.7in)

Multiplying and dividing come before adding and subtracting, so `3+4*5` is 23. Functions work on the number shown: type `30` and then `s` for its sine. `help calc` lists the letters. INV turns the next key around, so that INV and sin give the arcsine.

k{COPY} takes the number shown, and k{PASTE} brings one, or a whole sum, from a pad. k{UNDO} takes back one key at a time. k{EXIT} closes the calculator. For other number bases, and for sums in scripts, use DCALC.

!ext

* All of this chapter, except the DSPST command itself.
* In DSPST, a window of its own (CP DSPST) and the picture on its icon. The last group of bars has different rows from the Aegis display, because Linux counts different things.
* CTRL/E, and k{RETURN} at the program's prompt, follow the programs of Mentor Graphics as somebody who used them remembers. They are not in the 1987 manuals.
