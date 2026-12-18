// ZKT Integration - the version 16 sidebar for version 15.
//
// Style "rail": a 57px rail with an icon for each workspace, and beside it a panel with the
// menu of the workspace you are in. Collapsing leaves the rail.
// Style "list": one panel with every workspace by name. Collapsing leaves a strip of icons.
//
// Search, notifications, help and the user menu are version 15's own elements, moved here from
// the top bar, so they keep working exactly as they did. On phones they stay in the top bar and
// the sidebar is a drawer.

(function () {
	if (!window.frappe || !window.$) return;

	const STATE = "zkt_sidebar:state"; // open | collapsed
	const FOLDS = "zkt_sidebar:folds";
	const MODULE = "zkt_sidebar:module";
	const PHONE = window.matchMedia("(max-width: 991.98px)");
	const METHOD = "zkt_integration.sidebar.items";
	const VERSION = "2.3.1"; // compared with the server's by the Setup Check in Site Colour Settings

	const store = {
		get(key, fallback) {
			try {
				return JSON.parse(localStorage.getItem(key)) ?? fallback;
			} catch {
				return fallback;
			}
		},
		set(key, value) {
			try {
				localStorage.setItem(key, JSON.stringify(value));
			} catch {
				// full or blocked: the choice just isn't remembered
			}
		},
	};
	const esc = (text) => frappe.utils.escape_html(String(text ?? ""));
	const el = (html) => {
		const t = document.createElement("template");
		t.innerHTML = html.trim();
		return t.content.firstElementChild;
	};
	const icon = (name) => `<svg class="zs-svg" aria-hidden="true"><use href="#zkt-${name}"></use></svg>`;

	// version 15 icon name -> the version 16 style icon
	const ICONS = {
		accounting: "landmark", assets: "building-2", buying: "shopping-cart", crm: "handshake", sell: "store", retail: "store",
		stock: "package", project: "folder-kanban", "project-1": "folder-kanban", "project-2": "folder-kanban", projects: "folder-kanban",
		support: "headset", quality: "badge-check", "quality-3": "badge-check", organization: "factory", users: "users", website: "globe",
		tool: "wrench", setting: "settings", "setting-gear": "settings", integration: "plug", "getting-started": "house",
		"arrow-left": "arrow-left", "arrow-right": "arrow-right", file: "file", "image-view": "image", hr: "id-card", education: "graduation-cap",
		agriculture: "sprout", healthcare: "heart-pulse", "non-profit": "heart-handshake", loan: "hand-coins", "money-coins-1": "banknote",
		expenses: "receipt", income: "banknote", liabilities: "scale", equity: "chart-pie", customization: "palette", customer: "contact",
		"folder-normal": "folder", "folder-open": "folder", projects_: "folder", dashboard: "gauge", chart: "chart-line", calendar: "calendar",
		mail: "mail", printer: "printer", workflow: "workflow", permission: "shield", lock: "lock", map: "map-pin", list: "list", table: "table",
		message: "message-square", card: "credit-card", star: "star", tag: "tag",
	};
	const BY_TITLE = { Build: "hammer", "ZKT Integration": "fingerprint", Home: "house" };
	// words in a card's name -> icon of the group
	const GROUPS = [
		[/report|analytic|statement/i, "table"], [/setting|setup|configur/i, "settings"], [/master|data/i, "database"],
		[/\brole/i, "shield"], [/^user$/i, "user"], [/permission|security/i, "lock"], [/user|employee|customer|contact|supplier|lead/i, "users"], [/log|history|audit/i, "scroll-text"],
		[/email|newsletter|notification/i, "mail"], [/print/i, "printer"], [/script|developer|code/i, "code"], [/automation|workflow/i, "workflow"],
		[/attendance|shift|time|leave/i, "clock"], [/invoice|payment|billing|ledger|account/i, "receipt"], [/tax|bank/i, "landmark"],
		[/item|stock|warehouse|serial|batch/i, "package"], [/order|purchase|buying/i, "shopping-cart"], [/delivery|shipment|transport/i, "truck"],
		[/website|web|portal/i, "globe"], [/custom|theme|view/i, "palette"], [/module|package|plugin|extension/i, "puzzle"],
		[/key|auth|token|credential/i, "key-round"], [/language|translation/i, "languages"], [/desk|page/i, "app-window"], [/calendar|event|holiday/i, "calendar"], [/project|task|todo/i, "folder-kanban"], [/dashboard|chart/i, "gauge"],
	];
	const BY_TYPE = { DocType: "file-text", Report: "table", Page: "app-window", Dashboard: "gauge", URL: "link" };

	class Sidebar {
		constructor(options, pages) {
			this.opt = options;
			this.rail = options.style === "rail";
			this.folds = store.get(FOLDS, {});
			this.state = store.get(STATE, options.start);
			if (!["open", "collapsed"].includes(this.state)) this.state = "open"; // "hidden" was removed in 2.1
			this.menus = new Map(); // workspace name -> its items, or the promise of them

			this.make();
			this.move_top_bar_items();
			this.bind();
			this.set_pages(pages);
			this.apply();
		}

		// ------------------------------------------------------------ markup

		make() {
			const name = this.opt.title || frappe.boot.sysdefaults?.company || frappe.boot.sitename || "";
			const logo = `<img src="${esc(this.opt.logo || frappe.boot.app_logo_url)}" alt="">`;
			const me = frappe.user_info?.(frappe.session.user) || {};

			this.shell = el(`
				<div class="zs-shell" id="zkt-sidebar">
					${this.rail ? `<div class="zs-rail" role="navigation" aria-label="${esc(__("Workspaces"))}">
						<a class="zs-logo" href="/app" aria-label="${esc(name || __("Home"))}" data-tip="${esc(name || __("Home"))}">${logo}</a>
						<div class="zs-tools"></div>
						<div class="zs-tiles"></div>
						<div class="zs-user"></div>
					</div>` : ""}
					<aside class="zs-panel">
						<button type="button" class="zs-head" aria-haspopup="menu" aria-expanded="false">
							${this.rail ? "" : `<span class="zs-mark">${logo}</span>`}
							<span class="zs-title">${esc(this.rail ? "" : name)}</span>
							<span class="zs-down">${icon("chevron-down")}</span>
						</button>
						${this.rail ? "" : `<div class="zs-tools"></div>`}
						<nav class="zs-nav" aria-label="${esc(this.rail ? __("Menu") : __("Workspaces"))}"></nav>
						${this.opt.footer ? `<div class="zs-footer" title="${esc(this.opt.footer)}">${esc(this.opt.footer)}</div>` : ""}
						${this.rail ? "" : `<div class="zs-user"></div>`}
					</aside>
					<div class="zs-edge" aria-hidden="true"></div>
					<button type="button" class="zs-arrow">${icon("chevron-left")}</button>
				</div>`);
			const q = (s) => this.shell.querySelector(s);
			[this.panel, this.nav, this.head, this.title, this.tiles, this.tools, this.user, this.arrow] = [
				".zs-panel", ".zs-nav", ".zs-head", ".zs-title", ".zs-tiles", ".zs-tools", ".zs-user", ".zs-arrow",
			].map(q);

			this.search_btn = el(`<button type="button" class="zs-tool" aria-label="${esc(__("Search"))}" data-tip="${esc(__("Search"))} (Ctrl+K)">
				${icon("search")}<span class="zs-text">${esc(__("Search"))}</span><kbd class="zs-kbd">Ctrl K</kbd></button>`);
			this.palette = el(`<div class="zs-search" role="dialog" aria-label="${esc(__("Search"))}"><div class="zs-search-box">
				<div class="zs-search-slot"></div>
				<div class="zs-search-foot"><kbd>↑</kbd><kbd>↓</kbd> ${esc(__("to navigate"))} <kbd>↵</kbd> ${esc(__("to select"))} <kbd>Esc</kbd> ${esc(__("to close"))}</div>
			</div></div>`);
			this.menu = el(`<div class="zs-menu" role="menu" hidden></div>`);
			this.tip = el(`<div class="zs-tip" role="tooltip" hidden></div>`);
			this.backdrop = el(`<div class="zs-backdrop"></div>`);
			this.notice = el(`<div class="zs-notice"></div>`);
			this.opener = el(`<button type="button" class="zs-opener" aria-controls="zkt-sidebar">${icon("panel-left")}</button>`);
			this.me = { name: me.fullname || frappe.session.user_fullname || "", email: frappe.session.user_email || frappe.session.user };

			const cls = document.body.classList;
			cls.add("zs-on", this.rail ? "zs-railed" : "zs-listed");
			cls.toggle("zs-bare", !this.opt.top_bar);
			cls.toggle("zs-form-right", !!this.opt.form_right);
			const slug = (t) => String(t || "Normal").toLowerCase().split(" ")[0];
			cls.add(`zs-space-${slug(this.opt.spacing)}`, `zs-icons-${slug(this.opt.icon_size)}`, `zs-text-${slug(this.opt.font_size)}`);
			cls.add({ plain: "zs-plain", dark: "zs-darkbar" }[slug(this.opt.colour)] || "zs-tinted");
			cls.toggle("zs-no-icons", !this.opt.icons);
			cls.toggle("zs-no-scrollbar", !!this.opt.no_scrollbar);
			cls.toggle("zs-tint-active", !!this.opt.tint_active);
			document.body.style.setProperty("--zs-head-gap", `${this.opt.header_gap ?? 4}px`);
			document.body.style.setProperty("--zs-panel", `${this.opt.width}px`);
			document.body.append(this.shell, this.palette, this.menu, this.tip, this.backdrop, this.notice, this.opener);
			// Version 16 lists open without the filter column. The button in the page header still shows it.
			if (localStorage.getItem("show_sidebar") === null) localStorage.setItem("show_sidebar", "false");
		}

		// ------------------------------------------------------------ the old top bar

		// Moves version 15's own controls between the top bar (phones) and the sidebar.
		move_top_bar_items() {
			const bar = document.querySelector(".navbar .navbar-nav:not(#navbar-breadcrumbs)");
			if (this.opt.top_bar || !bar) {
				if (!this.opt.top_bar) document.body.classList.remove("zs-bare");
				return;
			}
			const form = document.querySelector(".navbar form");
			this.moved = [];
			const move = (node, to, before) => {
				if (!node) return;
				this.moved.push({ node, to, before, home: node.parentNode, mark: document.createComment("zs") });
			};
			// Placed by CSS, not by Popper. A dropdown that was already used remembers the old way.
			const unpin = (button) => {
				button.setAttribute("data-display", "static");
				$(button).data("display", "static"); // jQuery may have read the attributes already
				if ($(button).data("bs.dropdown")) $(button).dropdown("dispose");
			};
			const text = (node, label) => {
				const button = node?.querySelector("[data-toggle=dropdown]");
				if (!button) return;
				unpin(button);
				button.classList.add("zs-tool");
				button.dataset.tip = label;
				button.insertAdjacentHTML("beforeend", `<span class="zs-text">${esc(label)}</span>`);
			};

			const bell = bar.querySelector(".dropdown-notifications");
			const help = bar.querySelector(".dropdown-help");
			const user = bar.querySelector(".dropdown-navbar-user");
			if (bell) {
				text(bell, __("Notifications"));
				bell.querySelector(".zs-tool")?.insertAdjacentHTML("afterbegin", icon("bell"));
			}
			if (help) {
				text(help, __("Help"));
				help.querySelector(".zs-tool")?.insertAdjacentHTML("afterbegin", icon("circle-help"));
			}
			const face = user?.querySelector("[data-toggle=dropdown]");
			if (face) {
				unpin(face);
				face.dataset.tip = this.me.name;
				face.insertAdjacentHTML("beforeend", `<span class="zs-text zs-me"><b>${esc(this.me.name)}</b><small>${esc(this.me.email)}</small></span>`);
				face.querySelectorAll("[title]").forEach((n) => n.removeAttribute("title"));
			}
			if (this.opt.search) move(document.querySelector(".navbar .search-bar"), this.palette.querySelector(".zs-search-slot"));
			if (this.opt.notifications) move(bell, this.tools);
			if (this.opt.help) move(help, this.tools);
			move(user, this.user);
			form?.querySelectorAll(".indicator-pill").forEach((pill) => move(pill, this.notice));

			// Buttons other apps put in the top bar, now or later, come along too.
			const known = ".dropdown-notifications, .dropdown-help, .dropdown-navbar-user, .dropdown-message, .vertical-bar";
			const adopt = (li) => {
				if (li.nodeType !== 1 || li.matches(known) || this.moved.some((m) => m.node === li)) return;
				li.classList.add("zs-extra");
				li.querySelectorAll("[data-toggle=dropdown]").forEach(unpin);
				move(li, this.tools);
				if (!PHONE.matches) this.place(this.moved[this.moved.length - 1], true);
			};
			[...bar.children].forEach(adopt);
			new MutationObserver((changes) => changes.forEach((c) => c.addedNodes.forEach(adopt))).observe(bar, { childList: true });

			if (this.opt.search) this.tools.prepend(this.search_btn);
			this.relocate();
			this.tidy_tools();
		}

		// A tools box whose every entry is hidden must not leave an empty gap.
		tidy_tools() {
			const shown = [...this.tools.children].some((c) => getComputedStyle(c).display !== "none");
			this.tools.classList.toggle("zs-empty", !shown);
		}

		place(item, into_sidebar) {
			if (into_sidebar) {
				if (item.node.parentNode === item.to) return;
				item.node.before(item.mark);
				item.to.append(item.node);
			} else if (item.mark.parentNode) {
				item.mark.replaceWith(item.node);
			}
		}

		relocate() {
			(this.moved || []).forEach((item) => this.place(item, !PHONE.matches));
			this.tidy_tools?.();
			const crumbs = document.getElementById("navbar-breadcrumbs");
			if (PHONE.matches && crumbs) document.querySelector(".navbar .navbar-home")?.after(crumbs);
		}

		// ------------------------------------------------------------ workspaces

		set_pages(pages) {
			const hidden = new Set(this.opt.hidden || []);
			this.pages = (pages || []).filter((p) => !Number(p.is_hidden) && !hidden.has(p.name));
			// version 15 gives a workspace without a colour a random one each time; keep the first
			this.colours ||= {};
			this.pages.forEach((p) => (this.colours[this.key(p.title, p.public)] ??= p.indicator_color || "gray"));
			this.by_key = {};
			const roots = { 0: [], 1: [] };
			const kids = {};
			for (const p of this.pages) {
				const pub = Number(p.public) ? 1 : 0;
				const parent = p.parent_page && p.parent_page !== p.title &&
					this.pages.some((x) => (Number(x.public) ? 1 : 0) === pub && x.title === p.parent_page);
				if (parent) (kids[`${pub}/${p.parent_page}`] ||= []).push(p);
				else if (!p.parent_page && !roots[pub].some((x) => x.title === p.title)) roots[pub].push(p);
			}
			const build = (p, parent) => {
				const key = this.key(p.title, p.public);
				const entry = { key, page: p, parent, label: __(p.title), href: this.page_href(p), kids: [] };
				this.by_key[key] = entry;
				if (!parent) entry.kids = (kids[key] || []).map((k) => build(k, entry));
				return entry;
			};
			// pinned workspaces first, in the order chosen
			const pinned = this.opt.pinned || [];
			const rank = (p) => (pinned.includes(p.name) ? pinned.indexOf(p.name) : pinned.length);
			for (const list of Object.values(roots)) list.sort((a, b) => rank(a) - rank(b));
			this.roots = { personal: roots[0].map((p) => build(p)), public: roots[1].map((p) => build(p)) };
			this.menus.clear();
			if (this.rail) this.draw_tiles();
			else this.draw_list();
			const saved = this.by_key[store.get(MODULE, "")];
			this.module = null;
			if (this.rail) this.open_module(saved || this.roots.public[0] || this.roots.personal[0]);
			this.sync();
		}

		key(title, is_public) {
			return `${Number(is_public) ? 1 : 0}/${title}`;
		}

		page_href(p) {
			const slug = encodeURIComponent(frappe.router.slug(p.title));
			return Number(p.public) ? `/app/${slug}` : `/app/private/${slug}`;
		}

		// A workspace's icon: its own icon, as chosen on the workspace. If the site has no such
		// icon, a version 16 icon that means the same, else its first letter. Personal workspaces
		// keep the coloured letter, as their colour is what version 15 shows for them.
		page_icon(p) {
			const letter = esc(([...__(p.title)][0] || "?").toUpperCase());
			const own = Number(p.public) && p.icon;
			const alt = BY_TITLE[p.title] || ICONS[p.icon] || "";
			if (own) {
				return `<span class="zs-own" data-own="${esc(p.icon)}" data-alt="${esc(alt)}" data-letter="${letter}">${frappe.utils.icon(esc(p.icon), "md")}</span>`;
			}
			if (Number(p.public) && alt) return icon(alt);
			return `<span class="zs-letter" data-color="${Number(p.public) ? "" : esc(this.colours[this.key(p.title, p.public)])}">${letter}</span>`;
		}

		// Swap any icon the site does not have, once the site's icons have loaded. Sprites load
		// after the page, so until then the check waits; after a few seconds it decides anyway.
		own_icons(root = this.shell) {
			const ready = this.icons_ready || document.querySelector("[id^='icon-'], symbol[id^='es-']");
			if (!ready) return;
			this.icons_ready = true;
			root.querySelectorAll(".zs-own:not([data-checked])").forEach((n) => {
				n.dataset.checked = 1;
				const id = n.dataset.own.startsWith("es-") ? n.dataset.own : `icon-${n.dataset.own}`;
				if (document.getElementById(id)) return;
				n.innerHTML = n.dataset.alt ? icon(n.dataset.alt) : `<span class="zs-letter">${esc(n.dataset.letter)}</span>`;
			});
		}

		draw_tiles() {
			const tile = (w) => `<a class="zs-tile" href="${esc(w.href)}" data-key="${esc(w.key)}" data-tip="${esc(w.label)}"
				aria-label="${esc(w.label)}">${this.page_icon(w.page)}</a>`;
			const { personal, public: shared } = this.roots;
			this.tiles.innerHTML = shared.map(tile).join("") + (personal.length && shared.length ? `<hr>` : "") + personal.map(tile).join("");
			this.own_icons();
		}

		// ------------------------------------------------------------ panel contents

		draw_list() {
			const section = (id, label, list) => {
				if (!list.length) return "";
				const nodes = list.map((w) => ({
					key: w.key, label: w.label, href: w.href, icon: this.page_icon(w.page), page: true,
					kids: w.kids.map((k) => ({ key: k.key, label: k.label, href: k.href, page: true })),
				}));
				return `<div class="zs-section">${esc(label)}</div>${this.rows(nodes)}`;
			};
			const { personal, public: shared } = this.roots;
			this.nav.innerHTML = personal.length && this.opt.section_titles
				? section("personal", __("Personal", null, "Workspace Category"), personal) + section("public", __("Public", null, "Workspace Category"), shared)
				: this.rows([...personal, ...shared].map((w) => ({ key: w.key, label: w.label, href: w.href, icon: this.page_icon(w.page), page: true,
					kids: w.kids.map((k) => ({ key: k.key, label: k.label, href: k.href, page: true })) })));
			this.own_icons();
		}

		load(entry) {
			const name = entry.page.name;
			if (!this.menus.has(name)) {
				const asked = frappe.xcall(METHOD, { name }).then(
					(data) => data || { shortcuts: [], cards: [] },
					() => ({ shortcuts: [], cards: [] })
				);
				this.menus.set(name, asked);
				asked.then((data) => this.menus.get(name) === asked && this.menus.set(name, data));
			}
			return this.menus.get(name);
		}

		async open_module(entry) {
			if (!entry || entry === this.module) return;
			this.module = entry;
			store.set(MODULE, entry.key);
			this.title.textContent = entry.label;
			this.mark_tile();
			const ready = this.load(entry);
			if (ready instanceof Promise) {
				this.nav.innerHTML = this.rows(this.own_rows(entry)) + `<div class="zs-wait"><i></i><i></i><i></i><i></i></div>`;
				this.mark_row();
			}
			const data = await ready;
			if (this.module !== entry) return; // moved on while it loaded
			this.nav.innerHTML = this.rows(this.module_rows(entry, data));
			this.nav.scrollTop = 0;
			this.own_icons();
			this.sync();
		}

		own_rows(entry) {
			return [{ key: entry.key, label: __("Home"), href: entry.href, icon: icon("house"), page: true }];
		}

		module_rows(entry, data) {
			const rows = this.own_rows(entry);
			for (const kid of entry.kids) {
				rows.push({ key: kid.key, label: kid.label, href: kid.href, icon: this.page_icon(kid.page), page: true, lazy: kid.key });
			}
			const seen = new Set();
			for (const s of data.shortcuts) {
				const row = this.link_row(s);
				if (!row || seen.has(row.href)) continue;
				seen.add(row.href);
				const word = s.link_type === "DocType" && GROUPS.find(([w]) => w.test(s.label || ""));
				rows.push({ ...row, icon: icon((word && word[1]) || BY_TYPE[s.link_type] || "file-text") });
			}
			for (const card of data.cards) {
				const kids = card.links.map((l) => this.link_row(l)).filter(Boolean);
				if (kids.length) {
					const found = GROUPS.find(([word]) => word.test(card.label || ""));
					rows.push({ key: `${entry.key}:${card.label}`, label: card.label, icon: icon(found ? found[1] : "folder"), kids });
				}
			}
			return rows;
		}

		link_row(item) {
			const type = item.link_type || "DocType";
			if (type === "URL") return item.url && { key: item.url, label: item.label, href: item.url, external: /^https?:/i.test(item.url) };
			if (!item.link_to) return null;
			const href = frappe.utils.generate_route({
				type, name: item.link_to, is_query_report: item.is_query_report, doc_view: item.doc_view,
				kanban_board: item.kanban_board, report_ref_doctype: item.report_ref_doctype,
			});
			return { key: `${type}:${item.link_to}:${item.label}`, label: item.label || item.link_to, href, filters: type === "DocType" ? item.filters : "" };
		}

		// A row is a link, a group, or both (a workspace with workspaces under it).
		rows(list, nested) {
			return `<ul class="zs-list">${list.map((r) => {
				const group = Boolean(r.kids?.length || r.lazy);
				const open = group && (this.folds[r.key] ?? !!this.opt.open_groups) === true;
				const safe = !/^\s*javascript:/i.test(r.href || "");
				const inner = `${nested ? "" : `<span class="zs-icon">${r.icon || ""}</span>`}<span class="zs-text">${esc(r.label)}</span>`;
				const fold = group ? `<button type="button" class="zs-fold" data-fold aria-expanded="${open}"
					aria-label="${esc(__("Toggle Section: {0}", [r.label]))}">${icon("chevron-right")}</button>` : "";
				const body = r.href && safe
					? `<a class="zs-link" href="${esc(r.href)}" ${r.external ? `target="_blank" rel="noopener"` : ""} ${r.page ? "data-page" : ""}
						${r.filters ? `data-filters="${esc(r.filters)}"` : ""}>${inner}</a>${fold}`
					: `<button type="button" class="zs-link" data-fold aria-expanded="${open}">${inner}${icon("chevron-right")}</button>`;
				return `<li class="zs-item ${open ? "zs-unfolded" : ""}" data-key="${esc(r.key)}" ${r.lazy ? `data-lazy="${esc(r.lazy)}"` : ""}
					data-tip="${esc(r.label)}"><div class="zs-row">${body}</div>${group ? `<div class="zs-kids">${r.kids?.length ? this.rows(r.kids, true) : ""}</div>` : ""}</li>`;
			}).join("")}</ul>`;
		}

		async toggle_fold(item, open = !item.classList.contains("zs-unfolded"), remember = true) {
			item.classList.toggle("zs-unfolded", open);
			item.querySelectorAll(":scope > .zs-row [data-fold]").forEach((b) => b.setAttribute("aria-expanded", open));
			if (remember) {
				this.folds[item.dataset.key] = open;
				store.set(FOLDS, this.folds);
			}
			if (open) await this.fill_lazy(item);
		}

		// A workspace under this one: its links are fetched when it is first opened.
		async fill_lazy(item) {
			const kid = this.by_key[item.dataset.lazy];
			if (!kid || item.dataset.full) return;
			item.dataset.full = 1;
			const box = item.querySelector(":scope > .zs-kids");
			box.innerHTML = `<div class="zs-wait"><i></i><i></i></div>`;
			const data = await this.load(kid);
			const seen = new Set();
			const links = [...data.shortcuts, ...data.cards.flatMap((c) => c.links)].map((l) => this.link_row(l))
				.filter((r) => r && !seen.has(r.href) && seen.add(r.href));
			box.innerHTML = links.length ? this.rows(links, true) : `<div class="zs-none">${esc(__("No links"))}</div>`;
			this.mark_row();
		}

		// ------------------------------------------------------------ where am I

		route_entry() {
			const route = frappe.get_route();
			if (!route || route[0] !== "Workspaces" || !route[1]) return null;
			return this.by_key[route[1] === "private" ? this.key(route[2], 0) : this.key(route[1], 1)] || null;
		}

		crumb_entry() {
			if (!frappe.get_route()) return null;
			const name = frappe.breadcrumbs.all[frappe.breadcrumbs.current_page()]?.workspace;
			return Object.values(this.by_key).find((e) => Number(e.page.public) && e.page.name === name) || null;
		}

		// Follow the page: the workspace itself, or the one its breadcrumb names. A list or form
		// that is in the open menu keeps that menu, as version 16 does.
		sync() {
			const here = this.route_entry();
			if (this.rail) {
				const found = !here && this.find_row();
				const entry = here || (!found && this.crumb_entry());
				if (entry && (entry.parent || entry) !== this.module) return this.open_module(entry.parent || entry);
			}
			this.mark_row();
			this.mark_tile();
		}

		find_row() {
			const route = frappe.get_route();
			if (!route) return null;
			const here = this.route_entry();
			if (here) return this.nav.querySelector(`.zs-item[data-key="${CSS.escape(here.key)}"]`);
			if (!this.rail) {
				const crumb = this.crumb_entry();
				return crumb && this.nav.querySelector(`.zs-item[data-key="${CSS.escape(crumb.key)}"]`);
			}
			const tidy = (path) => decodeURIComponent(path).replace(/\/view\/.*$/, "").replace(/\/+$/, "").toLowerCase();
			const full = decodeURIComponent(location.pathname).toLowerCase();
			const short = tidy(location.pathname);
			let best = null;
			let score = 0;
			this.nav.querySelectorAll("a.zs-link:not([data-page], [target])").forEach((a) => {
				const path = decodeURIComponent(a.pathname).toLowerCase();
				const base = tidy(a.pathname);
				const points = path === full ? 3000 : base === short ? 2000 : full.startsWith(`${base}/`) ? 1000 + base.length : 0;
				if (points > score) [best, score] = [a.closest(".zs-item"), points];
			});
			return best;
		}

		mark_row() {
			this.nav.querySelectorAll(".zs-active").forEach((n) => {
				n.classList.remove("zs-active");
				n.querySelector("a")?.removeAttribute("aria-current");
			});
			const item = this.find_row();
			if (!item) return (this.marked = null);
			item.classList.add("zs-active");
			item.querySelector("a")?.setAttribute("aria-current", "page");
			if (this.marked === item.dataset.key) return;
			this.marked = item.dataset.key;
			// open the group it sits in, without making that a lasting choice
			const group = item.parentElement.closest(".zs-item");
			if (group && !group.classList.contains("zs-unfolded")) this.toggle_fold(group, true, false);
			if (item.dataset.lazy && !item.classList.contains("zs-unfolded")) this.toggle_fold(item, true, false);
			if (!PHONE.matches) item.scrollIntoView({ block: "nearest" });
		}

		mark_tile() {
			if (!this.rail) return;
			this.tiles.querySelectorAll(".zs-tile").forEach((t) => {
				const on = t.dataset.key === this.module?.key;
				if (on && !t.classList.contains("zs-active")) t.scrollIntoView({ block: "nearest" });
				t.classList.toggle("zs-active", on);
				on ? t.setAttribute("aria-current", "true") : t.removeAttribute("aria-current");
			});
		}

		// ------------------------------------------------------------ open, collapsed, hidden

		set_state(state) {
			this.state = state;
			store.set(STATE, state);
			this.apply();
			$(document.body).trigger("toggleSidebar");
			// Charts follow their container. Report tables have to be told.
			for (const view of [frappe.query_report, window.cur_list]) {
				if (view?.datatable?.datatableWrapper?.offsetParent) view.datatable.style?.setBodyStyle?.();
			}
		}

		toggle() {
			if (PHONE.matches) return this.drawer(false);
			// while peeking, the sidebar is really collapsed: a click keeps it open for good
			this.set_state(this.state === "open" ? "collapsed" : "open");
		}

		drawer(open = !document.body.classList.contains("zs-drawer")) {
			document.body.classList.toggle("zs-drawer", open);
			this.label();
			if (open) this.head.focus({ preventScroll: true });
		}

		// Single List, collapsed: pointing at the strip shows the full list over the page for a moment.
		peek(on) {
			clearTimeout(this.peek_timer);
			if (on && (!this.opt.peek || this.rail || this.state !== "collapsed" || PHONE.matches || this.peeking)) return;
			if (!on && !this.peeking) return;
			this.peek_timer = setTimeout(() => {
				this.peeking = on;
				const cls = document.body.classList;
				cls.toggle("zs-peeking", on);
				cls.toggle("zs-collapsed", !on);
				cls.toggle("zs-open", on);
				if (!on) this.hide_tip();
			}, on ? 280 : 200);
		}

		apply() {
			clearTimeout(this.peek_timer);
			this.peeking = false;
			document.body.classList.remove("zs-peeking");
			this.close_menu();
			this.hide_tip();
			for (const s of ["open", "collapsed"]) document.body.classList.toggle(`zs-${s}`, s === this.state);
			this.label();
		}

		label() {
			const text = this.state === "open" ? __("Collapse sidebar") : __("Expand sidebar");
			this.arrow.title = text;
			this.arrow.setAttribute("aria-label", text);
			const shown = document.body.classList.contains("zs-drawer");
			const opener = shown ? __("Close Menu") : __("Open Menu");
			this.opener.title = opener;
			this.opener.setAttribute("aria-label", opener);
			this.opener.setAttribute("aria-expanded", shown);
		}

		// ------------------------------------------------------------ menu under the title

		// Only what belongs to the sidebar itself. Settings live in the workspace pages and the hub.
		menu_items() {
			const go = (route) => () => frappe.set_route(route);
			return [
				...(this.rail
					? [...this.roots.public, ...this.roots.personal].map((w) => ({
						label: w.label, html: this.page_icon(w.page), run: go(w.href), on: w === this.module, scroll: true,
					}))
					: []),
				"-",
				!PHONE.matches && {
					label: this.state === "open" ? __("Collapse sidebar") : __("Expand sidebar"),
					icon: "panel-left",
					run: () => this.toggle(),
				},
			].filter(Boolean);
		}

		open_menu() {
			const items = this.menu_items();
			const button = (i, n) => `<button type="button" role="menuitem" data-i="${n}" class="${i.on ? "zs-current" : ""}">
				<span class="zs-icon">${i.html || icon(i.icon)}</span><span>${esc(i.label)}</span></button>`;
			const first = items.findIndex((i) => !i.scroll);
			this.menu.innerHTML =
				(first > 0 ? `<div class="zs-menu-scroll">${items.slice(0, first).map(button).join("")}</div>` : "") +
				items.map((i, n) => (n < first ? "" : i === "-" ? `<hr>` : button(i, n))).join("");
			// rules only between things
			this.menu.querySelectorAll("hr").forEach((hr) => {
				if (!hr.previousElementSibling || !hr.nextElementSibling || hr.nextElementSibling.tagName === "HR") hr.remove();
			});
			this.menu.hidden = false;
			this.head.setAttribute("aria-expanded", "true");
			const r = this.head.getBoundingClientRect();
			const rtl = document.documentElement.dir === "rtl";
			Object.assign(this.menu.style, {
				top: `${r.bottom + 4}px`, maxHeight: `${innerHeight - r.bottom - 16}px`,
				left: rtl ? "auto" : `${r.left}px`, right: rtl ? `${innerWidth - r.right}px` : "auto",
			});
			this.own_menu_icons();
			this.menu.onclick = (e) => {
				const b = e.target.closest("[data-i]");
				if (!b) return;
				this.close_menu();
				this.drawer(false);
				items[b.dataset.i].run();
			};
		}

		own_menu_icons() {
			this.own_icons(this.menu);
		}

		close_menu() {
			this.menu.hidden = true;
			this.head.setAttribute("aria-expanded", "false");
		}

		// ------------------------------------------------------------ search

		open_search() {
			document.getElementById("navbar-search")?.focus();
		}

		// ------------------------------------------------------------ tooltips

		show_tip(target) {
			const text = target.dataset.tip;
			const in_panel = this.panel.contains(target);
			// names are already readable in an open panel
			const narrow = this.state === "collapsed" && !this.rail && !this.peeking;
			if (!text || PHONE.matches || (in_panel && !narrow)) return this.hide_tip();
			if (target.closest(".show")) return this.hide_tip();
			const box = (target.querySelector(":scope > .zs-row") || target).getBoundingClientRect();
			this.tip.textContent = text;
			this.tip.hidden = false;
			const rtl = document.documentElement.dir === "rtl";
			this.tip.style.top = `${box.top + box.height / 2}px`;
			this.tip.style.left = rtl ? "auto" : `${box.right + 10}px`;
			this.tip.style.right = rtl ? `${innerWidth - box.left + 10}px` : "auto";
		}

		hide_tip() {
			this.tip.hidden = true;
		}

		// ------------------------------------------------------------ events

		bind() {
			this.shell.addEventListener("mouseenter", (e) => !e.target.closest?.(".zs-edge, .zs-arrow") && this.peek(true));
			this.shell.addEventListener("mouseleave", () => this.peek(false));
			this.arrow.addEventListener("click", () => this.toggle());
			this.shell.querySelector(".zs-edge").addEventListener("click", () => this.toggle());
			this.opener.addEventListener("click", () => this.drawer());
			this.backdrop.addEventListener("click", () => this.drawer(false));
			this.head.addEventListener("click", (e) => {
				e.stopPropagation();
				if (this.state === "collapsed" && !this.rail && !this.peeking && !PHONE.matches) return this.set_state("open");
				this.menu.hidden ? this.open_menu() : this.close_menu();
			});
			document.addEventListener("click", (e) => !this.menu.contains(e.target) && this.close_menu());

			this.nav.addEventListener("click", (e) => {
				const fold = e.target.closest("[data-fold]");
				if (fold) return this.toggle_fold(fold.closest(".zs-item"));
				const link = e.target.closest("a.zs-link");
				if (!link) return;
				if (link.dataset.filters && !e.ctrlKey && !e.metaKey) {
					const filters = frappe.utils.get_filter_from_json(link.dataset.filters);
					if (filters) frappe.route_options = filters;
				}
				if (!link.target) this.drawer(false);
			});
			// An icon opens its workspace. If the menu was folded away, a click on the icon you are
			// already on brings it back.
			this.tiles?.addEventListener("click", (e) => {
				const tile = e.target.closest(".zs-tile");
				if (!tile || e.ctrlKey || e.metaKey) return;
				const entry = this.by_key[tile.dataset.key];
				if (entry === this.module && this.state === "collapsed" && !PHONE.matches) {
					e.preventDefault();
					e.stopPropagation();
					return this.set_state("open");
				}
				this.open_module(entry);
			});

			const tip = (e) => {
				const target = e.target.closest?.("[data-tip]");
				target ? this.show_tip(target) : this.hide_tip();
			};
			this.shell.addEventListener("mouseover", tip);
			this.shell.addEventListener("focusin", (e) => e.target.matches(":focus-visible") && tip(e));
			this.shell.addEventListener("mouseleave", () => this.hide_tip());
			this.shell.addEventListener("focusout", () => this.hide_tip());
			this.shell.addEventListener("click", () => this.hide_tip());
			this.shell.addEventListener("scroll", () => this.hide_tip(), true);

			// The box is always there, only unseen, so every way version 15 has of focusing it opens it.
			this.search_btn.addEventListener("click", () => this.open_search());
			this.palette.addEventListener("focusin", () => this.palette.classList.add("zs-show"));
			this.palette.addEventListener("focusout", () =>
				setTimeout(() => !this.palette.contains(document.activeElement) && this.palette.classList.remove("zs-show"), 120)
			);
			this.palette.addEventListener("mousedown", (e) => {
				if (e.target !== this.palette) return;
				e.preventDefault();
				document.getElementById("navbar-search")?.blur();
			});
			if (!this.opt.top_bar && this.opt.search) {
				document.getElementById("navbar-search")?.setAttribute("tabindex", "-1");
				frappe.ui.keys.add_shortcut({ shortcut: "ctrl+k", action: (e) => (e.preventDefault(), this.open_search(), false), description: __("Search") });
			}

			document.addEventListener("keydown", (e) => {
				if (this.opt.shortcut && (e.ctrlKey || e.metaKey) && (e.code === "Backslash" || e.key === "\\")) {
					e.preventDefault();
					return PHONE.matches ? this.drawer() : this.toggle();
				}
				if (e.key === "Escape") {
					this.close_menu();
					this.hide_tip();
					if (document.body.classList.contains("zs-drawer")) this.drawer(false);
				}
				if (!this.menu.hidden && ["ArrowDown", "ArrowUp"].includes(e.key)) {
					const all = [...this.menu.querySelectorAll("button")];
					const at = all.indexOf(document.activeElement);
					all[(at + (e.key === "ArrowDown" ? 1 : -1) + all.length) % all.length]?.focus();
					e.preventDefault();
				}
			});

			PHONE.addEventListener("change", () => {
				this.drawer(false);
				this.relocate();
				this.apply();
				frappe.breadcrumbs.update();
			});
			const symbols = document.getElementById("all-symbols");
			if (symbols) new MutationObserver(() => this.own_icons()).observe(symbols, { childList: true, subtree: true });
			// whatever happens with the sprites, decide within a few seconds
			setTimeout(() => {
				this.icons_ready = true;
				this.own_icons();
				this.own_icons(this.menu);
			}, 4000);
			requestAnimationFrame(() => this.tidy_tools());
			setTimeout(() => this.tidy_tools(), 1500); // after the other apps have added their buttons
			frappe.router.on("change", () => this.sync());
		}

		// The breadcrumb stands in the page header, in front of the title.
		place_crumbs() {
			if (!document.body.classList.contains("zs-bare") || PHONE.matches) return;
			const title = [...document.querySelectorAll("#body > .page-container")].find((p) => p.offsetParent !== null)?.querySelector(".title-area");
			const crumbs = document.getElementById("navbar-breadcrumbs");
			if (!title || !crumbs) return;
			if (crumbs.parentNode !== title) title.prepend(crumbs);
			// the last one usually repeats the title that follows it
			const last = crumbs.querySelector("li:last-child");
			const view = (frappe.get_route() || [])[0];
			last?.classList.toggle("zs-repeat", last.classList.contains("disabled") || view === "List" || view === "Tree");
		}
	}

	// ---------------------------------------------------------------- start

	const start = () => {
		const options = frappe.boot?.zkt_sidebar;
		const pages = frappe.boot?.allowed_workspaces || [];
		if (!options || !pages.length || zkt.sidebar || frappe.boot.home_page === "setup-wizard") return;

		// The breadcrumb list could leave with a page that Frappe removes, so it is remade if missing.
		const before = frappe.breadcrumbs.update;
		frappe.breadcrumbs.update = function (...args) {
			if (!document.getElementById("navbar-breadcrumbs")) {
				document.querySelector(".navbar .container")?.append(el(`<ul class="nav navbar-nav d-none d-sm-flex" id="navbar-breadcrumbs"></ul>`));
			}
			const result = before.apply(this, args);
			zkt.sidebar?.place_crumbs();
			zkt.sidebar?.sync();
			return result;
		};
		// Creating, renaming, moving, hiding or deleting a workspace redraws the standard sidebar.
		const view = frappe.views?.Workspace?.prototype;
		if (view?.make_sidebar) {
			const make = view.make_sidebar;
			view.make_sidebar = function (...args) {
				const result = make.apply(this, args);
				zkt.sidebar?.set_pages([...this.public_pages, ...this.private_pages]);
				return result;
			};
		}
		fetch(`/assets/zkt_integration/icons/lucide-subset.svg?v=${options.version}`)
			.then((r) => (r.ok ? r.text() : ""))
			.then((svg) => document.body.insertAdjacentHTML("beforeend", svg))
			.catch(() => {});
		zkt.sidebar = new Sidebar(options, pages);
		zkt.sidebar.place_crumbs();
	};

	window.zkt = window.zkt || {};
	window.zkt.sidebar_js_version = VERSION;
	// The separate Desk Sidebar app, which this one includes, stays asleep if it is still installed.
	if (frappe.boot?.zkt_sidebar) frappe.desk_sidebar ||= { render() {}, set_active() {} };
	$(document).on("app_ready", start);
})();
