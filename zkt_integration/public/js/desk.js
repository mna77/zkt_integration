// ZKT Integration - options the Administrator sets for everyone, and the notice bar.
// Read from frappe.boot.zkt_desk (see desk_options.py). Runs before the desk is drawn, so
// hidden things never flash on screen.
(function () {
	const opt = window.frappe && frappe.boot && frappe.boot.zkt_desk;
	if (!opt) return;
	const root = document.documentElement;

	root.classList.toggle("zkt-no-help", !!opt.hide_help);
	root.classList.toggle("zkt-no-notifications", !!opt.hide_notifications);
	root.classList.toggle("zkt-no-search", !!opt.hide_search);
	root.classList.toggle("zkt-no-onboarding", !!opt.hide_onboarding);
	root.classList.toggle("zkt-ws-locked", !!opt.workspaces_locked);
	root.classList.toggle("zkt-no-form-details", !!opt.hide_form_details);
	root.classList.toggle("zkt-no-list-filters", !!opt.hide_list_filters);
	root.classList.toggle("zkt-no-likes", !!opt.hide_like_comment);

	// The top bar is drawn from these lists, so an entry left out here is never drawn at all.
	const nav = frappe.boot.navbar_settings || {};
	(nav.settings_dropdown || []).forEach((item) => {
		if (opt.menu.includes(item.item_label)) item.hidden = 1;
	});
	if (opt.hide_help) (nav.help_dropdown || []).forEach((item) => (item.hidden = 1));

	// ---- one theme for everyone
	if (opt.theme) {
		const system = () => (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
		const set = () => {
			root.setAttribute("data-theme-mode", opt.theme);
			root.setAttribute("data-theme", opt.theme === "automatic" ? system() : opt.theme);
		};
		set();
		if (frappe.boot.user) frappe.boot.user.desk_theme = opt.theme[0].toUpperCase() + opt.theme.slice(1);
		if (opt.theme === "automatic") matchMedia("(prefers-color-scheme: dark)").addEventListener("change", set);
	}

	// ---- the Administrator's own CSS, last of all
	if (opt.css) {
		const style = document.createElement("style");
		style.id = "zkt-custom-css";
		style.textContent = opt.css;
		document.head.appendChild(style);
	}

	// ---- notice bar
	const KEY = "zkt_notice:closed";
	let timer = null;

	function closed(id) {
		try {
			return localStorage.getItem(KEY) === id;
		} catch {
			return false;
		}
	}

	function notice() {
		clearTimeout(timer);
		const n = opt.notice;
		const old = document.getElementById("zkt-notice");
		if (!n || closed(n.id)) return old && old.remove();
		const now = Date.now();
		const due = (!n.from || n.from <= now) && (!n.to || now < n.to);
		// check again when it starts or ends (timers longer than a day are not kept exactly)
		const next = [n.from, n.to].filter((t) => t > now).sort((a, b) => a - b)[0];
		if (next) timer = setTimeout(notice, Math.min(next - now + 500, 3600000));
		if (!due) return old && old.remove();
		if (old) return;
		const host = document.querySelector(".main-section");
		if (!host) return;
		const bar = document.createElement("div");
		bar.id = "zkt-notice";
		bar.className = `zkt-notice zkt-notice-${n.kind}`;
		bar.setAttribute("role", n.kind === "danger" || n.kind === "warning" ? "alert" : "status");
		const text = document.createElement("div");
		text.className = "zkt-notice-text";
		text.textContent = n.text;
		bar.appendChild(text);
		if (n.link) {
			const a = document.createElement("a");
			a.className = "zkt-notice-link";
			a.href = n.link;
			a.textContent = n.link_text;
			if (/^https?:/i.test(n.link)) {
				a.target = "_blank";
				a.rel = "noopener";
			}
			bar.appendChild(a);
		}
		if (n.closable) {
			const x = document.createElement("button");
			x.type = "button";
			x.innerHTML = "&times;";
			x.setAttribute("aria-label", __("Close"));
			x.addEventListener("click", () => {
				try {
					localStorage.setItem(KEY, n.id);
				} catch {
					// not remembered; it comes back on the next page load
				}
				bar.remove();
			});
			bar.appendChild(x);
		}
		const body = host.querySelector("#body");
		body ? host.insertBefore(bar, body) : host.prepend(bar);
	}

	window.zkt = window.zkt || {};
	window.zkt.show_notice = notice;
	window.zkt.desk_js_version = "2.3.1";

	$(document).on("app_ready", () => {
		notice();
		document.addEventListener("visibilitychange", () => !document.hidden && notice());
		if (opt.theme && frappe.ui.ThemeSwitcher) {
			frappe.ui.ThemeSwitcher.prototype.show = () =>
				frappe.show_alert({ message: __("The theme is set for everyone on this site."), indicator: "blue" });
		}
		if (opt.hide_search) {
			// Ctrl+K and Ctrl+G would still reach the hidden box
			document.addEventListener(
				"keydown",
				(e) => {
					if ((e.ctrlKey || e.metaKey) && ["k", "g"].includes(String(e.key).toLowerCase())) {
						e.stopImmediatePropagation();
						e.preventDefault();
					}
				},
				true
			);
		}
	});
})();
