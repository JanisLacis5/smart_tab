# smart_tab

An opt-in candidate selector for Bash 5.2.21 and its bundled GNU Readline 8.2 on Linux. Tab completes a unique match or extends the common prefix as usual. When the word cannot grow, the first candidate is underlined below the command. Tab and Shift+Tab cycle, Enter accepts the selection, and Escape cancels. Other editing keys act on the original line. Accepting a match is one undo operation.

## Build and use

The build needs GNU make, a GNU C11 compiler, libc and termcap development headers (for instance `libncurses-dev` on Ubuntu), `patch`, `curl`, and tar with xz support. The first build downloads the Bash 5.2.21 original source archive from Ubuntu and checks its pinned SHA-256 before extracting. For an offline build, place the archive at `build/bash_5.2.21.orig.tar.xz` first. [Source archive](https://archive.ubuntu.com/ubuntu/pool/main/b/bash/bash_5.2.21.orig.tar.xz)

```sh
make -j4
./build/release/bash-5.2.21/bash -i
bind 'set smart-tab on'
```

Run the `bind` command inside the project-local shell. For persistent use, launch that executable from your terminal profile and add the following to your own `.bashrc`, substituting the absolute path you use to launch Bash.

```bash
if [[ $BASH == /absolute/path/to/smart_tab/build/release/bash-5.2.21/bash ]]; then
    bind 'set smart-tab on'
fi
```

Disable it in that session with `bind 'set smart-tab off'`. The setting defaults to off. The build writes to `build/` and leaves system installation and startup files under your control. This build uses upstream Bash startup conventions. Source your distribution's programmable completion setup if your usual shell loads it through a distribution-specific system bashrc.

## Integration

1. Readline's Emacs keymap dispatches Tab to `rl_complete()`. It chooses the ordinary `rl_complete_internal()` operation using the previous command and completion settings.
2. Readline finds the word boundaries and quote state. Its generator calls Bash's `rl_attempted_completion_function`, installed as `attempt_shell_completion` in `bashline.c`. Bash handles shell syntax and programmable completion. Readline handles any requested fallback and postprocesses the resulting vector, including duplicate removal and the application's ignore hook.
3. Element zero is the replacement or common prefix. On a stalled ambiguous Tab, `complete.c` transfers ownership of the postprocessed vector and its existing line snapshot to the selector. The selector retains the insertion point, delimiter and quoting context. A pending selection intercepts keys inside normal Readline dispatch, including the existing Escape-prefix keymaps. Cycling only changes an index and the display.
4. Enter calls the same private `insert_match(SINGLE_MATCH)` and `append_to_match()` helpers as `rl_menu_complete()`. Bash's quoting and filename hooks and Readline's append, slash and quote decisions therefore apply to the selected string. Accept, cancel, line teardown, abort recovery and signal cleanup release the vector through one cleanup function. Resize uses Readline's deferred terminal resize path.

Bash's `enable -f` loader resolves builtin descriptors and load/unload entry points. The installed Bash embeds one Readline instance. Its public display hook borrows a vector that the caller frees, and provides neither the insertion context nor an operation to commit an entry. `rl_menu_complete()` generates and owns a separate function-local list and immediately inserts as it cycles. The patch includes `smart_tab.c` in `complete.c` to share private insertion and display helpers without exporting them as a new ABI. The Bash-side one-line fix frees the old name when its command-name stat hook substitutes an executable path, a leak found during testing.

## Display and compatibility

- Targets the default Emacs map with Tab bound to `complete` and Shift+Tab sending Escape, `[`, `Z`. Escape alone uses Readline's key-sequence timeout. Selection temporarily consumes Tab, Shift+Tab, Enter and Escape without installing or replacing bindings.
- Vi mode, keyboard macros, callback mode, custom completion display/redisplay hooks, and terminals lacking the required underline or cursor-motion capabilities use ordinary completion.
- The list uses Readline's basename, multibyte width, column order, color, prefix and file-type routines. It reserves space below the last command row, returns to the editing cursor, and repaints only affected rows when cycling on one page. Large lists honor the normal confirmation threshold. Selection pages follow the highlighted item. Overwide names are clipped to the terminal, and the full candidate is used on acceptance. C0 controls and DEL use caret notation. Invalid or unprintable multibyte characters display as a question mark.
- A terminal needs room for the command and a candidate row. If resizing removes that space the selector dismisses. As with ordinary Readline editing, output written asynchronously by another process can disturb the display.
- The patch is version-specific. The local Bash uses the pinned source tree and does not receive system Bash updates.

## Verification

```sh
make test
make valgrind
make -j4 debug
make mode=debug test
```

Tests drive interactive Bash processes through Python's standard-library PTY interface. A test-only binding records `READLINE_LINE` and `READLINE_POINT` before execution. Tests compare native results against `/bin/bash` (override with `NATIVE_BASH`) and check underline output, key handling, query confirmation, undo, quoting, programmable completion call counts, multiline editing, and resize. Valgrind runs the same interactions with invalid accesses and definite leaks treated as failures. The debug executable is at `build/debug/bash-5.2.21/bash`.
