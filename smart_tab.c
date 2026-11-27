/* SPDX-License-Identifier: GPL-3.0-or-later */
/* Included by complete.c so candidate insertion stays private to Readline. */

int _rl_smart_tab;

static struct {
	char **matches;		/* Owns the postprocessed vector, including its LCD. */
	char *line;
	int start, point, delimiter, found_quote, count, index;
	char quote, completion_quote;
	int width, prefix_bytes, rows_drawn;
} selection;

static void capability(const char *s)
{
	tputs(s, 1, _rl_output_character_function);
}

static void draw_row(int row, int rows, int columns, int cell)
{
	int col;

	for (col = 0; col < columns; col++) {
		int n = _rl_print_completions_horizontally ?
			row * columns + col : col * rows + row;
		char *match;
		int width;

		if (n >= selection.count)
			break;
		match = selection.matches[n + 1];
		smart_underline = n == selection.index;
		smart_print_limit = _rl_screenwidth - col * cell - 2;
		width = print_filename(printable_part(match), match, selection.prefix_bytes);
		smart_print_limit = -1;
		smart_underline = 0;
		if (n == selection.index)
			capability(rl_get_termcap("ue"));
		if (col + 1 < columns) {
			while (width++ < cell)
				putc(' ', rl_outstream);
		}
	}
}

/* All motion is relative to Readline's cursor. Newlines reserve screen
 * space on first display, even when the prompt is on the bottom row. */
static void selection_draw(int erase, int previous)
{
	int row, i, distance = 0;
	int cursor_col = _rl_screen_cursor_column();
	int cols = complete_get_screenwidth();
	int cell = selection.width + 2;
	int columns, rows, page, height, visible, old_row = -1, new_row;

	if (cols < 3 || cols > _rl_screenwidth)
		cols = _rl_screenwidth;
	columns = (cols - 1) / cell;
	if (columns < 1)
		columns = 1;
	rows = 1 + (selection.count - 1) / columns;
	height = _rl_screenheight - _rl_vis_botlin - 1;
	if (height < 1 || cols < 3)
		return;
	row = _rl_print_completions_horizontally ? selection.index / columns :
		selection.index % rows;
	new_row = row;
	page = row / height * height;
	if (previous >= 0) {
		old_row = _rl_print_completions_horizontally ? previous / columns : previous % rows;
		if (old_row / height != row / height)
			old_row = -1;
	}
	visible = rows - page < height ? rows - page : height;
	if (erase)
		visible = 0;
	if (!visible && !selection.rows_drawn)
		return;

	for (i = _rl_last_v_pos; i < _rl_vis_botlin; i++) {
		rl_crlf();
		distance++;
	}
	for (row = 0; row < visible || row < selection.rows_drawn; row++) {
		rl_crlf();
		distance++;
		if (old_row >= 0 && page + row != old_row && page + row != new_row)
			continue;
		if (row < visible)
			draw_row(page + row, rows, columns, cell);
		capability(_rl_term_clreol);
	}
	selection.rows_drawn = visible;
	while (distance--)
		capability(_rl_term_up);
	_rl_cr();
	for (i = 0; i < cursor_col; i++)
		capability(_rl_term_forward_char);
	fflush(rl_outstream);
}

void _rl_smart_cancel(void)
{
	if (!selection.matches)
		return;
	selection_draw(1, -1);
	_rl_free_match_list(selection.matches);
	xfree(selection.line);
	memset(&selection, 0, sizeof(selection));
	RL_UNSETSTATE(RL_STATE_COMPLETING);
	_rl_reset_completion_state();
	rl_last_func = NULL;
}

void _rl_smart_resize(int redraw)
{
	if (!selection.matches || !selection.rows_drawn)
		return;
	/* Readline has cleared the command and moved to its first row.
	 * Reflow invalidates the old row count, so erase to screen end. */
	if (!redraw) {
		capability(rl_get_termcap("cd"));
		return;
	}
	selection.rows_drawn = 0;
	if (_rl_vis_botlin + 1 >= _rl_screenheight || _rl_screenwidth < 3) {
		_rl_smart_cancel();
		return;
	}
	selection_draw(0, -1);
}

