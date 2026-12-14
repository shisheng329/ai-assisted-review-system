// Streamlit owns the widgets. This component only handles position, focus and shortcuts.
(() => {
    let doc, host;
    try { host = window.parent; doc = host.document; } catch { return; }
    const main = doc.querySelector('[data-testid="stMain"]');
    if (!main) return;
    const active = selector => Array.from(main.querySelectorAll(selector)).find(
        node => !node.closest('[data-stale="true"]') && node.getClientRects().length
    );
    const frame = window.frameElement;
    const bar = () => active(".st-key-work_actions");
    const controlBox = node => node?.closest(
        'label, [data-testid="stTextArea"], [data-testid="stTextInput"], [data-testid="stSelectbox"], [data-testid="stNumberInput"]'
    ) || node;

    // Native Tab navigation may stop behind a sticky footer. Measure the real
    // obstruction, including wrapping translations and the on-screen keyboard.
    function bounds() {
        const viewport = host.visualViewport;
        const header = doc.querySelector('[data-testid="stHeader"]');
        const top = Math.max(viewport?.offsetTop || 0, header?.getBoundingClientRect().bottom || 0);
        const bottom = Math.min(main.getBoundingClientRect().bottom, (viewport?.offsetTop || 0) + (viewport?.height || host.innerHeight));
        const footer = bar()?.getBoundingClientRect();
        const overlap = footer && footer.bottom >= bottom - 1 && footer.top < bottom ? bottom - footer.top : 0;
        main.style.setProperty("--safe-bottom", Math.ceil(overlap + 16) + "px");
        return [top + 12, bottom - overlap - 12];
    }
    function reveal(target) {
        if (!frame?.isConnected || !main.contains(target) || target.closest(".st-key-work_actions")) return;
        const box = controlBox(target);
        const rect = box.getBoundingClientRect();
        if (!rect.height) return;
        const [top, bottom] = bounds();
        if (rect.top >= top && rect.bottom <= bottom) return;
        const delta = rect.height >= bottom - top ? rect.top - top :
            rect.bottom > bottom ? rect.bottom - bottom : rect.top - top;
        main.scrollBy({top: delta, behavior: "instant"});
    }
    let check;
    const focusChanged = () => {
        host.cancelAnimationFrame(check);
        check = host.requestAnimationFrame(() => {
            const target = doc.activeElement;
            if (target?.matches("input, textarea, button, summary, select, [tabindex]:focus-visible")) reveal(target);
        });
    };
    // The compact jump link is useful only while its target is out of view.
    // Keep its row height stable when it gives way to the save status.
    function updateReviewLink() {
        const footer = bar();
        if (!footer?.querySelector(".st-key-locate_review")) return;
        const field = active('.st-key-review_desk [class*="_exclusion_reason"]') ||
            active('.st-key-review_desk [role="radiogroup"]');
        if (!field) return;
        const box = field.getBoundingClientRect();
        const [top, bottom] = bounds();
        footer.toggleAttribute("data-choice-visible", box.top >= top && box.bottom <= bottom + 8);
    }
    const resize = () => {
        if (!frame?.isConnected) return;
        bounds();
        updateReviewLink();
        if (doc.activeElement?.matches("input,textarea")) focusChanged();
    };
    const observer = new ResizeObserver(resize);
    observer.observe(main);
    if (bar()) observer.observe(bar());
    const rememberList = event => {
        if (event.target.closest(".st-key-reader_rows button") && !active(".st-key-record_details")) {
            main.dataset.listOffset = String(main.scrollTop);
        }
    };
    if (main.querySelector(".st-key-locate_review")) {
        main.addEventListener("scroll", updateReviewLink, {passive: true});
        const desk = active(".st-key-review_desk");
        if (desk) observer.observe(desk);
    }
    main.addEventListener("click", rememberList, true);
    main.addEventListener("focusin", focusChanged);
    host.visualViewport?.addEventListener("resize", resize);
    host.addEventListener("resize", resize);

    const position = attempts => {
        if (!frame?.isConnected) return;
        bounds();
        if (task.field) {
            const group = active(".st-key-" + task.field);
            const input = group?.querySelector("input:checked, textarea") || group?.querySelector("input");
            if (!input && attempts) {
                host.requestAnimationFrame(() => position(attempts - 1));
                return;
            }
            if (input) {
                input.focus({preventScroll: true});
                reveal(input);
                return;
            }
        }
        if (task.reader) {
            const panel = active(".st-key-record_details");
            const list = active(".st-key-reader_rows");
            if (task.reader === "back" && list) {
                main.scrollTop = Number(main.dataset.listOffset || 0);
                const row = list.querySelector('button[kind="primary"]');
                row?.focus({preventScroll: true});
                if (row) reveal(row);
            } else {
                const target = task.reader === "page" ? list : panel;
                const [top, bottom] = bounds();
                if (target && (!list || target.getBoundingClientRect().top < top ||
                    target.getBoundingClientRect().top > bottom - 160)) {
                    main.scrollBy({top: target.getBoundingClientRect().top - top, behavior: "instant"});
                }
                if (!list) panel?.querySelector(".st-key-reader_back button")?.focus({preventScroll: true});
                panel?.querySelectorAll(".readonly-panel pre").forEach(box => { box.scrollTop = 0; });
            }
        }
        if (task.reset) {
            main.scrollTop = 0;
            main.querySelectorAll(".readonly-panel pre").forEach(box => { box.scrollTop = 0; });
        }
    };
    host.requestAnimationFrame(() => position(20));

    const keydown = event => {
        if (!window.frameElement?.isConnected || event.defaultPrevented || event.repeat ||
            event.isComposing || event.ctrlKey || event.altKey || event.metaKey || event.shiftKey ||
            doc.querySelector('[role="dialog"], [role="listbox"], [data-baseweb="popover"]')) return;
        if (event.target.closest('textarea, input:not([type="radio"]):not([type="checkbox"]), select, [contenteditable="true"], [role="combobox"]')) return;
        const desk = active(".st-key-review_desk");
        if (!desk || doc.getSelection()?.toString()) return;
        let control;
        if (["1", "2", "3"].includes(event.key)) {
            control = desk.querySelectorAll('input[type="radio"]')[Number(event.key) - 1];
        } else if (event.key === "j" || event.key === "k") {
            control = active(".st-key-work_actions .st-key-review_" + (event.key === "j" ? "next" : "previous") + " button");
        }
        if (!control || control.disabled || control.closest('[data-stale="true"]')) return;
        event.preventDefault();
        control.click();
    };
    if (task.shortcuts) doc.addEventListener("keydown", keydown);
    window.addEventListener("pagehide", () => {
        observer.disconnect();
        host.cancelAnimationFrame(check);
        main.removeEventListener("scroll", updateReviewLink);
        main.removeEventListener("click", rememberList, true);
        main.removeEventListener("focusin", focusChanged);
        host.visualViewport?.removeEventListener("resize", resize);
        host.removeEventListener("resize", resize);
        doc.removeEventListener("keydown", keydown);
    }, {once: true});
})();
