// ZKT Integration: wide child tables and wide list views for Frappe version 15,
// working the way version 16 does. Version 16 already has these, so this file
// does nothing there.
//
// Child tables: any number of columns, widths in pixels, sticky columns, drag
// to resize in the heading, and a scrollbar when the columns are wider than the form.
// List views: more than 10 columns, drag to resize, pin any column, and a scrollbar.
//
// Widths and pins are kept per user in the user settings of the parent doctype:
// "GridView" for child tables (the same place version 16 uses, so they carry over
// on upgrade) and "zkt_list" for list views.
(() => {
	const VERSION = "2.3.1";
	window.zkt = window.zkt || {};
	zkt.tables_js_version = VERSION;

	const major = () => cint(String(frappe.boot?.versions?.frappe || "15").split(".")[0]);
	const opt = () => (major() >= 16 ? {} : frappe.boot?.zkt_desk?.tables || {});
	const wide_tables = () => cint(opt().wide_tables) === 1;
	const wide_lists = () => cint(opt().wide_lists) === 1 && !frappe.is_mobile();

	// same numbers as version 16
	const LEGACY = { 1: 60, 2: 100, 3: 140, 4: 200, 5: 250, 6: 300, 7: 350, 8: 400, 9: 450, 10: 500, 11: 550, 12: 600 };
	const BY_TYPE = {
		Text: 200, "Small Text": 200, "Long Text": 200, "Text Editor": 240, Check: 60,
		Int: 100, Float: 100, Currency: 110, Percent: 100, Date: 110, Datetime: 160, Time: 100,
	}; // prettier-ignore

	const clamp = (w) => {
		const o = opt();
		const min = cint(o.min_width) || 60;
		const max = Math.max(cint(o.max_width) || 600, min);
		return Math.max(min, Math.min(max, cint(w) || 0));
	};

	// ------------------------------------------------------------------ child tables

	function patch_grid(Grid) {
		if (Grid.__zkt) return;
		Grid.__zkt = true;
		const orig = {};
		["setup_visible_columns", "setup_user_defined_columns", "make_head"].forEach(
			(m) => (orig[m] = Grid[m])
		);

		Grid.zkt_width = function (df) {
			const own = this.zkt_cols?.[df.fieldname];
			return clamp(
				own?.width || LEGACY[df.columns] || BY_TYPE[df.fieldtype] || cint(opt().default_width) || 140
			);
		};

		Grid.zkt_sticky = function (df) {
			return cint(this.zkt_cols?.[df.fieldname]?.sticky) === 1;
		};

		Grid.setup_user_defined_columns = function () {
			if (!wide_tables()) return orig.setup_user_defined_columns.call(this);
			this.zkt_cols = {};
			if (!this.frm) return;
			const saved = frappe.get_user_settings(this.frm.doctype, "GridView")?.[this.doctype];
			if (!saved?.length) return;
			this.user_defined_columns = saved
				.map((row) => {
					const df =
						this.docfields?.find((d) => d.fieldname === row.fieldname) ||
						frappe.meta.get_docfield(this.doctype, row.fieldname);
					if (!df) return null;
					df.in_list_view = 1;
					this.zkt_cols[row.fieldname] = {
						width: cint(row.width) || LEGACY[row.columns] || 0,
						sticky: cint(row.sticky),
					};
					return df;
				})
				.filter(Boolean);
		};

		Grid.setup_visible_columns = function () {
			if (!wide_tables()) return orig.setup_visible_columns.call(this);
			if (this.visible_columns && this.visible_columns.length > 0) return;

			this.user_defined_columns = [];
			this.setup_user_defined_columns();
			const own = this.user_defined_columns.length > 0;
			const fields = own ? this.user_defined_columns : this.editable_fields || this.docfields;
			this.visible_columns = [];

			for (const field of fields || []) {
				const df = own ? field : this.fields_map[field.fieldname];
				if (
					df &&
					!df.hidden &&
					(this.editable_fields || df.in_list_view) &&
					((this.frm && this.frm.get_perm(df.permlevel, "read")) || !this.frm) &&
					!frappe.model.layout_fields.includes(df.fieldtype)
				) {
					if (df.fieldtype == "Link" && !df.formatter && df.parent && frappe.meta.docfield_map[df.parent]) {
						const docfield = frappe.meta.docfield_map[df.parent][df.fieldname];
						if (docfield && docfield.formatter) df.formatter = docfield.formatter;
					}
					this.visible_columns.push([df, this.zkt_width(df)]);
				}
			}
			this.zkt_offsets();
		};

		// left position of each sticky column, after the check box and row number
		Grid.zkt_offsets = function () {
			this.zkt_left = {};
			let sum = 0;
			for (const [df, width] of this.visible_columns || []) {
				if (this.zkt_sticky(df)) {
					this.zkt_left[df.fieldname] = sum;
					sum += width;
				}
			}
		};

		Grid.make_head = function () {
			if (this.prevent_build) return;
			const grid = this;
			const on = wide_tables();
			const $grid = $(this.parent).find(".form-grid");
			$grid.toggleClass("zkt-wide-grid", on);
			if (on) {
				const o = opt();
				$grid.toggleClass("zkt-grid-pin", cint(o.pin_index) === 1);
				$grid.toggleClass("zkt-grid-wrap", cint(o.wrap_text) === 1);
				$grid.toggleClass("zkt-grid-zebra", cint(o.table_zebra) === 1);
			}
			if (Row) return after(orig.make_head.call(this));

			// GridRow is not global: catch its prototype as the first heading row is built,
			// before it draws anything, so even the first table uses the new columns
			const extend = $.extend;
			$.extend = function (target, opts) {
				if (!Row && opts && opts.grid === grid && opts.header_row && target && target !== true) {
					patch_row(Object.getPrototypeOf(target));
				}
				return extend.apply(this, arguments);
			};
			try {
				orig.make_head.call(this);
			} finally {
				$.extend = extend;
			}
			after();

			function after() {
				if (on) grid.zkt_resize();
			}
		};

		Grid.zkt_resize = function () {
			if (!this.wrapper || frappe.is_mobile() || cint(opt().resize) !== 1) return;
			const me = this;
			const ns = this.zkt_ns || (this.zkt_ns = "zkt-grid-" + frappe.utils.get_random(6));
			const dir = frappe.utils.is_rtl() ? -1 : 1;
			this.wrapper.off(`mousedown.${ns}`).on(`mousedown.${ns}`, ".grid-heading-row .zkt-grip", function (e) {
				e.preventDefault();
				e.stopPropagation();
				const $col = $(this).closest(".grid-static-col");
				const fieldname = $col.attr("data-fieldname");
				if (!fieldname) return;
				const x = e.pageX;
				const start = $col.outerWidth();
				$("body").addClass("zkt-resizing");
				$(document)
					.on(`mousemove.${ns}`, (ev) => {
						const w = clamp(start + dir * (ev.pageX - x));
						me.wrapper.find(`.grid-static-col[data-fieldname="${fieldname}"]`).css({ width: `${w}px`, flex: `0 0 ${w}px` });
					})
					.on(`mouseup.${ns}`, (ev) => {
						$(document).off(`mousemove.${ns} mouseup.${ns}`);
						$("body").removeClass("zkt-resizing");
						me.zkt_save_width(fieldname, clamp(start + dir * (ev.pageX - x)));
					});
			});
			// a double click on the grip goes back to the usual width
			this.wrapper.off(`dblclick.${ns}`).on(`dblclick.${ns}`, ".grid-heading-row .zkt-grip", function (e) {
				e.preventDefault();
				e.stopPropagation();
				const fieldname = $(this).closest(".grid-static-col").attr("data-fieldname");
				const df = me.visible_columns.find((c) => c[0].fieldname === fieldname)?.[0];
				if (!df) return;
				me.zkt_cols = me.zkt_cols || {};
				me.zkt_cols[fieldname] = { ...(me.zkt_cols[fieldname] || {}), width: 0 };
				me.zkt_save_width(fieldname, me.zkt_width(df), true);
			});
		};

		Grid.zkt_save_width = function (fieldname, width, redraw) {
			this.zkt_cols = this.zkt_cols || {};
			for (const col of this.visible_columns) {
				if (col[0].fieldname === fieldname) col[1] = width;
			}
			this.zkt_cols[fieldname] = { ...(this.zkt_cols[fieldname] || {}), width };
			this.zkt_offsets();
			const columns = this.visible_columns.map(([df, w]) => ({
				fieldname: df.fieldname,
				width: w,
				sticky: this.zkt_sticky(df) ? 1 : 0,
			}));
			const done = () => (redraw ? this.reset_grid() : this.zkt_place());
			if (!this.frm) return done();
			frappe.model.user_settings
				.save(this.frm.doctype, "GridView", { [this.doctype]: columns })
				.then((r) => {
					frappe.model.user_settings[this.frm.doctype] = r.message || r;
					done();
				});
		};

		// move sticky columns to their new places after a width changed
		Grid.zkt_place = function () {
			for (const [df] of this.visible_columns) {
				if (!this.zkt_sticky(df)) continue;
				this.wrapper
					.find(`.grid-static-col[data-fieldname="${df.fieldname}"]`)
					.css("left", `calc(var(--zg-base) + ${this.zkt_left[df.fieldname] || 0}px)`);
			}
		};
	}

	let Row = null;

	function patch_row(GridRow) {
		Row = GridRow;
		if (GridRow.__zkt) return;
		GridRow.__zkt = true;
		const orig = {};
		[
			"make_column", "make_search_column", "setup_columns_for_dialog", "prepare_wrapper_for_columns",
			"render_selected_columns", "sort_columns", "update_column_width", "validate_columns_width",
			"column_selector_for_dialog", "show_form",
		].forEach((m) => (orig[m] = GridRow[m])); // prettier-ignore

		function size($col, df, width, grid) {
			$col.removeClass(`col-xs-${width}`).addClass("zkt-cell");
			const css = { flex: `1 0 ${width}px`, width: `${width}px`, maxWidth: "none" };
			if (grid.zkt_sticky(df)) {
				$col.addClass("zkt-sticky");
				css.left = `calc(var(--zg-base) + ${grid.zkt_left?.[df.fieldname] || 0}px)`;
			}
			$col.css(css);
		}

		GridRow.make_column = function (df, width, txt, ci) {
			const $col = orig.make_column.call(this, df, width, txt, ci);
			if (!wide_tables()) return $col;
			size($col, df, width, this.grid);
			// the table scrolls by itself now: drop version 15's touch sliding
			$col.off("touchstart touchmove touchend");
			if (this.header_row && df.fieldname && !frappe.is_mobile() && cint(opt().resize) === 1) {
				$('<div class="zkt-grip"></div>')
					.attr("title", __("Drag to change the width, double-click for the usual width"))
					.appendTo($col);
			}
			// lists of choices would be cut off by the scrolling table: show them outside it
			if (["Link", "Dynamic Link", "Autocomplete"].includes(df.fieldtype)) {
				$col.on("focusin", (event) => lift_dropdown($col, event.target));
			}
			return $col;
		};

		GridRow.make_search_column = function (df, width) {
			const $col = orig.make_search_column.call(this, df, width);
			if (wide_tables()) size($col, df, width, this.grid);
			return $col;
		};

		GridRow.show_form = function () {
			if (wide_tables()) this.grid.wrapper?.find(".form-grid").scrollLeft(0);
			return orig.show_form.apply(this, arguments);
		};

		// ---- Configure Columns, as in version 16: width in pixels and sticky

		GridRow.setup_columns_for_dialog = function () {
			if (!wide_tables()) return orig.setup_columns_for_dialog.call(this);
			this.selected_columns_for_grid = this.grid.visible_columns.map(([df, width]) => ({
				fieldname: df.fieldname,
				width,
				sticky: this.grid.zkt_sticky(df) ? 1 : 0,
			}));
		};

		GridRow.prepare_wrapper_for_columns = function () {
			if (!wide_tables()) return orig.prepare_wrapper_for_columns.call(this);
			this.fields_html_wrapper = this.grid_settings_dialog.get_field("fields_html").$wrapper[0];
			this.grid_settings_dialog.$wrapper.addClass("zkt-columns-dialog");
			$(`
				<div class="form-group">
					<div class="zkt-cols-head">
						<span></span>
						<span>${__("Fieldname")}</span>
						<span class="text-right">${__("Column Width")}</span>
						<span class="text-center">${__("Sticky")}</span>
						<span></span>
					</div>
					<div class="control-input-wrapper selected-fields"></div>
					<p class="help-box small text-muted">
						<a class="add-new-fields text-muted">+ ${__("Add / Remove Columns")}</a>
					</p>
				</div>
			`).appendTo(this.fields_html_wrapper);
		};

		GridRow.column_selector_for_dialog = function () {
			if (!wide_tables()) return orig.column_selector_for_dialog.call(this);
			const keep = {};
			(this.selected_columns_for_grid || []).forEach((c) => (keep[c.fieldname] = c));
			orig.column_selector_for_dialog.call(this);
			// columns already chosen keep their width and pin; new ones get the usual width
			const render = this.render_selected_columns;
			this.render_selected_columns = function () {
				delete this.render_selected_columns;
				this.selected_columns_for_grid = this.selected_columns_for_grid.map((c) => {
					if (keep[c.fieldname]) return keep[c.fieldname];
					const df = frappe.meta.get_docfield(this.grid.doctype, c.fieldname) || {};
					return { fieldname: c.fieldname, width: this.grid.zkt_width({ ...df, columns: 0 }), sticky: 0 };
				});
				return render.call(this);
			};
		};

		GridRow.render_selected_columns = function () {
			if (!wide_tables()) return orig.render_selected_columns.call(this);
			const rows = (this.selected_columns_for_grid || [])
				.map((d) => {
					const df = frappe.meta.get_docfield(this.grid.doctype, d.fieldname);
					if (!df) return "";
					const width = clamp(cint(d.width) || LEGACY[d.columns] || this.grid.zkt_width(df));
					d.width = width;
					const label = frappe.utils.escape_html(__(df.label || df.fieldname, null, df.parent));
					return `
					<div class="zkt-cols-row fields_order sortable" data-fieldname="${df.fieldname}">
						<a class="sortable-handle" title="${__("Drag to move")}">${frappe.utils.icon("drag", "xs")}</a>
						<span class="ellipsis" title="${label}">${label}</span>
						<input class="form-control column-width input-xs text-right" type="number"
							min="${clamp(0)}" max="${clamp(99999)}" value="${width}" data-fieldname="${df.fieldname}">
						<input type="checkbox" class="sticky-column" data-fieldname="${df.fieldname}"
							title="${__("Keep this column in view when the table scrolls sideways")}" ${cint(d.sticky) ? "checked" : ""}>
						<a class="text-muted remove-field" data-fieldname="${df.fieldname}" title="${__("Remove")}">
							${frappe.utils.icon("delete", "sm")}
						</a>
					</div>`;
				})
				.join("");
			$(this.fields_html_wrapper).find(".selected-fields").html(rows);
			this.prepare_handler_for_sort();
			this.select_on_focus();
			this.update_column_width();
			this.remove_selected_column();
			$(this.fields_html_wrapper)
				.find(".sticky-column")
				.on("change", (e) => {
					const row = this.selected_columns_for_grid.find((r) => r.fieldname === e.target.dataset.fieldname);
					if (row) row.sticky = e.target.checked ? 1 : 0;
				});
		};

		GridRow.sort_columns = function () {
			if (!wide_tables()) return orig.sort_columns.call(this);
			const by_name = {};
			this.selected_columns_for_grid.forEach((c) => (by_name[c.fieldname] = c));
			this.selected_columns_for_grid = $(this.fields_html_wrapper)
				.find(".fields_order")
				.toArray()
				.map((el) => by_name[el.dataset.fieldname])
				.filter(Boolean);
		};

		GridRow.update_column_width = function () {
			if (!wide_tables()) return orig.update_column_width.call(this);
			$(this.fields_html_wrapper)
				.find(".column-width")
				.on("change", (e) => {
					const width = clamp(e.target.value);
					e.target.value = width;
					const row = this.selected_columns_for_grid.find((r) => r.fieldname === e.target.dataset.fieldname);
					if (row) row.width = width;
				});
		};

		GridRow.validate_columns_width = function () {
			// any number of columns: the table scrolls sideways when they do not fit
			if (!wide_tables()) return orig.validate_columns_width.call(this);
		};
	}

	function lift_dropdown($col, target) {
		const $grid_field = $col.closest(".grid-field");
		const $list = $col.find(".awesomplete > ul:first-of-type");
		if (!$grid_field.length || !$list.length) return;
		let $holder = $list.parent(".zkt-lifted");
		if (!$holder.length) {
			$holder = $(`<div class="awesomplete zkt-lifted"></div>`).appendTo($grid_field);
			$holder.append($list);
		}
		const place = () => {
			const a = target.getBoundingClientRect();
			const b = $grid_field[0].getBoundingClientRect();
			$holder.css({ top: `${a.bottom - b.top}px`, left: `${a.left - b.left}px`, width: `${Math.max(a.width, 250)}px` });
		};
		place();
		$(target).off("input.zkt focus.zkt").on("input.zkt focus.zkt", place);
	}

	function hook_tables() {
		const Control = frappe.ui.form.ControlTable;
		if (!Control || Control.prototype.__zkt) return;
		Control.prototype.__zkt = true;
		const make = Control.prototype.make;
		Control.prototype.make = function () {
			make.apply(this, arguments);
			if (this.grid) patch_grid(Object.getPrototypeOf(this.grid));
		};
	}

	// ------------------------------------------------------------------ list views

	const LIST_BY_TYPE = {
		Check: 80, Int: 110, Float: 120, Currency: 130, Percent: 110, Date: 120, Datetime: 170,
		Time: 100, Rating: 120, Select: 140, Link: 160, Data: 160,
	}; // prettier-ignore

	const PIN = `<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"
		stroke-linecap="round" stroke-linejoin="round"><path d="M12 17v5"/><path d="M9 10.76a2 2 0 0 1-1.11 1.79l-1.78.9A2
		2 0 0 0 5 15.24V16a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1v-.76a2 2 0 0 0-1.11-1.79l-1.78-.9A2 2 0 0 1 15 10.76V7a1 1 0 0 1
		1-1 2 2 0 0 0 0-4H8a2 2 0 0 0 0 4 1 1 0 0 1 1 1z"/></svg>`;

	function list_key(col) {
		return col.type === "Field" ? col.df?.fieldname : col.type;
	}

	function hook_lists() {
		const List = frappe.views.ListView?.prototype;
		if (!List || List.__zkt) return;
		List.__zkt = true;
		const orig = {};
		["setup_columns", "render_header", "render", "get_menu_items"].forEach((m) => (orig[m] = List[m]));

		List.setup_columns = function () {
			const lvs = this.list_view_settings;
			const count = cint(opt().list_columns);
			if (!wide_lists() || !lvs || cint(lvs.total_fields) || !count) return orig.setup_columns.call(this);
			// no number chosen in List Settings: use the site's number instead of the screen's
			this.list_view_settings = { ...lvs, total_fields: count };
			try {
				orig.setup_columns.call(this);
			} finally {
				this.list_view_settings = lvs;
			}
		};

		List.render_header = function () {
			const out = orig.render_header.apply(this, arguments);
			this.zkt_list();
			return out;
		};

		List.render = function () {
			const out = orig.render.apply(this, arguments);
			this.zkt_list();
			return out;
		};

		List.get_menu_items = function () {
			const items = orig.get_menu_items.call(this);
			if (!wide_lists()) return items;
			items.push({
				label: __("Configure Columns"),
				action: () => this.zkt_configure(),
				standard: true,
			});
			items.push({
				label: __("Reset Column Widths"),
				action: () => {
					frappe.model.user_settings.save(this.doctype, "zkt_list", { w: {}, pin: [] }).then(() => {
						this.zkt_saved = null;
						this.zkt_list();
						frappe.show_alert({ message: __("Column widths reset"), indicator: "green" });
					});
				},
				standard: true,
			});
			return items;
		};

		List.zkt_saved_get = function () {
			if (!this.zkt_saved) {
				const s = frappe.get_user_settings(this.doctype, "zkt_list") || {};
				this.zkt_saved = { w: { ...(s.w || {}) }, pin: [...(s.pin || [])] };
			}
			return this.zkt_saved;
		};

		List.zkt_width = function (col) {
			const saved = this.zkt_saved_get().w[list_key(col)];
			if (saved) return Math.max(50, Math.min(1000, cint(saved)));
			if (col.type === "Subject") return 240;
			if (col.type === "Status") return 130;
			if (col.type === "Tag") return 140;
			return LIST_BY_TYPE[col.df?.fieldtype] || 150;
		};

		List.zkt_pinned = function (col) {
			if (col.type === "Subject") return cint(opt().pin_title) === 1;
			return this.zkt_saved_get().pin.includes(list_key(col));
		};

		// one style sheet per list: widths and pins by column position
		List.zkt_list = function () {
			const $frappe_list = this.$frappe_list || this.$result?.closest(".frappe-list");
			if (!this.$result || !this.columns || !$frappe_list?.length) return;
			const on = wide_lists() && this.view_name === "List";
			const id = this.zkt_id || (this.zkt_id = "zkt-wl-" + frappe.utils.get_random(6));
			$frappe_list.toggleClass("zkt-wide-list", on).toggleClass(id, on);
			$frappe_list.toggleClass("zkt-list-zebra", on && cint(opt().list_zebra) === 1);
			let $style = $(`style[data-zkt-list="${id}"]`);
			if (!on) return $style.remove();
			if (!$style.length) $style = $(`<style data-zkt-list="${id}"></style>`).appendTo(document.head);

			let left = 0;
			const rules = this.columns.map((col, i) => {
				const width = this.zkt_width(col);
				const cell = `.${id} .level-left > .list-row-col:nth-child(${i + 1})`;
				if (!this.zkt_pinned(col)) return `${cell}{flex:1 0 ${width}px;width:${width}px;max-width:none;min-width:0}`;
				// a pinned column also covers the 15px gap after it, so nothing shows through
				const rule =
					`${cell}{flex:0 0 ${width + 15}px;width:${width + 15}px;max-width:none;min-width:0;margin-right:0;` +
					`padding-inline-end:15px;position:sticky;left:${left}px;z-index:2;background-color:inherit}`;
				left += width + 15;
				return rule;
			});
			$style.text(rules.join("\n"));
			this.zkt_head();
		};

		List.zkt_head = function () {
			const me = this;
			const $cells = this.$result.find(".list-row-head .list-header-subject > .list-row-col");
			$cells.each(function (i) {
				const col = me.columns[i];
				if (!col || this.querySelector(".zkt-grip")) return;
				this.dataset.zktIndex = i;
				if (cint(opt().list_resize) === 1) {
					$(`<span class="zkt-grip"></span>`)
						.attr("title", __("Drag to change the width, double-click for the usual width"))
						.appendTo(this);
				}
				if (col.type !== "Subject" && col.type !== "Tag") {
					$(`<span class="zkt-pin ${me.zkt_pinned(col) ? "zkt-pinned" : ""}"></span>`)
						.attr("title", me.zkt_pinned(col) ? __("Unpin this column") : __("Keep this column in view"))
						.html(PIN)
						.appendTo(this);
				}
			});

			const $right = this.$result.find(".list-row-head > .level-right").first();
			if ($right.length && !$right.find(".zkt-list-gear").length) {
				$(`<a class="zkt-list-gear" title="${__("Configure Columns")}">${frappe.utils.icon("setting-gear", "sm")}</a>`)
					.prependTo($right)
					.on("click", (e) => {
						e.preventDefault();
						e.stopPropagation();
						this.zkt_configure();
					});
			}

			this.$result.off(".zktlist");
			this.$result.on("mousedown.zktlist", ".list-row-head .zkt-grip", function (e) {
				e.preventDefault();
				e.stopPropagation();
				const cell = this.parentElement;
				const col = me.columns[cint(cell.dataset.zktIndex)];
				const x = e.pageX;
				const start = cell.getBoundingClientRect().width;
				const dir = frappe.utils.is_rtl() ? -1 : 1;
				const width = (ev) => Math.max(50, Math.min(1000, Math.round(start + dir * (ev.pageX - x))));
				$("body").addClass("zkt-resizing");
				$(document)
					.on("mousemove.zktlist", (ev) => {
						me.zkt_saved_get().w[list_key(col)] = width(ev);
						me.zkt_list();
					})
					.on("mouseup.zktlist", (ev) => {
						$(document).off("mousemove.zktlist mouseup.zktlist");
						$("body").removeClass("zkt-resizing");
						me.zkt_saved_get().w[list_key(col)] = width(ev);
						me.zkt_list();
						me.zkt_store();
					});
			});
			this.$result.on("click.zktlist", ".list-row-head .zkt-grip", (e) => e.stopPropagation());
			this.$result.on("dblclick.zktlist", ".list-row-head .zkt-grip", function (e) {
				e.preventDefault();
				e.stopPropagation();
				const col = me.columns[cint(this.parentElement.dataset.zktIndex)];
				delete me.zkt_saved_get().w[list_key(col)];
				me.zkt_list();
				me.zkt_store();
			});
			this.$result.on("click.zktlist", ".list-row-head .zkt-pin", function (e) {
				e.preventDefault();
				e.stopPropagation();
				const col = me.columns[cint(this.parentElement.dataset.zktIndex)];
				const pins = me.zkt_saved_get().pin;
				const key = list_key(col);
				const at = pins.indexOf(key);
				at >= 0 ? pins.splice(at, 1) : pins.push(key);
				this.classList.toggle("zkt-pinned", at < 0);
				this.title = at < 0 ? __("Unpin this column") : __("Keep this column in view");
				me.zkt_list();
				me.zkt_store();
			});
		};

		// Configure Columns for a list, as for tables: a width and a Sticky tick for each column
		List.zkt_configure = function () {
			const saved = this.zkt_saved_get();
			const cols = this.columns.filter((c) => c.type !== "Tag");
			const esc = frappe.utils.escape_html;
			const label = (c) =>
				c.type === "Subject"
					? __(this.meta?.title_field ? frappe.meta.get_label(this.doctype, this.meta.title_field) : "Title")
					: c.type === "Status"
					? __("Status")
					: __(c.df?.label || c.df?.fieldname || "", null, this.doctype);
			const title_pinned = cint(opt().pin_title) === 1;
			const rows = cols
				.map((c) => {
					const key = list_key(c);
					const locked = c.type === "Subject";
					return `<div class="zkt-cols-row" data-key="${esc(key)}">
						<span></span>
						<span class="ellipsis" title="${esc(label(c))}">${esc(label(c))}</span>
						<input class="form-control column-width input-xs text-right" type="number" min="50" max="1000" value="${this.zkt_width(c)}">
						<input type="checkbox" class="sticky-column" ${this.zkt_pinned(c) ? "checked" : ""} ${locked ? "disabled" : ""}
							title="${locked ? (title_pinned ? __("Always kept in view: see Site Colour Settings") : __("Not kept in view: see Site Colour Settings")) : __("Keep this column in view when the list scrolls sideways")}">
						<span></span>
					</div>`;
				})
				.join("");
			const dialog = new frappe.ui.Dialog({
				title: __("Configure Columns"),
				fields: [{ fieldtype: "HTML", fieldname: "cols" }],
				primary_action_label: __("Update"),
				primary_action: () => {
					dialog.$wrapper.find(".zkt-cols-row").each((i, row) => {
						const key = row.dataset.key;
						const col = cols.find((c) => list_key(c) === key);
						const width = Math.max(50, Math.min(1000, cint(row.querySelector(".column-width").value)));
						if (width !== this.zkt_width(col) || saved.w[key]) saved.w[key] = width;
						const pin = row.querySelector(".sticky-column");
						if (!pin.disabled) {
							saved.pin = saved.pin.filter((k) => k !== key);
							if (pin.checked) saved.pin.push(key);
						}
					});
					this.zkt_list();
					this.zkt_store();
					dialog.hide();
				},
				secondary_action_label: __("Reset to default"),
				secondary_action: () => {
					saved.w = {};
					saved.pin = [];
					this.zkt_list();
					this.zkt_store();
					dialog.hide();
				},
			});
			dialog.$wrapper.addClass("zkt-columns-dialog");
			dialog.fields_dict.cols.$wrapper.html(`
				<div class="zkt-cols-head">
					<span></span><span>${__("Column")}</span>
					<span class="text-right">${__("Column Width")}</span>
					<span class="text-center">${__("Sticky")}</span><span></span>
				</div>
				${rows}
				<p class="help-box small text-muted">
					<a class="zkt-list-settings text-muted">+ ${__("Add / Remove Columns")}</a>
				</p>`);
			dialog.$wrapper.find(".zkt-list-settings").on("click", () => {
				dialog.hide();
				this.show_list_settings();
			});
			dialog.show();
		};

		List.zkt_store = function () {
			const s = this.zkt_saved_get();
			frappe.model.user_settings.save(this.doctype, "zkt_list", { w: s.w, pin: s.pin });
		};
	}

	// the list's own scroll needs the header and rows to be one box
	function boot() {
		if (major() >= 16) return;
		hook_tables();
		hook_lists();
	}

	if (frappe.ui?.form?.ControlTable && frappe.views?.ListView) boot();
	else $(document).ready(boot);
})();