static int selection_available(void)
{
	return _rl_smart_tab && rl_executing_key == TAB &&
		_rl_keymap == emacs_standard_keymap && _rl_executing_func == rl_complete &&
		!RL_ISSTATE(RL_STATE_CALLBACK | RL_STATE_MACRODEF | RL_STATE_MACROINPUT) &&
		_rl_echoing_p && !rl_completion_display_matches_hook &&
		!CUSTOM_REDISPLAY_FUNC() && _rl_term_up && _rl_term_forward_char &&
		_rl_term_clreol && _rl_term_cr && rl_get_termcap("cd") && rl_get_termcap("us") &&
		rl_get_termcap("ue") && _rl_screenwidth >= 3 &&
		_rl_vis_botlin + 1 < _rl_screenheight;
}

static void selection_start(char **matches, char *line, int start, int delimiter,
			    char quote)
{
	selection.matches = matches;
	selection.line = line;
	selection.start = start;
	selection.point = rl_point;
	selection.delimiter = delimiter;
	selection.quote = quote;
	selection.found_quote = rl_completion_found_quote;
	selection.completion_quote = rl_completion_quote_character;

	while (matches[selection.count + 1]) {
		char *match = matches[++selection.count];
		int width = fnwidth(printable_part(match));

		if (width > selection.width)
			selection.width = width;
	}
	selection.prefix_bytes = display_prefix(matches, &selection.width);
	if (!rl_ignore_completion_duplicates && rl_sort_completion_matches)
		qsort(matches + 1, selection.count, sizeof(*matches),
		      (QSFUNC *)_rl_qsort_string_compare);

	if (rl_completion_query_items > 0 && selection.count >= rl_completion_query_items) {
		int yes;

		_rl_move_vert(_rl_vis_botlin);
		rl_crlf();
		fprintf(rl_outstream, "Display all %d possibilities? (y or n)", selection.count);
		fflush(rl_outstream);
		yes = get_y_or_n(0);
		rl_crlf();
		rl_forced_update_display();
		if (!yes || !selection.matches || !selection_available()) {
			_rl_smart_cancel();
			return;
		}
	}
	selection_draw(0, -1);
}

/* Let the normal dispatcher traverse ESC and CSI keymaps. Every other
 * sequence falls through with its already-read prefix intact. */
int _rl_smart_key(int key, Keymap map)
{
	int length = rl_key_sequence_length;
	int backwards;

	if (!selection.matches)
		return 0;
	backwards = length == 2 && !memcmp(rl_executing_keyseq, "\033[", 2) && key == 'Z';
	if (selection.point != rl_point || strcmp(selection.line, rl_line_buffer)) {
		_rl_smart_cancel();
		return 0;
	}
	if (length == 0 && key == ESC && map[key].type == ISKMAP) {
		if (!_rl_pushed_input_available() &&
		    !_rl_input_queued(_rl_keyseq_timeout > 0 ? _rl_keyseq_timeout * 1000 : 0)) {
			_rl_smart_cancel();
			return 1;
		}
		return 0;
	}
	if (length == 1 && rl_executing_keyseq[0] == ESC && key == '[' &&
	    map[key].type == ISKMAP)
		return 0;
	if ((!length && key == TAB) || backwards) {
		int previous = selection.index;

		if (backwards)
			selection.index = selection.index ? selection.index - 1 : selection.count - 1;
		else
			selection.index = (selection.index + 1) % selection.count;
		selection_draw(0, previous);
		return 1;
	}
	if (!length && (key == RETURN || key == NEWLINE)) {
		char *match = selection.matches[selection.index + 1];
		int changed;
		char quote = selection.quote;

		rl_completion_found_quote = selection.found_quote;
		rl_completion_quote_character = selection.completion_quote;
		selection.line[selection.point] = '\0';
		changed = compare_match(selection.line + selection.start, match);
		rl_begin_undo_group();
		insert_match(match, selection.start, SINGLE_MATCH, &quote);
		append_to_match(match, selection.delimiter, quote, changed);
		rl_end_undo_group();
		_rl_smart_cancel();
		return 1;
	}
	_rl_smart_cancel();
	return 0;
}
